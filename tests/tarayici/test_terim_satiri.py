"""Uzun terim ve karşılık "…" ile kesilmez; künyedeki karşılık kutusu okunur genişlikte kalır."""
from __future__ import annotations

from playwright.sync_api import expect

import tohum

SLUG = "gumus-kule"
UZUN = "Exploration Report on the Forgotten Shore"
UZUN_TR = "Doğu'nun Kötü Kalpli Kara Büyücüsü ve Unutulmuş Sahil Keşif Raporu"

KESIK = """(sec) => [...document.querySelectorAll(sec)]
  .filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.textContent)"""


def test_sozluk_listesinde_uzun_terim_kesilmez(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {UZUN: UZUN_TR, "Kaan": "Kaan"})
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#openGlossaryBtn").click()
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(2)
    assert sayfa.evaluate(KESIK, "#glossList .gloss-source, #glossList .gloss-target-metin") == []
    kisa = sayfa.locator("#glossList .gloss-row", has_text="Kaan")
    assert kisa.bounding_box()["height"] < 60  # kısa terim tek satırda kalır


def test_kunyede_karsilik_kutusu_tam_genislikte_ve_uzar(sayfa):
    tohum.kitap()
    sayfa.goto(sayfa.taban + "/")
    expect(sayfa.locator("#shelves .spine[data-slug]").first).to_be_visible()
    olcu = sayfa.evaluate("""async ([kaynak, karsilik]) => {
      const { kunyeTerimSatiri } = await import('/js/okuyucu.js');
      const ul = document.createElement('ul');
      ul.className = 'kunye-liste';
      const kutu = document.createElement('div');
      kutu.className = 'kunye';
      kutu.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:99;background:#fff';
      kutu.append(ul);
      document.body.append(kutu);
      ul.append(kunyeTerimSatiri({ bookSlug: 'gumus-kule' }, kaynak, karsilik));
      const ad = ul.querySelector('.gloss-source'), alan = ul.querySelector('.gloss-target');
      const tek = parseFloat(getComputedStyle(alan).lineHeight);
      return { adKesik: ad.scrollWidth > ad.clientWidth + 1, tag: alan.tagName,
               genislik: alan.clientWidth, satirGenisligi: ul.clientWidth,
               yukseklik: alan.clientHeight, tek,
               destek: CSS.supports('field-sizing', 'content') };
    }""", [UZUN, UZUN_TR])
    assert not olcu["adKesik"]
    assert olcu["tag"] == "TEXTAREA"
    assert olcu["genislik"] > olcu["satirGenisligi"] * 0.8
    if olcu["destek"]:
        assert olcu["yukseklik"] > olcu["tek"] * 1.5  # uzun karşılıkta kutu uzadı
