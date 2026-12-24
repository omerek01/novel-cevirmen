"""Sözlük silme: silinen kayıt yanıtta döner, geri alma kaydı TAM geri getirir.

Belge (2026-09-16): "Silme sonrasında geri alma sunulmalı." Geri almanın doğru
olması için yalnız karşılık değil KOŞUL ve KÖKEN de dönmeli — aksi hâlde geri
alınan kayıt "elle, şimdi eklendi" görünür ve prompt'taki bağlam kuralı kaybolur.
Silinen satır sunucuda silme isteğinin numarasıyla (`istek`) durur, `geri-al` ucu oradan
geri yazar. Numarasız silmede (inceleme reddi, eski istemci) satırı istemci geri verir.
"""
from __future__ import annotations

import json

import pytest

from core import glossary

KITAP = "gumus-kule"


def _client():
    from fastapi.testclient import TestClient

    import server

    return TestClient(server.app)


def _geri_al(c, source, spoiler=True, **govde):
    return c.post(f"/api/book/{KITAP}/glossary/geri-al", params={"spoiler": spoiler}, json={"source": source, **govde})


def _sil(c, source, istek, **sorgu):
    return c.delete(f"/api/book/{KITAP}/glossary", params={"source": source, "istek": istek, "spoiler": True, **sorgu})


def test_silme_silinen_satiri_dondurur():
    glossary.merge_terms(KITAP, {"Great": "Ulu"}, "auto", 4, {"Great": "Ulu bir yaratık."})
    glossary.set_kosul(KITAP, "Great", "rütbe")
    silinen = glossary.delete_term(KITAP, "Great")
    assert silinen["source"] == "Great"
    assert silinen["kosul"] == "rütbe"
    assert silinen["first_chapter"] == 4
    assert glossary.get_glossary(KITAP) == {}


def test_silme_yazim_varyantiyla_da_bulur():
    glossary.set_term(KITAP, "Ore Empire", "Ork İmparatorluğu")
    silinen = glossary.delete_term(KITAP, "OreEmpire")
    assert silinen["source"] == "Ore Empire"
    assert glossary.get_glossary(KITAP) == {}


def test_olmayan_terimi_silmek_none_doner():
    assert glossary.delete_term(KITAP, "Yok") is None


def test_uc_silinen_kaydi_dondurur_ve_geri_alma_tam_geri_getirir():
    glossary.merge_terms(KITAP, {"Great": "Ulu"}, "auto", 4, {"Great": "Ulu bir yaratık."})
    glossary.set_kosul(KITAP, "Great", "rütbe")
    once = {r["source"]: r for r in glossary.get_glossary_rows(KITAP)}["Great"]
    c = _client()

    r = c.delete(f"/api/book/{KITAP}/glossary", params={"source": "Great"})
    assert r.status_code == 200
    silinen = r.json()["silinen"]
    assert silinen["kosul"] == "rütbe"

    r = _geri_al(c, "Great", kayit=silinen)
    assert r.status_code == 200
    sonra = {r["source"]: r for r in glossary.get_glossary_rows(KITAP)}["Great"]
    # Geri alma bir DEĞİŞİKLİKTİR: sürüm artar (öteki cihaz eski tabanla yazamasın),
    # ama kimlik aynı kalır — geçmiş kopmaz. Geri kalan her alan birebir döner.
    assert sonra["kimlik"] == once["kimlik"]
    assert sonra["surum"] > once["surum"]
    haric = ("surum", "updated_at")
    assert {k: v for k, v in sonra.items() if k not in haric} == {
        k: v for k, v in once.items() if k not in haric
    }


def _ekli_terim():
    """Ek anlamı, öteki yazımı ve yasak karşılığı olan kayıt; (ekler, yasaklar) döner."""
    glossary.set_term(KITAP, "Saint", "Aziz")
    glossary.anlamlari_yaz(KITAP, "Saint", [
        {"target": "Saint", "kosul": "gölge adı olarak", "ad_mi": True, "etiket": "gölge", "ilk_bolum": 40},
        {"target": "Ermiş", "kosul": "dinî metinde"},
    ])
    glossary.yazim_ekle(KITAP, "Saint", "Seint")
    glossary.yazim_ekle(KITAP, "Saint", "Saynt")
    glossary.yasaklari_yaz(KITAP, "Saint", ["Evliya"])
    return glossary.ekler(KITAP), glossary.yasaklar(KITAP)


