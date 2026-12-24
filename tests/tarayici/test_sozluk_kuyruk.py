"""Sözlük kuyruğu v2 — kabul ölçütleri gerçek tarayıcıda.

Belge (2026-09-16) P0 bulguları:
* A gönderilirken B yazıldığında B kuyrukta kalır ve sunucuya ulaşır.
* Kaydedilmemiş değer hiçbir zaman kaydedilmiş gibi görünmez (depolama hatası,
  reddedilen istek).
"""
from __future__ import annotations

import json

import pytest
from playwright.sync_api import expect

import tohum
from yardimci import js_bekle

SLUG = "gumus-kule"
GECIKTIR = """(() => {
  const asil = window.fetch.bind(window);
  window.fetch = (url, opts = {}) =>
    (opts.method || 'GET') !== 'GET' && String(url).includes('/glossary')
      ? new Promise((r) => setTimeout(r, %d)).then(() => asil(url, opts))
      : asil(url, opts);
})()"""


def _sozluge_git(sayfa):
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#openGlossaryBtn").click()
    expect(sayfa.locator("#glossaryView")).to_be_visible()


def _sunucu_terimleri(sayfa):
    return sayfa.evaluate(
        "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms"
    )


def test_yaris_gonderim_surerken_yazilan_yeni_deger_sunucuya_ulasir(sayfa):
    sayfa.add_init_script(GECIKTIR % 1500)
    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Sen"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    alan = sayfa.locator("#terimKarsilik")
    expect(alan).to_have_value("Sen")
    alan.fill("Aziz")
    sayfa.locator("#terimKaydet").click()
    sayfa.wait_for_timeout(300)  # A uçuşta
    alan.fill("Ermiş")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Cihazda bekliyor")
    js_bekle(sayfa, "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms.Saint === 'Ermiş'",
        timeout=15000,
    )
    sayfa.wait_for_function("() => !document.querySelector('.gloss-row-pending')", timeout=15000)
    assert _sunucu_terimleri(sayfa)["Saint"] == "Ermiş"


def test_eklenen_terim_gonderimden_sonra_suzgecte_kaybolmaz(sayfa):
    sayfa.add_init_script(GECIKTIR % 800)
    tohum.kitap()
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossSource").fill("Mira")
    sayfa.locator("#glossAddBtn").click()
    js_bekle(sayfa, "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms.Mira === 'Mira'"
    )
    sayfa.wait_for_function("() => !document.querySelector('#glossList .gloss-row-pending')")
    sayfa.locator("#glossSearch").fill("x")
    sayfa.locator("#glossSearch").fill("")
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(2)


def test_depolama_yazilamazsa_uyari_gorunur_ve_kayit_yine_gider(sayfa):
    sayfa.add_init_script(
        """(() => {
          const asil = Storage.prototype.setItem;
          Storage.prototype.setItem = function (k, v) {
            if (String(k).startsWith('novellink:glossQueue')) {
              throw new DOMException('dolu', 'QuotaExceededError');
            }
            return asil.call(this, k, v);
          };
        })()"""
    )
    sayfa.add_init_script(GECIKTIR % 1200)
    tohum.kitap()
    _sozluge_git(sayfa)
    sayfa.locator("#glossSource").fill("Kaan")
    sayfa.locator("#glossAddBtn").click()
    expect(sayfa.locator("#glossPending")).to_contain_text("YAZILAMADI")
    expect(sayfa.locator("#glossList .gloss-durum").first).to_have_text("KAYDEDİLMEDİ")
    js_bekle(sayfa, "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms.Kaan === 'Kaan'"
    )


