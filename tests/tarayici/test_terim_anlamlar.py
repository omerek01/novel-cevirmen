"""TERİM paneli ANLAMLAR bölümü: her satır "ne zaman → karşılık", tek Kaydet hepsini yazar.

Kullanıcı talebi (2026-12-20): koşul ve ek anlam ayrı yerlerdeydi, iki ayrı Kaydet vardı ve
hangisinin neyi yazdığı anlaşılmıyordu. 1. satır kaydın karşılığı + koşulu, sonrakiler ek anlam.
"""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

import tohum
from yardimci import js_bekle

SLUG = "gumus-kule"
SOZLUK = "async () => (await (await fetch('/api/book/gumus-kule/glossary')).json())"


def _sozlukte(ifade):
    """`v` sunucudaki sözlük yanıtıyken doğru olması beklenen JS ifadesi."""
    return (
        "async () => { const v = await (await fetch('/api/book/gumus-kule/glossary')).json();"
        f" return ({ifade}); }}"
    )


def _sozluge_git(sayfa):
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#openGlossaryBtn").click()
    expect(sayfa.locator("#glossaryView")).to_be_visible()


def _ac(sayfa, kaynak):
    sayfa.locator("#glossList .gloss-row", has_text=kaynak).first.click()
    expect(sayfa.locator("#terimPaneli")).to_be_visible()
    expect(sayfa.locator("#terimKaynak")).to_have_value(kaynak)


def _ek_satir(sayfa, ne_zaman, karsilik):
    sayfa.locator("#terimAnlamEkle").click()
    satir = sayfa.locator("#terimAnlamlar .terim-anlam").last
    satir.locator(".terim-anlam-kosul").fill(ne_zaman)
    satir.locator(".terim-anlam-hedef").fill(karsilik)
    return satir