@pytest.mark.parametrize("yol", ["sil", "reddet"])
def test_uc_geri_alma_ekleri_de_getirir_ve_sonraki_kaydet_cakismaz(yol):
    """Ekler kimliğe bağlı ayrı tablolarda durur; geri alma yalnız ana satırı getiriyordu. Panel
    eskileri bellekten gösterdiği için kayıp görünmüyor, ek anlamı düzenleyip Kaydet 409 alıyordu."""
    once = _ekli_terim()
    c = _client()
    r = (c.delete(f"/api/book/{KITAP}/glossary", params={"source": "Saint"}) if yol == "sil" else
         c.post(f"/api/book/{KITAP}/glossary/review", json={"source": "Saint", "karar": "reddet"}))
    silinen = r.json()["silinen"]
    assert (glossary.ekler(KITAP), glossary.yasaklar(KITAP)) == ({}, {})

    r = _geri_al(c, "Saint", kayit=silinen)
    assert r.status_code == 200
    assert (glossary.ekler(KITAP), glossary.yasaklar(KITAP)) == once

    gorulen = [{"target": a["target"], "kosul": a["kosul"]} for a in once[0]["Saint"]["anlamlar"]]
    r = c.post(f"/api/book/{KITAP}/glossary", json={
        "source": "Saint", "target": "Aziz", "anlamlar": gorulen[:1], "onceki_anlamlar": gorulen})
    assert r.status_code == 200, r.text


def test_geri_alma_bu_arada_yeniden_eklenen_kayda_da_ekleri_yazar():
    """Bağlantı yokken basılan GERİ AL geç gider: terim yeniden eklenmiş, yazımlarından biri başka
    kayda bağlanmış, öteki ayrı kayıt olmuş olabilir. Ekler yeni kayda gelir, o ikisine dokunulmaz."""
    once = _ekli_terim()
    silinen = glossary.delete_term(KITAP, "Saint")
    glossary.merge_terms(KITAP, {"Saint": "Sen", "Sage": "Bilge", "Saynt": "Saynt"}, "auto", 9)
    glossary.yazim_ekle(KITAP, "Sage", "Seint")

    glossary.ice_aktar(KITAP, [silinen], "dosya")

    ekler = glossary.ekler(KITAP)
    assert ekler["Saint"] == {"anlamlar": once[0]["Saint"]["anlamlar"], "yazimlar": []}
    assert ekler["Sage"]["yazimlar"] == ["Seint"] and "Saynt" in glossary.get_glossary(KITAP)
    assert glossary.yasaklar(KITAP) == once[1]


def test_ikinci_kez_gelen_geri_alma_arada_yazilan_ekleri_silmez():
    """Yanıtı yolda kaybolan GERİ AL'ı kuyruk yineler. Silinirken eki olan da olmayan da: arada yazılan
    kalır, sürüm artmaz (artsa okurun sonraki Kaydet'i çakışırdı)."""
    def hal():
        surumler = [r["surum"] for r in glossary.get_glossary_rows(KITAP)]
        return glossary.ekler(KITAP), glossary.yasaklar(KITAP), surumler

    _ekli_terim()
    glossary.set_term(KITAP, "Sage", "Bilge")
    glossary.set_term(KITAP, "Mira", "Mira")
    silinenler = [glossary.delete_term(KITAP, terim) for terim in ("Saint", "Sage", "Mira")]
    for silinen in silinenler:
        glossary.silmeyi_geri_al(KITAP, silinen["source"], kayit=silinen)
    for terim in ("Saint", "Sage"):
        glossary.anlamlari_yaz(KITAP, terim, [{"target": "Yeni", "kosul": "arada yazıldı"}])
        glossary.yasaklari_yaz(KITAP, terim, ["Sofu"])
    once = hal()

    for silinen in silinenler:
        glossary.silmeyi_geri_al(KITAP, silinen["source"], kayit=silinen)

    assert hal() == once


def test_uc_olmayan_terim_silinen_null():
    r = _client().delete(f"/api/book/{KITAP}/glossary", params={"source": "Yok"})
    assert r.status_code == 200 and r.json()["silinen"] is None