def test_reddedilen_istek_silinmez_sebebiyle_gorunur_vazgecilebilir(sayfa):
    tohum.kitap()
    _sozluge_git(sayfa)
    sayfa.route(
        "**/api/book/*/glossary",
        lambda route: route.fulfill(
            status=422, content_type="application/json",
            body=json.dumps({"detail": "geçersiz terim"}),
        ) if route.request.method == "POST" else route.continue_(),
    )
    sayfa.locator("#glossSource").fill("Bozuk")
    sayfa.locator("#glossAddBtn").click()
    satir = sayfa.locator("#glossPending .gloss-pending-hata")
    expect(satir).to_contain_text("Gönderilemedi")
    expect(satir).to_contain_text("geçersiz terim")
    expect(sayfa.locator("#glossList .gloss-row-hata")).to_have_count(1)
    satir.get_by_role("button", name="Vazgeç").click()
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(0)
    expect(sayfa.locator("#glossPending")).to_be_hidden()


def test_429_kaydi_bekletir_sonra_gonderir(sayfa):
    tohum.kitap()
    _sozluge_git(sayfa)
    durum = {"red": True}
    sayfa.route(
        "**/api/book/*/glossary",
        lambda route: route.fulfill(status=429, body="{}")
        if route.request.method == "POST" and durum["red"] else route.continue_(),
    )
    sayfa.locator("#glossSource").fill("Kaan")
    sayfa.locator("#glossAddBtn").click()
    expect(sayfa.locator("#glossPending")).to_contain_text("sunucu 429")
    expect(sayfa.locator("#glossList .gloss-durum").first).to_have_text("CİHAZDA BEKLİYOR")
    durum["red"] = False
    # Otomatik yeniden deneme (5 sn) beklenmeden bağlantı olayı da tetikler.
    sayfa.evaluate("window.dispatchEvent(new Event('online'))")
    js_bekle(sayfa, "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms.Kaan === 'Kaan'"
    )


def test_silme_geri_alinir_kosul_ve_koken_korunur(sayfa):
    # Spoiler süzgeci (Faz 1): terim 2. bölümde öğrenildi, okur da 2. bölümde olmalı; koşulun
    # kökeni bilinmezse süzülmüş görünümde gizlenir (elle yazılan koşul okuma konumunu köken alır).
    tohum.kitap(konum=2)
    from core import glossary

    glossary.merge_terms(SLUG, {"Great": "Ulu"}, "auto", 2, {"Great": "Ulu yaratık."})
    glossary.set_kosul(SLUG, "Great", "rütbe")
    glossary.alan_kokeni_yaz(SLUG, "Great", "kosul", 2)
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    expect(sayfa.locator("#terimKosul")).to_have_value("rütbe")
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, "async () => !('Great' in (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms)"
    )
    sayfa.locator("#bildirim .bildirim-eylem").click()
    js_bekle(sayfa, "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json()).kosullar.Great === 'rütbe'"
    )
    satir = {r["source"]: r for r in glossary.get_glossary_rows(SLUG)}["Great"]
    assert satir["origin"] == "auto" and satir["first_chapter"] == 2
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(1)


@pytest.mark.parametrize("gecici_hata", [False, True])
def test_silme_yaniti_beklenmeden_basilan_geri_al_sunucuya_ulasir(sayfa, gecici_hata):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    _sozluge_git(sayfa)
    ucusta = []
    sayfa.route("**/glossary?source=*", lambda istek: ucusta.append(istek), times=1)
    sayfa.locator("#glossList .gloss-row").first.click()
    with sayfa.expect_request("**/glossary?source=*"):
        sayfa.locator("#terimSil").click()
    sayfa.locator("#bildirim .bildirim-eylem").click()
    with sayfa.expect_response("**/glossary/geri-al*", timeout=15000):
        if gecici_hata:
            ucusta[0].fulfill(status=503, body="{}")  # kuyruk birkaç saniye sonra yeniden dener
        else:
            ucusta[0].continue_()
    assert _sunucu_terimleri(sayfa) == {"Saint": "Aziz"}


KUYRUK_BOS = "() => !(JSON.parse(localStorage.getItem('novellink:glossQueue2')) || { islemler: [] }).islemler.length"


