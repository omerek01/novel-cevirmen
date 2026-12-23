"""Terim paneli — belgedeki kabul ölçütleri gerçek tarayıcıda.

* Türkçe metinden yapılan seçim İngilizce kaynağı OTOMATİK doldurmaz; hizalı
  paragraftan adaylar sunulur, kullanıcı seçer.
* Koşul panelde düzenlenir ve sunucuya ulaşır.
* "Etkilenen bölümler" örnekleriyle listelenir; seçilenler yeniden çeviri işine gider.
* Sözlük süzgeçleri: koşullu, okuduğum bölümde.
"""
from __future__ import annotations

import json

import pytest
from playwright.sync_api import expect

import tohum
from yardimci import js_bekle

SLUG = "gumus-kule"


def _okuyucuya_gir(sayfa):
    urller = tohum.kitap(bolum_sayisi=2)
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#chapterList .chapter-row").last.click()
    expect(sayfa.locator("#readerBody article.chapter").first.locator("p[data-idx]")).to_have_count(
        len(tohum.TR)
    )
    return urller


def _sec(sayfa, secici, sozcuk):
    sayfa.evaluate(
        """([secici, sozcuk]) => {
          const n = document.querySelector(secici).firstChild;
          const i = n.textContent.indexOf(sozcuk);
          const r = document.createRange();
          r.setStart(n, i); r.setEnd(n, i + sozcuk.length);
          const s = getSelection(); s.removeAllRanges(); s.addRange(r);
        }""",
        [secici, sozcuk],
    )


def _sozluge_git(sayfa):
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#openGlossaryBtn").click()
    expect(sayfa.locator("#glossaryView")).to_be_visible()


def test_turkce_secim_kaynagi_otomatik_doldurmaz_aday_sunar(sayfa):
    _okuyucuya_gir(sayfa)
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"})
    # 3. paragraf: "Gümüş Kule'nin çanı…" ↔ "The bell of the Silver Tower…"
    _sec(sayfa, "#readerBody article.chapter p[data-idx='2']", "Gümüş Kule")
    expect(sayfa.locator("#selGlossBtn")).to_be_visible()
    sayfa.locator("#selGlossBtn").click()
    expect(sayfa.locator("#terimPaneli")).to_be_visible()
    expect(sayfa.locator("#terimEnParagraf")).to_contain_text("Silver Tower")
    expect(sayfa.locator("#terimKaynak")).to_have_value("")
    aday = sayfa.locator("#terimAdaylar .terim-aday-kayitli")
    expect(aday).to_have_text("Silver Tower → Gümüş Kule")
    aday.click()
    expect(sayfa.locator("#terimKaynak")).to_have_value("Silver Tower")
    expect(sayfa.locator("#terimKarsilik")).to_have_value("Gümüş Kule")
    expect(sayfa.locator("#terimSil")).to_be_visible()
    # Kapatınca okuyucu yerinde kalır.
    sayfa.keyboard.press("Escape")
    expect(sayfa.locator("#terimPaneli")).to_be_hidden()
    expect(sayfa.locator("#readerView")).to_be_visible()


def test_kosul_panelde_duzenlenir_ve_koşullu_suzgeci(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Great": "Ulu", "Kaan": "Kaan"})
    _sozluge_git(sayfa)
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(2)
    sayfa.locator("#glossList .gloss-row", has_text="Great").click()
    sayfa.locator("#terimKosul").fill("yalnız rütbe adı olarak")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json())"
        ".kosullar.Great === 'yalnız rütbe adı olarak'"
    )
    # Karşılığa dokunmayan ikinci kayıt koşulu SİLMEZ.
    sayfa.locator("#terimKarsilik").fill("Yüce")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms.Great === 'Yüce'"
    )
    sayfa.keyboard.press("Escape")
    sayfa.locator("[data-gloss-filter=kosullu]").click()
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(1)
    expect(sayfa.locator("#glossList .gloss-row .gloss-cip-kosul")).to_have_text("KOŞULLU")
    veri = sayfa.evaluate("async () => (await fetch('/api/book/gumus-kule/glossary')).json()")
    assert veri["kosullar"]["Great"] == "yalnız rütbe adı olarak"


