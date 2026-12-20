"""TERİM paneli ANLAMLAR bölümü: her satır "ne zaman → karşılık", tek Kaydet hepsini yazar.

Kullanıcı talebi (2026-12-20): koşul ve ek anlam ayrı yerlerdeydi, iki ayrı Kaydet vardı ve
hangisinin neyi yazdığı anlaşılmıyordu. 1. satır kaydın karşılığı + koşulu, sonrakiler ek anlam.
"""
from __future__ import annotations

from playwright.sync_api import expect

import tohum
from yardimci import js_bekle

SLUG = "gumus-kule"
SOZLUK = "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json())"


def _sozlukte(ifade):
    """`v` sunucudaki sözlük yanıtıyken doğru olması beklenen JS ifadesi."""
    return (
        "async () => { const v = await (await fetch('/api/book/gumus-kule/glossary')).json();"
        f" return ({ifade}); }}"
    )


def _sozluge_git(sayfa):
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#openGlossaryBtn").click()
    expect(sayfa.locator("#glossaryView")).to_be_visible()


def _ac(sayfa, kaynak):
    sayfa.locator("#glossList .gloss-row", has_text=kaynak).first.click()
    expect(sayfa.locator("#terimPaneli")).to_be_visible()
    expect(sayfa.locator("#terimKaynak")).to_have_value(kaynak)


def _ek_satir(sayfa, ne_zaman, karsilik):
    sayfa.locator("#terimAnlamEkle").click()
    satir = sayfa.locator("#terimAnlamlar .terim-anlam").last
    satir.locator(".terim-anlam-kosul").fill(ne_zaman)
    satir.locator(".terim-anlam-hedef").fill(karsilik)
    return satir


def test_tek_kaydet_karsilik_kosul_ve_ek_anlami_yazar(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Queen": "Queen"})
    _sozluge_git(sayfa)
    _ac(sayfa, "Queen")
    expect(sayfa.locator("#terimAnlamlarBolumu")).to_contain_text("ANLAMLAR")
    expect(sayfa.locator("#terimAnlamNotu")).to_be_hidden()
    _ek_satir(sayfa, "unvan ya da hükümdar olarak", "Kraliçe")
    expect(sayfa.locator("#terimAnlamNotu")).to_be_visible()
    sayfa.locator("#terimKosul").fill("Sunny'nin ablası olarak")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, _sozlukte("v.ekler?.Queen?.anlamlar?.length === 1"))
    veri = js_bekle(sayfa, SOZLUK)
    assert veri["kosullar"]["Queen"] == "Sunny'nin ablası olarak"
    assert [(a["target"], a["kosul"]) for a in veri["ekler"]["Queen"]["anlamlar"]] == [
        ("Kraliçe", "unvan ya da hükümdar olarak")]
    expect(sayfa.locator("#terimEkDurum")).to_contain_text("sunucuya kaydedildi")
    expect(sayfa.locator("#terimAnlamNotu")).to_be_visible()


def test_eksik_ne_zaman_hicbir_sey_kaydetmez(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Queen": "Queen"})
    _sozluge_git(sayfa)
    _ac(sayfa, "Queen")
    satir = _ek_satir(sayfa, "", "Kraliçe")
    sayfa.locator("#terimKosul").fill("Sunny'nin ablası olarak")
    sayfa.locator("#terimKaydet").click()
    expect(satir.locator(".terim-anlam-kosul")).to_have_class("terim-anlam-kosul alan-hatali")
    expect(sayfa.locator("#terimDurum")).to_contain_text("Kaydedilmedi")
    sayfa.wait_for_timeout(600)
    veri = js_bekle(sayfa, SOZLUK)
    assert not (veri.get("kosullar") or {}).get("Queen")
    assert not (veri.get("ekler", {}).get("Queen") or {}).get("anlamlar")


def test_yeni_terimde_ek_satir_kayit_olusunca_gider(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Kaan": "Kaan"})
    _sozluge_git(sayfa)
    _ac(sayfa, "Kaan")
    # "Ayrı kayıt": panel kayıtsız "Great" için YENİ terim olarak açılır.
    sayfa.locator("#terimGelismis > summary").click()
    sayfa.locator("#terimYazimYeni").fill("Great")
    sayfa.locator("#terimYazimAyri").click()
    expect(sayfa.locator("#terimKaynak")).to_have_value("Great")
    sayfa.locator("#terimKarsilik").fill("Habis")
    sayfa.locator("#terimKosul").fill("rütbe olarak")
    _ek_satir(sayfa, "aile adı olarak", "Büyük")
    sayfa.locator("#terimKaydet").click()
    sayfa.locator("#terimKapat").click()  # panel HEMEN kapanır; ek satır yine gitmeli
    expect(sayfa.locator("#terimPaneli")).to_be_hidden()
    js_bekle(sayfa, _sozlukte("v.ekler?.Great?.anlamlar?.[0]?.target === 'Büyük'"))
    veri = js_bekle(sayfa, SOZLUK)
    assert veri["terms"]["Great"] == "Habis"
    assert veri["ekler"]["Great"]["anlamlar"][0]["kosul"] == "aile adı olarak"


def test_ad_alanlari_kayitta_korunur(sayfa):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    satir = glossary.kayit_bul(SLUG, "Saint")
    glossary.anlamlari_yaz(SLUG, "Saint", [
        {"target": "Saint", "kosul": "gölgenin adı olarak", "ad_mi": True, "etiket": "gölge",
         "ilk_bolum": 1}], satir["surum"])
    _sozluge_git(sayfa)
    _ac(sayfa, "Saint")
    ek = sayfa.locator("#terimAnlamlar .terim-anlam").first
    expect(ek.locator(".terim-anlam-hedef")).to_have_value("Saint")
    ek.locator(".terim-anlam-hedef").fill("Azize")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, _sozlukte("v.ekler?.Saint?.anlamlar?.[0]?.target === 'Azize'"))
    a = js_bekle(sayfa, SOZLUK)["ekler"]["Saint"]["anlamlar"][0]
    assert (a["ad_mi"], a["etiket"], a["ilk_bolum"]) == (True, "gölge", 1)