def test_yaniti_kaybolan_silme_geri_alinir():
    """Silme sunucuya ulaştı, yanıtı yolda kaldı: okurun elinde silinen kayıt yok. Aynı silme yinelenirse
    ilk yanıt döner; GERİ AL kaydı numarasından bulup ekleriyle geri yazar."""
    once = _ekli_terim()
    kimlik = glossary.kayit_bul(KITAP, "Saint")["kimlik"]
    c = _client()
    ilk = _sil(c, "Saint", "n1").json()["silinen"]
    assert _sil(c, "Saint", "n1").json()["silinen"] == ilk and ilk["yasaklar"] == ["Evliya"]

    r = _geri_al(c, "Saint", istek="n1")

    assert r.status_code == 200, r.text
    assert (glossary.ekler(KITAP), glossary.yasaklar(KITAP)) == once
    kayit = glossary.kayit_bul(KITAP, "Saint")
    assert kayit["kimlik"] == kimlik
    # Yanıt, arkada bekleyen düzenlemenin tabanını ve panelin ek anlamlarını taşır.
    assert r.json()["taban_surum"] == r.json()["kayit"]["surum"] == kayit["surum"]
    assert r.json()["anlamlar"] == once[0]["Saint"]["anlamlar"]
    # Yolda kalan silme GERİ AL'dan sonra ulaşırsa ne siler ne de silmiş gibi yanıt verir.
    assert _sil(c, "Saint", "n1").json()["silinen"] is None
    assert glossary.kayit_bul(KITAP, "Saint") == kayit


@pytest.mark.parametrize("eskiden_silinmis", [False, True])
def test_ulasmamis_silmenin_geri_alinmasi_terime_dokunmaz(eskiden_silinmis):
    """Silme hiç ulaşmadı: terime dokunulmaz, aynı adla ESKİDEN silinmiş kayıt üstüne yazılmaz.
    Yolda kalan silme sonradan gelirse, sürüm göndermese de (bölüm künyesi) artık silmez."""
    c = _client()
    if eskiden_silinmis:
        glossary.set_term(KITAP, "Saint", "Evliya")
        _sil(c, "Saint", "n0")
    once = _ekli_terim()
    kayit = glossary.kayit_bul(KITAP, "Saint")

    for _ in range(2):  # yanıtı kaybolan GERİ AL yinelenir
        r = _geri_al(c, "Saint", istek="n1")
        # Düzenlemenin tabanı okurun gördüğü sürüm kalır: kaydı öteki cihaz değiştirmiş olabilir.
        assert (r.status_code, r.json()["taban_surum"]) == (200, None), r.text
    gec = _sil(c, "Saint", "n1")
    assert (gec.status_code, gec.json()["silinen"]) == (200, None)
    assert glossary.kayit_bul(KITAP, "Saint") == kayit
    assert (glossary.ekler(KITAP), glossary.yasaklar(KITAP)) == once


@pytest.mark.parametrize("yol", ["sil", "reddet"])
def test_sozlukte_olmayan_terimin_silinip_geri_alinmasi_eski_kaydi_diriltmez(yol):
    """Bölüm künyesi sözlükten çıkmış terimi hâlâ listeler. Oradaki × silecek bir şey bulmaz; GERİ AL,
    okurun daha önce sildiği ya da reddettiği karşılığı kural olarak geri getirmemeli."""
    glossary.set_term(KITAP, "Saint", "YANLIŞ")
    c = _client()
    if yol == "sil":
        _sil(c, "Saint", "n0")
    else:
        glossary.reddet(KITAP, "Saint")

    assert _sil(c, "Saint", "n1").json()["silinen"] is None
    assert _geri_al(c, "Saint", istek="n1").status_code == 404

    assert glossary.get_glossary(KITAP) == {}


@pytest.mark.parametrize("silme_ulasti", [True, False])
def test_geri_alma_oteki_cihazda_elle_yazilan_kaydi_ezmez(silme_ulasti):
    _ekli_terim()
    c = _client()
    if silme_ulasti:
        _sil(c, "Saint", "n1")
    else:  # telefonun listesi eski, silmesi yolda kaldı
        glossary.delete_term(KITAP, "Saint")
    glossary.terimi_yaz(KITAP, "Saint", "Azize", kosul="kadın azizler")
    kayit = glossary.kayit_bul(KITAP, "Saint")

    r = _geri_al(c, "Saint", istek="n1")

    assert r.json()["kayit"] == kayit == glossary.kayit_bul(KITAP, "Saint")
    assert glossary.ekler(KITAP) == {}
    # Okur bu kaydı görmedi: arkadan gelen düzenlemesi "kayıt yok" tabanıyla gidip çakışmalı. Yeniden
    # eklenen kaydın sürümü 1'den başlar, okurun eski tabanı onunla rastlantıyla tutabilirdi.
    assert r.json()["taban_surum"] == (0 if silme_ulasti else None)


