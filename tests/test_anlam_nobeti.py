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


# ---------- kartlar, karar ucu, İKİ ANLAM (Görev 8) ----------

from fastapi.testclient import TestClient  # noqa: E402

from core import library, sozluk_dogrulama  # noqa: E402


def _kart(source, bolum=60, neden="patlama", satirlar=None, kosulsuz=True):
    kimlik = glossary.kayit_bul(SLUG, source)["kimlik"]
    satirlar = satirlar or [{"ne_zaman": "unvan olarak", "karsilik": "Aziz", "kayitli": True},
                            {"ne_zaman": "gölgenin adı", "karsilik": "Saint",
                             "ornek": {"bolum": bolum, "bicim": "yalın", "metin": "fed them to Saint"}}]
    conn = an._connect()
    cur = conn.execute(
        "INSERT INTO anlam_nobeti (book_slug, kimlik, bolum, neden, bicim, hiz, durum, oneri, karar, zaman) "
        "VALUES (?, ?, ?, ?, NULL, NULL, 'kart', ?, NULL, 0)",
        (SLUG, kimlik, bolum, neden, _json.dumps({"satirlar": satirlar, "kosulsuz": kosulsuz})))
    conn.commit()
    conn.close()
    return cur.lastrowid


def _konum(no):
    library.upsert_book(SLUG, "Nöbet", f"https://y/{SLUG}/{no}", f"Chapter {no}", no)


def _istemci():
    import server
    return TestClient(server.app)


def test_onayli_kayitta_da_kart_listede():
    glossary.set_term(SLUG, "Saint", "Aziz")
    conn = glossary._connect()
    conn.execute("UPDATE glossary SET inceleme = 'onaylandi' WHERE book_slug = ?", (SLUG,))
    conn.commit()
    conn.close()
    _kart("Saint")
    liste, _ = glossary.inceleme_durumu(SLUG)
    saint = [x for x in liste if x["source"] == "Saint"]
    assert saint and [n["tur"] for n in saint[0]["nedenler"]] == ["yeni_anlam"]
    n = saint[0]["nedenler"][0]
    assert n["bolum"] == 60 and n["satirlar"][1]["karsilik"] == "Saint" and n["kosulsuz"] is True


def test_kart_okuma_konumuna_gelince_gorunur():
    glossary.set_term(SLUG, "Saint", "Aziz")
    _kart("Saint", bolum=60)
    _konum(55)
    c = _istemci()
    assert not [x for x in c.get(f"/api/book/{SLUG}/glossary/review").json()["liste"] if x["source"] == "Saint"]
    assert c.get(f"/api/book/{SLUG}/glossary/uyari").json()["sayi"] == 0
    _konum(60)
    assert [x for x in c.get(f"/api/book/{SLUG}/glossary/review").json()["liste"] if x["source"] == "Saint"]
    u = c.get(f"/api/book/{SLUG}/glossary/uyari").json()
    assert u["sayi"] == 1 and u["terimler"][0]["source"] == "Saint"


def test_ekle_kosulsuz_kayda_ne_zaman_ve_ek_anlam_yazar():
    glossary.set_term(SLUG, "Saint", "Aziz")
    _konum(60)
    gecmis_once = len(glossary.gecmis(SLUG, "Saint"))
    id_ = _kart("Saint")
    r = _istemci().post(f"/api/book/{SLUG}/glossary/anlam-karari", json={
        "id": id_, "karar": "ekle", "satirlar": [{"ne_zaman": "unvan olarak", "karsilik": "Aziz"},
                                                 {"ne_zaman": "gölgenin adı", "karsilik": "Saint"}]})
    assert r.status_code == 200 and r.json()["ok"] is True
    k = glossary.kayit_bul(SLUG, "Saint")
    assert k["kosul"] == "unvan olarak"
    assert [(a["target"], a["kosul"]) for a in glossary.ek_anlamlar(SLUG, k["kimlik"])] == [("Saint", "gölgenin adı")]
    assert len(glossary.gecmis(SLUG, "Saint")) - gecmis_once == 2
    assert _satirlar()[-1]["karar"] == "ekle"
    assert an.kartlar(SLUG) == []


def test_ekle_kosullu_kayitta_kosulu_ezmez():
    glossary.set_term(SLUG, "Saint", "Aziz")
    glossary.set_kosul(SLUG, "Saint", "rütbe olarak")
    id_ = _kart("Saint", kosulsuz=False)
    an.karar_ver(SLUG, id_, "ekle", [{"ne_zaman": "unvan olarak", "karsilik": "Aziz"},
                                     {"ne_zaman": "gölgenin adı", "karsilik": "Saint"}])
    k = glossary.kayit_bul(SLUG, "Saint")
    assert k["kosul"] == "rütbe olarak"
    assert [a["target"] for a in glossary.ek_anlamlar(SLUG, k["kimlik"])] == ["Saint"]


