"""Yazma isteğinin NUMARASI: geç gelen, iki kez gelen ve yanıtı kaybolan sözlük istekleri.

Telefon isteği zaman aşımıyla bırakır ama istek sunucuya sonradan ulaşabilir. Her yazma ve silme kendi
numarasını (`istek`) taşır; yerine geçtiği isteklerin numaralarını da (`yerine`) söyler."""
from __future__ import annotations

import pytest

from core import glossary, library

KITAP = "gumus-kule"


@pytest.fixture
def c():
    from fastapi.testclient import TestClient

    import server

    return TestClient(server.app)


def _yaz(c, source, target, kitap=KITAP, **govde):
    return c.post(f"/api/book/{kitap}/glossary", params={"spoiler": True},
                  json={"source": source, "target": target, **govde})


def _sil(c, source, istek, kitap=KITAP, **sorgu):
    return c.delete(f"/api/book/{kitap}/glossary",
                    params={"source": source, "istek": istek, "spoiler": True, **sorgu})


def _surum(source):
    return glossary.kayit_bul(KITAP, source)["surum"]


# ---------- geç gelen istek ----------
def test_silindikten_sonra_ulasan_ekleme_terimi_geri_getirmez(c):
    """Ekleme zaman aşımına uğradı, okur terimi sildi; ekleme isteği sonra ulaştı."""
    r = _sil(c, "Neph", "s1", taban_surum=0, yerine=["e1"])
    assert r.status_code == 200 and r.json()["silinen"] is None
    assert _yaz(c, "Neph", "Nef", taban_surum=0, istek="e1").status_code == 200
    assert glossary.get_glossary(KITAP) == {}


def test_iki_kez_ulasan_ekleme_silinen_terimi_geri_getirmez(c):
    _yaz(c, "Neph", "Nef", taban_surum=0, istek="e1")
    _sil(c, "Neph", "s1", taban_surum=_surum("Neph"))
    _yaz(c, "Neph", "Nef", taban_surum=0, istek="e1")
    assert glossary.get_glossary(KITAP) == {}


def test_yerine_yenisi_yazilan_silme_gec_gelirse_silmez(c):
    glossary.set_term(KITAP, "Neph", "Nef")
    assert _yaz(c, "Neph", "Nefi", taban_surum=_surum("Neph"), istek="y1", yerine=["s1"]).status_code == 200
    _sil(c, "Neph", "s1")
    assert glossary.get_glossary(KITAP) == {"Neph": "Nefi"}


# ---------- yanıtı kaybolan istek: okur kendi kaydıyla çakışmaz ----------
@pytest.mark.parametrize("sonraki", ["yaz", "sil"])
def test_yaniti_kaybolan_kaydin_ardindan_duzenleme_cakismaz(c, sonraki):
    glossary.set_term(KITAP, "Neph", "Nef")
    taban = _surum("Neph")
    _yaz(c, "Neph", "Nefi", taban_surum=taban, istek="y1")  # yazıldı, yanıtı yolda kayboldu
    r = (_yaz(c, "Neph", "Nefis", taban_surum=taban, istek="y2", yerine=["y1"]) if sonraki == "yaz"
         else _sil(c, "Neph", "s1", taban_surum=taban, yerine=["y1"]))
    assert r.status_code == 200, r.text
    assert glossary.get_glossary(KITAP) == ({"Neph": "Nefis"} if sonraki == "yaz" else {})


def test_yaniti_kaybolan_silmenin_ardindan_ekleme_cakismaz(c):
    glossary.set_term(KITAP, "Neph", "Nef")
    taban = _surum("Neph")
    _sil(c, "Neph", "s1", taban_surum=taban)
    r = _yaz(c, "Neph", "Nefi", taban_surum=taban, istek="y1", yerine=["s1"])
    assert r.status_code == 200, r.text
    # Bu da kaybolursa: silme eski, kendi eklemesi yeni; taban eklemenin sürümü olur.
    r = _yaz(c, "Neph", "Nefis", taban_surum=taban, istek="y2", yerine=["s1", "y1"])
    assert r.status_code == 200, r.text


