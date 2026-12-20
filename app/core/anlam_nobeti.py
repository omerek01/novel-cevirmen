"""Anlam nöbeti: kayıtlı sözcüğün kitapta sonradan çıkan yeni anlamını fark etmek.

Kullanıcı talebi (2026-12-20): "bir sözcük kayıtlı olsa da ek anlamı sonradan çıkarsa onu fark edip
koşul olarak önermesi lazım". Tasarım: docs/superpowers/specs/2026-12-20-sozluk-anlamlar-kosul-onerisi-design.md.

Her çevrilen bölümde kayıtlı sözcüklerin geçişleri BİÇİME göre sayılır (ucuz, model yok). Bir biçimin
payı birden artarsa (kayma: "the Saint" unvanı yanına artikelsiz "Saint" adı gelir) ya da sıklık
birden patlarsa (patlama) tetik olur; model yalnız o zaman bakar. Mevcut tablolara dokunulmaz.
"""
from __future__ import annotations

import os
import sqlite3

from . import anlam_onerisi as ao
from . import db, glossary

PENCERE = 15
_SUTUN = {"yalın": "yalin", "artikelli": "artikelli", "bileşik": "bilesik", "cümle başı": "cumle_basi",
          "küçük harf": "kucuk"}
TABAN = -1  # sozluk_kullanim satırı: "bu kaydın tabanı dolduruldu" işareti


def acik_mi() -> bool:
    return os.getenv("SOZLUK_ANLAM_NOBETI") == "1"


def _connect() -> sqlite3.Connection:
    yol = db.db_path()
    yol.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(yol, timeout=10)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_kullanim (book_slug TEXT, kimlik TEXT, bolum INTEGER, "
        "yalin INTEGER, artikelli INTEGER, bilesik INTEGER, cumle_basi INTEGER, kucuk INTEGER, "
        "PRIMARY KEY (book_slug, kimlik, bolum))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS anlam_nobeti (id INTEGER PRIMARY KEY AUTOINCREMENT, book_slug TEXT, "
        "kimlik TEXT, bolum INTEGER, neden TEXT, bicim TEXT, hiz REAL, durum TEXT, oneri TEXT, "
        "karar TEXT, zaman REAL)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS anlam_nobeti_kayit ON anlam_nobeti (book_slug, kimlik)")
    return conn


def sayilacak_kayitlar(slug: str) -> list[dict]:
    """Kural olan (tutulmamış), en çok 3 sözcüklü kayıtlar: uzun adlar anlam değiştirmez."""
    return [r for r in glossary.get_glossary_rows(slug)
            if r.get("durum") != glossary.TUTULDU and r.get("kimlik") and len(r["source"].split()) <= 3]


def bolum_say(slug: str, no: int, metin: str, kayitlar: list[dict]) -> dict[str, dict[str, int]]:
    """Bölümdeki geçişleri kayıt kayıt biçime göre sayar ve yazar. Geçmeyen kayda satır yazılmaz."""
    kaynaklar = [k["source"] for k in kayitlar]
    sonuc: dict[str, dict[str, int]] = {}
    for k in kayitlar:
        gec = ao.gecisler(metin, k["source"], ao.kapsayan_desenler(kaynaklar, k["source"]))
        if not gec:
            continue
        say = {b: 0 for b in ao.BICIMLER}
        for g in gec:
            say[g[0]] += 1
        sonuc[k["kimlik"]] = say
    conn = _connect()
    try:
        conn.execute("DELETE FROM sozluk_kullanim WHERE book_slug = ? AND bolum = ?", (slug, no))
        conn.executemany(
            "INSERT OR REPLACE INTO sozluk_kullanim (book_slug, kimlik, bolum, yalin, artikelli, bilesik, "
            "cumle_basi, kucuk) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(slug, kim, no, *(say[b] for b in ao.BICIMLER)) for kim, say in sonuc.items()],
        )
        conn.commit()
    finally:
        conn.close()
    return sonuc


def tetik_hesapla(sayim: dict[int, dict[str, int]], bolumler: list[int], no: int,
                  gecmis: list[dict]) -> dict | None:
    """`no` bölümünde biten pencere için kayma ya da patlama; yoksa None.

    `bolumler` kitabın sıralı bölüm numaralarıdır; indeksler bu sıradır (bölüm atlaması olabilir).
    `gecmis` bu kaydın önceki nöbet satırlarıdır: bilinen biçimler, hız tabanı ve son tetik oradan okunur.
    """
    if no not in bolumler:
        return None
    i = bolumler.index(no)
    if i + 1 < PENCERE:
        return None
    b = i - PENCERE + 1
    if any((g.get("bolum") or 0) >= bolumler[b] for g in gecmis):
        return None  # son tetik pencerenin içinde
    bilinen = {g.get("bicim") for g in gecmis if g.get("neden") == "kayma"}
    hiz_taban = max([g.get("hiz") or 0.0 for g in gecmis if g.get("neden") == "patlama"] or [0.0])
    say = [sayim.get(n) or {} for n in bolumler[:i + 1]]
    dolu = [j for j, s in enumerate(say) if any(s.values())]
    if not dolu:
        return None
    ilk = dolu[0]
    if i - ilk < PENCERE:
        return None
    w = {k: sum(s.get(k, 0) for s in say[b:i + 1]) for k in ao.BICIMLER}
    t = {k: sum(s.get(k, 0) for s in say[:b]) for k in ao.BICIMLER}
    wn, tn = sum(w.values()), sum(t.values())
    if not wn:
        return None
    if tn >= 30:
        for k in ao.BICIMLER:
            if k in bilinen:
                continue
            kb = sum(1 for s in say[b:i + 1] if s.get(k))
            ps, pt = w[k] / wn, t[k] / tn
            if w[k] >= 6 and kb >= 3 and ps >= 0.25 and ps >= 4 * max(pt, 0.01):
                return {"neden": "kayma", "bicim": k, "once": round(pt, 3), "son": round(ps, 3),
                        "bas": bolumler[b]}
    pencere_bolum = sum(1 for s in say[b:i + 1] if any(s.values()))
    if b - ilk >= 30 and wn >= 10 and pencere_bolum >= 4:
        hiz_t, hiz_w = tn / (b - ilk), wn / PENCERE
        once = max(hiz_t, hiz_taban, 0.02)
        if hiz_w >= 5 * once:
            return {"neden": "patlama", "bicim": None, "once": round(max(hiz_t, hiz_taban), 3),
                    "son": round(hiz_w, 3), "bas": bolumler[b]}
    return None