def _baglanti_gelsin(sayfa):
    """Kopan istek bitmeden gelen `online` boşa gider, sonraki deneme 60 sn'ye kadar seyrekleşir: önce bitsin."""
    js_bekle(sayfa, "async () => (await import('/js/sozluk.js')).kuyruk.ucustakiKimlik() === null")
    sayfa.unroute("**/api/book/*/glossary**")
    sayfa.evaluate("window.dispatchEvent(new Event('online'))")


def _ekli_saint():
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"}, {"Saint": "rütbe"})
    glossary.alan_kokeni_yaz(SLUG, "Saint", "kosul", 1)  # kökeni bilinmeyen koşul okurdan gizlenir
    glossary.anlamlari_yaz(SLUG, "Saint", [{"target": "Ermiş", "kosul": "dinî metinde", "ilk_bolum": 1}])


def _sunucudaki_saint(ad="Saint"):
    from core import glossary

    kayit = glossary.kayit_bul(SLUG, ad)
    ekler = glossary.ekler(SLUG).get(ad, {}).get("anlamlar", [])
    return kayit and (kayit["target"], kayit["kosul"], [a["target"] for a in ekler])


def test_baglanti_yokken_geri_alinip_duzenlenen_terim_kosulunu_ve_ek_anlamini_korur(sayfa):
    _ekli_saint()
    _sozluge_git(sayfa)
    satir = sayfa.locator("#glossList .gloss-row")
    satir.click()
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucudaki_saint() is None
    sayfa.route("**/api/book/*/glossary**", lambda istek: istek.abort())
    sayfa.locator("#bildirim .bildirim-eylem").click()
    satir.click()
    expect(sayfa.locator("#terimKosul")).to_have_value("rütbe")
    sayfa.locator("#terimKarsilik").fill("Azize")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Cihazda bekliyor")
    _baglanti_gelsin(sayfa)
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi")
    assert _sunucudaki_saint() == ("Azize", "rütbe", ["Ermiş"])


@pytest.mark.parametrize("ulasti", [False, True])
def test_geri_al_basilip_uygulama_kapaninca_terim_kaybolmaz(sayfa, ulasti):
    """Silmenin yanıtı gelmeden GERİ AL'a basılıp uygulama kapatılıyor. Silme sunucuya ulaşmış da
    olabilir, ulaşmamış da; açılışta silme yinelenmez, terim ekleriyle durur."""
    _ekli_saint()
    _sozluge_git(sayfa)
    silmeler = []
    sayfa.on("request", lambda istek: istek.method == "DELETE" and silmeler.append(istek.url))
    sayfa.route("**/glossary?source=*", lambda istek: ulasti and istek.fetch(), times=1)  # yanıt dönmez
    satir = sayfa.locator("#glossList .gloss-row")
    satir.click()
    with sayfa.expect_request("**/glossary?source=*"):
        sayfa.locator("#terimSil").click()
    if ulasti:
        js_bekle(sayfa, "async () => !('Saint' in (await (await fetch('/api/book/gumus-kule/glossary')).json()).terms)")
    sayfa.locator("#bildirim .bildirim-eylem").click()
    expect(satir).to_have_count(1)
    with sayfa.expect_request("**/glossary/geri-al*") as geri:
        sayfa.reload()
    assert f"istek={geri.value.post_data_json['istek']}" in silmeler[0]
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucudaki_saint() == ("Aziz", "rütbe", ["Ermiş"])
    assert len(silmeler) == 1


