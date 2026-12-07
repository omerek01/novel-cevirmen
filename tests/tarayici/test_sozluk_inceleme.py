"""4. aşama arayüzü gerçek tarayıcıda: inceleme listesi (nedenli), ret + geri al,
tür süzgeci, alternatif yazım, ek anlam, künyede "bağlam nedeniyle denetlenmedi"."""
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


def test_inceleme_listesi_nedenleri_gosterir_onay_ve_ret(sayfa):
    from core import glossary

    tohum.kitap()
    glossary.merge_terms(SLUG, {"Nightmare Spell": "Kabus Büyüsü"}, "auto", 1, {"Nightmare Spell": "The Nightmare Spell woke."})
    glossary.set_term(SLUG, "Orc Empire", "Ork İmparatorluğu")
    glossary.set_term(SLUG, "Ore Empire", "Ork İmparatorluğu")
    glossary.set_term(SLUG, "Temiz", "Temiz Karşılık")
    _sozluge_git(sayfa)
    kutu = sayfa.locator("#glossReviewBox")
    expect(kutu).to_be_visible()
    expect(sayfa.locator("#glossReviewSayi")).to_have_text("İNCELENECEKLER (3)")
    kutu.locator("summary").click()
    kartlar = kutu.locator(".inceleme-kart")
    expect(kartlar).to_have_count(3)
    # Çakışanlar öne çıkar; yeni otomatik ekleme kaynak cümlesiyle gelir.
    expect(kartlar.first).to_contain_text("ÇAKIŞMA")
    yeni = kutu.locator(".inceleme-kart", has_text="Nightmare Spell")
    expect(yeni).to_contain_text("The Nightmare Spell woke.")
    # "İncelenecek" süzgeci aynı üç kaydı gösterir, temiz kayıt gizlenir.
    sayfa.locator("[data-gloss-filter=incelenecek]").click()
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(3)

    yeni.get_by_role("button", name="Reddet").click()
    js_bekle(sayfa, _sozlukte("!('Nightmare Spell' in v.terms)"))
    expect(kutu.locator(".inceleme-red")).to_contain_text("Nightmare Spell")
    # Reddedilen aday bir daha otomatik eklenmez.
    assert glossary.merge_terms(SLUG, {"Nightmare Spell": "Kabus Büyüsü"}, "auto", 5) == {}
    # GERİ AL: kayıt koşul/köken ile döner ve ret kalkar.
    sayfa.locator("#bildirim .bildirim-eylem").click()
    js_bekle(sayfa, _sozlukte("v.terms['Nightmare Spell'] === 'Kabus Büyüsü'"))
    assert glossary.red_listesi(SLUG) == []

    ore = kutu.locator(".inceleme-kart[data-sozluk-kaynak='Ore Empire']")
    ore.get_by_role("button", name="Doğru").click()
    expect(ore).to_have_count(0)


def test_tur_panelde_yazilir_ve_suzulur(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Saint": "Aziz", "Kaan": "Kaan"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row", has_text="Saint").click()
    sayfa.locator("#terimTur").select_option("rutbe")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi", timeout=10000)
    js_bekle(sayfa, _sozlukte("v.rows.find((r) => r.source === 'Saint').tur === 'rutbe'"))
    sayfa.keyboard.press("Escape")
    _sozluge_git(sayfa)  # tür sunucudan yeniden okunur
    sayfa.locator("#glossTurSuz").select_option("rutbe")
    expect(sayfa.locator("#glossList .gloss-row")).to_have_count(1)
    expect(sayfa.locator("#glossList .gloss-row .gloss-source")).to_have_text("Saint")


