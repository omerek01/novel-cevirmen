"""Ayarlarda model listesi: abonelik üstte, seçili model en başta, kalanlar kapalı; terim önerisi modeli.

Sözleşme: docs/superpowers/specs/2026-12-23-limit-bekleme-ve-model-listesi-design.md (bölüm 6).
Hangi modellerin listelendiğini tests/test_model_listesi.py tutar.
"""
from __future__ import annotations

from playwright.sync_api import expect

from core import translate
from test_ayarlar_salon import _ayarlar
from yardimci import js_bekle

ABONELIK = [ad for ad, b in translate.CLAUDE_MODELLER.items() if b.get("abonelik")]
AYAR = "async () => (await (await fetch('/api/settings/model')).json())"


def _adlar(secim, suzgec=""):
    return secim.locator(f"[data-model]{suzgec}").evaluate_all("(d) => d.map((e) => e.dataset.model)")


def _dizilis(sayfa, secim, ustte):
    """Kapalı listede yalnız `ustte` görünür; her model bir kez çizilir, kalanı "Diğer"dedir."""
    expect(secim.locator('[data-model][aria-pressed="true"]')).to_have_count(1)
    assert _adlar(secim, ":visible") == ustte
    hepsi = [m["ad"] for m in sayfa.evaluate(AYAR)["secenekler"]]
    assert sorted(_adlar(secim)) == sorted(hepsi)
    expect(secim.locator("#modelDiger > summary")).to_have_text(f"Diğer modeller ({len(hepsi) - len(ustte)})")


def test_abonelik_ustte_secili_model_en_basta_kalanlar_kapali(sayfa):
    secim = _ayarlar(sayfa).locator("#modelSecim")
    expect(secim.get_by_text("Seçili", exact=True)).to_be_visible()
    assert secim.text_content().strip().startswith("Seçili")
    _dizilis(sayfa, secim, [translate.VARSAYILAN_MODEL, *ABONELIK])
    expect(secim.locator(f'[data-model="{translate.VARSAYILAN_MODEL}"]')).to_have_attribute("aria-pressed", "true")


def test_secim_degisince_model_yerini_degistirir(sayfa):
    secim = _ayarlar(sayfa).locator("#modelSecim")
    secim.locator(f'[data-model="{ABONELIK[1]}"]').click()
    expect(secim.get_by_text("Seçili", exact=True)).to_have_count(0)  # zaten üstteki grupta
    _dizilis(sayfa, secim, ABONELIK)
    secim.locator("#modelDiger > summary").click()
    secim.locator('#modelDiger [data-model="gemini-3.8-flash"]').click()
    expect(secim.get_by_text("Seçili", exact=True)).to_be_visible()
    assert _adlar(secim)[:1 + len(ABONELIK)] == ["gemini-3.8-flash", *ABONELIK]
    assert len(_adlar(secim)) == len(set(_adlar(secim)))
    js_bekle(sayfa, AYAR + ".secili === 'gemini-3.8-flash'")


def test_terim_onerisi_modeli_secilir_dusen_kayit_geri_alinir(sayfa):
    secim = _ayarlar(sayfa).get_by_label("Terim önerisi")
    expect(secim).to_have_attribute("id", "oneriSecim")
    hepsi = [m["ad"] for m in sayfa.evaluate(AYAR)["secenekler"]]
    expect(secim.locator("option")).to_have_count(1 + len(hepsi))
    assert secim.locator("option").evaluate_all("(d) => d.map((e) => e.value)") == ["", *hepsi]
    secim.select_option("gemini-3.8-flash")
    js_bekle(sayfa, AYAR + ".oneri_secili === 'gemini-3.8-flash'")
    sayfa.route("**/api/settings/oneri-modeli", lambda r: r.abort())
    secim.select_option("gemini-3.5-flash")
    expect(secim).to_have_value("gemini-3.8-flash")