def test_yaniti_kaybolan_ek_anlamli_kaydin_ardindan_duzenleme_cakismaz(c):
    glossary.set_term(KITAP, "Saint", "Aziz")
    taban = _surum("Saint")
    ilk, son = ([{"target": t, "kosul": "gölge adı olarak"}] for t in ("Saint", "Ermiş"))
    _yaz(c, "Saint", "Aziz", taban_surum=taban, istek="y1", anlamlar=ilk, onceki_anlamlar=[])
    r = _yaz(c, "Saint", "Aziz", taban_surum=taban, istek="y2", yerine=["y1"], anlamlar=son, onceki_anlamlar=[])
    assert r.status_code == 200, r.text
    assert [a["target"] for a in glossary.ekler(KITAP)["Saint"]["anlamlar"]] == ["Ermiş"]


@pytest.mark.parametrize("sonraki", ["yaz", "sil"])
def test_araya_oteki_cihaz_girdiyse_yine_cakisir(c, sonraki):
    glossary.set_term(KITAP, "Neph", "Nef")
    taban = _surum("Neph")
    _yaz(c, "Neph", "Nefi", taban_surum=taban, istek="y1")
    glossary.set_term(KITAP, "Neph", "ÖTEKİ")
    r = (_yaz(c, "Neph", "Nefis", taban_surum=taban, istek="y2", yerine=["y1"]) if sonraki == "yaz"
         else _sil(c, "Neph", "s1", taban_surum=taban, yerine=["y1"]))
    assert r.status_code == 409
    assert glossary.get_glossary(KITAP) == {"Neph": "ÖTEKİ"}


def test_silmeden_sonra_oteki_cihaz_eklediyse_cakisir_ve_benimkini_yaz_gecer(c):
    glossary.set_term(KITAP, "Neph", "Nef")
    taban = _surum("Neph")
    _sil(c, "Neph", "s1", taban_surum=taban)
    glossary.set_term(KITAP, "Neph", "ÖTEKİ")
    r = _yaz(c, "Neph", "Nefi", taban_surum=taban, istek="y1", yerine=["s1"])
    assert r.status_code == 409
    guncel = r.json()["detail"]["guncel"]["surum"]
    assert _yaz(c, "Neph", "Nefi", taban_surum=guncel, istek="y1", yerine=["s1"]).status_code == 200


# ---------- yanıttaki taban: isteğin YAZDIĞI sürüm ----------
def test_ikinci_kez_gelen_istek_oteki_cihazin_kaydini_gorulmus_saymaz(c):
    glossary.set_term(KITAP, "Neph", "Nef")
    yazdigi = _yaz(c, "Neph", "Nefi", taban_surum=_surum("Neph"), istek="y1").json()["taban_surum"]
    assert yazdigi == _surum("Neph")
    glossary.set_term(KITAP, "Neph", "ÖTEKİ")
    r = _yaz(c, "Neph", "Nefi", taban_surum=yazdigi - 1, istek="y1")
    assert r.status_code == 200 and r.json()["taban_surum"] == yazdigi < _surum("Neph")
    assert glossary.get_glossary(KITAP) == {"Neph": "ÖTEKİ"}


def test_yazma_ile_yanit_arasinda_yazan_oteki_cihaz_gorulmus_sayilmaz(c, monkeypatch):
    """Sunucu kaydı yazdıktan sonra yeniden okur; öteki cihaz tam o arada yazdı."""
    asil = glossary.terimi_yaz

    def araya_giren(*a, **k):
        satir = asil(*a, **k)
        asil(KITAP, "Neph", "ÖTEKİ")
        return satir

    monkeypatch.setattr(glossary, "terimi_yaz", araya_giren)
    taban = _yaz(c, "Neph", "Nef", taban_surum=0).json()["taban_surum"]
    monkeypatch.undo()
    assert _yaz(c, "Neph", "Nefi", taban_surum=taban).status_code == 409