@pytest.mark.parametrize("numarali", [True, False])
def test_ikinci_kez_gelen_geri_alma_arada_yapilan_duzeltmeyi_ezmez(numarali):
    _ekli_terim()
    c = _client()
    silinen = _sil(c, "Saint", "n1").json()["silinen"]
    govde = {"istek": "n1"} if numarali else {"kayit": silinen}
    ilk = _geri_al(c, "Saint", **govde)
    glossary.terimi_yaz(KITAP, "Saint", "Ermiş", kosul="unvan")

    ikinci = _geri_al(c, "Saint", **govde)

    assert (ilk.status_code, ikinci.status_code) == (200, 200)
    kayit = glossary.kayit_bul(KITAP, "Saint")
    assert (kayit["target"], kayit["kosul"]) == ("Ermiş", "unvan")
    # Okurun bekleyen düzenlemesi aradaki düzeltmeyi görmedi: tabanı geri yazılan sürüm kalır.
    assert ilk.json()["taban_surum"] == ilk.json()["kayit"]["surum"] < kayit["surum"]
    assert ikinci.json()["taban_surum"] == (ilk.json()["taban_surum"] if numarali else 0)


def test_aday_ikinci_kez_geri_alininca_arada_yazilan_kosul_silinmez():
    """İnceleme reddinin GERİ AL'ı numarasızdır; koşul yazmak adayı onaylamaz, kökeni otomatik kalır."""
    glossary.merge_terms(KITAP, {"Saint": "Aziz"}, "auto", 1)
    c = _client()
    silinen = glossary.delete_term(KITAP, "Saint")
    assert _geri_al(c, "Saint", kayit=silinen).status_code == 200
    glossary.set_kosul(KITAP, "Saint", "unvan")

    assert _geri_al(c, "Saint", kayit=silinen).status_code == 200

    assert glossary.kayit_bul(KITAP, "Saint")["kosul"] == "unvan"


def test_geri_alma_okurun_onayladigi_adayi_ezmez():
    _ekli_terim()
    c = _client()
    _sil(c, "Saint", "n1")
    glossary.merge_terms(KITAP, {"Saint": "Sen"}, "auto", 9)
    glossary.onayla(KITAP, "Saint")

    assert _geri_al(c, "Saint", istek="n1").status_code == 200

    assert glossary.get_glossary(KITAP) == {"Saint": "Sen"}


def test_gec_gelen_geri_alma_yeniden_silinen_terimi_diriltmez():
    _ekli_terim()
    c = _client()
    _sil(c, "Saint", "n1")
    _geri_al(c, "Saint", istek="n1")
    _sil(c, "Saint", "n2")

    assert _geri_al(c, "Saint", istek="n1").status_code == 404

    assert glossary.get_glossary(KITAP) == {}


def test_silmeden_sonra_yeniden_eklenen_onaysiz_adayin_ustune_geri_gelir():
    once = _ekli_terim()
    c = _client()
    _sil(c, "Saint", "n1")
    glossary.merge_terms(KITAP, {"Saint": "Sen"}, "auto", 9)

    assert _geri_al(c, "Saint", istek="n1").status_code == 200

    assert glossary.get_glossary_rows(KITAP)[0]["target"] == "Aziz"
    assert glossary.ekler(KITAP) == once[0]


def test_geri_alma_onaysiz_adaya_arada_yazilan_ekleri_silmez():
    """Karşılık eskisine döner, ama adayın o arada eklenen ek anlamı ve yasağı durur."""
    _ekli_terim()
    glossary.yasaklari_yaz(KITAP, "Saint", ["Sofu"])
    glossary.delete_term(KITAP, "Saint", istek="n1")
    glossary.merge_terms(KITAP, {"Saint": "Sen"}, "auto", 9)
    glossary.anlamlari_yaz(KITAP, "Saint", [{"target": "Yeni", "kosul": "arada yazıldı"}])
    glossary.yasaklari_yaz(KITAP, "Saint", ["Arada"])

    glossary.silmeyi_geri_al(KITAP, "Saint", istek="n1")

    assert glossary.kayit_bul(KITAP, "Saint")["target"] == "Aziz"
    assert [a["target"] for a in glossary.ekler(KITAP)["Saint"]["anlamlar"]] == ["Yeni"]
    assert glossary.yasaklar(KITAP)["Saint"] == ["Arada"]


