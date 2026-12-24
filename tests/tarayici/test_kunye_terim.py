"""Bölüm künyesindeki terim satırı sözlüğün bugünkü hâlini gösterir, öteki cihazın değerini uyarısız ezmez."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

import tohum
from test_sozluk_kuyruk import KUYRUK_BOS, SLUG, _baglanti_gelsin
from yardimci import js_bekle

AD = "Silver Tower"  # tohum: 1. bölümün künyesinde "Gümüş Kule" karşılığıyla durur


def _sunucuda():
    from core import glossary

    kayit = glossary.kayit_bul(SLUG, AD)
    return kayit and kayit["target"]


def _okuyucuda(sayfa):
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#resumeBtn").click()
    return sayfa.locator("#readerBody .kunye", has=sayfa.locator(".kunye-terim")).first


def _satir(sayfa, kunye):
    kunye.locator("summary").click()
    return kunye.locator(f'.kunye-terim[data-sozluk-kaynak="{AD}"]')


def _yaz(satir, karsilik):
    satir.locator(".gloss-target").fill(karsilik)
    satir.locator(".gloss-target").blur()


def _tohumla(karsilik="Gümüş Hisar"):
    tohum.kitap()
    if karsilik:
        tohum.sozluk(SLUG, {AD: karsilik})


def test_kunye_sozlukteki_guncel_karsiligi_gosterir_ve_ard_arda_kaydeder(sayfa):
    _tohumla()
    satir = _satir(sayfa, _okuyucuda(sayfa))
    alan = satir.locator(".gloss-target")
    expect(alan).to_have_value("Gümüş Hisar")
    for karsilik in ("Ak Kule", "Gümüş Burç"):  # ikincisi okurun kendi ilk kaydıyla çakışmamalı
        _yaz(satir, karsilik)
        expect(satir.locator('.gloss-durum[data-durum="kaydedildi"]')).to_be_visible()
        js_bekle(sayfa, KUYRUK_BOS)
        assert _sunucuda() == karsilik


@pytest.mark.parametrize("islem", ["yaz", "sil"])
def test_kunye_acikken_oteki_cihazda_degisen_terim_ezilmez(sayfa, islem):
    from core import glossary

    _tohumla()
    satir = _satir(sayfa, _okuyucuda(sayfa))
    expect(satir.locator(".gloss-target")).to_have_value("Gümüş Hisar")
    glossary.terimi_yaz(SLUG, AD, "Evliya Kulesi")
    if islem == "yaz":
        _yaz(satir, "Ak Kule")
    else:
        satir.locator(".gloss-del").click()
    expect(sayfa.locator("#bildirim")).to_contain_text("sunucuda şu an: Evliya Kulesi")
    expect(satir.locator('.gloss-durum[data-durum="hata"]')).to_be_visible()
    assert _sunucuda() == "Evliya Kulesi"


def test_reddedilen_duzenleme_kunye_yeniden_acilinca_da_ezmez(sayfa):
    from core import glossary

    _tohumla()
    kunye = _okuyucuda(sayfa)
    satir = _satir(sayfa, kunye)
    expect(satir.locator(".gloss-target")).to_have_value("Gümüş Hisar")
    glossary.terimi_yaz(SLUG, AD, "Evliya Kulesi")
    _yaz(satir, "Ak Kule")
    hatali = satir.locator('.gloss-durum[data-durum="hata"]')
    expect(hatali).to_be_visible()
    kunye.locator("summary").click()
    with sayfa.expect_response("**/glossary/kayitlar**"):
        kunye.locator("summary").click()
    expect(satir.locator(".gloss-target")).to_have_value("Ak Kule")
    with sayfa.expect_response(lambda y: y.request.method == "POST" and y.url.endswith("/glossary")) as yanit:
        _yaz(satir, "Kül Kulesi")
    assert yanit.value.status == 409
    assert _sunucuda() == "Evliya Kulesi"


def test_sozlukten_silinmis_terimin_ustu_cizili_ve_kapali(sayfa):
    _tohumla(karsilik=None)
    satir = _satir(sayfa, _okuyucuda(sayfa))
    expect(satir).to_have_class("kunye-terim kunye-terim-silindi")
    expect(satir.locator(".gloss-target")).to_be_disabled()


def test_kunyeden_silinen_terim_geri_alininca_duzenlenir(sayfa):
    _tohumla()
    satir = _satir(sayfa, _okuyucuda(sayfa))
    expect(satir.locator(".gloss-target")).to_have_value("Gümüş Hisar")
    satir.locator(".gloss-del").click()
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucuda() is None
    sayfa.locator("#bildirim .bildirim-eylem").click()
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucuda() == "Gümüş Hisar"
    _yaz(satir, "Ak Kule")
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucuda() == "Ak Kule"


def test_baglanti_yokken_kunyeden_duzeltilen_terim_baglanti_gelince_cakismadan_gider(sayfa):
    """Sözlük bellekteyse künye ona düşer: okurun gördüğü sürüm bilinir, gereksiz çakışma çıkmaz."""
    _tohumla()
    kunye = _okuyucuda(sayfa)
    sayfa.evaluate("async (slug) => { await (await import('/js/sozluk.js')).fetchGlossary(slug); }", SLUG)
    sayfa.route("**/api/book/*/glossary**", lambda istek: istek.abort())
    satir = _satir(sayfa, kunye)
    expect(satir.locator(".gloss-target")).to_have_value("Gümüş Hisar")
    _yaz(satir, "Ak Kule")
    expect(satir.locator('.gloss-durum[data-durum="bekliyor"]')).to_be_visible()
    _baglanti_gelsin(sayfa)
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucuda() == "Ak Kule"


@pytest.mark.parametrize("islem", ["yaz", "sil"])
def test_bekleyen_duzenleme_reddedilince_kunyeden_sonraki_islem_ezmez(sayfa, islem):
    """Künye yeniden açılınca satır bekleyen düzenlemeyi gösterir: öteki cihazın değerini okur görmedi."""
    from core import glossary

    _tohumla()
    kunye = _okuyucuda(sayfa)
    satir = _satir(sayfa, kunye)
    expect(satir.locator(".gloss-target")).to_have_value("Gümüş Hisar")
    sayfa.route("**/api/book/*/glossary**", lambda istek: istek.abort())
    _yaz(satir, "Ak Kule")
    glossary.terimi_yaz(SLUG, AD, "Evliya Kulesi")
    js_bekle(sayfa, "async () => (await import('/js/sozluk.js')).kuyruk.ucustakiKimlik() === null")
    sayfa.unroute("**/api/book/*/glossary**")
    kunye.locator("summary").click()
    with sayfa.expect_response("**/glossary/kayitlar**"):
        kunye.locator("summary").click()
    sayfa.evaluate("window.dispatchEvent(new Event('online'))")
    expect(satir.locator('.gloss-durum[data-durum="hata"]')).to_be_visible()
    with sayfa.expect_response(lambda y: y.request.method == ("POST" if islem == "yaz" else "DELETE")) as yanit:
        if islem == "yaz":
            _yaz(satir, "Kül Kulesi")
        else:
            satir.locator(".gloss-del").click()
    assert yanit.value.status == 409
    assert _sunucuda() == "Evliya Kulesi"


def test_gec_gelen_kunye_yaniti_okurun_kaydini_geri_almaz(sayfa):
    sayfa.add_init_script("""(() => { const asil = window.fetch.bind(window);
      window.fetch = async (url, o) => { const yanit = await asil(url, o);
        if (String(url).includes('/glossary/kayitlar') && window.beklet) await new Promise((r) => { window.birak = r; });
        return yanit; }; })()""")
    _tohumla()
    kunye = _okuyucuda(sayfa)
    satir = _satir(sayfa, kunye)
    alan = satir.locator(".gloss-target")
    expect(alan).to_have_value("Gümüş Hisar")
    sayfa.evaluate("window.beklet = true")
    kunye.locator("summary").click()
    kunye.locator("summary").click()
    js_bekle(sayfa, "() => !!window.birak")
    _yaz(satir, "Ak Kule")
    js_bekle(sayfa, KUYRUK_BOS)
    sayfa.evaluate("async () => { window.birak(); await new Promise((r) => setTimeout(r, 200)); }")
    expect(alan).to_have_value("Ak Kule")
    _yaz(satir, "Kül Kulesi")
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucuda() == "Kül Kulesi"