def test_okudugum_bolumde_suzgeci(sayfa):
    tohum.kitap()
    # "Ore Empire" hiçbir bölüm kaynağında geçmiyor.
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule", "Ore Empire": "Maden İmparatorluğu"})
    _sozluge_git(sayfa)
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(2)
    sayfa.locator("[data-gloss-filter=bolumde]").click()
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(1)
    expect(sayfa.locator("#glossList .gloss-row .gloss-source")).to_have_text("Silver Tower")
    expect(sayfa.locator("#glossCount")).to_contain_text("Okuduğun bölümde")


def test_etkilenen_bolumler_ornekli_listelenir_secilenler_ise_gider(sayfa):
    urller = tohum.kitap(bolum_sayisi=2)
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"})
    # Karşılık düzeltildi: bölümler ESKİ adı taşıyor, varsayılan olarak seçili gelmeli.
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Burç"})
    istekler = []

    def retranslate(route):
        istekler.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json", body='{"job_id": "is-1"}')

    sonuclar = {urller[0]: {"durum": "tamam", "hizali": True, "ihlal": 0, "kalinti": 0,
                            "model": "gemini-3.6-flash"}}
    sayfa.route("**/api/book/*/retranslate", retranslate)
    sayfa.route(
        "**/api/bulk/is-1",
        lambda route: route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps({"state": "done", "message": "Bitti — 1 bölüm yeniden çevrildi.",
                             "params": {"urls": [urller[0]], "sonuclar": sonuclar}}),
        ),
    )
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    sayfa.locator("#terimEtkiBtn").click()
    satirlar = sayfa.locator("#terimEtki .terim-etki-satir")
    expect(satirlar).to_have_count(2)
    expect(satirlar.first.locator(".terim-etki-ornek[lang=en]")).to_contain_text("Silver Tower")
    expect(satirlar.first.locator(".terim-etki-ornek[lang=tr]")).to_contain_text("Gümüş Kule")
    expect(satirlar.first.locator(".terim-etki-zaman")).to_contain_text("ESKİ karşılık duruyor")
    # İkinci bölümün işaretini kaldır: yalnız seçilen gider.
    sayfa.locator(f"#terimEtki li[data-url='{urller[1]}'] input[type=checkbox]").uncheck()
    sayfa.get_by_role("button", name="Seçilenleri yeniden çevir").click()
    expect(sayfa.locator(f"#terimEtki li[data-url='{urller[0]}'] .terim-etki-sonuc")).to_contain_text(
        "YENİLENDİ"
    )
    assert istekler == [{"urls": [urller[0]]}]


def _ceviri(sayfa, url):
    return sayfa.evaluate(
        "u => fetch('/api/chapter?url=' + encodeURIComponent(u)).then(r => r.json())"
        ".then(v => v.translation)", url)