@pytest.mark.parametrize("yinelendi", [False, True])
def test_yaniti_kaybolan_silme_geri_al_ile_doner(sayfa, yinelendi):
    """Silme sunucuya ulaştı ama yanıtı bağlantı hatası oldu: telefon silinmedi sanıyor. İşlemden
    vazgeçmek yetmez, terim sunucuda silinmiş kalırdı. Yinelenen silme de aynı kaydı döndürür."""
    _ekli_saint()
    _sozluge_git(sayfa)
    sayfa.route("**/glossary?source=*", lambda istek: (istek.fetch(), istek.abort()), times=1)
    sayfa.locator("#glossList .gloss-row").click()
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, "() => JSON.parse(localStorage.getItem('novellink:glossQueue2')).islemler[0]?.deneme === 1")
    assert _sunucudaki_saint() is None
    if yinelendi:
        sayfa.evaluate("window.dispatchEvent(new Event('online'))")
        js_bekle(sayfa, KUYRUK_BOS)
    sayfa.locator("#bildirim .bildirim-eylem").click()
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucudaki_saint() == ("Aziz", "rütbe", ["Ermiş"])
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(1)


def test_geri_al_beklerken_cevrimdisi_acilan_panel_ek_anlami_gosterir(sayfa):
    """Silme tamamlandı, bağlantı koptu, GERİ AL'a basılıp uygulama yeniden açıldı: ek anlam yalnız
    kuyrukta. Panel onu göstermezse okurun yeni eklediği anlam eskisini silerdi."""
    _ekli_saint()
    _sozluge_git(sayfa)
    satir = sayfa.locator("#glossList .gloss-row")
    satir.click()
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, KUYRUK_BOS)
    sayfa.route("**/api/book/*/glossary**", lambda istek: istek.abort())
    sayfa.locator("#bildirim .bildirim-eylem").click()
    expect(satir).to_have_count(1)
    _sozluge_git(sayfa)
    satir.click()
    ekler = sayfa.locator("#terimAnlamlar .terim-anlam")
    expect(ekler).to_have_count(1)
    sayfa.locator("#terimAnlamEkle").click()
    ekler.last.locator(".terim-anlam-kosul").fill("gölge olarak")
    ekler.last.locator(".terim-anlam-hedef").fill("Gölge")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Cihazda bekliyor")
    _baglanti_gelsin(sayfa)
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucudaki_saint() == ("Aziz", "rütbe", ["Ermiş", "Gölge"])


def test_geri_alip_duzenlemek_oteki_cihazin_duzeltmesini_uyarisiz_ezmez(sayfa):
    """Telefonun listesi eski, bağlantısı yok: silme hiç ulaşmadı. GERİ AL'ın yanıtındaki kayıt öteki
    cihazındır; okur onu görmedi, düzenlemesi çakışma uyarısıyla durmalı."""
    from core import glossary

    _ekli_saint()
    _sozluge_git(sayfa)
    glossary.terimi_yaz(SLUG, "Saint", "Evliya")  # öteki cihaz
    sayfa.route("**/api/book/*/glossary**", lambda istek: istek.abort())
    satir = sayfa.locator("#glossList .gloss-row")
    satir.click()
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, "() => JSON.parse(localStorage.getItem('novellink:glossQueue2')).islemler[0]?.deneme === 1")
    sayfa.locator("#bildirim .bildirim-eylem").click()
    satir.click()
    sayfa.locator("#terimKarsilik").fill("Azize")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Cihazda bekliyor")
    _baglanti_gelsin(sayfa)
    expect(sayfa.locator("#glossPending")).to_contain_text("Başka bir cihazda değişti")
    assert _sunucudaki_saint() == ("Evliya", "rütbe", ["Ermiş"])