def test_tek_kaydet_karsilik_kosul_ve_ek_anlami_yazar(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Queen": "Queen"})
    _sozluge_git(sayfa)
    _ac(sayfa, "Queen")
    expect(sayfa.locator("#terimAnlamlarBolumu")).to_contain_text("ANLAMLAR")
    expect(sayfa.locator("#terimAnlamNotu")).to_be_hidden()
    _ek_satir(sayfa, "unvan ya da hükümdar olarak", "Kraliçe")
    # Koşulsuz kayıtta ana karşılık öteki her yerde geçerlidir: "bağlama göre" notu yanlış olurdu.
    expect(sayfa.locator("#terimAnlamNotu")).to_be_hidden()
    sayfa.locator("#terimKosul").fill("Sunny'nin ablası olarak")
    expect(sayfa.locator("#terimAnlamNotu")).to_be_visible()
    sayfa.locator("#terimKaydet").click()
    # Koşul beklenir: bölüm kökeni ayrı işlemde yazılıyor, arada koşul okurdan gizli kalıyor.
    js_bekle(sayfa, _sozlukte("v.ekler?.Queen?.anlamlar?.length === 1 && v.kosullar.Queen"))
    veri = js_bekle(sayfa, SOZLUK)
    assert veri["kosullar"]["Queen"] == "Sunny'nin ablası olarak"
    assert [(a["target"], a["kosul"]) for a in veri["ekler"]["Queen"]["anlamlar"]] == [
        ("Kraliçe", "unvan ya da hükümdar olarak")]
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi")
    expect(sayfa.locator("#terimAnlamNotu")).to_be_visible()


def test_eksik_ne_zaman_hicbir_sey_kaydetmez(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Queen": "Queen"})
    _sozluge_git(sayfa)
    _ac(sayfa, "Queen")
    satir = _ek_satir(sayfa, "", "Kraliçe")
    sayfa.locator("#terimKosul").fill("Sunny'nin ablası olarak")
    sayfa.locator("#terimKaydet").click()
    expect(satir.locator(".terim-anlam-kosul")).to_have_class("terim-anlam-kosul alan-hatali")
    expect(sayfa.locator("#terimDurum")).to_contain_text("Kaydedilmedi")
    sayfa.wait_for_timeout(600)
    veri = js_bekle(sayfa, SOZLUK)
    assert not (veri.get("kosullar") or {}).get("Queen")
    assert not (veri.get("ekler", {}).get("Queen") or {}).get("anlamlar")


def test_yeni_terimde_ek_satir_kayit_olusunca_gider(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Kaan": "Kaan"})
    _sozluge_git(sayfa)
    _ac(sayfa, "Kaan")
    # "Ayrı kayıt": panel kayıtsız "Great" için YENİ terim olarak açılır.
    sayfa.locator("#terimGelismis > summary").click()
    sayfa.locator("#terimYazimYeni").fill("Great")
    sayfa.locator("#terimYazimAyri").click()
    expect(sayfa.locator("#terimKaynak")).to_have_value("Great")
    sayfa.locator("#terimKarsilik").fill("Habis")
    sayfa.locator("#terimKosul").fill("rütbe olarak")
    _ek_satir(sayfa, "aile adı olarak", "Büyük")
    sayfa.locator("#terimKaydet").click()
    sayfa.locator("#terimKapat").click()  # panel HEMEN kapanır; ek satır yine gitmeli
    expect(sayfa.locator("#terimPaneli")).to_be_hidden()
    js_bekle(sayfa, _sozlukte("v.ekler?.Great?.anlamlar?.[0]?.target === 'Büyük'"))
    veri = js_bekle(sayfa, SOZLUK)
    assert veri["terms"]["Great"] == "Habis"
    assert veri["ekler"]["Great"]["anlamlar"][0]["kosul"] == "aile adı olarak"


def test_ad_alanlari_kayitta_korunur(sayfa):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    satir = glossary.kayit_bul(SLUG, "Saint")
    glossary.anlamlari_yaz(SLUG, "Saint", [
        {"target": "Saint", "kosul": "gölgenin adı olarak", "ad_mi": True, "etiket": "gölge",
         "ilk_bolum": 1}], satir["surum"])
    _sozluge_git(sayfa)
    _ac(sayfa, "Saint")
    ek = sayfa.locator("#terimAnlamlar .terim-anlam").first
    expect(ek.locator(".terim-anlam-hedef")).to_have_value("Saint")
    ek.locator(".terim-anlam-hedef").fill("Azize")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, _sozlukte("v.ekler?.Saint?.anlamlar?.[0]?.target === 'Azize'"))
    a = js_bekle(sayfa, SOZLUK)["ekler"]["Saint"]["anlamlar"][0]
    assert (a["ad_mi"], a["etiket"], a["ilk_bolum"]) == (True, "gölge", 1)


def test_silip_geri_alinan_terimin_ek_anlami_duzenlenip_kaydedilir(sayfa):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz"})
    glossary.anlamlari_yaz(SLUG, "Saint", [
        {"target": "Saint", "kosul": "gölgenin adı olarak", "ilk_bolum": 1}])
    _sozluge_git(sayfa)
    _ac(sayfa, "Saint")
    sayfa.locator("#terimSil").click()
    js_bekle(sayfa, _sozlukte("!('Saint' in v.terms)"))
    sayfa.locator("#bildirim .bildirim-eylem").click()
    js_bekle(sayfa, _sozlukte("'Saint' in v.terms"))
    _ac(sayfa, "Saint")
    sayfa.locator("#terimAnlamlar .terim-anlam-hedef").first.fill("Azize")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi")
    assert [a["target"] for a in glossary.ekler(SLUG)["Saint"]["anlamlar"]] == ["Azize"]


# ---------- öneri hâli ve "Kitaba bak" (uçlar sahte, model çağrılmaz) ----------

import json  # noqa: E402

IKI_ANLAM = {
    "satirlar": [
        {"ne_zaman": "kulenin adı olarak", "karsilik": "Gümüş Kule", "kayitli": True, "ornek": None},
        {"ne_zaman": "tabeladaki İngilizce yazı olarak", "karsilik": "Silver Tower", "kayitli": False,
         "ornek": {"bolum": 2, "bicim": "yalın", "metin": "The sign said Silver Tower."}},
    ],
    "gundelik": [], "tek_anlam": False, "ornek_sayisi": 2, "son_bolum": 2,
}
TEK_ANLAM = {"satirlar": [{"ne_zaman": "her yerde", "karsilik": "Gümüş Kule", "kayitli": True,
                           "ornek": None}], "gundelik": [], "tek_anlam": True}


def _json(route, veri):
    route.fulfill(status=200, content_type="application/json", body=json.dumps(veri))


def _oneriyi_sahtele(sayfa, yanit, istekler=None):
    sayfa.route("**/glossary/suggest", lambda r: _json(r, {"target": "Gümüş Kule"}))

    def anlam(route):
        if istekler is not None:
            istekler.append(route.request.post_data_json)
        _json(route, yanit() if callable(yanit) else yanit)

    sayfa.route("**/glossary/anlam-onerisi", anlam)


def _secimle_yeni_terim(sayfa):
    tohum.kitap(bolum_sayisi=2)
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#chapterList .chapter-row").last.click()
    p = sayfa.locator("#readerBody article.chapter p[data-idx='2']").first
    expect(p).to_be_visible()
    sayfa.evaluate(
        """() => {
          const n = document.querySelector("#readerBody article.chapter p[data-idx='2']").firstChild;
          const i = n.textContent.indexOf("Gümüş Kule");
          const r = document.createRange();
          r.setStart(n, i); r.setEnd(n, i + "Gümüş Kule".length);
          const s = getSelection(); s.removeAllRanges(); s.addRange(r);
        }"""
    )
    sayfa.locator("#selGlossBtn").click()
    expect(sayfa.locator("#terimPaneli")).to_be_visible()


def test_yeni_terimde_oneri_satirlari_doldurur(sayfa):
    _oneriyi_sahtele(sayfa, IKI_ANLAM)
    _secimle_yeni_terim(sayfa)
    sayfa.locator("#terimAdaylar .terim-aday", has_text="Silver Tower").click()
    satir = sayfa.locator("#terimAnlamlar .terim-anlam.oneri")
    expect(satir).to_have_count(1)
    expect(satir.locator(".terim-anlam-hedef")).to_have_value("Silver Tower")
    expect(satir.locator(".terim-anlam-kosul")).to_have_value("tabeladaki İngilizce yazı olarak")
    expect(sayfa.locator("#terimKosul")).to_have_value("kulenin adı olarak")
    expect(sayfa.locator("#terimOneriSerit")).to_be_visible()
    expect(sayfa.locator("#terimOneriSerit")).to_contain_text(
        "Bu sözcük kitapta iki anlamda geçiyor. Öneriye bak, düzelt, Kaydet'e bas.")


def test_ek_anlamli_terimden_yeni_terime_gecince_yazilan_kaybolmaz(sayfa):
    """Yeni terim, bir önce bakılan kaydın koşulunu ve ek anlamlarını taban almaz."""
    from core import glossary

    _oneriyi_sahtele(sayfa, TEK_ANLAM)
    _secimle_yeni_terim(sayfa)
    sayfa.keyboard.press("Escape")
    tohum.sozluk(SLUG, {"bell": "çan"}, {"bell": "kulede"})
    glossary.alan_kokeni_yaz(SLUG, "bell", "kosul", 1)
    glossary.anlamlari_yaz(SLUG, "bell", [{"target": "zil", "kosul": "kapıda", "ilk_bolum": 1}])
    sayfa.reload()
    sayfa.evaluate("async (secim) => (await import('/js/terim-paneli.js')).terimPaneliAc({ slug: 'gumus-kule', secim })",
                   {"terim": "Gümüş Kule", "enParagraf": tohum.EN[2], "kaynaktan": False})
    adaylar = sayfa.locator("#terimAdaylar .terim-aday")
    adaylar.filter(has_text="bell").click()
    expect(sayfa.locator("#terimAnlamlar .terim-anlam-hedef")).to_have_value("zil")
    expect(sayfa.locator("#terimKosul")).to_have_value("kulede")
    adaylar.filter(has_text="Silver Tower").click()
    expect(sayfa.locator("#terimAnlamlar .terim-anlam")).to_have_count(0)
    expect(sayfa.locator("#terimKarsilik")).to_have_value("Gümüş Kule")
    sayfa.locator("#terimKosul").fill("kulede")
    _ek_satir(sayfa, "kapıda", "zil")  # hepsi önceki kaydınkiyle aynı: "değişmedi" sayılmamalı
    sayfa.locator("#terimAnlamlar .terim-anlam-gelismis summary").click()
    sayfa.locator("#terimAnlamlar .terim-anlam-ilk").fill("1")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi")
    assert glossary.kayit_bul(SLUG, "Silver Tower")["kosul"] == "kulede"
    assert [a["target"] for a in glossary.ekler(SLUG)["Silver Tower"]["anlamlar"]] == ["zil"]


def test_tek_anlamli_oneriyi_birakir(sayfa):
    _oneriyi_sahtele(sayfa, IKI_ANLAM)
    _secimle_yeni_terim(sayfa)
    sayfa.locator("#terimAdaylar .terim-aday", has_text="Silver Tower").click()
    expect(sayfa.locator("#terimAnlamlar .terim-anlam")).to_have_count(1)
    sayfa.locator("#terimTekAnlam").click()
    expect(sayfa.locator("#terimAnlamlar .terim-anlam")).to_have_count(0)
    expect(sayfa.locator("#terimOneriSerit")).to_be_hidden()
    expect(sayfa.locator("#terimKosul")).to_have_value("")


def test_okur_karsiligi_kendi_yazdiysa_oneri_karsiligi_ezmez(sayfa):
    istekler = []
    bekleyen = []
    sayfa.route("**/glossary/suggest", lambda r: bekleyen.append(r))

    def anlam(route):
        istekler.append(route.request.post_data_json)
        _json(route, TEK_ANLAM)

    sayfa.route("**/glossary/anlam-onerisi", anlam)
    _secimle_yeni_terim(sayfa)
    sayfa.locator("#terimAdaylar .terim-aday", has_text="Silver Tower").click()
    sayfa.wait_for_function("() => document.querySelector('#terimDurum').textContent.includes('öneriliyor')")
    sayfa.locator("#terimKarsilik").fill("Gümüş Burç")
    assert bekleyen, "öneri isteği gitmedi"
    _json(bekleyen[0], {"target": "Gümüş Kule"})
    sayfa.wait_for_function("() => document.querySelector('#terimDurum').textContent.includes('dolduruldu')")
    expect(sayfa.locator("#terimKarsilik")).to_have_value("Gümüş Burç")
    for _ in range(50):
        if istekler:
            break
        sayfa.wait_for_timeout(100)
    assert istekler and istekler[0]["target"] == "Gümüş Burç"
    assert "Silver Tower" in istekler[0]["paragraf"]


def test_kitaba_bak_yeni_anlam_karti_ekle_ve_gerek_yok(sayfa):
    yanit = {"v": IKI_ANLAM}
    _oneriyi_sahtele(sayfa, lambda: yanit["v"])
    tohum.kitap()
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"})
    _sozluge_git(sayfa)
    _ac(sayfa, "Silver Tower")
    kart = sayfa.locator("#terimYeniAnlamKarti")
    sayfa.locator("#terimKitabaBak").click()
    expect(kart).to_be_visible()
    expect(kart).to_contain_text("Silver Tower")
    expect(kart).to_contain_text("BÖLÜM 2")
    kart.get_by_role("button", name="Ekle").click()
    expect(kart).to_be_hidden()
    expect(sayfa.locator("#terimAnlamlar .terim-anlam .terim-anlam-hedef")).to_have_value("Silver Tower")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, _sozlukte("v.ekler?.['Silver Tower']?.anlamlar?.[0]?.target === 'Silver Tower'"))

    # Panelde zaten olan karşılık ikinci kez önerilmez; başka bir anlam kart olur.
    yanit["v"] = {**IKI_ANLAM, "satirlar": [IKI_ANLAM["satirlar"][0], IKI_ANLAM["satirlar"][1],
                  {"ne_zaman": "şiirde mecaz olarak", "karsilik": "Gümüş Burç", "kayitli": False,
                   "ornek": None}]}
    sayfa.locator("#terimKitabaBak").click()
    expect(kart).to_be_visible()
    expect(kart).to_contain_text("Gümüş Burç")
    expect(kart.get_by_role("button", name="Ekle")).to_have_count(1)
    kart.get_by_role("button", name="Gerek yok").click()
    expect(kart).to_be_hidden()

    yanit["v"] = TEK_ANLAM
    sayfa.locator("#terimKitabaBak").click()
    expect(sayfa.locator("#terimDurum")).to_have_text("Kitapta yeni bir anlam bulunmadı.")
    expect(kart).to_be_hidden()


@pytest.mark.parametrize("panelden", [False, True])
def test_baska_cihazin_ek_anlami_ezilmez(sayfa, panelden):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Queen": "Queen"})
    _sozluge_git(sayfa)
    _ac(sayfa, "Queen")
    # Panel açıkken başka cihaz ek anlam ekledi (sürüm arttı).
    k = glossary.kayit_bul(SLUG, "Queen")
    glossary.anlamlari_yaz(SLUG, "Queen", [{"target": "Kraliçe", "kosul": "hükümdar olarak", "ad_mi": False,
                                            "etiket": None, "ilk_bolum": 1}], k["surum"])
    _ek_satir(sayfa, "arı kraliçesi olarak", "Ana Arı")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Gönderilemedi")
    veri = js_bekle(sayfa, SOZLUK)
    assert [a["target"] for a in veri["ekler"]["Queen"]["anlamlar"]] == ["Kraliçe"]
    # Çakışma satırı iki listeyi de söyler; okur görerek kendi listesini yazabilir.
    sayfa.keyboard.press("Escape")
    satir = sayfa.locator(".gloss-pending-hata")
    expect(satir).to_contain_text("Ana Arı (arı kraliçesi olarak)")
    expect(satir).to_contain_text("Kraliçe (hükümdar olarak)")
    if panelden:  # panel reddedilen listeyi gösterir, tabanı sunucudaki listedir
        _sozluge_git(sayfa)
        _ac(sayfa, "Queen")
        expect(sayfa.locator("#terimAnlamlar .terim-anlam-hedef")).to_have_value("Ana Arı")
        sayfa.locator("#terimKaydet").click()
    else:
        satir.get_by_role("button", name="Benimkini yaz").click()
    js_bekle(sayfa, _sozlukte("v.ekler.Queen.anlamlar.length === 1 && v.ekler.Queen.anlamlar[0].target === 'Ana Arı'"))


def test_cok_satirli_kosul_dokunulmadan_kaydedilince_degismez(sayfa):
    tohum.kitap()
    from core import glossary

    tohum.sozluk(SLUG, {"Saint": "Aziz"}, {"Saint": "unvan olarak\ngündelik anlamda çevrilir"})
    glossary.alan_kokeni_yaz(SLUG, "Saint", "kosul", 1)  # spoiler süzgeci kökensiz koşulu gizler
    _sozluge_git(sayfa)
    _ac(sayfa, "Saint")
    sayfa.locator("#terimKarsilik").fill("Ermiş")
    sayfa.locator("#terimKaydet").click()
    veri = js_bekle(sayfa, _sozlukte("v.terms.Saint === 'Ermiş' && v"))
    assert veri["kosullar"]["Saint"] == "unvan olarak\ngündelik anlamda çevrilir"


def _kosullu(sayfa, koken_var=True):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"}, {"Silver Tower": "yapı olarak Gümüş Kule, han adıysa Gümüş Han"})
    if koken_var:
        glossary.alan_kokeni_yaz(SLUG, "Silver Tower", "kosul", 1)
    _sozluge_git(sayfa)
    _ac(sayfa, "Silver Tower")


def test_kosulu_satirlara_ayir_oneriyi_yazar_kaydet_kaydeder(sayfa):
    istekler = []
    _oneriyi_sahtele(sayfa, {"tek_anlam": False, "satirlar": [
        {"ne_zaman": "yapı olarak", "karsilik": "Gümüş Kule", "kayitli": True},
        {"ne_zaman": "han adı olarak", "karsilik": "Gümüş Han", "kayitli": False}]}, istekler)
    _kosullu(sayfa)
    kart = sayfa.locator("#terimYeniAnlamKarti")
    sayfa.locator("#terimKosulBol").click()
    expect(kart).to_contain_text("yapı olarak → Gümüş Kule")
    expect(kart).to_contain_text("han adı olarak → Gümüş Han")
    assert istekler[0]["kosul"].startswith("yapı olarak Gümüş Kule")
    # Onaylanana dek panel değişmez.
    expect(sayfa.locator("#terimKosul")).to_have_value("yapı olarak Gümüş Kule, han adıysa Gümüş Han")
    kart.get_by_role("button", name="Satırlara yaz").click()
    expect(kart).to_be_hidden()
    expect(sayfa.locator("#terimKosul")).to_have_value("yapı olarak")
    expect(sayfa.locator("#terimAnlamlar .terim-anlam-hedef")).to_have_value("Gümüş Han")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, _sozlukte(
        "v.ekler?.['Silver Tower']?.anlamlar?.[0]?.target === 'Gümüş Han' && v.kosullar['Silver Tower']"))
    assert js_bekle(sayfa, SOZLUK)["kosullar"]["Silver Tower"] == "yapı olarak"


