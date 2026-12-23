"""Sözlük silme: silinen kayıt yanıtta döner, geri alma kaydı TAM geri getirir.

Belge (2026-09-16): "Silme sonrasında geri alma sunulmalı." Geri almanın doğru
olması için yalnız karşılık değil KOŞUL ve KÖKEN de dönmeli — aksi hâlde geri
alınan kayıt "elle, şimdi eklendi" görünür ve prompt'taki bağlam kuralı kaybolur.
Silinen satır sunucudan döner; istemci onu içe aktarma ucuyla (dosya stratejisi)
geri yazar.
"""
from __future__ import annotations

import pytest

from core import glossary

KITAP = "gumus-kule"


def _client():
    from fastapi.testclient import TestClient

    import server

    return TestClient(server.app)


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

    r = c.post(f"/api/book/{KITAP}/glossary/import",
               json={"kayitlar": [silinen], "strateji": "dosya"})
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

    r = c.post(f"/api/book/{KITAP}/glossary/import", json={"kayitlar": [silinen], "strateji": "dosya"})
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
    glossary.ice_aktar(KITAP, silinenler, "dosya")
    for terim in ("Saint", "Sage"):
        glossary.anlamlari_yaz(KITAP, terim, [{"target": "Yeni", "kosul": "arada yazıldı"}])
        glossary.yasaklari_yaz(KITAP, terim, ["Sofu"])
    once = hal()

    glossary.ice_aktar(KITAP, silinenler, "dosya")

    assert hal() == once


def test_uc_olmayan_terim_silinen_null():
    r = _client().delete(f"/api/book/{KITAP}/glossary", params={"source": "Yok"})
    assert r.status_code == 200 and r.json()["silinen"] is None