def test_eski_karsilik_yeniden_cevirmeden_yerinde_guncellenir_ve_geri_alinir(sayfa):
    """Ö1: önce önizleme (yazmaz), onayla yazar; her bölüm arşivden geri alınabilir."""
    urller = tohum.kitap(bolum_sayisi=2)
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"})
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Burç"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    sayfa.locator("#terimEtkiBtn").click()
    expect(sayfa.locator("#terimEtki .terim-etki-satir")).to_have_count(2)
    sayfa.locator(f"#terimEtki li[data-url='{urller[1]}'] input[type=checkbox]").uncheck()
    sayfa.get_by_role("button", name="Yerinde güncelle (ücretsiz)").click()
    ozet = sayfa.locator("#terimEtki .terim-yerinde-ozet")
    expect(ozet).to_contain_text("1 bölümde")
    ilk = sayfa.locator(f"#terimEtki li[data-url='{urller[0]}'] .terim-etki-sonuc")
    expect(ilk).to_contain_text("Gümüş Burç")
    # Önizleme yazmaz.
    bolum = _ceviri(sayfa, urller[0])
    assert "Gümüş Kule" in bolum
    sayfa.get_by_role("button", name="Onayla ve güncelle").click()
    expect(ilk).to_contain_text("YERİNDE GÜNCELLENDİ")
    bolum = _ceviri(sayfa, urller[0])
    assert "Gümüş Burç" in bolum and "Gümüş Kule" not in bolum
    ikinci = _ceviri(sayfa, urller[1])
    assert "Gümüş Kule" in ikinci  # seçilmeyen bölüme dokunulmadı
    ilk.get_by_role("button", name="Eski çeviriye dön").click()
    expect(ilk).to_contain_text("ESKİ ÇEVİRİYE DÖNÜLDÜ")
    bolum = _ceviri(sayfa, urller[0])
    assert "Gümüş Kule" in bolum


def test_guncel_karsiligi_tasiyan_bolum_varsayilan_secilmez(sayfa):
    """Etki listesi bölümün BUGÜNKÜ çevirisine bakar: güncel karşılığı taşıyan bölümü
    yeniden çevirmek boşa istek harcar (Faz A4)."""
    tohum.kitap(bolum_sayisi=2)
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    sayfa.locator("#terimEtkiBtn").click()
    satirlar = sayfa.locator("#terimEtki .terim-etki-satir")
    expect(satirlar).to_have_count(2)
    expect(satirlar.first.locator(".terim-etki-zaman")).to_contain_text("güncel karşılık kullanılmış")
    for kutucuk in satirlar.locator("input[type=checkbox]").all():
        expect(kutucuk).not_to_be_checked()


SOZLUK_GECIKTIR = r"""(() => {
  const asil = window.fetch.bind(window);
  window.__sozlukGet = 0;
  window.fetch = (url, opts = {}) => {
    const u = String(url);
    if ((opts.method || 'GET') === 'GET' && /\/api\/book\/[^/]+\/glossary(\?|$)/.test(u)) {
      window.__sozlukGet += 1;
      if (window.__sozlukGecikme) {
        return new Promise((r) => setTimeout(r, window.__sozlukGecikme)).then(() => asil(url, opts));
      }
    }
    return asil(url, opts);
  };
})()"""


def test_panel_sozlugu_bir_kez_ceker_sonra_beklemeden_acilir(sayfa):
    # Canlı vaka 2026-11-09: her açılış 676 KB'lık sözlüğü bekliyordu (~7 sn sessiz panel).
    sayfa.add_init_script(SOZLUK_GECIKTIR)
    _okuyucuya_gir(sayfa)
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"})
    secici = "#readerBody article.chapter p[data-idx='2']"
    _sec(sayfa, secici, "Gümüş Kule")
    sayfa.locator("#selGlossBtn").click()
    aday = sayfa.locator("#terimAdaylar .terim-aday-kayitli")
    expect(aday).to_have_text("Silver Tower → Gümüş Kule")
    # Seçimdeki ön yükleme ile panelin isteği aynı uçuşu paylaşır.
    assert sayfa.evaluate("window.__sozlukGet") == 1
    sayfa.keyboard.press("Escape")
    # Sunucu artık çok yavaş: bellekteki kopya yetmeli, panel beklememeli.
    sayfa.evaluate("window.__sozlukGecikme = 15000")
    _sec(sayfa, secici, "Gümüş Kule")
    sayfa.locator("#selGlossBtn").click()
    expect(aday).to_have_text("Silver Tower → Gümüş Kule", timeout=1500)