# ---------- silinip yeniden açılan kayıt eski sürüm numarasını almaz ----------
def _elle(source):
    glossary.set_term(KITAP, source, "ÖTEKİ")


def _oto(source):
    glossary.merge_terms(KITAP, {source: "ÖTEKİ"}, "auto", 4)


def _dosyadan(source):
    glossary.ice_aktar(KITAP, [{"source": source, "target": "ÖTEKİ"}])


@pytest.mark.parametrize("ekle", [_elle, _oto, _dosyadan])
@pytest.mark.parametrize("bosalt", ["sil", "ad", "yazim"])
def test_silinip_yeniden_eklenen_terim_eski_surumle_ezilmez(c, ekle, bosalt):
    glossary.set_term(KITAP, "Neph", "Nef")
    for t in ("Nefi", "Nefis"):
        glossary.set_term(KITAP, "Neph", t)
    gorulen = _surum("Neph")
    if bosalt == "sil":
        glossary.delete_term(KITAP, "Neph")
    elif bosalt == "ad":
        glossary.kaynagi_degistir(KITAP, "Neph", "Nephis")
    else:
        glossary.set_term(KITAP, "Nephis", "Nefis")
        glossary.yazim_ekle(KITAP, "Nephis", "Neph")
        glossary.yazim_sil(KITAP, "Nephis", "Neph")
    ekle("Neph")
    for _ in range(3):  # sonraki düzeltmeler de denk düşmesin
        assert _yaz(c, "Neph", "BENİMKİ", taban_surum=gorulen).status_code == 409
        glossary.set_term(KITAP, "Neph", glossary.get_glossary(KITAP)["Neph"] + "x")


# ---------- aynı değerle kaydetmek de okurun onayıdır ----------
def test_eski_surumle_ayni_degeri_kaydetmek_listeden_cikarir(c):
    glossary.set_term(KITAP, "Neph", "Nef")
    eski = _surum("Neph")
    glossary.set_term(KITAP, "Neph", "Nefi")
    glossary.dogrulama_yaz(KITAP, "Neph", "sorunlu", {"sorun": "x"})
    conn = glossary._connect()
    conn.execute("UPDATE glossary SET inceleme = 'bekliyor'")
    conn.commit()
    conn.close()
    surum = _surum("Neph")
    assert _yaz(c, "Neph", "Nefi", taban_surum=eski).status_code == 200
    kayit = glossary.kayit_bul(KITAP, "Neph")
    assert (kayit["inceleme"], kayit["surum"]) == ("onaylandi", surum)


# ---------- koşul ile kökeni tek işlemde ----------
def test_kosul_ile_bolum_kokeni_ayni_islemde_yazilir(c, monkeypatch):
    """Ayrı yazılınca araya giren okuma koşulu bir an gizli gösteriyordu."""
    library.upsert_book(KITAP, "Gümüş Kule", "u7", "B7", 7)
    monkeypatch.setattr(glossary, "alan_kokeni_yaz", lambda *a: pytest.fail("köken ayrı işlemde yazıldı"))
    for source in ("Great", "Great"):  # yeni kayıt, sonra var olan kayıt
        r = c.post(f"/api/book/{KITAP}/glossary", json={"source": source, "target": "Ulu", "kosul": f"rütbe {_n()}"})
        assert r.json()["kayit"]["kosul"] and not r.json()["kayit"]["gizli_alanlar"]


_sayac = iter(range(100))


def _n():
    return next(_sayac)


