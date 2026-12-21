"""Okuyucudan tek paragraf önerisi (Ö2 yeniden çeviri, Ö4 hedefli onarım) ve kabul."""
from __future__ import annotations

import json

import pytest

from core import cache, translate

URL = "https://ornek.test/paragraf-kitap/3"


def _client():
    from fastapi.testclient import TestClient

    import server

    return TestClient(server.app)


def _bolum(kalite=None, kaynak="One.\n\nTwo.\n\nThree."):
    cache.save_chapter(URL, {
        "book_slug": "paragraf-kitap", "book_title": "P", "title": "3", "chapter_no": 3,
        "translation": "Bir.\n\nİki.\n\nÜç.", "source": kaynak,
        "ceviri_kalitesi": kalite,
    })


def test_yeniden_oneri_kaydetmez_ve_baglam_verir(monkeypatch):
    _bolum()
    gorulen = {}

    def sahte(text, api_key, **kw):
        gorulen.update(text=text, prev=kw.get("prev_context"))
        return {"translation": "İKİ (yeni)", "model": "m"}
    monkeypatch.setattr(translate, "translate_chapter", sahte)
    r = _client().post("/api/chapter/paragraf/oneri", json={"url": URL, "sira": 1})
    assert r.status_code == 200
    assert r.json()["aday"] == "İKİ (yeni)" and r.json()["mevcut"] == "İki."
    assert gorulen == {"text": "Two.", "prev": "Bir."}
    assert cache.get_chapter(URL)["translation"] == "Bir.\n\nİki.\n\nÜç."


def test_yeniden_oneri_hafif_kipte_cevirir(monkeypatch):
    # Tek cümlelik öneri bölüm hattının bütün turlarıyla 3-5 çağrı / 40-75 sn sürüyordu.
    _bolum()
    gorulen = {}

    def sahte(text, api_key, **kw):
        gorulen["hafif"] = kw.get("hafif")
        return {"translation": "İKİ", "model": "m"}
    monkeypatch.setattr(translate, "translate_chapter", sahte)
    _client().post("/api/chapter/paragraf/oneri", json={"url": URL, "sira": 1})
    assert gorulen["hafif"] is True


class _Tur:
    """Ek turları sayar; hafif kipte hiçbiri çağrılmamalı."""

    def __init__(self, monkeypatch):
        from core import ceviri_baglam, ceviri_cilala, ceviri_kalite

        self.turlar = []
        self.ceviri = 0
        self.terim = 0
        def cilala(tr, *a, **k):
            self.turlar.append("cilalama")
            return {}
        def kalite(*a, **k):
            self.turlar.append("kalite")
            return {"durum": "temiz", "supheli": [], "onarim_modelleri": []}
        def analiz(*a, **k):
            self.turlar.append("analiz")
            raise ceviri_baglam.AnalizHatasi("testte analiz yok")
        def parca(*a, **k):
            # Terim alanları eksik yanıt: hafif olmayan kipte bir tekrar daha tetikler.
            self.ceviri += 1
            return {"translation": "[[1]] Merhaba dostum, nasılsın.", "detected_names": [],
                    "detected_terms": {}, "model": "m", "alan_eksik": True}
        monkeypatch.setattr(ceviri_cilala, "cilala", cilala)
        monkeypatch.setattr(ceviri_kalite, "denetle_ve_onar", kalite)
        monkeypatch.setattr(ceviri_baglam, "analiz", analiz)
        monkeypatch.setattr(translate, "_translate_chunk", parca)
        def terim(*a, **k):
            # 2026-12-14: terim alanı onarımı çeviriyi tekrarlamaz, ayrı kısa istek yapar.
            self.terim += 1
            return set(), {}
        monkeypatch.setattr(translate, "_terimleri_ayri_cikar", terim)
        for ad in ("CEVIRI_CILALA", "CEVIRI_KALITE"):
            monkeypatch.setenv(ad, "1")