def test_alternatif_yazim_ve_ek_anlam_panelden_eklenir(sayfa):
    tohum.kitap()
    tohum.sozluk(SLUG, {"Great": "Ulu"}, {"Great": "rütbe"})
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row").first.click()
    sayfa.locator("#terimEkler > summary").click()
    sayfa.locator("#terimYazimYeni").fill("Grate")
    sayfa.locator("#terimYazimEkle").click()
    expect(sayfa.locator("#terimYazimlar .terim-aday")).to_have_text("Grate ×")
    # Kendi yazımını alternatif olarak eklemek reddedilir, sebep söylenir.
    sayfa.locator("#terimYazimYeni").fill("GREAT")
    sayfa.locator("#terimYazimEkle").click()
    expect(sayfa.locator("#terimEkDurum")).to_contain_text("kendi yazımı")

    sayfa.locator("#terimAnlamEkle").click()
    satir = sayfa.locator("#terimAnlamlar .terim-anlam").last
    satir.locator(".terim-anlam-hedef").fill("Harika")
    sayfa.locator("#terimAnlamKaydet").click()
    expect(sayfa.locator("#terimEkDurum")).to_contain_text("alanı boş")
    satir.locator(".terim-anlam-kosul").fill("gündelik ünlem")
    sayfa.locator("#terimAnlamKaydet").click()
    expect(sayfa.locator("#terimEkDurum")).to_contain_text("Sunucuya kaydedildi")
    veri = js_bekle(sayfa, SOZLUK)
    ek = veri["ekler"]["Great"]
    assert ek["yazimlar"] == ["Grate"]
    # Ek anlam şeması sonradan genişledi (ad_mi/etiket/ilk_bolum); elle yazılan anlam yazanın
    # okuma konumunu köken alır, yoksa spoiler süzgeci onu gizlerdi.
    assert [(a["target"], a["kosul"], a["ilk_bolum"]) for a in ek["anlamlar"]] == [
        ("Harika", "gündelik ünlem", veri.get("okuma_konumu", ek["anlamlar"][0]["ilk_bolum"]))]
    assert ek["anlamlar"][0]["ilk_bolum"] is not None
    # Ek düzenlemeler sürümü artırdı; ardından yapılan karşılık düzeltmesi kendi
    # kaydıyla çakışmamalı (panel yeni tabanı yanıtlardan aldı).
    sayfa.locator("#terimKarsilik").fill("Yüce")
    sayfa.locator("#terimKaydet").click()
    expect(sayfa.locator("#terimDurum")).to_contain_text("Sunucuya kaydedildi", timeout=10000)
    sayfa.keyboard.press("Escape")
    expect(sayfa.locator("#glossList .gloss-row .gloss-cip-yazim")).to_have_text("+1 YAZIM")


def _nightingale_paneli(sayfa):
    from core import glossary

    tohum.kitap()
    tohum.sozluk(SLUG, {"Nightingale": "Nightingale"})
    glossary.yazim_ekle(SLUG, "Nightingale", "Night")
    _sozluge_git(sayfa)
    sayfa.locator("#glossList .gloss-row", has_text="Nightingale").click()
    expect(sayfa.locator("#terimEkler")).to_have_attribute("open", "")


def test_alternatif_yazim_ayrilip_kendi_kaydi_olur(sayfa):
    """Kullanıcı talebi (2026-10-12): `Night`, `Nightingale`ın yazımı yapılınca çeviride
    `Nightingale`a zorlanıyordu. Yazım, panelden ayrılıp kendi karşılığıyla ayrı
    kayıt olabilmeli."""
    _nightingale_paneli(sayfa)
    sayfa.locator("#terimYazimlar .terim-yazim-ayir").click()
    # Yazım ana kayıttan kalktı ve panel yeni kayıt olarak `Night` ile açıldı.
    js_bekle(sayfa, _sozlukte("!(v.ekler.Nightingale && v.ekler.Nightingale.yazimlar.length)"))
    expect(sayfa.locator("#terimKaynak")).to_have_value("Night")
    expect(sayfa.locator("#terimKarsilik")).to_have_value("")
    sayfa.locator("#terimAynen").check()
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, _sozlukte("v.terms.Night === 'Night' && v.terms.Nightingale === 'Nightingale'"))


def test_ayri_kayit_dugmesi_yazim_yerine_yeni_kayit_acar(sayfa):
    _nightingale_paneli(sayfa)
    sayfa.locator("#terimYazimYeni").fill("Gale")
    sayfa.locator("#terimYazimAyri").click()
    expect(sayfa.locator("#terimKaynak")).to_have_value("Gale")
    sayfa.locator("#terimKarsilik").fill("Fırtına")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, _sozlukte("v.terms.Gale === 'Fırtına' && v.ekler.Nightingale.yazimlar.join() === 'Night'"))


def test_ayri_kayit_dugmesi_bagli_yazimi_ana_kayda_yazdirmaz(sayfa):
    """Bağlı bir yazım (`Night`) panelde ana kayda çözülür; düğme onu yeni kayıt diye
    açsaydı kaydet ANA kaydın karşılığını değiştirirdi. Önce ayrılması istenir."""
    _nightingale_paneli(sayfa)
    sayfa.locator("#terimYazimYeni").fill("night")
    sayfa.locator("#terimYazimAyri").click()
    expect(sayfa.locator("#terimEkDurum")).to_contain_text("Ayır")
    expect(sayfa.locator("#terimKaynak")).to_have_value("Nightingale")