IKI_SATIR = {"tek_anlam": False, "atilan": [], "satirlar": [
    {"ne_zaman": "yapı olarak", "karsilik": "Gümüş Kule", "kayitli": True},
    {"ne_zaman": "han adı olarak", "karsilik": "Gümüş Han", "kayitli": False}]}
ESKI_KOSUL = "yapı olarak Gümüş Kule, han adıysa Gümüş Han"


def _db():
    from core import glossary

    r = glossary.kayit_bul(SLUG, "Silver Tower")
    return r["kosul"], [(a["target"], a["kosul"]) for a in glossary.ek_anlamlar(SLUG, r["kimlik"])]


def _yazimi_kes(sayfa):
    sayfa.route("**/api/book/*/glossary", lambda r: r.abort() if r.request.method == "POST" else r.continue_())


def _ayir_ve_kaydet(sayfa):
    sayfa.locator("#terimKosulBol").click()
    sayfa.get_by_role("button", name="Satırlara yaz").click()
    sayfa.locator("#terimKaydet").click()


def _yazildi(sayfa):
    return sayfa.expect_response(
        lambda r: r.request.method == "POST" and r.url.split("?")[0].endswith("/glossary") and r.ok)


def test_baglanti_kopunca_ayrilan_kosul_ek_anlamiyla_birlikte_bekler(sayfa):
    """Kısalan koşul gidip ek anlam yolda kalıyordu: ikisi tek işlemde bekler ve birlikte gider."""
    _oneriyi_sahtele(sayfa, IKI_SATIR)
    _kosullu(sayfa)
    _yazimi_kes(sayfa)
    _ayir_ve_kaydet(sayfa)
    expect(sayfa.locator("#terimDurum")).to_contain_text("Cihazda bekliyor")
    assert _db() == (ESKI_KOSUL, [])
    sayfa.unroute("**/api/book/*/glossary")
    with _yazildi(sayfa):
        sayfa.reload()
    assert _db() == ("yapı olarak", [("Gümüş Han", "han adı olarak")])


