"""Kitap ekle: tek alan, türü uygulama anlar (2026-12-24)."""
from __future__ import annotations

import json

from playwright.sync_api import expect

import tohum


def _ac(sayfa):
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator(".spine-add").click()
    expect(sayfa.locator("#addGirdi")).to_be_focused()


def _istekleri_yakala(sayfa, desen, yanit):
    istekler = []

    def yakala(rota):
        istekler.append(rota.request)
        rota.fulfill(status=200, content_type="application/json", body=json.dumps(yanit))

    sayfa.route(desen, yakala)
    return istekler


def test_baglanti_yapistirilip_enter_basilinca_bolum_acilir(sayfa):
    url = tohum.kitap()[0]
    _ac(sayfa)
    sayfa.locator("#addGirdi").fill(url)
    expect(sayfa.locator("#addTur")).to_contain_text("Bağlantı")
    expect(sayfa.locator("#addMetinAlanlari")).to_be_hidden()
    sayfa.locator("#addGirdi").press("Enter")
    expect(sayfa.locator("#addModal")).to_be_hidden()
    expect(sayfa.locator("#readerChapter")).to_contain_text("Chapter 1")


def test_metin_yapistirilinca_kitap_alanlari_cikar_ve_gonderilir(sayfa):
    slug = "gumus-kule"
    tohum.kitap()
    istekler = _istekleri_yakala(sayfa, "**/api/import/paste", {"slug": slug})
    _ac(sayfa)
    alan = sayfa.locator("#addGirdi")
    alan.fill("Kaan lit his lantern.")
    alan.press("End")
    alan.press("Enter")  # metinde yeni satır açar, göndermez
    alan.press_sequentially("Mira followed.")
    expect(sayfa.locator("#addTur")).to_contain_text("Bölüm metni")
    sayfa.locator("#pasteBookTitle").fill("Yeni Kitap")
    # Taslak: pencere kapanıp açılınca kaybolmaz.
    sayfa.locator("#addCancel").click()
    sayfa.locator(".spine-add").click()
    expect(alan).to_have_value("Kaan lit his lantern.\nMira followed.")
    expect(sayfa.locator("#pasteBookTitle")).to_have_value("Yeni Kitap")
    sayfa.locator("#addConfirm").click()
    expect(sayfa.locator("#bookView")).to_be_visible()
    govde = istekler[0].post_data_json
    assert (govde["text"], govde["book_title"]) == ("Kaan lit his lantern.\nMira followed.", "Yeni Kitap")
    assert sayfa.evaluate("() => localStorage.getItem('novellink:pasteDraft')") is None


def test_dosya_secilince_yuklenir_yazmaya_donen_okur_dosyadan_vazgecer(sayfa):
    url = tohum.kitap()[0]
    istekler = _istekleri_yakala(sayfa, "**/api/import/epub**", {"chapter_count": 2, "first_url": url})
    _ac(sayfa)
    dosya = {"name": "kitap.epub", "mimeType": "application/epub+zip", "buffer": b"epub"}
    sayfa.locator("#fileInput").set_input_files(dosya)
    expect(sayfa.locator("#addTur")).to_contain_text("Dosya")
    expect(sayfa.locator("#addConfirm")).to_have_text("Yükle ve Oku")
    sayfa.locator("#addGirdi").fill("https://asurascans.com/x/1")
    expect(sayfa.locator("#addTur")).to_contain_text("Manga bağlantısı")
    assert sayfa.locator("#fileInput").evaluate("(e) => e.files.length") == 0
    sayfa.locator("#fileInput").set_input_files(dosya)
    sayfa.locator("#addConfirm").click()
    expect(sayfa.locator("#readerView")).to_be_visible()
    assert "filename=kitap.epub" in istekler[0].url


def test_bos_alanla_ekle_bir_sey_yapmaz(sayfa):
    tohum.kitap()
    _ac(sayfa)
    sayfa.locator("#addConfirm").click()
    expect(sayfa.locator("#addModal")).to_be_visible()
    expect(sayfa.locator("#addGirdi")).to_be_focused()