def test_hafif_kip_tek_ceviri_cagrisi_yapar(monkeypatch):
    tur = _Tur(monkeypatch)
    monkeypatch.setenv("CEVIRI_ANALIZ", "1")
    sonuc = translate.translate_chapter("Hello my friend, how are you.", "anahtar",
                                        models=("m",), hafif=True)
    assert sonuc["translation"] == "Merhaba dostum, nasılsın."
    assert tur.ceviri == 1 and tur.turlar == []


def test_hafif_olmayan_kip_ek_turlari_calistirir(monkeypatch):
    # Karşı test: ek turlar bu kurulumda gerçekten tetikleniyor, yani yukarıdaki
    # "hiçbiri çağrılmadı" sonucu kurulum hatasından gelmiyor.
    tur = _Tur(monkeypatch)
    monkeypatch.setenv("CEVIRI_ANALIZ", "0")
    translate.translate_chapter("Hello my friend, how are you.", "anahtar", models=("m",))
    assert tur.ceviri == 1 and tur.terim == 1 and tur.turlar == ["cilalama", "kalite"]


@pytest.mark.parametrize("acilan, beklenen", [
    (("cilalama",), ["cilalama"]),
    (("kalite",), ["kalite"]),
    (("cilalama", "kalite"), ["cilalama", "kalite"]),
])
def test_hafif_kipte_paragraf_anahtari_acik_asamayi_calistirir(monkeypatch, acilan, beklenen):
    # Ayarlardaki "Paragraf önerisinde" anahtarı: yalnız açılan tur koşar; analiz ve
    # terim tekrarı hafif kipte yine atlanır (tek çeviri çağrısı).
    from core import ceviri_asamalari

    tur = _Tur(monkeypatch)
    monkeypatch.setenv("CEVIRI_ANALIZ", "1")
    for ad in acilan:
        ceviri_asamalari.ayarla_paragraf(ad, True)
    translate.translate_chapter("Hello my friend, how are you.", "anahtar",
                                models=("m",), hafif=True)
    assert tur.ceviri == 1 and tur.turlar == beklenen


def test_paragraf_anahtari_bolum_cevirisini_etkilemez(monkeypatch):
    # Bölüm anahtarı kapalıyken paragraf anahtarı açık: bölüm çevirisinde tur KOŞMAZ.
    from core import ceviri_asamalari

    tur = _Tur(monkeypatch)
    monkeypatch.setenv("CEVIRI_ANALIZ", "0")
    ceviri_asamalari.ayarla("cilalama", False)
    ceviri_asamalari.ayarla("kalite", False)
    ceviri_asamalari.ayarla_paragraf("cilalama", True)
    ceviri_asamalari.ayarla_paragraf("kalite", True)
    translate.translate_chapter("Hello my friend, how are you.", "anahtar", models=("m",))
    assert tur.turlar == []


def _tut(kaynak, karsilik):
    """Kaydı kapıda TUTULMUŞ (onay bekleyen, prompt dışı) hâle getir."""
    import sqlite3

    from core import db, glossary

    glossary.set_term("paragraf-kitap", kaynak, karsilik)
    with sqlite3.connect(db.db_path()) as c:
        c.execute("UPDATE glossary SET durum='tutuldu' WHERE book_slug=? AND source=?",
                  ("paragraf-kitap", kaynak))