def test_beklerken_ikinci_kaydet_kazanir_panel_bekleyeni_gosterir(sayfa):
    _oneriyi_sahtele(sayfa, IKI_SATIR)
    _kosullu(sayfa)
    _yazimi_kes(sayfa)
    _ayir_ve_kaydet(sayfa)
    sayfa.keyboard.press("Escape")
    expect(sayfa.locator("#terimPaneli")).to_be_hidden()
    _ac(sayfa, "Silver Tower")
    expect(sayfa.locator("#terimAnlamlar .terim-anlam-hedef")).to_have_value("Gümüş Han")
    sayfa.locator("#terimKosul").fill("yapı ya da kale olarak")
    sayfa.locator("#terimAnlamlar .terim-anlam-kosul").fill("han")
    sayfa.locator("#terimKaydet").click()
    sayfa.unroute("**/api/book/*/glossary")
    with _yazildi(sayfa):
        sayfa.reload()
    assert _db() == ("yapı ya da kale olarak", [("Gümüş Han", "han")])


def test_bekleyen_kayit_baska_kitap_acikken_dogru_yazilir(sayfa):
    from core import glossary

    _oneriyi_sahtele(sayfa, IKI_SATIR)
    _kosullu(sayfa)
    tohum.kitap("oteki", "Öteki")
    tohum.sozluk("oteki", {"Silver Tower": "BAŞKA KİTAP"}, {"Silver Tower": "x"})
    _yazimi_kes(sayfa)
    _ayir_ve_kaydet(sayfa)
    sayfa.evaluate("async () => { const m = await import('/js/sozluk.js'); await m.fetchGlossary('oteki'); }")
    sayfa.unroute("**/api/book/*/glossary")
    with _yazildi(sayfa):
        sayfa.evaluate("async () => { const m = await import('/js/sozluk.js'); await m.flushGlossQueue(); }")
    assert _db() == ("yapı olarak", [("Gümüş Han", "han adı olarak")])
    assert glossary.kayit_bul(SLUG, "Silver Tower")["target"] == "Gümüş Kule"
    assert glossary.kayit_bul("oteki", "Silver Tower")["target"] == "BAŞKA KİTAP"