@pytest.mark.parametrize("silme_ulasti", [True, False])
@pytest.mark.parametrize("oteki_cihaz", [True, False])
def test_geri_al_yaniti_panel_acikken_gelirse_yalniz_gorulmeyen_kayit_cakisir(sayfa, silme_ulasti, oteki_cihaz):
    """Kaydet, GERİ AL'ın yanıtından SONRA basılıyor. Yanıt listeyi tazeledi, panel okurun açtığı hâli
    gösteriyor: öteki cihazın kaydı uyarısız ezilmemeli, okur kendi geri aldığı kayıtla çakışmamalı."""
    from core import glossary

    _ekli_saint()
    glossary.terimi_yaz(SLUG, "Mira", "Mira")
    _sozluge_git(sayfa)
    satir = sayfa.locator("#glossList .gloss-row", has_text="Saint")
    satir.click()
    if silme_ulasti:
        sayfa.locator("#terimSil").click()
        js_bekle(sayfa, KUYRUK_BOS)
        sayfa.evaluate("async (slug) => { await (await import('/js/sozluk.js')).fetchGlossary(slug, { taze: true }); }", SLUG)
    sayfa.route("**/api/book/*/glossary**", lambda istek: istek.abort())
    if not silme_ulasti:
        sayfa.locator("#terimSil").click()
        js_bekle(sayfa, "() => JSON.parse(localStorage.getItem('novellink:glossQueue2')).islemler[0]?.deneme === 1")
    if oteki_cihaz:
        glossary.terimi_yaz(SLUG, "Saint", "Evliya")
    sayfa.locator("#bildirim .bildirim-eylem").click()
    satir.click()
    sayfa.locator("#terimKarsilik").fill("Azize")
    if not oteki_cihaz:  # ötekinde de değişse çakışmayı liste karşılaştırması bulur, sürüm tabanı sınanmazdı
        sayfa.locator("#terimAnlamlar .terim-anlam-hedef").fill("Ermişe")
    _baglanti_gelsin(sayfa)
    js_bekle(sayfa, KUYRUK_BOS)
    sayfa.locator("#terimKaydet").click()
    if oteki_cihaz:
        expect(sayfa.locator("#glossPending")).to_contain_text("Başka bir cihazda değişti")
        assert _sunucudaki_saint()[0] == "Evliya"
    else:
        js_bekle(sayfa, KUYRUK_BOS)
        assert _sunucudaki_saint() == ("Azize", "rütbe", ["Ermişe"])


def test_art_arda_kosul_ve_ek_anlam_kaydi_kendisiyle_cakismaz(sayfa):
    """Panel kapanmadan art arda Kaydet: her kayıt bir öncekinin yazdığını taban alır."""
    _ekli_saint()
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").click()
    for kosul, ek in [("rütbe", "Ermiş"), ("unvan", "Ermişe"), ("rütbe", "Evliya")]:
        sayfa.locator("#terimKarsilik").fill("Azize")
        sayfa.locator("#terimKosul").fill(kosul)
        sayfa.locator("#terimAnlamlar .terim-anlam-hedef").fill(ek)
        sayfa.locator("#terimKaydet").click()
        expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi")
        assert _sunucudaki_saint() == ("Azize", kosul, [ek])


@pytest.mark.parametrize("onceki_kayit", ["bekliyor", "yeniden_acildi", "reddedildi"])
def test_gitmemis_kaydin_ardindan_ad_degisince_yazilanlar_yeni_ada_gecer(sayfa, onceki_kayit):
    """Eski adla kuyrukta kalan düzenleme yeni ada ulaşmaz: formdakinin tamamı yeni adla gitmeli."""
    from core import glossary

    _ekli_saint()
    _sozluge_git(sayfa)
    satir = sayfa.locator("#glossList .gloss-row")
    satir.click()
    if onceki_kayit == "reddedildi":
        glossary.terimi_yaz(SLUG, "Saint", "PC", kosul="PC koşulu")
    else:
        sayfa.route("**/api/book/*/glossary",
                    lambda istek: istek.abort() if istek.request.method == "POST" else istek.continue_())
    sayfa.locator("#terimKarsilik").fill("Azize")
    sayfa.locator("#terimKosul").fill("unvan")
    sayfa.locator("#terimAnlamlar .terim-anlam-hedef").fill("Evliya")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text(
        "Gönderilemedi" if onceki_kayit == "reddedildi" else "Cihazda bekliyor")
    if onceki_kayit != "bekliyor":
        _sozluge_git(sayfa)
        satir.click()
        expect(sayfa.locator("#terimKosul")).to_have_value("unvan")
    js_bekle(sayfa, "async () => (await import('/js/sozluk.js')).kuyruk.ucustakiKimlik() === null")
    sayfa.unroute("**/api/book/*/glossary")
    sayfa.locator("#terimKaynak").fill("Saints")
    sayfa.locator("#terimKaynak").press("Tab")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi")
    assert _sunucudaki_saint("Saints") == ("Azize", "unvan", ["Evliya"])