@pytest.mark.parametrize("mod", ["yeniden", "onar"])
def test_oneri_cevirmeye_girmeyen_bekleyen_terimi_bildirir(monkeypatch, mod):
    # Canlı vaka (1978): "Pièce de Résistance -> Mukavemet Parçası" onay beklerken prompt'a
    # girmiyordu; paragraf her yeniden çeviride "Başyapıt" oldu, okur sebebini göremedi.
    _bolum(kaynak="One.\n\nSunny called it the [Pièce de Résistance].\n\nThree.")
    _tut("Pièce de Résistance", "Mukavemet Parçası")
    _tut("Silver Tower", "Gümüş Kule")  # paragrafta geçmiyor: listeye girmez
    gorulen = {}

    def sahte(*a, **kw):
        gorulen["sozluk"] = kw.get("glossary", a[3] if len(a) > 3 else None)
        return {"translation": "Sunny ona [Başyapıt] dedi.", "aday": "x", "model": "m", "kalan": []}
    monkeypatch.setattr(translate, "translate_chapter", sahte)
    monkeypatch.setattr(translate, "paragraf_onar", sahte)
    r = _client().post("/api/chapter/paragraf/oneri", json={"url": URL, "sira": 1, "mod": mod})
    assert r.json()["bekleyen"] == [{"source": "Pièce de Résistance", "target": "Mukavemet Parçası"}]
    assert r.json()["slug"] == "paragraf-kitap"
    assert "Pièce de Résistance" not in gorulen["sozluk"]  # karar okurun: hâlâ prompt dışı


@pytest.mark.parametrize("mod", ["yeniden", "onar"])
@pytest.mark.parametrize("mevcut, girer", [("Kraliçe'nin kuklaları yürüdü.", False),
                                           ("Queen'in kuklaları yürüdü.", True)])
def test_turkcelesmis_kosullu_ad_oneriye_girmez(monkeypatch, mod, mevcut, girer):
    # Canlı vaka (2212, 2026-12-21): bölümde "Kraliçe'nin" doğruydu; tek paragrafta koşullu
    # `Queen -> Queen` kaydı yüzünden DeepSeek 4 önerinin 4'ünde "Queen'in" yazdı.
    from core import glossary

    cache.save_chapter(URL, {
        "book_slug": "paragraf-kitap", "book_title": "P", "title": "3", "chapter_no": 3,
        "translation": f"Bir.\n\n{mevcut}", "source": "One.\n\nNephis saw the Queen’s puppets march.",
    })
    glossary.set_term("paragraf-kitap", "Queen", "Queen")
    glossary.set_kosul("paragraf-kitap", "Queen", "YALNIZ Queen Bee lakabında; hükümdar Kraliçe.")
    glossary.set_term("paragraf-kitap", "Nephis", "Nephis")  # koşulsuz: her durumda girer
    gorulen = {}

    def sahte(*a, **kw):
        gorulen["sozluk"] = kw.get("glossary", a[3] if len(a) > 3 else None)
        return {"translation": "X", "aday": "X", "model": "m", "kalan": []}
    monkeypatch.setattr(translate, "translate_chapter", sahte)
    monkeypatch.setattr(translate, "paragraf_onar", sahte)
    r = _client().post("/api/chapter/paragraf/oneri", json={"url": URL, "sira": 1, "mod": mod})
    assert r.status_code == 200
    assert ("Queen" in gorulen["sozluk"]) is girer
    assert "Nephis" in gorulen["sozluk"]


@pytest.mark.parametrize("kosul, cikan", [
    ("YALNIZ Queen Bee lakabında.", {"Queen"}),
    ("", set()),
    # Okurun yasağı ve kayıtlı ek anlamı kaybolmasın: bu kayıtlar istekte kalır.
    (f'YALNIZ lakapta. ; {translate.YASAK_ISARETI} "Ece"', set()),
    (f'YALNIZ lakapta. ; {translate.EK_ANLAM_ISARETI} "Kraliçe" — unvan', set()),
])
def test_turkcelesmis_kosullular_yasak_ve_ek_anlami_birakir(kosul, cikan):
    assert translate.turkcelesmis_kosullular(
        {"Queen": "Queen"}, {"Queen": kosul}, "The Queen’s puppets.", "Kraliçe'nin kuklaları.") == cikan


def test_bekleyen_terim_yoksa_liste_bos(monkeypatch):
    _bolum()
    monkeypatch.setattr(translate, "translate_chapter", lambda *a, **k: {"translation": "X"})
    assert _client().post("/api/chapter/paragraf/oneri", json={"url": URL, "sira": 1}).json()["bekleyen"] == []


