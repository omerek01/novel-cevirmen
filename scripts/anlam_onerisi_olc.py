"""Ekleme anı anlam önerisinin ölçümü (anlam önerisi, 2026-12-20).

15 sözcük iki zamanda önerilir: "eklendiği an" (kaydın ilk bölümüne kadarki metin, okunan cümleyle)
ve "bugün" (bütün kitap). KAYIT YAZMAZ; model çağırır (Öner zinciri, sözcük başına 2 çağrı).

Doğru sayılan: "bugün" önerisi `BEKLENEN` ile örtüşür. Beklenen ek karşılığı olan sözcükte önerilen
satırlardan biri o karşılıkla aynı köktendir; olmayanda kayıtlı satırdan başka SABİT karşılıklı satır
yoktur (gündelik satır serbest: İngilizce kalan kayıtta küçük harfli kullanım ve kayıtlıyla aynı kökten
gündelik anlam tasarım gereği tek satıra iner). Beklenenler 2026-12-20 denemesinin elle
değerlendirmesinden ve kullanıcının kayıtlarından alındı. "Eklendiği an" otomatik puanlanmaz:
ikinci anlam çoğu zaman kayıttan sonra çıktığı için tek anlam da doğru olabilir (Saint, Nightmare);
bu satırlar elle değerlendirilmek üzere basılır.

Kullanım (proje kökünden; canlı DB'nin KOPYASIYLA çalıştırın, `NOVEL_DB_PATH`):
    python scripts/anlam_onerisi_olc.py --kitap shadow-slave
Çıktı: her öneri bir `SONUC {json}` satırı; sonda `DOGRU n/15`.
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "app"))

from core import anlam_onerisi as ao  # noqa: E402
from core import glossary, turkce_eslesme  # noqa: E402

SOZCUKLER = ["Queen", "Nightmare", "Saint", "Ash", "Fool", "Great", "Hollow", "Silence",  # koşullu
             "Fiend", "Major",  # işaretli
             "Nephis", "Echo", "Tyrant", "Bastion", "Nightingale"]  # kontrol
# Kayıtlı karşılıktan başka beklenen sabit karşılık (yoksa: ek satır çıkmamalı).
BEKLENEN = {"Queen": "Kraliçe", "Nightmare": "Nightmare", "Saint": "Saint", "Hollow": "Oyuk"}


def puanla(kelime: str, sonuc: dict) -> bool:
    ekler = [s.get("karsilik") or "" for s in (sonuc.get("satirlar") or [])[1:]]
    beklenen = BEKLENEN.get(kelime)
    if beklenen is None:
        return not ekler
    return any(turkce_eslesme.ayni_karsilik(e, beklenen) for e in ekler)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kitap", default="shadow-slave")
    ap.add_argument("--is-parcacigi", type=int, default=3)
    a = ap.parse_args()
    isler = []
    for s in SOZCUKLER:
        k = glossary.kayit_bul(a.kitap, s)
        if not k:
            print(f"YOK {s}", flush=True)
            continue
        if k.get("first_chapter"):
            isler.append((k, "eklendiği an"))
        isler.append((k, "bugün"))

    def kos(is_):
        k, senaryo = is_
        ek = [x["target"] for x in glossary.ek_anlamlar(a.kitap, k["kimlik"])]
        try:
            if senaryo == "bugün":
                sonuc = ao.oner(a.kitap, k["source"], k["target"])
            else:
                sonuc = ao.oner(a.kitap, k["source"], k["target"], okunan=k.get("kaynak_cumle") or "",
                                son_bolum=k["first_chapter"])
            hata = None
        except Exception as exc:  # noqa: BLE001 — ölçüm sürer, hata satırda görünür
            sonuc, hata = {}, f"{type(exc).__name__}: {str(exc)[:200]}"
        dogru = None if senaryo != "bugün" or hata else puanla(k["source"], sonuc)
        satir = {"kelime": k["source"], "senaryo": senaryo, "target": k["target"], "kosul": k.get("kosul") or "",
                 "ek": ek, "ilk": k.get("first_chapter"), "sonuc": sonuc, "hata": hata, "dogru": dogru}
        print("SONUC " + json.dumps(satir, ensure_ascii=False), flush=True)
        return satir

    with ThreadPoolExecutor(a.is_parcacigi) as ex:
        sonuclar = list(ex.map(kos, isler))
    bugun = [r for r in sonuclar if r["senaryo"] == "bugün"]
    print(f"DOGRU {sum(1 for r in bugun if r['dogru'])}/{len(bugun)} "
          f"(hata {sum(1 for r in sonuclar if r['hata'])})", flush=True)


if __name__ == "__main__":
    main()
