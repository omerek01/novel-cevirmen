"""TERİM paneli ANLAMLAR bölümü: her satır "ne zaman → karşılık", tek Kaydet hepsini yazar.

Kullanıcı talebi (2026-12-20): koşul ve ek anlam ayrı yerlerdeydi, iki ayrı Kaydet vardı ve
hangisinin neyi yazdığı anlaşılmıyordu. 1. satır kaydın karşılığı + koşulu, sonrakiler ek anlam.
"""
from __future__ import annotations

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
    js_bekle(sayfa, _sozlukte("v.ekler?.Queen?.anlamlar?.length === 1"))
    veri = js_bekle(sayfa, SOZLUK)
    assert veri["kosullar"]["Queen"] == "Sunny'nin ablası olarak"
    assert [(a["target"], a["kosul"]) for a in veri["ekler"]["Queen"]["anlamlar"]] == [
        ("Kraliçe", "unvan ya da hükümdar olarak")]
    expect(sayfa.locator("#terimEkDurum")).to_contain_text("sunucuya kaydedildi")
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


def test_baska_cihazin_ek_anlami_ezilmez(sayfa):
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
    expect(sayfa.locator("#terimEkDurum")).to_contain_text("kaydedilmedi")
    veri = js_bekle(sayfa, SOZLUK)
    assert [a["target"] for a in veri["ekler"]["Queen"]["anlamlar"]] == ["Kraliçe"]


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