def test_bolunen_paragraf_tek_paragrafa_indirilir(monkeypatch):
    _bolum()
    monkeypatch.setattr(translate, "translate_chapter",
                        lambda *a, **k: {"translation": "A.\n\nB."})
    r = _client().post("/api/chapter/paragraf/oneri", json={"url": URL, "sira": 0})
    assert r.json()["aday"] == "A. B."


def test_onar_modu_kalite_onarimini_kullanir(monkeypatch):
    _bolum()
    monkeypatch.setattr(translate, "paragraf_onar", lambda en, tr, sira, *a, **k: {
        "aday": tr[sira] + " (onarıldı)", "model": "m", "kalan": []})
    r = _client().post("/api/chapter/paragraf/oneri", json={"url": URL, "sira": 2, "mod": "onar"})
    assert r.json()["aday"] == "Üç. (onarıldı)" and r.json()["mod"] == "onar"


def test_hizasiz_bolumde_409():
    _bolum(kaynak="Only one paragraph.")
    r = _client().post("/api/chapter/paragraf/oneri", json={"url": URL, "sira": 0})
    assert r.status_code == 409


def test_kaydet_paragrafi_degistirir_arsivler_ve_supheyi_dusurur():
    _bolum(kalite={"durum": "supheli", "supheli": [
        {"paragraf": 1, "tur": "anlam", "aciklama": "x"},
        {"paragraf": 2, "tur": "uslup", "aciklama": "y"}]})
    r = _client().post("/api/chapter/paragraf/kaydet",
                       json={"url": URL, "sira": 1, "mevcut": "İki.", "metin": "İki yeni."})
    assert r.status_code == 200 and r.json()["ceviri_zamani"]
    b = cache.get_chapter(URL)
    assert b["translation"] == "Bir.\n\nİki yeni.\n\nÜç."
    assert [x["paragraf"] for x in b["ceviri_kalitesi"]["supheli"]] == [2]
    assert b["ceviri_kalitesi"]["elle_degisen"] == [1]
    assert len(cache.arsiv_listesi(URL)) == 1


def test_kaydet_arada_degismisse_409():
    _bolum()
    r = _client().post("/api/chapter/paragraf/kaydet",
                       json={"url": URL, "sira": 1, "mevcut": "Eski görünüm.", "metin": "X"})
    assert r.status_code == 409
    assert cache.get_chapter(URL)["translation"] == "Bir.\n\nİki.\n\nÜç."


@pytest.mark.parametrize("metin", ["", "A.\n\nB."])
def test_kaydet_bos_ya_da_bolunmus_metni_reddeder(metin):
    _bolum()
    r = _client().post("/api/chapter/paragraf/kaydet",
                       json={"url": URL, "sira": 0, "mevcut": "Bir.", "metin": metin})
    assert r.status_code == 400


def test_paragraf_onar_degismeyen_metinde_oneri_vermez(monkeypatch):
    from core import ceviri_kalite

    def sahte(tr, en, *a, **k):
        return {"supheli": [{"paragraf": 0}], "onarim_modeli": None, "durum": "supheli"}
    monkeypatch.setattr(ceviri_kalite, "denetle_ve_onar", sahte)
    monkeypatch.setattr(translate, "_gemini_fabrikasi", lambda k: None)
    sonuc = translate.paragraf_onar(["a"], ["b"], 0, {}, {}, None, models=("m",))
    assert sonuc["aday"] is None and sonuc["kalan"] == [{"paragraf": 0}]
    assert json.dumps(sonuc)


def test_paragraf_onari_yedek_zincirle_calisir(monkeypatch):
    # Yedek tur son tur zincirine gider.
    from core import ceviri_kalite
    zincirler = []

    def sahte(tr, en, sozluk, kosul, uret, kabul, **k):
        k["yedek_uret"]("{}", "s", "kalite_onarimi")
        return {"supheli": [], "onarim_modeli": None, "durum": "denetlendi"}
    monkeypatch.setattr(ceviri_kalite, "denetle_ve_onar", sahte)
    monkeypatch.setattr(translate, "_gemini_fabrikasi", lambda k: None)
    monkeypatch.setattr(translate, "_izli_uret", lambda f, z, *a, **k: zincirler.append(z) or ("{}", "m"))
    translate.paragraf_onar(["The cult."], ["Kült."], 0, {}, {}, None, models=("m",))
    assert zincirler == [(translate.ONARIM_YEDEK_VARSAYILAN,)]
    assert translate.yedek_zinciri((translate.ONARIM_YEDEK_VARSAYILAN,)) is None


