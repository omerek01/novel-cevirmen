"""3. aşama kabul ölçütleri gerçek tarayıcıda: sürüm çakışması, geçmiş, çeviri
arşivine dönüş, telefondaki bayat bölüm kopyasının tazelenmesi."""
from __future__ import annotations

import json
import sqlite3
import time

import pytest
from playwright.sync_api import expect

import tohum
from yardimci import js_bekle

SLUG = "gumus-kule"


def _sozluge_git(sayfa):
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#openGlossaryBtn").click()
    expect(sayfa.locator("#glossaryView")).to_be_visible()


def _sunucu_terimleri(sayfa):
    return sayfa.evaluate("async () => (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms")


def _listeyi_tazele(sayfa):
    """Panel açıkken arka plan çekimi (tür yöneticisi de bu olayla tazeler)."""
    sayfa.evaluate("document.dispatchEvent(new Event('sozluk-turler-degisti'))")


@pytest.mark.parametrize("liste_tazelenir, acilirken_yolda", [(False, False), (True, False), (True, True)])
def test_baska_cihazin_degisikligi_ezilmez_kullanici_karar_verir(sayfa, liste_tazelenir, acilirken_yolda):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    _sozluge_git(sayfa)
    expect(sayfa.locator("#glossList .gloss-row")).to_be_visible()
    bekleyen = []
    if acilirken_yolda:  # panel, listenin yeni yanıtı yoldayken açılıyor
        sayfa.route("**/api/book/gumus-kule/glossary",
                    lambda r: r.continue_() if bekleyen else bekleyen.append(r))
        with sayfa.expect_request("**/api/book/gumus-kule/glossary"):
            _listeyi_tazele(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    expect(sayfa.locator("#terimKarsilik")).to_have_value("Aziz")
    if acilirken_yolda:
        with sayfa.expect_response("**/api/book/gumus-kule/glossary"):
            bekleyen[0].continue_()
    # Panel açıkken başka bir cihaz aynı terimi değiştirdi.
    glossary.set_term(SLUG, "Saint", "Evliya")
    if liste_tazelenir:  # liste yeni kaydı aldı, panel eskisini gösteriyor
        _listeyi_tazele(sayfa)
        expect(sayfa.locator("#glossList .gloss-target-metin")).to_have_text("Evliya")
        # Okurun başka terimi ve başka kitabı da kaydoldu: bu kaydı görmüş sayılmaz.
        sayfa.evaluate("""async (slug) => {
            const { saveTerm } = await import('/js/sozluk.js');
            saveTerm(slug, 'Mira', 'Mira');
            saveTerm('baska-kitap', 'Saint', 'Sen');
        }""", SLUG)
        js_bekle(sayfa, "() => !JSON.parse(localStorage.getItem('novellink:glossQueue2')).islemler.length")
    sayfa.locator("#terimKarsilik").fill("Ermiş")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Gönderilemedi", timeout=10000)
    assert _sunucu_terimleri(sayfa)["Saint"] == "Evliya", "öteki cihazın değeri ezildi"
    sayfa.keyboard.press("Escape")
    not_ = sayfa.locator("#glossPending .gloss-pending-hata")
    expect(not_).to_contain_text("Başka bir cihazda değişti")
    expect(not_).to_contain_text("sunucuda şu an: Evliya")
    not_.get_by_role("button", name="Benimkini yaz").click()
    js_bekle(sayfa, "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms.Saint === 'Ermiş'"
    )
    expect(sayfa.locator("#glossPending")).to_be_hidden()


def test_baska_kitaba_gecince_eski_kitabin_satirlari_kalmaz(sayfa):
    """Kalsaydı yanıt gelmeden eklenen terim, öteki kitaptaki aynı adlı kaydın sürümünü taban alırdı.
    Yeni kitabın listesi yüklenemezse eski kitap da bellekte sayılmaz."""
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    glossary.anlamlari_yaz(SLUG, "Saint", [{"target": "Ermiş", "kosul": "dinî metinde", "ilk_bolum": 1}])
    _sozluge_git(sayfa)
    expect(sayfa.locator("#glossList .gloss-row")).to_be_visible()
    sayfa.route("**/api/book/baska-kitap/glossary", lambda r: r.abort())
    assert sayfa.evaluate("""async () => {
        const s = await import('/js/sozluk.js');
        const yolda = s.fetchGlossary('baska-kitap');
        const kalan = Object.keys({ ...s.glossRows, ...s.glossEkler });
        await yolda;
        return [kalan, s.sozlukBellekte('gumus-kule')];
    }""") == [[], False]


def test_cakismada_sunucudakini_kullanmak_yerel_degeri_birakir(sayfa):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    glossary.set_term(SLUG, "Saint", "Evliya")
    sayfa.locator("#terimKarsilik").fill("Ermiş")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Gönderilemedi", timeout=10000)
    sayfa.keyboard.press("Escape")
    sayfa.locator("#glossPending").get_by_role("button", name="Sunucudakini kullan").click()
    expect(sayfa.locator("#glossList .gloss-row .gloss-target-metin")).to_have_text("Evliya")
    expect(sayfa.locator("#glossPending")).to_be_hidden()


@pytest.mark.parametrize("degisen, dugme", [
    ("kosul", "#terimKaydet"), ("ek_anlam", "#terimKaydet"), ("kosul", "#terimSil")])
def test_listeyle_gelen_kosul_ve_ek_anlam_uyarisiz_ezilmez(sayfa, degisen, dugme):
    """Karşılık aynı; öteki cihaz koşulu ya da ek anlamı değiştirdi, panel eskisini gösteriyor."""
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    if degisen == "kosul":
        glossary.set_kosul(SLUG, "Saint", "rütbe")
        glossary.alan_kokeni_yaz(SLUG, "Saint", "kosul", 1)  # kökeni bilinmeyen koşul okurdan gizlenir
    else:
        glossary.anlamlari_yaz(SLUG, "Saint", [{"target": "Ermiş", "kosul": "dinî metinde", "ilk_bolum": 1}])
    oteki = glossary.kayit_bul(SLUG, "Saint"), glossary.ekler(SLUG)
    _listeyi_tazele(sayfa)
    js_bekle(sayfa, "async () => (await import('/js/sozluk.js')).glossRows.Saint?.surum === 2")
    sayfa.locator("#terimKarsilik").fill("Azize")
    sayfa.locator(dugme).click()
    expect(sayfa.locator("#glossPending")).to_contain_text("Başka bir cihazda değişti")
    assert (glossary.kayit_bul(SLUG, "Saint"), glossary.ekler(SLUG)) == oteki
    if dugme == "#terimKaydet":  # okur yalnız karşılığı değiştirdi: koşul ve ek anlam ötekinin kalır
        sayfa.keyboard.press("Escape")
        sayfa.get_by_role("button", name="Benimkini yaz").click()
        expect(sayfa.locator("#glossPending")).to_be_hidden()
        yeni = glossary.kayit_bul(SLUG, "Saint")
        assert (yeni["target"], yeni["kosul"]) == ("Azize", oteki[0]["kosul"])
        assert glossary.ekler(SLUG) == oteki[1]


def test_yalniz_surumu_artan_kayit_uyarisiz_kaydedilir(sayfa):
    """Panel açıkken kayda yazım eklendi (çeviri de ekler): okurun gördüğü karşılık aynı."""
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    glossary.yazim_ekle(SLUG, "Saint", "Sainte")
    _listeyi_tazele(sayfa)
    expect(sayfa.locator("#glossList .gloss-cip-yazim")).to_have_text("+1 YAZIM")
    sayfa.locator("#terimKarsilik").fill("Ermiş")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi")
    assert _sunucu_terimleri(sayfa)["Saint"] == "Ermiş"


def test_ardisik_iki_kayit_kendi_kendiyle_cakismaz(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    sayfa.locator("#terimKarsilik").fill("Ermiş")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi", timeout=10000)
    # Yazım eklemek de sürümü artırır.
    sayfa.locator("#terimGelismis > summary").click()
    sayfa.locator("#terimYazimYeni").fill("Sainte")
    sayfa.locator("#terimYazimEkle").click()
    expect(sayfa.locator("#terimYazimlar .terim-aday")).to_have_text("Sainte ×")
    sayfa.locator("#terimKarsilik").fill("Evliya")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi", timeout=10000)
    assert _sunucu_terimleri(sayfa)["Saint"] == "Evliya"


def test_gecmis_listelenir_onceki_hal_forma_alinir(sayfa):
    from core import glossary

    tohum.kitap(konum=2)  # spoiler süzgeci: terim 2. bölümde öğrenildi
    glossary.merge_terms(SLUG, {"Great": "Ulu"}, "auto", 2)
    glossary.set_term(SLUG, "Great", "Yüce")
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    sayfa.locator("#terimGecmisBtn").click()
    satirlar = sayfa.locator("#terimGecmis .terim-gecmis-satir")
    expect(satirlar).to_have_count(2)
    expect(satirlar.first).to_contain_text("Ulu → Yüce")
    expect(satirlar.nth(1)).to_contain_text("otomatik")
    satirlar.first.get_by_role("button", name="Bu hâli forma al").click()
    expect(sayfa.locator("#terimKarsilik")).to_have_value("Ulu")


def test_yeniden_ceviri_sonucu_eski_ceviriye_donulebilir(sayfa):
    urller = tohum.kitap(bolum_sayisi=1)
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"})
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Burç"})  # bölüm eski adı taşır: seçili gelir
    geri = []
    sayfa.route("**/api/book/*/retranslate", lambda r: r.fulfill(
        status=200, content_type="application/json", body='{"job_id": "is-2"}'))
    sayfa.route("**/api/bulk/is-2", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"state": "done", "message": "Bitti", "params": {"sonuclar": {
            urller[0]: {"durum": "tamam", "hizali": False, "ihlal": 0, "kalinti": 0,
                        "model": "gemini-2.5-flash", "arsiv_id": 7}}}})))

    def arsiv_geri(route):
        geri.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json", body='{"ok": true}')

    sayfa.route("**/api/chapter/arsiv/geri", arsiv_geri)
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    sayfa.locator("#terimEtkiBtn").click()
    sayfa.get_by_role("button", name="Seçilenleri yeniden çevir").click()
    sonuc = sayfa.locator("#terimEtki .terim-etki-sonuc")
    expect(sonuc).to_contain_text("hizalama tutmadı")
    sonuc.get_by_role("button", name="Eski çeviriye dön").click()
    expect(sonuc).to_have_text("ESKİ ÇEVİRİYE DÖNÜLDÜ")
    assert geri == [{"url": urller[0], "id": 7}]