# ---------- birleştirilmiş kitabın eski adresi ----------
def test_eski_adresten_gelen_yazma_ve_silme_yeni_kitaba_islenir(c):
    library.upsert_book("eski-adres", "Eski", "e1", "B1", 1)
    library.upsert_book(KITAP, "Gümüş Kule", "u1", "B1", 1)
    library.merge_books("eski-adres", KITAP)
    e = "/api/book/eski-adres/glossary"
    assert _yaz(c, "Neph", "Nef", kitap="eski-adres", taban_surum=0).status_code == 200
    assert glossary.get_glossary(KITAP) == {"Neph": "Nef"} and glossary.get_glossary("eski-adres") == {}
    assert c.get(e, params={"spoiler": True}).json()["terms"] == {"Neph": "Nef"}
    assert c.post(e + "/kaynak", json={"source": "Neph", "yeni": "Nephis"}).status_code == 200
    assert c.post(e + "/yazim", json={"source": "Nephis", "yazim": "Neph"}).json()["yazimlar"] == ["Neph"]
    assert c.delete(e + "/yazim", params={"source": "Nephis", "yazim": "Neph"}).json()["yazimlar"] == []
    assert c.put(e + "/anlamlar", json={"source": "Nephis", "anlamlar": []}).status_code == 200
    assert c.put(e + "/yasak", json={"source": "Nephis", "yasaklar": ["Nefes"]}).status_code == 200
    assert c.put(e + "/tanim", json={"source": "Nephis", "tanim": "bir kişi"}).status_code == 200
    r = _sil(c, "Nephis", "s1", kitap="eski-adres")
    assert r.json()["silinen"]["target"] == "Nef" and glossary.get_glossary(KITAP) == {}


def test_eski_adreste_bekleyen_duzenleme_yeni_kitabin_kaydini_sessizce_ezmez(c):
    for kitap, target in (("eski-adres", "Nef"), (KITAP, "ÖTEKİ")):
        library.upsert_book(kitap, kitap, f"{kitap}-1", "B1", 1)
        glossary.set_term(kitap, "Neph", target)
    gorulen = glossary.kayit_bul("eski-adres", "Neph")["surum"]
    library.merge_books("eski-adres", KITAP)
    assert _yaz(c, "Neph", "Nefi", kitap="eski-adres", taban_surum=gorulen).status_code == 409


# ---------- geri alınan kaydın onay hâli ----------
def _aday(source="Neph", target="Nef", bolum=4):
    glossary.merge_terms(KITAP, {source: target}, "auto", bolum)


def test_geri_alinan_oneri_onaylanmis_sayilmaz(c):
    _aday()
    glossary.dogrulama_yaz(KITAP, "Neph", "sorunlu", {"sorun": "x"})
    onceki = glossary.kayit_bul(KITAP, "Neph")
    for yol in ("numarali", "reddet"):
        if yol == "numarali":
            _sil(c, "Neph", "s1")
            govde = {"istek": "s1"}
        else:
            r = c.post(f"/api/book/{KITAP}/glossary/review", json={"source": "Neph", "karar": "reddet"})
            govde = {"kayit": r.json()["silinen"]}
            glossary.reddi_kaldir(KITAP, "Neph")
        r = c.post(f"/api/book/{KITAP}/glossary/geri-al", json={"source": "Neph", **govde})
        assert r.status_code == 200, r.text
        kayit = glossary.kayit_bul(KITAP, "Neph")
        for alan in ("durum", "inceleme", "kapi", "dogrulama", "dogrulama_notu"):
            assert kayit[alan] == onceki[alan], (yol, alan)
        assert glossary.ceviri_sozlugu(KITAP) == {}


def test_geri_alinan_kural_arada_gelen_adayin_ustunde_kural_kalir(c):
    glossary.set_term(KITAP, "Neph", "Nef")
    _sil(c, "Neph", "s1")
    _aday(target="Model")
    glossary.dogrulama_yaz(KITAP, "Neph", "sorunlu", {"sorun": "x"})
    c.post(f"/api/book/{KITAP}/glossary/geri-al", json={"source": "Neph", "istek": "s1"})
    assert glossary.ceviri_sozlugu(KITAP) == {"Neph": "Nef"}
    kayit = glossary.kayit_bul(KITAP, "Neph")
    assert not kayit["dogrulama"] and not kayit["dogrulama_notu"]


