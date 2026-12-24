"""Sözlükte veri kaybı ve şaşırtma açıkları (2026-12-24): kapanan hâller gerçek tarayıcıda."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

import tohum
from test_sozluk_kuyruk import KUYRUK_BOS, SLUG, _baglanti_gelsin, _ekli_saint, _sozluge_git, _sunucudaki_saint
from yardimci import js_bekle

DENENDI = "() => JSON.parse(localStorage.getItem('novellink:glossQueue2')).islemler.at(-1)?.deneme >= 1"


def _baglanti_kopsun(sayfa):
    sayfa.route("**/api/book/*/glossary**", lambda istek: istek.abort())


def _satir(sayfa, ad="Saint"):
    return sayfa.locator(f'#glossList .gloss-row[data-sozluk-kaynak="{ad}"]')


def _duzelt(sayfa, karsilik):
    sayfa.locator("#terimKarsilik").fill(karsilik)
    sayfa.locator("#terimKaydet").click()


def test_gonderilemeyen_kaydi_yeniden_acan_okur_sunucudaki_degeri_gorur(sayfa):
    """Çakışan düzenleme yeniden açılıyor. Öteki cihazın değeri söylenmeden üstüne yazılmamalı; söylenince
    Kaydet okurun kararıdır. O sırada üçüncü bir değişiklik geldiyse yeniden çakışmalı."""
    from core import glossary

    _ekli_saint()
    _sozluge_git(sayfa)
    _satir(sayfa).click()
    glossary.terimi_yaz(SLUG, "Saint", "Evliya")
    _duzelt(sayfa, "Azize")
    durum = sayfa.locator("#terimDurum")
    expect(durum).to_contain_text("sunucuda şu an: Evliya")
    sayfa.locator("#terimKapat").click()
    glossary.terimi_yaz(SLUG, "Saint", "Üçüncü")
    sayfa.evaluate("async (slug) => { await (await import('/js/sozluk.js')).fetchGlossary(slug, { taze: true }); }", SLUG)
    _satir(sayfa).click()
    expect(sayfa.locator("#terimKarsilik")).to_have_value("Azize")
    expect(durum).to_contain_text("sunucuda şu an: Evliya")
    sayfa.locator("#terimKaydet").click()
    expect(durum).to_contain_text("sunucuda şu an: Üçüncü")
    assert _sunucudaki_saint()[0] == "Üçüncü"
    sayfa.locator("#terimKaydet").click()
    expect(durum).to_contain_text("Sunucuya kaydedildi")
    assert _sunucudaki_saint() == ("Azize", "rütbe", ["Ermiş"])


def test_hizli_ekleme_sozlukte_olan_terimi_sormadan_ezmez(sayfa):
    _ekli_saint()
    _sozluge_git(sayfa)
    sayfa.locator("#glossSource").fill("Saint")
    sayfa.locator("#glossTarget").fill("Azize")
    sayfa.locator("#glossAddBtn").click()
    uyari = sayfa.locator("#glossPending .gloss-pending-hata")
    expect(uyari).to_contain_text("sözlükte zaten vardı")
    expect(uyari).to_contain_text("sunucuda şu an: Aziz")
    assert _sunucudaki_saint() == ("Aziz", "rütbe", ["Ermiş"])
    uyari.locator("button", has_text="Benimkini yaz").click()
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucudaki_saint() == ("Azize", "rütbe", ["Ermiş"])


def test_reddedilen_silmeden_sonra_ayni_adi_yazmak_oteki_cihazin_kaydini_ezmez(sayfa):
    from core import glossary

    _ekli_saint()
    _sozluge_git(sayfa)
    _satir(sayfa).click()
    glossary.terimi_yaz(SLUG, "Saint", "Evliya")
    sayfa.locator("#terimSil").click()
    expect(sayfa.locator("#glossPending")).to_contain_text("sunucuda şu an: Evliya")
    sayfa.evaluate("async (slug) => (await import('/js/terim-paneli.js')).terimPaneliAc({ slug, source: 'Saint' })", SLUG)
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sözlükte yok")
    _duzelt(sayfa, "Azize")
    expect(sayfa.locator("#terimDurum")).to_contain_text("sunucuda şu an: Evliya")
    assert _sunucudaki_saint()[0] == "Evliya"


@pytest.mark.parametrize("yeni_terim", [False, True])
def test_gonderilmemis_duzenleme_silip_geri_alinca_kaybolmaz(sayfa, yeni_terim):
    ad = "Neph" if yeni_terim else "Saint"
    _ekli_saint()
    _sozluge_git(sayfa)
    _baglanti_kopsun(sayfa)
    if yeni_terim:
        sayfa.locator("#glossSource").fill(ad)
        sayfa.locator("#glossTarget").fill("Azize")
        sayfa.locator("#glossAddBtn").click()
        _satir(sayfa, ad).click()
    else:
        _satir(sayfa).click()
        _duzelt(sayfa, "Azize")
    js_bekle(sayfa, DENENDI)
    expect(sayfa.locator("#terimSil")).to_be_visible()
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, DENENDI)
    expect(_satir(sayfa, ad)).to_have_count(0)
    sayfa.locator("#bildirim .bildirim-eylem").click()
    expect(_satir(sayfa, ad)).to_contain_text("Azize")
    _baglanti_gelsin(sayfa)
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucudaki_saint(ad) == (("Azize", None, []) if yeni_terim else ("Azize", "rütbe", ["Ermiş"]))
    expect(sayfa.locator("#glossPending")).to_be_hidden()


def test_geri_al_beklerken_gizli_kosul_soylenir(sayfa):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"}, {"Saint": "rütbe"})  # kökeni bilinmeyen koşul okurdan gizlenir
    assert not glossary.kayit_bul(SLUG, "Saint")["kosul_koken"]
    _sozluge_git(sayfa)
    expect(_satir(sayfa)).to_contain_text("KOŞUL GİZLİ")
    _satir(sayfa).click()
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, KUYRUK_BOS)
    _baglanti_kopsun(sayfa)
    sayfa.locator("#bildirim .bildirim-eylem").click()
    expect(_satir(sayfa)).to_contain_text("KOŞUL GİZLİ")
    _satir(sayfa).click()
    expect(sayfa.locator("#terimKosulGizli")).to_be_visible()


def test_ad_degisince_yazim_panel_kapanmadan_silinir(sayfa):
    from core import glossary

    _ekli_saint()
    glossary.yazim_ekle(SLUG, "Saint", "Saintess")
    _sozluge_git(sayfa)
    _satir(sayfa).click()
    sayfa.locator("#terimKaynak").fill("Holy Saint")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimPaneli-baslik")).to_have_text("Holy Saint")
    js_bekle(sayfa, KUYRUK_BOS)
    sayfa.get_by_role("button", name="Saintess yazımını kaldır").click()
    expect(sayfa.locator("#terimEkDurum")).to_contain_text("Sunucuya kaydedildi")
    assert not glossary.ekler(SLUG)["Holy Saint"]["yazimlar"]


def test_kaydin_yaniti_gelmeden_ad_degistirmek_cakismaz(sayfa):
    """Kaydet'in yanıtı 1 sn gecikiyor; okur beklemeden adı değiştirip yine kaydediyor. Ad değişene dek eski
    adın kaydı bittiği için "Sunucuya kaydedildi" denmemeli."""
    from core import glossary

    _ekli_saint()
    _sozluge_git(sayfa)

    def geciktir(rota):
        if rota.request.method != "POST":
            return rota.continue_()
        yanit = rota.fetch()
        sayfa.wait_for_timeout(1000)
        rota.fulfill(response=yanit)

    sayfa.route("**/api/book/*/glossary", geciktir)
    _satir(sayfa).click()
    _duzelt(sayfa, "Azize")
    sayfa.locator("#terimKaynak").fill("Holy Saint")
    sayfa.evaluate("""() => {
      window.erken = [];
      const yazi = (id) => document.getElementById(id).textContent;
      new MutationObserver(() => {
        if (yazi('terimPaneli-baslik') === 'Saint') window.erken.push(yazi('terimDurum'));
      }).observe(document.getElementById('terimDurum'), { childList: true, characterData: true, subtree: true });
    }""")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimPaneli-baslik")).to_have_text("Holy Saint", timeout=10000)
    erken = sayfa.evaluate("() => window.erken")
    assert "Kaynak adı değiştiriliyor…" in erken and "Sunucuya kaydedildi." not in erken
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucudaki_saint("Holy Saint") == ("Azize", "rütbe", ["Ermiş"])
    assert glossary.kayit_bul(SLUG, "Saint") is None


def test_bekleyen_kayit_reddedilince_ad_degismez_okur_sunucudaki_degeri_gorur(sayfa):
    """Kayıt cihazda beklerken öteki cihaz karşılığı değiştirdi, okur da adı değiştiriyor. İlk Kaydet öteki
    cihazın değerini göstermeli; ikincisi okurun kararıdır."""
    from core import glossary

    _ekli_saint()
    _sozluge_git(sayfa)
    sayfa.route("**/api/book/*/glossary",
                lambda istek: istek.abort() if istek.request.method == "POST" else istek.continue_())
    _satir(sayfa).click()
    sayfa.locator("#terimTur").evaluate("(e) => { e.closest('details').open = true; }")
    sayfa.locator("#terimTur").select_option(index=1)
    tur = sayfa.locator("#terimTur").input_value()
    _duzelt(sayfa, "Azize")
    durum = sayfa.locator("#terimDurum")
    expect(durum).to_contain_text("Cihazda bekliyor")
    js_bekle(sayfa, "async () => (await import('/js/sozluk.js')).kuyruk.ucustakiKimlik() === null")
    glossary.terimi_yaz(SLUG, "Saint", "Evliya")
    sayfa.unroute("**/api/book/*/glossary")
    sayfa.locator("#terimKaynak").fill("Holy Saint")
    sayfa.locator("#terimKaydet").click()
    expect(durum).to_contain_text("sunucuda şu an: Evliya")
    assert _sunucudaki_saint()[0] == "Evliya"
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimPaneli-baslik")).to_have_text("Holy Saint")
    js_bekle(sayfa, KUYRUK_BOS)  # eski adın reddedilen kaydı "Gönderilemedi" diye kalmaz
    assert _sunucudaki_saint("Holy Saint")[0] == "Azize"
    assert glossary.kayit_bul(SLUG, "Holy Saint")["tur"] == tur


def test_cakisan_duzenleme_silinip_geri_alininca_benimkini_yaz_bir_kez_yeter(sayfa):
    from core import glossary

    _ekli_saint()
    _sozluge_git(sayfa)
    _satir(sayfa).click()
    glossary.terimi_yaz(SLUG, "Saint", "Evliya")
    _duzelt(sayfa, "Azize")
    expect(sayfa.locator("#terimDurum")).to_contain_text("sunucuda şu an: Evliya")
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, KUYRUK_BOS)
    sayfa.locator("#bildirim .bildirim-eylem").click()
    sayfa.get_by_role("button", name="Benimkini yaz").click()
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucudaki_saint()[0] == "Azize"


def test_gec_biten_istek_baska_kitabin_sozlugunu_bozmaz(sayfa):
    """A, B, yine A istendi; B'nin yanıtı en son geldi. Panelin belleği A'nınki kalmalı."""
    _ekli_saint()
    _sozluge_git(sayfa)
    sonuc = sayfa.evaluate("""async (slug) => {
      const m = await import('/js/sozluk.js');
      const asil = window.fetch.bind(window);
      let birak;
      const kapi = new Promise((r) => (birak = r));
      window.fetch = async (url, o) => {
        if (!String(url).includes('/api/book/oteki-kitap/')) return asil(url, o);
        await kapi;
        return new Response(JSON.stringify({ terms: { Baska: 'Başka' }, rows: [{ source: 'Baska', surum: 1 }] }));
      };
      const oteki = m.fetchGlossary('oteki-kitap');
      await m.fetchGlossary(slug);
      birak();
      const donen = await oteki;
      return [Object.keys(m.glossRows), Object.keys(m.glossTermsSonHal), m.sozlukBellekte(slug), Object.keys(donen)];
    }""", SLUG)
    assert sonuc == [["Saint"], ["Saint"], True, ["Baska"]]


def test_kisi_fisinde_yeni_ad_sozlukte_varsa_yazildi_gibi_gosterilmez(sayfa):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Kaan": "Kaan", "Warden": "Muhafız"})
    glossary.tanim_yaz(SLUG, "Kaan", None, "kisi")
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#openGlossaryBtn").click()
    sayfa.evaluate("async ([s, k]) => (await import('/js/kisi-fisi.js')).kisiFisiAc(s, k)",
                   [SLUG, glossary.kayit_bul(SLUG, "Kaan")["kimlik"]])
    sayfa.locator("#kisiFisiIcerik button", has_text="Yeni ad").first.click()
    sayfa.locator("#bagKaynak").fill("Warden")
    sayfa.locator("#bagKarsilik").fill("Gardiyan")
    sayfa.locator("#bagKaydet").click()
    expect(sayfa.locator("#bagDurum")).to_contain_text("sunucuda şu an: Muhafız")
    expect(sayfa.locator("#bagKarsilik")).to_have_value("Gardiyan")
    assert glossary.kayit_bul(SLUG, "Warden")["target"] == "Muhafız"
    js_bekle(sayfa, KUYRUK_BOS)

    sayfa.locator("#bagKaynak").fill("Dawn")
    sayfa.locator("#bagKarsilik").fill("Şafak")
    sayfa.locator("#bagKaydet").click()
    expect(sayfa.locator("#bildirim")).to_contain_text("Bağlandı: Dawn")
    assert glossary.kayit_bul(SLUG, "Dawn")["target"] == "Şafak"