def test_son_tur_modeli_ayardan_secilir_bilinmeyen_reddedilir():
    from fastapi.testclient import TestClient

    import server

    c = TestClient(server.app)
    veri = c.get("/api/settings/model").json()
    adlar = {m["ad"] for m in veri["yedek_secenekler"]}
    assert veri["yedek_secili"] == "" and veri["yedek_varsayilan"] in adlar
    assert translate.ONARIM_YEDEK_MODELI in adlar and "claude-sonnet-5" in adlar
    assert c.post("/api/settings/yedek-modeli", json={"model": "uydurma"}).status_code == 400
    assert c.post("/api/settings/yedek-modeli", json={"model": translate.ONARIM_YEDEK_MODELI}).status_code == 200
    assert translate.yedek_zinciri(("m",)) == (translate.ONARIM_YEDEK_MODELI,)
    assert c.post("/api/settings/yedek-modeli", json={"model": ""}).json() == {"yedek_secili": ""}
    assert translate.yedek_zinciri(("m",)) == (translate.ONARIM_YEDEK_VARSAYILAN,)


def test_yanlis_alarm_supheyi_duser_ve_alintiyi_kitaba_yazar():
    from core import kalip_kurali
    _bolum(kalite={"durum": "supheli", "bulgular": [
        {"paragraf": 1, "kaynak": "Two", "ceviri": "İki", "aciklama": "Ad çevrilmiş."}],
        "supheli": [{"paragraf": 1, "tur": "anlam", "aciklama": "Ad çevrilmiş. (otomatik onarılamadı)"}]})
    r = _client().post("/api/chapter/kalite/yanlis-alarm",
                       json={"url": URL, "paragraf": 1, "aciklama": "Ad çevrilmiş. (otomatik onarılamadı)"})
    assert r.status_code == 200 and r.json()["alintili"] is True
    k = cache.get_chapter(URL)["ceviri_kalitesi"]
    assert k["supheli"] == [] and k["durum"] == "denetlendi" and len(k["yanlis_alarm"]) == 1
    gb = kalip_kurali.geri_bildirim("paragraf-kitap")
    assert gb["yanlis_alarmlar"][0] == {"kaynak": "Two", "ceviri": "İki", "aciklama": "Ad çevrilmiş."}
    r = _client().post("/api/chapter/kalite/yanlis-alarm",
                       json={"url": URL, "paragraf": 1, "aciklama": "Ad çevrilmiş. (otomatik onarılamadı)"})
    assert r.status_code == 409


def test_yanlis_oneri_ders_olarak_kaydedilir():
    from core import kalip_kurali
    _bolum()
    r = _client().post("/api/chapter/paragraf/yanlis",
                       json={"url": URL, "sira": 2, "aday": "Üçüncü.", "neden": "sayı adı korunmalı"})
    assert r.status_code == 200
    gb = kalip_kurali.geri_bildirim("paragraf-kitap")
    assert gb["dersler"] == ["sayı adı korunmalı"] and kalip_kurali.reddedilenler(gb, "Three.") == ["Üçüncü."]


KULT = {"desen": r"\bcult\b", "gerekli": [], "yasak": [r"\bkült(?!ür)"], "aciklama": "cult = tarikat"}
URL2 = URL + "-2"


