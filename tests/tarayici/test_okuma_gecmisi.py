"""Okuma geçmişi, okundu/yeni işareti, bekleme ölçümü ve ayarlardaki durum bölümü (2026-12-24)."""
from __future__ import annotations

import time

from playwright.sync_api import expect

import tohum
from yardimci import js_bekle

BEKLEYEN = "JSON.parse(localStorage.getItem('novellink:bekleyenOkuma') || '[]').length"


def _okuyucuda_ac(sayfa, url):
    sayfa.goto(sayfa.taban + "/")
    sayfa.evaluate("async (url) => (await import('/js/gezinme.js')).navigate({ view: 'reader', url })", url)
    expect(sayfa.locator("#readerBody article").first).to_be_visible()


def _okunanlar():
    from core import reading_log

    return [k["url"] for k in reading_log.gecmis()["kayitlar"]]


def _bekle(kosul, sn=10):
    son = time.monotonic() + sn
    while not kosul():
        assert time.monotonic() < son, "koşul sağlanmadı"
        time.sleep(0.1)


def test_gecmis_gune_gore_listelenir_ve_bolum_acilir(sayfa):
    from core import cache, reading_log

    u1, u2, u3 = tohum.kitap(bolum_sayisi=3, konum=1)
    reading_log.log_read("2026-01-05", "gumus-kule", u1, ts=1767600000)
    reading_log.log_read("2026-01-04", "gumus-kule", u3, ts=1767500000)
    cache.delete_chapter(u3)
    _okuyucuda_ac(sayfa, u2)
    _bekle(lambda: u2 in _okunanlar())
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#gecmisBtn").click()
    expect(sayfa.locator(".gecmis-gun").first).to_have_text("Bugün")
    expect(sayfa.locator(".gecmis-gun").nth(1)).to_contain_text("5 Ocak 2026")
    satirlar = sayfa.locator(".gecmis-satir")
    expect(satirlar).to_have_count(3)
    expect(satirlar.nth(1)).to_contain_text("Chapter 1")
    expect(satirlar.nth(1)).to_contain_text("Gumus Kule")
    expect(satirlar.nth(2)).to_contain_text("Silinmiş bölüm")
    expect(satirlar.nth(2)).to_be_disabled()
    satirlar.nth(1).click()
    expect(sayfa.locator("#readerChapter")).to_contain_text("Chapter 1")
    sayfa.go_back()
    expect(satirlar.first).to_be_visible()
    sayfa.locator("#gecmisGeri").click()
    expect(sayfa.locator("#libraryView")).to_be_visible()


def test_gecmis_alinamazsa_soyler_ve_tekrar_dener(sayfa):
    tohum.kitap()
    sayfa.goto(sayfa.taban + "/")
    sayfa.route("**/api/reading-log**", lambda r: r.abort())
    sayfa.locator("#gecmisBtn").click()
    expect(sayfa.locator("#gecmisBilgi")).to_contain_text("Okuma geçmişi alınamadı")
    sayfa.unroute("**/api/reading-log**")
    sayfa.get_by_role("button", name="Tekrar dene").click()
    expect(sayfa.locator("#gecmisBilgi")).to_contain_text("Henüz okuduğun bir bölüm yok")


def test_bolum_listesinde_okundu_ve_yeni_isareti(sayfa):
    from core import cache, reading_log

    urller = tohum.kitap(bolum_sayisi=3, konum=1)
    for url in urller[:2]:
        reading_log.log_read("2026-12-24", "gumus-kule", url)
    cache.save_chapter(tohum.bolum_url("gumus-kule", 4), {
        "book_slug": "gumus-kule", "book_title": "Gumus Kule", "title": "Chapter 4", "chapter_no": 4,
        "translation": "Yeni bölüm.", "source": "New chapter."})
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    satir = sayfa.locator("#chapterList .chapter-row")
    expect(satir).to_have_count(4)  # en yenisi üstte
    expect(satir.nth(0).locator(".chapter-isaret")).to_have_text("yeni")
    expect(satir.nth(1).locator(".chapter-isaret")).to_have_count(0)
    expect(satir.nth(2).get_by_role("img", name="okundu")).to_be_visible()
    expect(satir.nth(3)).to_contain_text("burada")
    expect(sayfa.locator("#bookHeroInfo")).to_have_text("4 bölüm çevrildi · 1 yeni")


def test_cevrimdisi_okunan_bolum_baglanti_gelince_gecmise_yazilir(sayfa):
    u1, _u2 = tohum.kitap(bolum_sayisi=2, konum=1)
    sayfa.route("**/api/reading-log", lambda r: r.abort())
    _okuyucuda_ac(sayfa, u1)
    js_bekle(sayfa, f"() => {BEKLEYEN} === 1")
    assert u1 not in _okunanlar()
    sayfa.unroute("**/api/reading-log")
    sayfa.evaluate("() => window.dispatchEvent(new Event('online'))")
    js_bekle(sayfa, f"() => {BEKLEYEN} === 0")
    assert u1 in _okunanlar()


def test_bolum_beklemesi_kaydedilir_hazir_bolum_kaydedilmez(sayfa):
    from core import reading_log

    u1, u2 = tohum.kitap(bolum_sayisi=2, konum=1)
    gun = "() => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); }"
    _okuyucuda_ac(sayfa, u1)
    bugun = sayfa.evaluate(gun)
    assert reading_log.bekleme_ozeti(bugun) is None

    sayfa.goto(sayfa.taban + "/")
    sayfa.evaluate("""async (url) => {
      const asil = window.fetch.bind(window);
      window.fetch = async (adres, o) => {
        if (String(adres).startsWith('/api/chapter?')) await new Promise((r) => setTimeout(r, 2500));
        return asil(adres, o);
      };
      (await import('/js/gezinme.js')).navigate({ view: 'reader', url });
    }""", u2)
    _bekle(lambda: reading_log.bekleme_ozeti(bugun), sn=20)
    ozet = reading_log.bekleme_ozeti(bugun)
    assert ozet["sayi"] == 1 and 2000 <= ozet["toplam_ms"] < 10000


def test_ayarlarda_durum_bolumu(sayfa):
    tohum.kitap(bolum_sayisi=2)
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator('.navtab[data-tab="settings"]').click()
    kutu = sayfa.locator("#durumKutusu")
    expect(kutu).to_contain_text("sunucu yanıt verdi")
    expect(kutu).to_contain_text("2 bölüm, veritabanı")
    expect(kutu.locator("dd").nth(1)).to_have_text("Yok")
    sayfa.route("**/api/settings/durum", lambda r: r.abort())
    sayfa.keyboard.press("Escape")
    sayfa.locator('.navtab[data-tab="settings"]').click()
    expect(kutu).to_contain_text("Sunucuya ulaşılamadı; son yanıt")
    expect(kutu).to_contain_text("Sunucudaki işler bilinmiyor")