def _yaniti_kaybolan_silmeyi_geri_al(sayfa):
    """Silme sunucuya ulaştı, yanıtı kayboldu; GERİ AL kuyrukta bekliyor."""
    def yaniti_kaybet(istek):
        if istek.request.method == "GET":
            return istek.continue_()
        if istek.request.method == "DELETE":
            istek.fetch()
        istek.abort()

    _ekli_saint()
    _sozluge_git(sayfa)
    sayfa.route("**/api/book/*/glossary**", yaniti_kaybet)
    sayfa.locator("#glossList .gloss-row").click()
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, "() => JSON.parse(localStorage.getItem('novellink:glossQueue2')).islemler[0]?.deneme === 1")
    sayfa.locator("#bildirim .bildirim-eylem").click()


@pytest.mark.parametrize("anlam_eklenir", [False, True])
def test_geri_al_yaniti_panel_sozlukte_yok_derken_gelirse_kosul_ve_ek_anlam_kalir(sayfa, anlam_eklenir):
    """GERİ AL beklerken uygulama yeniden açıldı: sunucunun listesinde terim yok, panel onu yeni sanıyor.
    Okur ek anlam eklediyse göremediği ek anlam sorulmadan silinmez."""
    _yaniti_kaybolan_silmeyi_geri_al(sayfa)
    _sozluge_git(sayfa)
    expect(sayfa.locator("#glossList")).to_contain_text("Henüz terim yok")
    sayfa.evaluate("async (slug) => (await import('/js/terim-paneli.js')).terimPaneliAc({ slug, source: 'Saint' })", SLUG)
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sözlükte yok")
    sayfa.locator("#terimKarsilik").fill("Azize")
    _baglanti_gelsin(sayfa)
    js_bekle(sayfa, KUYRUK_BOS)
    assert _sunucudaki_saint() == ("Aziz", "rütbe", ["Ermiş"])
    if anlam_eklenir:
        sayfa.locator("#terimAnlamEkle").click()
        sayfa.locator("#terimAnlamlar .terim-anlam-kosul").fill("gölge olarak")
        sayfa.locator("#terimAnlamlar .terim-anlam-hedef").fill("Gölge")
    sayfa.locator("#terimKaydet").click()
    if anlam_eklenir:
        expect(sayfa.locator("#glossPending")).to_contain_text("Ermiş")
        assert _sunucudaki_saint() == ("Aziz", "rütbe", ["Ermiş"])
    else:
        expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi")
        assert _sunucudaki_saint() == ("Azize", "rütbe", ["Ermiş"])


def _gelen(sayfa, istekler):
    for _ in range(100):
        if istekler:
            return istekler[0]
        sayfa.wait_for_timeout(50)
    raise AssertionError("istek gelmedi")