def _kult_bolumleri(monkeypatch, oner=None):
    _bolum(kaynak="One.\n\nThe cult grew.\n\nThree.")
    cache.save_chapter(URL2, {"book_slug": "paragraf-kitap", "book_title": "P", "title": "4", "chapter_no": 4,
                              "translation": "Kült büyüdü.\n\nSon.", "source": "The cult grew.\n\nEnd."})
    monkeypatch.setattr(translate, "kural_oner", oner or (lambda *a, **k: {"kural": KULT, "neden": None}))
    monkeypatch.setattr(translate, "paragraf_onar", lambda *a, **k: pytest.fail("eski paragraf onarıldı"))
    return {"url": URL, "sira": 1, "eski": "Kült büyüdü.", "yeni": "Tarikat büyüdü."}


def test_kabul_edilen_duzeltme_kural_olur_eski_bolumlere_dokunmaz(monkeypatch):
    # 2026-12-19, kullanıcı kararı: okunmuş bölümler düzeltilmez, kural yalnız yeni çevirilerde geçerli.
    # Geriye uygulama son 24 saatte 34 bölümde 102 istek, ~214K token harcamıştı.
    from core import kalip_kurali
    govde = _kult_bolumleri(monkeypatch)
    r = _client().post("/api/kalip/otomatik", json=govde).json()
    assert r["kaydedildi"] and "duzeltilecek" not in r
    assert any(k["id"] == r["id"] for k in kalip_kurali.kurallar("paragraf-kitap"))
    assert cache.get_chapter(URL2)["translation"] == "Kült büyüdü.\n\nSon."
    # Aynı hata yeniden kabul edilirse ikinci kural yazılmaz, model de çağrılmaz.
    monkeypatch.setattr(translate, "kural_oner", lambda *a, **k: pytest.fail("model çağrıldı"))
    assert _client().post("/api/kalip/otomatik", json=govde).json()["neden"] == "bu hata için kural zaten var"


def test_genellesmeyen_ya_da_fazla_genis_kural_kaydedilmez(monkeypatch):
    import server
    from core import kalip_kurali
    govde = _kult_bolumleri(monkeypatch, lambda *a, **k: {"kural": None, "neden": "tek seferlik"})
    assert _client().post("/api/kalip/otomatik", json=govde).json() == {"kaydedildi": False, "neden": "tek seferlik"}
    monkeypatch.setattr(translate, "kural_oner", lambda *a, **k: {"kural": KULT, "neden": None})
    monkeypatch.setattr(server, "OTOMATIK_KURAL_SINIRI", 0)
    r = _client().post("/api/kalip/otomatik", json=govde).json()
    assert not r["kaydedildi"] and "fazla geniş" in r["neden"]
    assert not any(k["aciklama"] == "cult = tarikat" for k in kalip_kurali.kurallar("paragraf-kitap"))


def test_kural_listesi_ve_silme():
    from core import kalip_kurali
    _bolum()
    kalip_kurali.geri_bildirim_ekle("paragraf-kitap", "yanlis_alarm", "Two", "İki", "x")
    kalip_kurali.geri_bildirim_ekle("baska-kitap", "yanlis_alarm", "A", "B", "y")
    v = _client().get("/api/book/paragraf-kitap/kurallar").json()
    assert len(v["kurallar"]) == 3 and all(k["genel"] for k in v["kurallar"])
    assert [a["kaynak"] for a in v["yanlis_alarmlar"]] == ["Two"]
    baska = kalip_kurali.liste("baska-kitap")["yanlis_alarmlar"][0]["id"]
    assert _client().delete(f"/api/book/paragraf-kitap/kurallar/{baska}").status_code == 404
    alarm = v["yanlis_alarmlar"][0]["id"]
    assert _client().delete(f"/api/book/paragraf-kitap/kurallar/{alarm}").status_code == 200
    assert kalip_kurali.geri_bildirim("paragraf-kitap")["yanlis_alarmlar"] == []


# --- Paragraf onarım modeli (2026-12-17, kullanıcı isteği: kalite ve doğrulama gibi ayrı seçilsin) ---
SONNET, SONNET_AWS = "claude-sonnet-5", "bedrock/anthropic.claude-sonnet-5"