@pytest.mark.sw_acik
def test_sunucuda_yeniden_cevrilen_bolumun_telefondaki_kopyasi_tazelenir(sayfa):
    from core import db

    urller = tohum.kitap(bolum_sayisi=2)
    sayfa.goto(sayfa.taban + "/")
    sayfa.evaluate("navigator.serviceWorker.ready.then(() => true)")
    sayfa.reload()
    sayfa.wait_for_function("() => !!navigator.serviceWorker.controller")
    ICERIK = """async (url) => {
      for (const k of await caches.keys()) {
        const c = await caches.open(k);
        for (const r of await c.keys()) {
          const u = new URL(r.url);
          if (u.pathname === '/api/chapter' && u.searchParams.get('url') === url) {
            return (await (await c.match(r)).json()).translation;
          }
        }
      }
      return null;
    }"""
    # İKİ bölüm de önbellekte ve tarama durulmuş olmalı: yeniden çeviri ilk ısıtma
    # sürerken yazılırsa telefon YENİ metni ilk seferde alır ve test tazelemeyi
    # hiç sınamaz (mutasyonla ölçüldü: bayatlık denetimi kapalıyken test geçiyordu).
    for url in urller:
        js_bekle(sayfa, f"async () => !!(await ({ICERIK})({json.dumps(url)}))", timeout=20000)
    sayfa.wait_for_timeout(1500)
    assert sayfa.evaluate(ICERIK, urller[0]) != "YENİ ÇEVİRİ"
    # Sunucuda yeniden çevrildi (başka bir cihazdan): çeviri zamanı kopyadan SONRA.
    conn = sqlite3.connect(db.db_path())
    conn.execute(
        "UPDATE chapters SET translation = ?, created_at = ? WHERE url = ?",
        ("YENİ ÇEVİRİ", time.time() + 30, urller[0]),
    )
    conn.commit()
    conn.close()
    sayfa.reload()  # kütüphane taraması yeniden koşar
    js_bekle(sayfa, f"async () => (await ({ICERIK})({json.dumps(urller[0])})) === 'YENİ ÇEVİRİ'", timeout=20000
    )
