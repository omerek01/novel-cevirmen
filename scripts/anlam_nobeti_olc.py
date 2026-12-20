"""Anlam nöbetinin ölçümü (yeni sözcüklerle, 2026-12-20).

Kitap baştan sona yeniden oynatılır; nöbetin sayım, tetik, örnekleme ve kart kuralları canlıdakiyle
aynı fonksiyonlardır (`core.anlam_nobeti`). KAYIT YAZMAZ; tetikte model çağırır (Öner zinciri).

* Yakalama seti: kayıt geçmişinde eklenişinden en az 50 bölüm sonra koşul ya da ek anlam yazılmış
  kayıtlar. Yazılma anındaki okuma konumu `chapters.created_at` ile bulunur. Nöbetin ayarlandığı
  22 sözcük dışarıdadır. Her kayıt "koşulsuz kayıt" (bugünkü karşılık, koşul ve ek anlam yok) olarak
  oynatılır; kart kullanıcının düzelttiği bölümden ÖNCE açılırsa yakalama sayılır.
* Aynı kayıtlar "bugünkü kayıt" olarak bütün kitapta oynatılır; çıkan her kart yersizdir.

Kullanım (proje kökünden; canlı DB'nin KOPYASIYLA çalıştırın, `NOVEL_DB_PATH`):
    python scripts/anlam_nobeti_olc.py --kitap shadow-slave [--en-cok 40]
Çıktı: her model bakışı bir `SONUC {json}` satırı; sonda `YAKALAMA a/b`, `YERSIZ c/d tetik`, çağrı, token.
"""
from __future__ import annotations

import argparse
import bisect
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "app"))

from core import anlam_nobeti as an  # noqa: E402
from core import anlam_onerisi as ao  # noqa: E402
from core import api_durum, cache, glossary, translate  # noqa: E402

AYAR_SOZCUKLERI = {"Saint", "Nightmare", "Queen", "Fiend", "Ash", "Silence", "Hollow", "Fool", "Great", "Major",
                   "Abomination", "Guard", "Scavenger", "Ravenheart", "Rank", "Divine", "Transcendent", "Lost",
                   "Fragment", "Shell", "Others", "Shadow"}
ARALIK = 50
_SAYAC = {"cagri": 0, "giris": 0, "cikis": 0}
_KILIT = threading.Lock()


def yakalama_seti(slug: str, kayitlar: list[dict]) -> list[dict]:
    """(kayıt, düzeltme bölümü) — koşul ya da ek anlamın ilk yazıldığı andaki okuma konumu."""
    conn = cache._connect()
    try:
        zamanlar = sorted(conn.execute(
            "SELECT created_at, chapter_no FROM chapters WHERE book_slug = ? AND created_at IS NOT NULL "
            "AND chapter_no IS NOT NULL", (slug,)).fetchall())
    finally:
        conn.close()
    anlar = [z for z, _ in zamanlar]
    enbuyuk, konum = [], 0
    for _, no in zamanlar:
        konum = max(konum, no)
        enbuyuk.append(konum)

    def okuma_konumu(t: float) -> int:
        i = bisect.bisect_right(anlar, t)
        return enbuyuk[i - 1] if i else 0

    gconn = glossary._connect()
    try:
        satirlar = gconn.execute(
            "SELECT kimlik, islem, onceki, sonraki, zaman FROM sozluk_gecmis WHERE book_slug = ? "
            "AND islem IN ('guncelle', 'anlam') ORDER BY zaman", (slug,)).fetchall()
    finally:
        gconn.close()
    ilk_yazim: dict[str, float] = {}
    for kimlik, islem, onceki, sonraki, zaman in satirlar:
        try:
            o, s = json.loads(onceki or "{}"), json.loads(sonraki or "{}")
        except ValueError:
            continue
        yeni_kosul = islem == "guncelle" and (s.get("kosul") or "").strip() and not (o.get("kosul") or "").strip()
        if (yeni_kosul or (islem == "anlam" and s.get("anlamlar"))) and kimlik not in ilk_yazim:
            ilk_yazim[kimlik] = zaman
    out = []
    for k in kayitlar:
        if k["source"] in AYAR_SOZCUKLERI or k["kimlik"] not in ilk_yazim or not k.get("first_chapter"):
            continue
        duzeltme = okuma_konumu(ilk_yazim[k["kimlik"]])
        if duzeltme >= k["first_chapter"] + ARALIK:
            out.append({**k, "_duzeltme": duzeltme})
    return out