def test_paragraf_onarim_modeli_secilince_onde_eski_zincir_yedekte():
    z = ("m1", "m2")
    assert translate.paragraf_onarim_zinciri(z) == z  # seçim yok: eski düzen
    translate._ayarlar.set(translate.PARAGRAF_ONARIM_AYAR_ANAHTARI, "uydurma")
    assert translate.paragraf_onarim_zinciri(z) == z  # tanınmayan kayıt yok sayılır
    translate.paragraf_onarim_modeli_ayarla(SONNET)
    assert translate.paragraf_onarim_zinciri(z) == (SONNET, "m1", "m2")
    assert translate.paragraf_onarim_zinciri((SONNET, "m1")) == (SONNET, "m1")  # tekrar yok
    with pytest.raises(ValueError):
        translate.paragraf_onarim_modeli_ayarla("uydurma")


def test_onarim_modeli_ucu_kaydeder_bilinmeyeni_reddeder():
    c = _client()
    assert c.get("/api/settings/model").json()["onarim_secili"] == ""
    assert c.post("/api/settings/onarim-modeli", json={"model": "uydurma"}).status_code == 400
    assert c.post("/api/settings/onarim-modeli", json={"model": SONNET}).json() == {"onarim_secili": SONNET}
    assert c.get("/api/settings/model").json()["onarim_secili"] == SONNET
    assert c.post("/api/settings/onarim-modeli", json={"model": ""}).status_code == 200
    assert translate.paragraf_onarim_zinciri(("m",)) == ("m",)


def test_yeniden_oneri_secili_onarim_modeliyle_cevirir(monkeypatch):
    _bolum()
    gorulen = {}
    monkeypatch.setattr(translate, "translate_chapter", lambda text, k, **kw: gorulen.update(
        models=kw.get("models")) or {"translation": "X", "model": "m"})
    translate.paragraf_onarim_modeli_ayarla(SONNET)
    _client().post("/api/chapter/paragraf/oneri", json={"url": URL, "sira": 1})
    assert gorulen["models"] == tuple(dict.fromkeys((SONNET, *translate.secili_zincir())))


def test_paragraf_onarinda_yalniz_onarim_secili_modele_gider(monkeypatch):
    from core import ceviri_kalite
    zincirler = []

    def sahte(tr, en, sozluk, kosul, uret, kabul, **k):
        for asama in ("kalite_denetimi", "kalite_onarimi", "kalite_dogrulama"):
            uret("{}", "s", asama)
        return {"supheli": [], "onarim_modeli": None, "durum": "denetlendi"}
    monkeypatch.setattr(ceviri_kalite, "denetle_ve_onar", sahte)
    monkeypatch.setattr(translate, "_gemini_fabrikasi", lambda k: None)
    monkeypatch.setattr(translate, "_izli_uret", lambda f, z, *a, **k: zincirler.append(z) or ("{}", "m"))
    translate.paragraf_onarim_modeli_ayarla(SONNET)
    translate.paragraf_onar(["One."], ["Bir."], 0, {}, {}, None, models=("m",))
    assert zincirler == [("m",), (SONNET, "m"), ("m",)]


def test_bolum_cevirisinde_onarimlar_secili_modelle_denetim_kalite_modeliyle(monkeypatch):
    from core import ceviri_kalite
    _Tur(monkeypatch)
    monkeypatch.setenv("CEVIRI_ANALIZ", "0")
    kalite_zincirleri, kalinti_zincirleri = [], []

    def kalite(tr, en, sozluk, kosul, uret, kabul, **k):
        for asama in ("kalite_denetimi", "kalite_onarimi"):
            uret("{}", "s", asama)
        return {"durum": "temiz", "supheli": [], "onarim_modelleri": []}
    monkeypatch.setattr(ceviri_kalite, "denetle_ve_onar", kalite)
    monkeypatch.setattr(translate, "_izli_uret", lambda f, z, *a, **k: kalite_zincirleri.append(z) or ("{}", "m"))
    monkeypatch.setattr(translate, "ingilizce_kalinti", lambda *a, **k: {0: ["friend"]})
    monkeypatch.setattr(translate, "_kalintiyi_onar", lambda f, z, *a, **k: kalinti_zincirleri.append(z) or {})
    translate._ayarlar.set(translate.KALITE_AYAR_ANAHTARI, SONNET)
    translate.paragraf_onarim_modeli_ayarla(SONNET_AWS)
    translate.translate_chapter("Hello my friend, how are you.", "anahtar", models=("m",))
    assert kalinti_zincirleri == [(SONNET_AWS, "m")]
    assert kalite_zincirleri == [(SONNET, "m"), (SONNET_AWS, SONNET, "m")]