def test_ayirma_karti_eski_kosula_uygulanmaz(sayfa):
    _oneriyi_sahtele(sayfa, IKI_SATIR)
    _kosullu(sayfa)
    sayfa.locator("#terimKosulBol").click()
    expect(sayfa.locator("#terimYeniAnlamKarti")).to_be_visible()
    yeni = ESKI_KOSUL + "; gemi adıysa Gümüş Yelken"
    sayfa.locator("#terimKosul").fill(yeni)
    sayfa.get_by_role("button", name="Satırlara yaz").click()
    expect(sayfa.locator("#terimKosul")).to_have_value(yeni)
    expect(sayfa.locator("#terimDurum")).to_contain_text("değişti")


def test_ayirma_var_olan_satirin_ne_zamanini_birlestirir_atilani_soyler(sayfa):
    _oneriyi_sahtele(sayfa, {**IKI_SATIR, "atilan": ["Gümüş Yelken"]})
    _kosullu(sayfa)
    _ek_satir(sayfa, "1. bölümde", "Gümüş Han")
    sayfa.locator("#terimKosulBol").click()
    expect(sayfa.locator("#terimYeniAnlamKarti")).to_contain_text("Gümüş Yelken")
    sayfa.get_by_role("button", name="Satırlara yaz").click()
    expect(sayfa.locator("#terimAnlamlar .terim-anlam")).to_have_count(1)
    expect(sayfa.locator("#terimAnlamlar .terim-anlam-kosul")).to_have_value("1. bölümde; han adı olarak")