@pytest.mark.parametrize("numarali", [True, False])
def test_uzun_alanli_kayit_da_geri_alinir(numarali):
    """Kayıt yazılırken geçerli olan her uzunluk geri alınırken de geçerli olmalı."""
    glossary.merge_terms(KITAP, {"Saint": "Aziz"}, "auto", 1)
    tur = glossary.tur_ekle(KITAP, "Gölge Klanının Soylu Unvanları")  # 30 harf, izin verilen en uzunu
    glossary.terimi_yaz(KITAP, "Saint", "Aziz", tur=tur, kosul="k" * (2500 if numarali else 100))
    with glossary._connect() as conn:  # yüzlerce bölümde önerilmiş aday
        conn.execute("UPDATE glossary SET oneri_bolumleri = ?", (json.dumps(list(range(1, 2500))),))
    once = glossary.kayit_bul(KITAP, "Saint")
    c = _client()
    silinen = _sil(c, "Saint", "n1").json()["silinen"]

    r = _geri_al(c, "Saint", **({"istek": "n1"} if numarali else {"kayit": silinen}))

    assert r.status_code == 200, r.text
    sonra = glossary.kayit_bul(KITAP, "Saint")
    assert [sonra[a] for a in ("tur", "kosul", "oneri_bolumleri")] == [
        once[a] for a in ("tur", "kosul", "oneri_bolumleri")]


def test_silme_yaniti_okurdan_gizli_bilgiyi_tasimaz_geri_alma_tam_getirir():
    """GERİ AL beklerken ekran `silinen`i gösterir: ilerideki bölümün koşulu ve ek anlamı sızmasın."""
    glossary.set_term(KITAP, "Saint", "Aziz")
    glossary.set_kosul(KITAP, "Saint", "sonradan öğrenilen")
    glossary.alan_kokeni_yaz(KITAP, "Saint", "kosul", 40)
    glossary.anlamlari_yaz(KITAP, "Saint", [
        {"target": "Ermiş", "kosul": "baştan beri", "ilk_bolum": 0},
        {"target": "Gölge", "kosul": "sonradan", "ilk_bolum": 40},
    ])
    once = glossary.ekler(KITAP)
    c = _client()

    silinen = _sil(c, "Saint", "n1", spoiler=False).json()["silinen"]

    assert (silinen["kosul"], [a["target"] for a in silinen["anlamlar"]]) == (None, ["Ermiş"])
    donen = _geri_al(c, "Saint", spoiler=False, istek="n1", kayit=silinen).json()
    assert (donen["kosullar"], donen["kayit"]["kosul"], [a["target"] for a in donen["anlamlar"]]) == ({}, None, ["Ermiş"])
    assert glossary.ekler(KITAP) == once
    assert glossary.kayit_bul(KITAP, "Saint")["kosul"] == "sonradan öğrenilen"


def test_geri_alinacak_kayit_yoksa_ya_da_yazilamiyorsa_basarili_gorunmez():
    c = _client()
    assert _geri_al(c, "Yok").status_code == 404
    assert _geri_al(c, "Yok", kayit={"source": "Yok", "target": "x" * 501}).status_code == 400
    assert glossary.get_glossary(KITAP) == {}


def test_kitap_birlestirilince_bekleyen_geri_alma_yeni_kitaba_yazar():
    """GERİ AL çevrimdışıyken kuyrukta bekler; kitap bu arada öteki cihazda başka kitapla birleşti."""
    from core import library

    library.upsert_book(KITAP, "Gümüş Kule", "u1", "B1", 1)
    library.upsert_book("hedef", "Hedef", "u2", "B1", 1)
    _ekli_terim()
    c = _client()
    _sil(c, "Saint", "n1")
    library.merge_books(KITAP, "hedef")

    assert _geri_al(c, "Saint", istek="n1").status_code == 200

    assert glossary.get_glossary("hedef") == {"Saint": "Aziz"}
