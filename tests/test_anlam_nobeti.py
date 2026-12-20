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


# ---------- işçi, model bakışı, kanca (Görev 7) ----------

import json as _json  # noqa: E402
import time  # noqa: E402

import pytest  # noqa: E402

from core import cache, pipeline, translate  # noqa: E402


def _bolum(no, metin, kitap=SLUG):
    conn = cache._connect()
    conn.execute(
        "INSERT INTO chapters (url, book_slug, chapter_no, translation, source_text, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)", (f"https://y/{kitap}/{no}", kitap, no, "ç", metin, time.time()))
    conn.commit()
    conn.close()


ESKI = "Everyone bowed before the Saint. The Saint raised a hand."
YENI = "Sunny fed them to Saint. Saint was standing behind him."


def _saint_kitabi(kosul=None, son=59):
    for n in range(1, son + 1):
        _bolum(n, ESKI if n <= 45 else YENI)
    glossary.set_term(SLUG, "Saint", "Aziz")
    if kosul:
        glossary.set_kosul(SLUG, "Saint", kosul)


def _sahte_model(monkeypatch, metin):
    cagri = []

    class Yanit:
        text = metin

    def sahte(fab, zincir, user, **k):
        cagri.append(user)
        return Yanit(), "m"

    monkeypatch.setattr(translate, "_izli_uret", sahte)
    return cagri


SAINT_YENI = _json.dumps({"kayitli": "unvan", "yeni": [
    {"ne_zaman": "gölgenin adı", "karsilik": "Saint", "ornek": 4}], "gerekce": "ad"})


def _satirlar():
    conn = an._connect()
    try:
        return [dict(zip(("id", "bolum", "neden", "durum", "oneri", "karar"), r)) for r in conn.execute(
            "SELECT id, bolum, neden, durum, oneri, karar FROM anlam_nobeti WHERE book_slug = ? ORDER BY id",
            (SLUG,))]
    finally:
        conn.close()


@pytest.fixture
def acik(monkeypatch):
    monkeypatch.setenv("SOZLUK_ANLAM_NOBETI", "1")


def test_kapaliyken_hicbir_sey_yapmaz(monkeypatch):
    monkeypatch.delenv("SOZLUK_ANLAM_NOBETI", raising=False)
    cagri = _sahte_model(monkeypatch, SAINT_YENI)
    _saint_kitabi()
    assert an.bolum_geldi(SLUG, 60, YENI) is False
    assert _satirlar() == [] and cagri == []
    conn = an._connect()
    try:
        assert conn.execute("SELECT COUNT(*) FROM sozluk_kullanim").fetchone()[0] == 0
    finally:
        conn.close()


def test_saint_kaymasi_kart_acar(monkeypatch, acik):
    cagri = _sahte_model(monkeypatch, SAINT_YENI)
    _saint_kitabi()
    idler = an.isle(SLUG, 60, YENI)
    assert len(idler) == 1 and len(cagri) == 1
    s = _satirlar()[0]
    assert s["durum"] == "kart" and s["neden"] == "kayma"
    oneri = _json.loads(s["oneri"])
    assert oneri["satirlar"][0] == {"ne_zaman": "unvan", "karsilik": "Aziz", "kayitli": True}
    assert oneri["satirlar"][1]["karsilik"] == "Saint"
    assert oneri["satirlar"][1]["ornek"]["bolum"] >= 46
    assert oneri["kosulsuz"] is True
    assert "future" not in cagri[0] and "fed them to Saint" in cagri[0]


def test_kapsanmis_oneri_sessiz_kalir(monkeypatch, acik):
    _sahte_model(monkeypatch, SAINT_YENI)
    _saint_kitabi(kosul="Sunny'nin gölgesi olduğunda İngilizce yazılır")
    assert len(an.isle(SLUG, 60, YENI)) == 1
    assert _satirlar()[0]["durum"] == "sessiz"


def test_gerek_yok_denen_karsilik_yeniden_kart_olmaz(monkeypatch, acik):
    _sahte_model(monkeypatch, SAINT_YENI)
    _saint_kitabi()
    kimlik = glossary.kayit_bul(SLUG, "Saint")["kimlik"]
    conn = an._connect()
    conn.execute(
        "INSERT INTO anlam_nobeti (book_slug, kimlik, bolum, neden, bicim, hiz, durum, oneri, karar, zaman) "
        "VALUES (?, ?, 20, 'patlama', NULL, 0.01, 'kart', ?, 'gerek_yok', 0)",
        (SLUG, kimlik, _json.dumps({"satirlar": [{"karsilik": "Aziz"}, {"karsilik": "saint"}]})))
    conn.commit()
    conn.close()
    an.isle(SLUG, 60, YENI)
    assert _satirlar()[-1]["durum"] == "sessiz"


def test_bozuk_json_hata_durumu_okumayi_dusurmez(monkeypatch, acik):
    _sahte_model(monkeypatch, "{bozuk")
    _saint_kitabi()
    assert len(an.isle(SLUG, 60, YENI)) == 1
    assert _satirlar()[0]["durum"] == "hata"


def test_eski_bolumun_yeniden_cevirisi_tetiklemez(monkeypatch, acik):
    _sahte_model(monkeypatch, SAINT_YENI)
    _saint_kitabi(son=59)
    an.isle(SLUG, 60, YENI)
    once = len(_satirlar())
    assert an.isle(SLUG, 50, YENI + " Saint again.") == []
    assert len(_satirlar()) == once
    kimlik = glossary.kayit_bul(SLUG, "Saint")["kimlik"]
    conn = an._connect()
    try:
        assert conn.execute("SELECT yalin + cumle_basi FROM sozluk_kullanim WHERE book_slug=? AND kimlik=? "
                            "AND bolum=50", (SLUG, kimlik)).fetchone()[0] == 3
    finally:
        conn.close()


def test_taban_bir_kez_doldurulur(monkeypatch, acik):
    _sahte_model(monkeypatch, "{}")
    _saint_kitabi(son=20)
    gercek = an.ao.kitap_bolumleri
    sayac = []

    def sayan(slug, son_bolum):
        sayac.append(son_bolum)
        return gercek(slug, son_bolum)

    monkeypatch.setattr(an.ao, "kitap_bolumleri", sayan)
    an.isle(SLUG, 21, ESKI)
    an.isle(SLUG, 22, ESKI)
    assert sayac == [20]
    kimlik = glossary.kayit_bul(SLUG, "Saint")["kimlik"]
    conn = an._connect()
    try:
        bolumler = {r[0] for r in conn.execute(
            "SELECT bolum FROM sozluk_kullanim WHERE book_slug=? AND kimlik=?", (SLUG, kimlik))}
    finally:
        conn.close()
    assert bolumler == {-1, *range(1, 23)}


def test_cevirinin_kancasi_nobete_iletir(monkeypatch):
    gelen = []
    monkeypatch.setattr(an, "bolum_geldi", lambda *a: gelen.append(a) or True)
    pipeline._sozluge_isle(SLUG, {"detected_names": [], "detected_terms": {}}, chapter_no=7, kaynak_metin="Saint.")
    assert gelen == [(SLUG, 7, "Saint.")]

    def patla(*a):
        raise RuntimeError("nöbet çöktü")

    monkeypatch.setattr(an, "bolum_geldi", patla)
    assert pipeline._sozluge_isle(SLUG, {"detected_names": [], "detected_terms": {}}, chapter_no=8,
                                  kaynak_metin="Saint.") == {}