@pytest.mark.parametrize("anlam_eklenir", [False, True])
def test_silmenin_yaniti_panel_acikken_gelirse_gorulmeyen_ek_anlam_silinmez(sayfa, anlam_eklenir):
    """Silmenin yanıtı yoldayken GERİ AL'a basıldı, panel terimi sözlükte bulamadı. Yanıt sonra gelince
    kuyruk ek anlamı öğrenir ama okur onu görmedi: Kaydet sormadan silmemeli."""
    _ekli_saint()
    _sozluge_git(sayfa)
    silmeler, geriler = [], []
    sayfa.route("**/glossary?source=*", lambda istek: silmeler.append((istek, istek.fetch())))
    sayfa.route("**/glossary/geri-al*", lambda istek: geriler.append(istek))
    sayfa.locator("#glossList .gloss-row").click()
    sayfa.locator("#terimSil").click()
    silme, yanit = _gelen(sayfa, silmeler)
    sayfa.locator("#bildirim .bildirim-eylem").click()
    sayfa.evaluate("""async (slug) => {
        await (await import('/js/sozluk.js')).fetchGlossary(slug, { taze: true });
        await (await import('/js/terim-paneli.js')).terimPaneliAc({ slug, source: 'Saint' }); }""", SLUG)
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sözlükte yok")
    sayfa.locator("#terimKarsilik").fill("Azize")
    if anlam_eklenir:
        sayfa.locator("#terimAnlamEkle").click()
        sayfa.locator("#terimAnlamlar .terim-anlam-kosul").fill("gölge olarak")
        sayfa.locator("#terimAnlamlar .terim-anlam-hedef").fill("Gölge")
    silme.fulfill(response=yanit)
    geri = _gelen(sayfa, geriler)
    sayfa.locator("#terimKaydet").click()
    geri.continue_()
    if anlam_eklenir:
        expect(sayfa.locator("#glossPending")).to_contain_text("Ermiş")
        assert _sunucudaki_saint() == ("Aziz", "rütbe", ["Ermiş"])
    else:
        expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi")
        assert _sunucudaki_saint() == ("Azize", "rütbe", ["Ermiş"])


def test_geri_al_beklerken_eklenen_anlam_okurun_gormedigi_anlami_silmez(sayfa):
    """GERİ AL beklerken uygulama yeniden açıldı. Sunucunun listesinde terim yok, panel ek anlamı
    gösteremiyor: okurun eklediği anlam onu sessizce silmemeli."""
    _yaniti_kaybolan_silmeyi_geri_al(sayfa)
    satir = sayfa.locator("#glossList .gloss-row")
    satir.click()
    sayfa.locator("#terimKarsilik").fill("Azize")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Cihazda bekliyor")
    _sozluge_git(sayfa)
    satir.click()
    ekler = sayfa.locator("#terimAnlamlar .terim-anlam")
    expect(ekler).to_have_count(0)
    sayfa.locator("#terimAnlamEkle").click()
    ekler.last.locator(".terim-anlam-kosul").fill("gölge olarak")
    ekler.last.locator(".terim-anlam-hedef").fill("Gölge")
    sayfa.locator("#terimKaydet").click()
    _baglanti_gelsin(sayfa)
    expect(sayfa.locator("#glossPending")).to_contain_text("Ermiş")
    assert _sunucudaki_saint() == ("Aziz", "rütbe", ["Ermiş"])


def test_sozlukten_cikmis_terimin_kunyeden_silinip_geri_alinmasi_onu_kural_yapmaz(sayfa):
    """Terim, künye açıkken öteki cihazda siliniyor: oradaki × silecek bir şey bulmaz."""
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Silver Tower": "YANLIŞ"})
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#chapterList .chapter-row").last.click()
    kart = sayfa.locator("#readerBody .kunye").first
    kart.locator("summary").click()
    sil = kart.locator("li", has_text="Silver Tower").locator(".gloss-del")
    expect(sil).to_be_enabled()
    glossary.delete_term(SLUG, "Silver Tower")
    sil.click()
    js_bekle(sayfa, KUYRUK_BOS)
    sayfa.locator("#bildirim .bildirim-eylem").click()
    expect(sayfa.locator("#bildirim")).to_contain_text("geri alınamadı")
    assert _sunucu_terimleri(sayfa) == {}
