"""Anlam nöbeti: kayıtlı sözcüğün kitapta sonradan çıkan yeni anlamını fark etmek.

Tasarım: docs/superpowers/specs/2026-12-20-sozluk-anlamlar-kosul-onerisi-design.md (Anlam nöbeti).
Tetik ucuzdur (sayım), model yalnız tetikte bakar. Testler çevrimdışıdır.
"""
from __future__ import annotations

from core import anlam_nobeti as an
from core import anlam_onerisi as ao
from core import glossary

SLUG = "nobet-kitap"


def _s(**k):
    return {b: 0 for b in ao.BICIMLER} | {b.replace("_", " "): v for b, v in k.items()}


def test_kayma_yeni_bicimde_tetikler():
    sayim = {n: _s(artikelli=2) for n in range(1, 46)} | {n: {**_s(artikelli=1), "yalın": 1} for n in range(46, 54)}
    t = an.tetik_hesapla(sayim, list(range(1, 61)), 60, [])
    assert t["neden"] == "kayma" and t["bicim"] == "yalın" and t["bas"] == 46


def test_bilinen_bicim_yeniden_tetiklemez():
    sayim = {n: _s(artikelli=2) for n in range(1, 46)} | {n: {**_s(artikelli=1), "yalın": 1} for n in range(46, 54)}
    gecmis = [{"bolum": 30, "neden": "kayma", "bicim": "yalın", "hiz": None}]
    assert an.tetik_hesapla(sayim, list(range(1, 61)), 60, gecmis) is None


def test_patlama_siklik_bes_kat():
    sayim = {n: _s(artikelli=1) for n in (1, 11, 21, 31)} | {n: _s(artikelli=1) for n in range(41, 56)}
    t = an.tetik_hesapla(sayim, list(range(1, 56)), 55, [])
    assert t["neden"] == "patlama" and t["son"] >= 5 * 0.1


def test_pencere_beklemesi():
    sayim = {n: _s(artikelli=2) for n in range(1, 46)} | {n: {**_s(artikelli=1), "yalın": 1} for n in range(46, 54)}
    gecmis = [{"bolum": 50, "neden": "patlama", "bicim": None, "hiz": 0.1}]
    assert an.tetik_hesapla(sayim, list(range(1, 61)), 60, gecmis) is None


def test_az_gecmis_tetiklemez():
    # Geçmişte 20 geçiş: kayma payı ve sayısı tutsa da taban güvenilmez (≥ 30 gerekir).
    sayim = {n: _s(artikelli=1) for n in range(1, 21)} | {n: _s(yalın=1) for n in range(46, 61)}
    assert an.tetik_hesapla(sayim, list(range(1, 61)), 60, []) is None


def test_kisa_liste_tetiklemez():
    sayim = {n: _s(yalın=3) for n in range(1, 11)}
    assert an.tetik_hesapla(sayim, list(range(1, 11)), 10, []) is None


def test_bolum_say_uzun_kaydi_ve_cogulunu_saymaz_sifir_satir_yazmaz():
    glossary.set_term(SLUG, "Great", "Ulu")
    glossary.set_term(SLUG, "Great Clan", "Ulu Klan")
    glossary.set_term(SLUG, "Mira", "Mira")
    kayitlar = an.sayilacak_kayitlar(SLUG)
    assert {k["source"] for k in kayitlar} == {"Great", "Great Clan", "Mira"}
    sonuc = an.bolum_say(SLUG, 7, "The Great Clans met. Great one.", kayitlar)
    kim = {k["source"]: k["kimlik"] for k in kayitlar}
    assert sonuc[kim["Great"]]["cümle başı"] == 1 and sum(sonuc[kim["Great"]].values()) == 1
    assert sum(sonuc[kim["Great Clan"]].values()) == 1
    assert kim["Mira"] not in sonuc
    conn = an._connect()
    try:
        satirlar = conn.execute("SELECT kimlik, cumle_basi, artikelli FROM sozluk_kullanim WHERE book_slug=? "
                                "AND bolum=7", (SLUG,)).fetchall()
    finally:
        conn.close()
    assert sorted(satirlar) == sorted([(kim["Great"], 1, 0), (kim["Great Clan"], 0, 1)])


def test_sayilacak_kayitlar_tutulani_ve_uzunu_atlar():
    glossary.set_term(SLUG, "Saint", "Aziz")
    glossary.set_term(SLUG, "Lord of the Dead Sky", "Ölü Gök Efendisi")
    glossary.set_term(SLUG, "Hungry Forest", "Aç Orman")
    conn = glossary._connect()
    try:
        conn.execute("UPDATE glossary SET durum = 'tutuldu' WHERE book_slug = ? AND source = 'Hungry Forest'",
                     (SLUG,))
        conn.commit()
    finally:
        conn.close()
    kayitlar = {k["source"] for k in an.sayilacak_kayitlar(SLUG)}
    assert kayitlar == {"Saint"}


def test_bayrak_yalniz_bir_iken_acik(monkeypatch):
    monkeypatch.setenv("SOZLUK_ANLAM_NOBETI", "1")
    assert an.acik_mi()
    for deger in ("0", "true", ""):
        monkeypatch.setenv("SOZLUK_ANLAM_NOBETI", deger)
        assert not an.acik_mi()