@pytest.mark.parametrize("yaziyor", [False, True])
def test_liste_yoldayken_yazilan_terim_kayitliysa_panel_kayda_gecer(sayfa, yaziyor):
    """Okur "Sözlükte yok" görüp yazdı, liste sonra geldi: kaydı görmeden üstüne yazmasın. Kaynağı hâlâ
    yazıyorsa ("Silver" › "Silver Crown") panel yarım ada geçmesin: sonu ad değiştirmeye dönerdi."""
    _okuyucuya_gir(sayfa)
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule", "Silver": "Gümüş"})
    bekleyen = []
    sayfa.route("**/api/book/gumus-kule/glossary", lambda r: r.continue_() if bekleyen else bekleyen.append(r))
    _sec(sayfa, "#readerBody article.chapter p[data-idx='2']", "Gümüş Kule")
    sayfa.locator("#selGlossBtn").click()
    kaynak, karsilik, durum = (sayfa.locator(s) for s in ("#terimKaynak", "#terimKarsilik", "#terimDurum"))
    if yaziyor:
        kaynak.press_sequentially("Silver")
    else:
        kaynak.fill("Silver Tower")
        karsilik.fill("Kule")
        expect(durum).to_contain_text("Sözlükte yok")
    with sayfa.expect_response("**/api/book/gumus-kule/glossary"):
        bekleyen[0].continue_()
    js_bekle(sayfa, "async () => (await import('/js/sozluk.js')).sozlukBellekte('gumus-kule')")
    if yaziyor:
        kaynak.press_sequentially(" Crown")
        karsilik.click()
        expect(durum).to_contain_text("Sözlükte yok")
    else:
        expect(karsilik).to_have_value("Gümüş Kule")
        expect(sayfa.locator("#terimSil")).to_be_visible()


def test_bekleyen_kayit_acilista_gider_reddedilen_okurken_bildirilir(sayfa):
    tohum.kitap()
    kuyruk = {"surum": 2, "sayac": 2, "islemler": [
        {"id": 1, "slug": SLUG, "source": "Shadow", "tur": "yaz", "target": "Gölge",
         "zaman": 1, "durum": "bekliyor", "deneme": 0},
        {"id": 2, "slug": SLUG, "source": "Queen", "tur": "yaz", "target": "Kraliçe",
         "zaman": 1, "durum": "hata", "deneme": 0, "hata": {"kod": 400, "mesaj": "bozuk"}},
    ]}
    sayfa.add_init_script(
        "if (!sessionStorage.getItem('tohumlandi')) {"
        f"  localStorage.setItem('novellink:glossQueue2', {json.dumps(json.dumps(kuyruk))});"
        "  sessionStorage.setItem('tohumlandi', '1'); }"
    )
    sayfa.goto(sayfa.taban + "/")
    js_bekle(sayfa, "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json())"
             ".terms.Shadow === 'Gölge'", timeout=10000)
    bildirim = sayfa.locator("#bildirim")
    expect(bildirim).to_contain_text("gönderilemeyen 1 kayıt")
    bildirim.get_by_role("button", name="GÖSTER").click()
    expect(sayfa.locator("#glossaryView")).to_be_visible()


def test_kayitli_terimde_oner_dugmesi_oneriyi_alana_yazar(sayfa):
    """2026-11-24: kayıtlı terimde "Öner"e basınca yanıt `panel.kayitli` diye atılıyor,
    durum "öneriliyor…"da takılı kalıyordu (kullanıcı: "10-20 saniye geçti hala ses yok")."""
    _okuyucuya_gir(sayfa)
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"})
    sayfa.route("**/glossary/suggest", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"source": "Silver Tower", "target": "Gümüş Kale", "is_character": False})))
    _sec(sayfa, "#readerBody article.chapter p[data-idx='2']", "Gümüş Kule")
    sayfa.locator("#selGlossBtn").click()
    sayfa.locator("#terimAdaylar .terim-aday-kayitli").click()
    expect(sayfa.locator("#terimKarsilik")).to_have_value("Gümüş Kule")
    sayfa.locator("#terimOner").click()
    expect(sayfa.locator("#terimKarsilik")).to_have_value("Gümüş Kale")
    expect(sayfa.locator("#terimDurum")).to_contain_text("Önerilen karşılık dolduruldu")