def test_kosul_tek_anlamliysa_ayrilmaz_kosulsuzda_dugme_yok(sayfa):
    _oneriyi_sahtele(sayfa, {"tek_anlam": True, "atilan": [], "satirlar": IKI_SATIR["satirlar"][:1]})
    _kosullu(sayfa)
    sayfa.locator("#terimKosulBol").click()
    expect(sayfa.locator("#terimDurum")).to_have_text("Koşul tek anlam anlatıyor; ayrılacak satır yok.")
    expect(sayfa.locator("#terimKosulGizli")).to_be_hidden()
    sayfa.locator("#terimKosul").fill("")
    expect(sayfa.locator("#terimKosulBol")).to_be_hidden()


def test_gizli_kosul_panelde_soylenir(sayfa):
    _kosullu(sayfa, koken_var=False)
    expect(sayfa.locator("#terimKosul")).to_have_value("")
    expect(sayfa.locator("#terimKosulGizli")).to_be_visible()
    expect(sayfa.locator("#terimKosulGizli")).to_contain_text("gizli bir koşul")
    expect(sayfa.locator("#terimKosul")).not_to_have_attribute("placeholder", "her yerde")
    expect(sayfa.locator("#terimKosulBol")).to_be_hidden()
    # Kaydettikten sonra da: yazma yanıtı gizli alan bilgisini taşır.
    sayfa.locator("#terimKarsilik").fill("Gümüş Burç")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, _sozlukte("v.terms['Silver Tower'] === 'Gümüş Burç'"))
    sayfa.keyboard.press("Escape")
    expect(sayfa.locator("#terimPaneli")).to_be_hidden()
    _ac(sayfa, "Silver Tower")
    expect(sayfa.locator("#terimKosulGizli")).to_be_visible()