def test_ekle_mevcut_ek_anlamlari_korur_ve_ayni_kokluyu_eklemez():
    glossary.set_term(SLUG, "Saint", "Aziz")
    k = glossary.kayit_bul(SLUG, "Saint")
    glossary.anlamlari_yaz(SLUG, "Saint", [{"target": "Ermiş", "kosul": "dinî anlamda", "ad_mi": False,
                                           "etiket": None, "ilk_bolum": 3}], k["surum"])
    id_ = _kart("Saint")
    an.karar_ver(SLUG, id_, "ekle", [{"ne_zaman": "unvan olarak", "karsilik": "Aziz"},
                                     {"ne_zaman": "aziz kişi", "karsilik": "Azizi"},
                                     {"ne_zaman": "gölgenin adı", "karsilik": "Saint"}])
    ek = glossary.ek_anlamlar(SLUG, k["kimlik"])
    assert [(a["target"], a["ilk_bolum"]) for a in ek] == [("Ermiş", 3), ("Saint", 60)]


def test_ekle_bos_ne_zaman_400():
    glossary.set_term(SLUG, "Saint", "Aziz")
    id_ = _kart("Saint")
    r = _istemci().post(f"/api/book/{SLUG}/glossary/anlam-karari", json={
        "id": id_, "karar": "ekle", "satirlar": [{"ne_zaman": "unvan olarak", "karsilik": "Aziz"},
                                                 {"ne_zaman": " ", "karsilik": "Saint"}]})
    assert r.status_code == 400
    assert _satirlar()[-1]["karar"] is None
    assert _istemci().post(f"/api/book/{SLUG}/glossary/anlam-karari",
                           json={"id": 99999, "karar": "gerek_yok"}).status_code == 404


def test_gerek_yok_karari_saklar_ve_listeden_duser():
    glossary.set_term(SLUG, "Saint", "Aziz")
    id_ = _kart("Saint")
    r = _istemci().post(f"/api/book/{SLUG}/glossary/anlam-karari", json={"id": id_, "karar": "gerek_yok"})
    assert r.status_code == 200
    assert _satirlar()[-1]["karar"] == "gerek_yok"
    assert an.kartlar(SLUG) == []
    assert glossary.kayit_bul(SLUG, "Saint")["target"] == "Aziz"


def test_dogrulamadan_gecen_kayit_ekleme_kuyruguna_girer(monkeypatch):
    monkeypatch.setenv("SOZLUK_DOGRULAMA", "1")
    monkeypatch.setattr(translate, "ceviri_anahtari_var_mi", lambda *_: True)
    monkeypatch.setattr(sozluk_dogrulama, "kitabi_dogrula",
                        lambda slug, kapsam, **k: [{"source": "Saint", "sonuc": "gecti"},
                                                   {"source": "Ash", "sonuc": "sorunlu"}])
    gelen = []
    monkeypatch.setattr(an, "ekleme_kuyruga", lambda slug, source: gelen.append((slug, source)) or True)
    assert sozluk_dogrulama.arka_planda_dogrula(SLUG, "bekleyen", bekle=0) is True
    for _ in range(300):
        if SLUG not in sozluk_dogrulama._CALISAN:
            break
        time.sleep(0.01)
    assert gelen == [(SLUG, "Saint")]


def test_ekleme_kuyrugu_kapaliyken_false(monkeypatch):
    monkeypatch.delenv("SOZLUK_ANLAM_NOBETI", raising=False)
    assert an.ekleme_kuyruga(SLUG, "Saint") is False


def test_ekleme_isi_iki_anlam_karti_yazar(monkeypatch, acik):
    glossary.merge_terms(SLUG, {"Great": "Habis", "Kaan": "Kaan"}, "auto", 4)
    monkeypatch.setattr(an.ao, "oner", lambda slug, kaynak, hedef, **k: {
        "satirlar": [{"ne_zaman": "rütbe olarak", "karsilik": "Habis", "kayitli": True, "ornek": None},
                     {"ne_zaman": "aile adı", "karsilik": "Büyük", "kayitli": False, "ornek": None}],
        "gundelik": [], "tek_anlam": False})
    an.ekleme_isle(SLUG, "Great")
    an.ekleme_isle(SLUG, "Great")  # ikinci kez kart açılmaz
    monkeypatch.setattr(an.ao, "oner", lambda slug, kaynak, hedef, **k: {
        "satirlar": [{"ne_zaman": "her yerde", "karsilik": "Kaan", "kayitli": True, "ornek": None}],
        "gundelik": [], "tek_anlam": True})
    an.ekleme_isle(SLUG, "Kaan")
    kartlar = an.kartlar(SLUG)
    assert [(k["tur"], k["satirlar"][1]["karsilik"]) for k in kartlar] == [("iki_anlam", "Büyük")]