def test_kunyede_kosullu_kayit_denetlenmedi_notu(sayfa):
    tohum.kitap(bolum_sayisi=1)
    tohum.sozluk(SLUG, {"Silver Tower": "Gümüş Kule"}, {"Silver Tower": "yalnız yapı adı"})
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#chapterList .chapter-row").last.click()
    kunye = sayfa.locator("#readerBody .kunye").first
    kunye.locator("summary").click()
    expect(kunye.locator(".kunye-denetlenmedi")).to_contain_text("Silver Tower")


def test_inceleme_listesi_guncellenirken_kendiliginden_tazelenir(sayfa):
    # Sunucu ağır kısmı arka planda tazelerken saklı listeyle `guncelleniyor` döner;
    # arayüz bunu gösterip listeyi yeniden istemeli (2026-10-13).
    from urllib.parse import urlparse

    from core import glossary

    tohum.kitap()
    glossary.set_term(SLUG, "Orc Empire", "Ork İmparatorluğu")
    glossary.set_term(SLUG, "Ore Empire", "Ork İmparatorluğu")
    istekler = []

    def _inceleme(route):
        istek = route.request
        if istek.method != "GET" or urlparse(istek.url).path != f"/api/book/{SLUG}/glossary/review":
            route.continue_()
            return
        istekler.append(istek.url)
        yanit = route.fetch()
        govde = yanit.json()
        govde["guncelleniyor"] = len(istekler) == 1
        route.fulfill(response=yanit, json=govde)

    sayfa.route("**/api/book/**", _inceleme)
    _sozluge_git(sayfa)
    sayi = sayfa.locator("#glossReviewSayi")
    expect(sayi).to_have_text("İNCELENECEKLER (2) · güncelleniyor…")
    expect(sayi).to_have_text("İNCELENECEKLER (2)", timeout=10000)
    assert len(istekler) == 2


def test_inceleme_modunda_liste_kendiliginden_cizilmez_yenile_dugmesi_cikar(sayfa):
    """Liste AÇIKKEN arka planda gelen değişiklik okunan listeyi yeniden çizmez (2026-12-07,
    kullanıcı isteği); "Yenile" düğmesi çıkar ve sunucuya inceleme modu bildirilir."""
    import json
    from urllib.parse import urlparse

    from core import glossary

    tohum.kitap()
    glossary.set_term(SLUG, "Orc Empire", "Ork İmparatorluğu")
    glossary.set_term(SLUG, "Ore Empire", "Ork İmparatorluğu")
    istekler, modlar = [], []

    def _yakala(route):
        istek = route.request
        yol = urlparse(istek.url).path
        if istek.method == "POST" and yol == f"/api/book/{SLUG}/glossary/inceleme":
            modlar.append(json.loads(istek.post_data)["acik"])
        if istek.method != "GET" or yol != f"/api/book/{SLUG}/glossary/review":
            route.continue_()
            return
        istekler.append(istek.url)
        yanit = route.fetch()
        govde = yanit.json()
        govde["guncelleniyor"] = len(istekler) == 1
        if len(istekler) > 1:  # arka plan hesabı listeyi değiştirdi
            govde["liste"] = govde["liste"][:1]
        route.fulfill(response=yanit, json=govde)

    sayfa.route("**/api/book/**", _yakala)
    _sozluge_git(sayfa)
    sayi = sayfa.locator("#glossReviewSayi")
    expect(sayi).to_have_text("İNCELENECEKLER (2) · güncelleniyor…")
    sayi.click()  # kullanıcı listeyi açtı: inceleme modu
    yenile = sayfa.locator("#glossReviewList .inceleme-yenile")
    expect(yenile).to_be_visible(timeout=10000)
    expect(sayi).to_have_text("İNCELENECEKLER (2)")  # okunan liste yerinde kaldı
    expect(sayfa.locator("#glossReviewList .inceleme-kart")).to_have_count(2)
    assert True in modlar
    yenile.click()
    expect(sayi).to_have_text("İNCELENECEKLER (1)")
    expect(yenile).to_have_count(0)
    assert len(istekler) == 2


