"""Okuma Salonu ayarlar paneli: bölüm etiketleri ve tema örnekleri."""
from __future__ import annotations

from playwright.sync_api import expect

import tohum


def _ayarlar(sayfa):
    tohum.kitap()
    sayfa.goto(sayfa.taban + "/")
    expect(sayfa.locator("#shelves .spine[data-slug]").first).to_be_visible()
    sayfa.locator('.navtab[data-tab="settings"]').click()
    panel = sayfa.locator("#settingsPanel")
    expect(panel).to_be_visible()
    return panel


def test_ayarlar_bolumleri_ve_tema_ornekleri(sayfa):
    panel = _ayarlar(sayfa)
    expect(panel.locator(".ayar-bolumu")).to_have_text(
        ["Sayfa", "Okuma hızı", "Çeviri modeli", "Çeviri aşamaları", "Durum", "Bakım"])
    expect(panel.locator("[data-theme-opt] i.theme-swatch")).to_have_count(3)