def test_kalite_modeli_son_turla_ayniyken_onarim_baska_modelse_son_tur_calisir(monkeypatch):
    """2026-12-18 canlı ayar: kalite denetimi ve son tur aynı model, paragraf onarımı başka model.
    Son tur, onarımı yapan zincirle karşılaştırılmalı; denetim zinciriyle karşılaştırılınca hiç koşmuyordu."""
    from core import ceviri_kalite
    _Tur(monkeypatch)
    monkeypatch.setenv("CEVIRI_ANALIZ", "0")
    zincirler, gelen = [], {}

    def kalite(tr, en, sozluk, kosul, uret, kabul, **k):
        gelen.update(k)
        if k.get("yedek_uret"):
            k["yedek_uret"]("{}", "s", "kalite_onarimi")
        return {"durum": "temiz", "supheli": [], "onarim_modelleri": []}
    monkeypatch.setattr(ceviri_kalite, "denetle_ve_onar", kalite)
    monkeypatch.setattr(translate, "_izli_uret", lambda f, z, *a, **k: zincirler.append(z) or ("{}", "m"))
    translate._ayarlar.set(translate.KALITE_AYAR_ANAHTARI, SONNET)
    translate.yedek_modeli_ayarla(SONNET)
    translate.paragraf_onarim_modeli_ayarla(SONNET_AWS)
    translate.translate_chapter("Hello my friend, how are you.", "anahtar", models=("m",))
    assert gelen["yedek_uret"] is not None and zincirler == [(SONNET,)]
    # Onarımı zaten son tur modeli yapıyorsa aynı modelle bir tur daha anlamsız: son tur yok.
    translate.paragraf_onarim_modeli_ayarla(SONNET)
    translate.translate_chapter("Hello my friend, how are you, again.", "anahtar", models=("m",))
    assert gelen["yedek_uret"] is None


def test_paragraf_onerisi_ad_terim_listesi_istemez_ceviri_kurallari_kalir(monkeypatch):
    """Öneri sözlüğe yazmaz: ad/terim çıkarma maddeleri gitmez, çeviri kuralları ve dil düzeyi kalır.
    2026-12-19 canlı: tek paragraf isteğinin ~5.200 token girişinin ~%90'ı bölüm talimatıydı."""
    from types import SimpleNamespace
    from core.ceviri_dili import ROMAN_DILI
    giden = []

    def uret(f, z, user, system=None, **k):
        giden.append(system)
        return SimpleNamespace(text='{"translation": "[[1]] Merhaba dostum, nasılsın."}'), "m"
    monkeypatch.setattr(translate, "_izli_uret", uret)
    sonuc = translate.translate_chapter("Hello my friend, how are you.", "anahtar",
                                        models=("m",), hafif=True)
    assert sonuc["translation"] == "Merhaba dostum, nasılsın."
    s, = giden
    assert "detected_" not in s and "LAKAP ÖLÇÜTÜ" in s and s.endswith(ROMAN_DILI)
    # Bölüm çevirisinin istemi değişmez: ad/terim listesi sözlüğe oradan girer.
    giden.clear()
    translate._translate_chunk(None, ("m",), ["Hello my friend, how are you."], {}, "")
    assert giden == [translate.sistem_talimati()]