def test_karsilik_degisince_eski_uyari_kalkar_ayni_kalinca_durur():
    _aday()
    glossary.dogrulama_yaz(KITAP, "Neph", "sorunlu", {"sorun": "x"})
    glossary.ice_aktar(KITAP, [{"source": "Neph", "target": "Nef"}], "dosya")
    assert glossary.kayit_bul(KITAP, "Neph")["dogrulama"] == "sorunlu"
    glossary.ice_aktar(KITAP, [{"source": "Neph", "target": "Nefi"}], "dosya")
    kayit = glossary.kayit_bul(KITAP, "Neph")
    assert not kayit["dogrulama"] and not kayit["dogrulama_notu"]


def test_ice_aktarilan_kayit_dosyadaki_bekleme_halini_almaz():
    glossary.ice_aktar(KITAP, [{"source": "Neph", "target": "Nef", "durum": "tutuldu"}])
    assert glossary.ceviri_sozlugu(KITAP) == {"Neph": "Nef"}


def test_disa_aktarilan_dosya_ekleri_de_geri_getirir():
    glossary.terimi_yaz(KITAP, "Saint", "Aziz", kosul="rütbe", anlamlar=[{"target": "Saint", "kosul": "gölge adı"}])
    glossary.yazim_ekle(KITAP, "Saint", "Saintess")
    glossary.yasaklari_yaz(KITAP, "Saint", ["Ermiş"])
    glossary.set_term(KITAP, "Neph", "Nef")
    yedek = glossary.disa_aktar(KITAP)
    glossary.ice_aktar("bos-kitap", yedek["kayitlar"])
    for oku in (glossary.ekler, glossary.yasaklar, glossary.ceviri_sozlugu):
        assert oku("bos-kitap") == oku(KITAP)


def test_cakisma_yaniti_okurdan_gizli_kosulu_tasimaz(c):
    library.upsert_book(KITAP, "Gümüş Kule", "u7", "B7", 7)
    glossary.terimi_yaz(KITAP, "Neph", "Nef", kosul="40. bölümde ölünce", konum=40)
    for r in (c.post(f"/api/book/{KITAP}/glossary", json={"source": "Neph", "target": "X", "taban_surum": 9}),
              c.delete(f"/api/book/{KITAP}/glossary", params={"source": "Neph", "taban_surum": 9})):
        guncel = r.json()["detail"]["guncel"]
        assert r.status_code == 409 and guncel["target"] == "Nef"
        assert guncel["kosul"] is None and guncel["gizli_alanlar"] == ["kosul"]


def test_bosalan_ada_yeniden_adlandirilan_kayit_eski_tabanla_denk_dusmez():
    """Telefon Neph'i 3. sürümde gördü; öteki cihaz onu silip Nephis'in adını Neph yaptı."""
    for hedef in ("a", "b", "c"):
        glossary.terimi_yaz(KITAP, "Neph", hedef)
    for hedef in ("x", "y"):
        glossary.terimi_yaz(KITAP, "Nephis", hedef)
    glossary.delete_term(KITAP, "Neph")
    glossary.kaynagi_degistir(KITAP, "Nephis", "Neph")
    with pytest.raises(glossary.SurumCakismasi):
        glossary.terimi_yaz(KITAP, "Neph", "telefon", taban_surum=3)


def test_birlestirmede_silinmis_terimin_surumu_hedefe_gecer():
    library.upsert_book("eski-kitap", "Eski", "e1", "B1", 1)
    library.upsert_book(KITAP, "Gümüş Kule", "u1", "B1", 1)
    for hedef in ("a", "b", "c"):
        glossary.terimi_yaz("eski-kitap", "Neph", hedef)
    glossary.delete_term("eski-kitap", "Neph")
    library.merge_books("eski-kitap", KITAP)
    for hedef in ("x", "y", "öteki"):
        glossary.terimi_yaz(KITAP, "Neph", hedef)
    with pytest.raises(glossary.SurumCakismasi):
        glossary.terimi_yaz(KITAP, "Neph", "telefon", taban_surum=3)


def test_uzun_inceleme_notu_kaydi_ice_aktarmadan_dusurmez():
    kayit = {"source": "Neph", "target": "Nef", "dogrulama_notu": "x" * 20_001, "kapi": "y" * 20_001}
    assert glossary.ice_aktar(KITAP, [kayit])["eklenen"] == 1