def test_karakter_defteri_takma_ad_onerisi_karar_dugmeleriyle_kapanir(sayfa):
    import json

    from core import db, glossary, karakter_defteri, varlik_grafigi

    tohum.kitap()
    tohum.sozluk(SLUG, {"Nephis": "Nephis", "Changing Star": "Değişen Yıldız"})
    kimlik = {r["source"]: r["kimlik"] for r in glossary.get_glossary_rows(SLUG)}
    karakter_defteri._connect().close()
    conn = db.connect()
    for bolum in (3, 7):
        conn.execute(
            "INSERT INTO defter_iddia (book_slug, bolum, tur, ozne_ad, ozne_kimlik, iliski, nesne_ad, nesne_kimlik, "
            "deger, gecerli, istem_surumu, created_at) VALUES (?, ?, 'varlik', 'Changing Star', ?, 'takma_adi', "
            "'Nephis', ?, ?, 1, 'test', 0)",
            (SLUG, bolum, kimlik["Changing Star"], kimlik["Nephis"],
             json.dumps({"tr": "Değişen Yıldız", "t": "kisi"})),
        )
    conn.commit()
    conn.close()
    _sozluge_git(sayfa)
    kutu = sayfa.locator("#glossReviewBox")
    kutu.locator("summary").click()
    kart = kutu.locator(".inceleme-kart[data-sozluk-kaynak='Changing Star']")
    expect(kart).to_contain_text("TAKMA AD?")
    expect(kart).to_contain_text("'Nephis' için takma ad")
    kart.get_by_role("button", name="Ayrı").click()
    expect(kutu.locator(".inceleme-kart[data-sozluk-kaynak='Changing Star']", has_text="TAKMA AD?")).to_have_count(
        0, timeout=15000)
    bag = [b for b in varlik_grafigi.baglar(SLUG, durumlar=("reddedildi",)) if b["iliski"] == "takma_adi"]
    assert [(b["kaynak"], b["hedef"]) for b in bag] == [("Nephis", "Changing Star")]


def test_ayni_karsilik_uyarisindan_tek_dokunusla_yazim_yapilir(sayfa):
    """Yeni kayıt başka bir kaynakla aynı Türkçe karşılığı alınca kullanıcı hangi kayıtla
    aynı olduğunu sözlükte arıyordu. Kart çakışan kaydı adıyla gösterir; düğme yeni
    sözcüğü o kayda alternatif yazım olarak bağlar ve ayrı kaydı kaldırır."""
    from core import glossary

    tohum.kitap()
    glossary.set_term(SLUG, "Lord of Shadows", "Gölgelerin Efendisi")
    glossary.set_term(SLUG, "Shadow Lord", "Gölgelerin Efendisi")
    _sozluge_git(sayfa)
    kutu = sayfa.locator("#glossReviewBox")
    kutu.locator("summary").click()
    kart = kutu.locator(".inceleme-kart[data-sozluk-kaynak='Shadow Lord']")
    expect(kart).to_contain_text("Lord of Shadows")
    dugme = kart.get_by_role("button", name="“Lord of Shadows” yazımı yap")
    assert dugme.bounding_box()["height"] >= 44
    dugme.click()
    expect(kart).to_have_count(0)
    expect(sayfa.locator("#bildirim")).to_contain_text("Lord of Shadows")
    js_bekle(sayfa, _sozlukte(
        "!('Shadow Lord' in v.terms) && v.ekler['Lord of Shadows'].yazimlar.includes('Shadow Lord')"))
    # Karşı kart da (Lord of Shadows: "aynı karşılık Shadow Lord'da") liste tazelenince düşer.
    expect(kutu.locator(".inceleme-kart")).to_have_count(0, timeout=10000)


def test_duzenle_ile_kaynagi_tekile_cevirmek_kokeni_korur(sayfa):
    """Kullanıcı vakası (2026-11-07): inceleme "Chaos Beings" için tekil öneriyordu;
    Düzenle'de "Chaos Being" yazıp kaydedince yeni, kökensiz kayıt açılıyor ve kaydın
    yakalandığı paragraf kayboluyordu. Ad değişir, kayıt aynı kalır."""
    from core import glossary

    tohum.kitap()
    glossary.merge_terms(SLUG, {"Chaos Beings": "Kaos Varlıkları"}, "auto", 1,
                         {"Chaos Beings": "The Chaos Beings swarmed the gate."})
    _sozluge_git(sayfa)
    kutu = sayfa.locator("#glossReviewBox")
    kutu.locator("summary").click()
    kutu.locator(".inceleme-kart[data-sozluk-kaynak='Chaos Beings']").get_by_role(
        "button", name="Düzenle").click()
    sayfa.locator("#terimKaynak").fill("Chaos Being")
    sayfa.locator("#terimKaydet").click()
    js_bekle(sayfa, _sozlukte(
        "!('Chaos Beings' in v.terms) && v.terms['Chaos Being'] === 'Kaos Varlıkları'"
        " && v.rows.find((r) => r.source === 'Chaos Being').kaynak_cumle"
        " === 'The Chaos Beings swarmed the gate.'"))