# ---------- son inceleme düzeltmeleri ----------

def test_ekle_kaydi_onaylamaz_ve_kapi_nedenlerini_silmez():
    glossary.merge_terms(SLUG, {"Saint": "Aziz"}, "auto", 5)
    conn = glossary._connect()
    conn.execute("UPDATE glossary SET durum = ?, kapi = ? WHERE book_slug = ? AND source = 'Saint'",
                 (glossary.TUTULDU, _json.dumps([{"tur": "politika", "aciklama": "x"}]), SLUG))
    conn.commit()
    conn.close()
    id_ = _kart("Saint")
    an.karar_ver(SLUG, id_, "ekle", [{"ne_zaman": "unvan olarak", "karsilik": "Aziz"},
                                     {"ne_zaman": "gölgenin adı", "karsilik": "Saint"}])
    k = glossary.kayit_bul(SLUG, "Saint")
    assert k["kosul"] == "unvan olarak"
    assert (k["origin"], k["inceleme"], k["durum"]) == ("auto", "bekliyor", glossary.TUTULDU)
    assert k["kapi"]


def test_basarisiz_bakis_bicimi_bilinen_saymaz():
    sayim = {n: _s(artikelli=2) for n in range(1, 46)} | {n: {**_s(artikelli=1), "yalın": 1} for n in range(46, 54)}
    for durum in ("hata", "bekliyor"):
        gecmis = [{"bolum": 30, "neden": "kayma", "bicim": "yalın", "hiz": None, "durum": durum}]
        t = an.tetik_hesapla(sayim, list(range(1, 61)), 60, gecmis)
        assert t and t["bicim"] == "yalın", durum


def test_hata_sonrasi_sonraki_pencerede_yeniden_bakar(monkeypatch, acik):
    _sahte_model(monkeypatch, "{bozuk")
    _saint_kitabi()
    an.isle(SLUG, 60, YENI)
    _bolum(60, YENI)
    _sahte_model(monkeypatch, SAINT_YENI)
    for n in range(61, 76):
        _bolum(n, YENI)
        an.isle(SLUG, n, YENI)
    conn = an._connect()
    try:
        satir = conn.execute("SELECT neden, bicim, durum FROM anlam_nobeti WHERE book_slug = ? ORDER BY id", (SLUG,)).fetchall()
    finally:
        conn.close()
    assert satir[0][2] == "hata" and satir[1] == (satir[0][0], satir[0][1], "kart"), satir


def test_hepsi_dogrulamasi_ve_elle_kayit_iki_anlama_girmez(monkeypatch):
    monkeypatch.setenv("SOZLUK_DOGRULAMA", "1")
    monkeypatch.setenv("SOZLUK_ANLAM_NOBETI", "1")
    monkeypatch.setattr(translate, "ceviri_anahtari_var_mi", lambda *_: True)
    monkeypatch.setattr(sozluk_dogrulama, "kitabi_dogrula",
                        lambda slug, kapsam, **k: [{"source": "Saint", "sonuc": "gecti"}])
    gelen = []
    monkeypatch.setattr(an, "ekleme_kuyruga", lambda slug, source: gelen.append(source) or True)
    assert sozluk_dogrulama.arka_planda_dogrula(SLUG, "hepsi", bekle=0) is True
    for _ in range(300):
        if SLUG not in sozluk_dogrulama._CALISAN:
            break
        time.sleep(0.01)
    assert gelen == []
    monkeypatch.undo()
    monkeypatch.setenv("SOZLUK_ANLAM_NOBETI", "1")
    glossary.set_term(SLUG, "Ash", "Ash")
    assert an.ekleme_kuyruga(SLUG, "Ash") is False


def test_ilk_bolumu_bilinmeyen_kayitta_iki_anlam_bakilmaz(monkeypatch, acik):
    glossary.merge_terms(SLUG, {"Great": "Habis"}, "auto", None)
    cagri = []
    monkeypatch.setattr(an.ao, "oner", lambda *a, **k: cagri.append(1) or {})
    assert an.ekleme_isle(SLUG, "Great") is None and cagri == []