def bakis(fab, zincir, kelime: str, kapsam: dict, tetik: dict, gec: list[tuple]) -> dict | None:
    """`anlam_nobeti.bak`ın kayıt verisi elle verilen eşi (koşulsuz senaryo DB'deki ek anlamı görmemeli)."""
    eski, yeni = an.ornekle(gec, tetik)
    if not yeni:
        return None
    with api_durum.islem("olcum_anlam_nobeti"):
        yanit, model = translate._izli_uret(fab, zincir, an._istem(kelime, kapsam, eski, yeni),
                                            system=an.NOBET_TALIMATI, max_tokens=600)
    meta = getattr(yanit, "usage_metadata", None)
    with _KILIT:
        _SAYAC["cagri"] += 1
        _SAYAC["giris"] += getattr(meta, "prompt_token_count", 0) or 0
        _SAYAC["cikis"] += getattr(meta, "candidates_token_count", 0) or 0
    veri = ao.json_oku(getattr(yanit, "text", "") or "")
    return {"model": model, "veri": veri, "kart": an.kart_satirlari(veri, kapsam, eski, yeni, kelime, set())}


def oynat(fab, zincir, k: dict, kapsam: dict, senaryo: str, bolumler: list[int], gec: list[tuple],
          son: int | None) -> list[dict]:
    """Bölüm bölüm tetik değerlendirir; tetikte modele bakar. `son`: bu bölüme gelmeden durur ve ilk
    kartta biter (yakalama senaryosu)."""
    sayim: dict[int, dict[str, int]] = {}
    for g in gec:
        sayim.setdefault(g[0], {b: 0 for b in ao.BICIMLER})[g[1]] += 1
    gecmis, olaylar = [], []
    for no in bolumler:
        if son is not None and no >= son:
            break
        t = an.tetik_hesapla(sayim, bolumler, no, gecmis)
        if not t:
            continue
        t = {**t, "bolum": no}
        gecmis.append({"bolum": no, "neden": t["neden"], "bicim": t["bicim"],
                       "hiz": t["son"] if t["neden"] == "patlama" else None})
        try:
            b = bakis(fab, zincir, k["source"], kapsam, t, [g for g in gec if g[0] <= no])
        except Exception as exc:  # noqa: BLE001 — ölçüm sürer, hata satırda görünür
            b = {"hata": f"{type(exc).__name__}: {str(exc)[:200]}"}
        olay = {"kelime": k["source"], "senaryo": senaryo, "tetik": t, "target": k["target"],
                "kosul": kapsam["kosul"], "ek": kapsam["ek"], "duzeltme": k.get("_duzeltme"), **(b or {})}
        print("SONUC " + json.dumps(olay, ensure_ascii=False), flush=True)
        olaylar.append(olay)
        if son is not None and olay.get("kart"):
            break
    return olaylar


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kitap", default="shadow-slave")
    ap.add_argument("--en-cok", type=int, default=0, help="yakalama setinden en çok bu kadar kayıt (0 = hepsi)")
    ap.add_argument("--is-parcacigi", type=int, default=3)
    a = ap.parse_args()
    kayitlar = an.sayilacak_kayitlar(a.kitap)
    kaynaklar = [k["source"] for k in kayitlar]
    set_ = yakalama_seti(a.kitap, kayitlar)
    if a.en_cok:
        set_ = set_[:a.en_cok]
    print("SET " + json.dumps([(k["source"], k["first_chapter"], k["_duzeltme"]) for k in set_], ensure_ascii=False),
          flush=True)
    metinler = ao.kitap_bolumleri(a.kitap, None)
    bolumler = [no for no, _ in metinler]
    fab = translate._gemini_fabrikasi(os.getenv("GEMINI_API_KEY", ""))
    zincir = translate.oneri_zinciri()
    print("zincir:", zincir, flush=True)

    def kos(k):
        kapsayan = ao.kapsayan_desenler(kaynaklar, k["source"])
        kucuk = k["source"].lower()
        gec = [(no, *g) for no, m in metinler if kucuk in m.lower() for g in ao.gecisler(m, k["source"], kapsayan)]
        bugun = {"target": k["target"], "kosul": k.get("kosul") or "",
                 "ek": [(x["target"], x["kosul"]) for x in glossary.ek_anlamlar(a.kitap, k["kimlik"])]}
        kosulsuz = {"target": k["target"], "kosul": "", "ek": []}
        yak = oynat(fab, zincir, k, kosulsuz, "koşulsuz kayıt", bolumler, gec, k["_duzeltme"])
        bug = oynat(fab, zincir, k, bugun, "bugünkü kayıt", bolumler, gec, None)
        return k, yak, bug

    with ThreadPoolExecutor(a.is_parcacigi) as ex:
        sonuc = list(ex.map(kos, set_))
    yakalanan = sum(1 for _, yak, _ in sonuc if any(o.get("kart") for o in yak))
    tetik = sum(len(bug) for _, _, bug in sonuc)
    yersiz = sum(1 for _, _, bug in sonuc for o in bug if o.get("kart"))
    hata = sum(1 for _, yak, bug in sonuc for o in yak + bug if o.get("hata"))
    print(f"YAKALAMA {yakalanan}/{len(sonuc)}", flush=True)
    print(f"YERSIZ {yersiz}/{tetik} tetik", flush=True)
    print(f"CAGRI {_SAYAC['cagri']} giris {_SAYAC['giris']} cikis {_SAYAC['cikis']} token, hata {hata}", flush=True)


if __name__ == "__main__":
    main()
