"""Sözlük YAZMA KAPISI (`core.sozluk_kapi`) ve kapının sözlükle bağlantısı.

Her vaka Shadow Slave sözlüğünün 2026-10-06 incelemesinde ölçülmüş gerçek bir
kayıttır. Meşru kayıtlar için de test var: kapı her şeye uyarırsa görmezden
gelinir (projenin `ISLEV_SOZCUKLERI` dersi).
"""
from __future__ import annotations

import json

from core import cache, glossary, sozluk_kapi, translate

KITAP = "kapi-kitap"


def _satir(source, kitap=KITAP):
    return {r["source"]: r for r in glossary.get_glossary_rows(kitap)}.get(source)


def _neden_turleri(kaynak, hedef, mevcut=(), **kw):
    return [n["tur"] for n in sozluk_kapi.kapi_denetle(kaynak, hedef, list(mevcut), **kw)["nedenler"]]


def _m(kaynak, hedef):
    return {"source": kaynak, "target": hedef}


# ---------- biçim ----------
def test_bicim_ingilizce_iyelik_ve_yalin_olmayan_karsilik():
    assert sozluk_kapi.BICIM in _neden_turleri("Weaver", "Weaver’s")
    assert sozluk_kapi.BICIM in _neden_turleri("Weaver's Mask", "Weaver’s Maskesi")
    assert sozluk_kapi.BICIM in _neden_turleri("Terror of the Crimson Spire", "Kızıl Kule'nin Dehşet'i")
    assert sozluk_kapi.BICIM in _neden_turleri("Anvil of Valor", "Valor'un Anvil'i")
    assert sozluk_kapi.BICIM in _neden_turleri("What? No, wait", "What? No, wait!")


def test_bicim_mesru_kayitlara_dokunmaz():
    for kaynak, hedef in [
        ("Sunny", "Sunny"),  # İngilizce korunan
        ("PTVs", "PTV'ler"),  # kesmeli çoğul meşru
        ("Morgan’s Warbow", "Morgan'ın Savaş Yayı"),
        ("Sunny's Astonishing Emporium", "Sunny'nin Şaşırtıcı Çarşısı"),
        ("Call of the Nightmare", "Kabus'un Çağrısı"),
    ]:
        assert sozluk_kapi.BICIM not in _neden_turleri(kaynak, hedef), kaynak


# ---------- sayı ----------
def test_sayi_tekil_kaynak_cogul_karsilik_ve_tersi():
    for kaynak, hedef in [("Seven", "Yediler"), ("Lost", "Kayıplar"), ("Unknown", "Bilinmeyenler"),
                          ("Eyeless", "Gözsüzler"), ("Chained Island", "Zincirli Adalar"),
                          ("abominations", "ucube")]:
        assert sozluk_kapi.SAYI_UYUMSUZLUGU in _neden_turleri(kaynak, hedef), kaynak


def test_sayi_bas_sozcuge_ve_istisnalara_bakar():
    for kaynak, hedef in [
        ("Chains of Longing", "Özlem Zincirleri"),  # baş: Chains (çoğul)
        ("Lake of Bones", "Kemikler Gölü"),  # baş: Lake (tekil)
        ("Raised by Wolves", "Kurtlar Tarafından Büyütülen"),
        ("Northern Quadrant Corps", "Kuzey Çeyreği Kolordusu"),  # corps tekildir
        ("Doubtless", "Şüphesiz"),  # -ss çoğul değil
        ("Tenacious", "Azimli"),  # -ous
        ("Kuluçka", "Kuluçka"),
        ("Brood beasts", "Kuluçka Mahlukları"),  # iyelikli çoğul
        ("Five Plagues", "Beş Bela"),  # Türkçede sayıdan sonra ad tekil
        ("Six Heralds of the Estuary", "Nehir Ağzı'nın Altı Müjdecisi"),
    ]:
        assert sozluk_kapi.SAYI_UYUMSUZLUGU not in _neden_turleri(kaynak, hedef), kaynak
    assert sozluk_kapi.SAYI_UYUMSUZLUGU in _neden_turleri("Nine", "Dokuzlar")  # istisna yalnız çoğul kaynakta


# ---------- parça çelişkisi ----------
def test_ingilizce_bilesik_turkce_parcayla_celisirse_tutulur():
    mevcut = [_m("Nine", "Dokuzlar"), _m("Aletheia", "Aletheia")]
    assert sozluk_kapi.PARCA_CELISKISI in _neden_turleri("Aletheia of the Nine", "Aletheia of the Nine", mevcut)
    assert sozluk_kapi.PARCA_CELISKISI in _neden_turleri(
        "Golden Serpent", "Golden Serpent", [_m("Serpent", "Yılan")])


def test_parca_celiskisi_mesru_kayitlara_dokunmaz():
    # Türkçe bileşik, İngilizce parça, ardışık olmayan parça ve tek sözcük denetlenmez.
    assert sozluk_kapi.PARCA_CELISKISI not in _neden_turleri(
        "Aletheia of the Nine", "Dokuzların Aletheia'sı", [_m("Nine", "Dokuzlar")])
    assert sozluk_kapi.PARCA_CELISKISI not in _neden_turleri(
        "Aletheia of the Nine", "Aletheia of the Nine", [_m("Aletheia", "Aletheia")])
    assert sozluk_kapi.PARCA_CELISKISI not in _neden_turleri(
        "Golden Winged Serpent", "Golden Winged Serpent", [_m("Golden Serpent", "Altın Yılan")])
    assert sozluk_kapi.PARCA_CELISKISI not in _neden_turleri("Serpent", "Serpent", [_m("Serpent", "Yılan")])


# ---------- varyant ----------
def test_zararsiz_varyant_mevcut_kayda_baglanir():
    for yeni, mevcut, hedef in [
        ("Temple of the Chalice", "Temple of Chalice", "Kadeh Tapınağı"),
        ("The Lord of the Dead", "Lord of the Dead", "Ölülerin Efendisi"),
        ("Puppeteer Shroud", "Puppeteer's Shroud", "Kuklacının Örtüsü"),
    ]:
        sonuc = sozluk_kapi.kapi_denetle(yeni, "başka", [_m(mevcut, hedef)])
        assert sonuc["yazim_of"] == mevcut, yeni


def test_dizilis_varyanti_yalniz_ayni_karsilikta_baglanir():
    assert sozluk_kapi.kapi_denetle("clan Song", "Song klanı", [_m("Song clan", "Song klanı")])["yazim_of"] == "Song clan"
    sonuc = sozluk_kapi.kapi_denetle("Shadows Sense", "Gölge Hissi", [_m("Shadow Sense", "Gölge Duyusu")])
    assert sonuc["yazim_of"] is None
    assert sozluk_kapi.YAKIN_YAZIM in [n["tur"] for n in sonuc["nedenler"]]


def test_tekil_cogul_cifti_ozel_ad_onayi_olmadan_bekler():
    sonuc = sozluk_kapi.kapi_denetle("Seeds of Nightmare", "Kabus Tohumları", [_m("Seed of Nightmare", "Kabus Tohumu")])
    assert sonuc["yazim_of"] is None
    assert [n["tur"] for n in sonuc["nedenler"]] == [sozluk_kapi.COGUL_BICIM]
    assert sozluk_kapi.kapi_denetle("Seeds of Nightmare", "Kabus Tohumları",
        [_m("Seed of Nightmare", "Kabus Tohumu")], cogul_ozel_ad=True)["nedenler"] == []


def test_tek_harf_yakinligi_kisa_adlarda_susar():
    assert _neden_turleri("Obel", "Obel", [_m("Abel", "Abel")]) == []
    assert _neden_turleri("Gale", "Gale", [_m("Dale", "Dale"), _m("Vale", "Vale")]) == []
    assert sozluk_kapi.YAKIN_YAZIM in _neden_turleri(
        "Locomotive Chiffonnier", "Hareketli Konsol", [_m("Locomotive Chiffonier", "Gezici Dolap")]
    )


# ---------- ters benzersizlik ----------
def test_iki_ayri_kavram_ayni_karsiligi_alamaz():
    assert sozluk_kapi.KARSILIK_CAKISMASI in _neden_turleri("daemon", "Şeytan", [_m("Devil", "Şeytan")])
    assert sozluk_kapi.KARSILIK_CAKISMASI in _neden_turleri(
        "God of Death", "Savaş Tanrısı", [_m("God of War", "Savaş Tanrısı")]
    )


def test_ingilizce_korunan_ve_varyant_cakisma_sayilmaz():
    assert _neden_turleri("Sunny", "Sunny", [_m("Sunless", "Sunny")]) == []
    assert _neden_turleri("War God", "Savaş Tanrısı", [_m("God of War", "Savaş Tanrısı")]) == []


def test_yasak_karsilik_ve_politika():
    assert sozluk_kapi.YASAK_KARSILIK in _neden_turleri(
        "Hollow", "Kovan", [], yasaklar={"Hollow Mountains": ["Kovan"]}
    )
    assert sozluk_kapi.POLITIKA in _neden_turleri(
        "Changing Star", "Değişen Yıldız", [], politikalar={"kisi": "ingilizce"}, tur="kisi"
    )
    assert _neden_turleri("Sunless", "Sunless", [], politikalar={"kisi": "ingilizce"}, tur="kisi") == []


# ---------- kalıp ----------
def test_kalip_tutarsizligi_azinlik_bicimi_isaretler():
    satirlar = [
        _m("Dormant", "Uykuda"), _m("Dormant Memory", "Uykuda Anı"),
        _m("Dormant Rank", "Uykuda Rütbesi"), _m("Dormant Ability", "Uykudaki Yetenek"),
        _m("Soul Beast", "Ruh Mahluku"), _m("Beast of Twilight", "Alacakaranlık Mahluku"),
        _m("Mirror Beast", "Ayna Mahluğu"),
        # Anlam farkı: ortak kökü yok, işaretlenmez.
        _m("Great Clan", "Büyük Klan"), _m("Great Devil", "Ulu Şeytan"), _m("Great Titan", "Ulu Titan"),
    ]
    sonuc = sozluk_kapi.kalip_tutarsizliklari(satirlar)
    assert set(sonuc) == {"Dormant Ability", "Mirror Beast"}


# ---------- aynı ad iki kayıtta farklı çevrilmiş ----------
def _celisen(*ciftler):
    return [set(g["kaynaklar"]) for g in sozluk_kapi.ad_celiskileri([_m(k, h) for k, h in ciftler])]


def test_ad_celiskisi_ayni_adin_iki_ayri_cevirisini_bulur():
    assert _celisen(
        ("Hollows of the First Rib", "Birinci Kaburga Çukurları"), ("First Rib Hollow", "Birinci Kaburga Oyuğu"),
        ("Blessing of Dusk", "Alacakaranlık Kutsaması"), ("Blessing Dusk", "Alacakaranlık Lütfu"),
        ("Prince of War", "Savaş Prensi"), ("Princes of War", "Savaş Prensesi"),
    ) == [{"Hollows of the First Rib", "First Rib Hollow"}, {"Blessing of Dusk", "Blessing Dusk"},
          {"Prince of War", "Princes of War"}]


def test_ad_celiskisi_cogul_ek_ve_dizilis_farkini_isaretlemez():
    """Canlı sözlükteki meşru çiftler (2026-12-21): yalnız çoğul, ek ya da sözcük sırası farkı."""
    assert _celisen(
        ("Gate of Shadow", "Gölge Geçidi"), ("Gates of Shadow", "Gölge Geçitleri"),
        ("God of Shadows", "Gölgelerin Tanrısı"), ("Shadow God", "Gölge Tanrısı"),
        ("Estuary Key", "Nehir Ağzı Anahtarı"), ("Key of the Estuary", "Nehir Ağzı'nın Anahtarı"),
        ("King of Swords", "Kılıçların Kralı"), ("Sword King", "Kılıç Kralı"),
        ("Lord Shadow", "Lord Gölge"), ("Shadow Lord", "Gölge Lordu"),
        ("Memory Enchantment", "Anı Efsunu"), ("Memory Enchantments", "Anı Efsunları"),
        ("Son of Night", "Gecenin Oğlu"), ("Sons of Night", "Gecenin Oğulları"),
        ("Soul Arrow", "Ruh Oku"), ("Soul Arrows", "Ruh Okları"),
        ("God of Water", "Suyun Tanrısı"), ("Water God", "Su Tanrısı"),
        ("sleeping pod", "uyku kapsülü"), ("sleeping pods", "uyku kapsülleri"),
        ("Sleeping Pod", "Uyku Kapsülü"),
    ) == []


def test_ad_celiskisi_onayli_kayitta_da_tek_kart_dogru_deyince_bir_daha_cikmaz():
    glossary.set_term(KITAP, "Blessing of Dusk", "Alacakaranlık Kutsaması")
    glossary.set_term(KITAP, "Blessing Dusk", "Alacakaranlık Lütfu")
    glossary.onayla(KITAP, "Blessing of Dusk")
    glossary.onayla(KITAP, "Blessing Dusk")

    def kartlar():
        return [(x["source"], n) for x in glossary.inceleme_listesi(KITAP) for n in x["nedenler"]
                if n["tur"] == sozluk_kapi.AD_CELISKISI]

    (kaynak, neden), = kartlar()
    assert kaynak == "Blessing Dusk" and "Alacakaranlık Kutsaması" in neden["aciklama"]
    # Okurun GÖRMEDİĞİ çelişki kabul edilmiş sayılmaz: yalnız kartın yolladığı anahtar kapatır.
    glossary.onayla(KITAP, "Blessing of Dusk")
    assert len(kartlar()) == 1
    assert glossary.onayla(KITAP, kaynak, celiski=neden["anahtar"])
    assert kartlar() == []
    # Karşılık değişince yeni bir çelişkidir.
    glossary.set_term(KITAP, "Blessing Dusk", "Alacakaranlık Bereketi")
    assert len(kartlar()) == 1


def test_ad_celiskisi_onaysiz_kaydin_kartinda_gorunur_tutulan_kayit_sayilmaz():
    glossary.set_term(KITAP, "Hollows of the First Rib", "Birinci Kaburga Çukurları")
    glossary.onayla(KITAP, "Hollows of the First Rib")
    glossary.set_term(KITAP, "First Rib Hollow", "Birinci Kaburga Oyuğu")
    liste = {x["source"]: [n["tur"] for n in x["nedenler"]] for x in glossary.inceleme_listesi(KITAP)}
    assert sozluk_kapi.AD_CELISKISI in liste["First Rib Hollow"]
    assert "Hollows of the First Rib" not in liste
    conn = glossary._connect()
    conn.execute("UPDATE glossary SET durum = ? WHERE source = 'First Rib Hollow'", (glossary.TUTULDU,))
    conn.commit()
    conn.close()
    assert sozluk_kapi.AD_CELISKISI not in [n["tur"] for x in glossary.inceleme_listesi(KITAP) for n in x["nedenler"]]


def test_ad_celiskisi_okurun_gelmedigi_bolumdeki_kaydi_soylemez():
    from fastapi.testclient import TestClient

    import server
    from core import library

    glossary.set_term(KITAP, "Blessing of Dusk", "Alacakaranlık Kutsaması")
    glossary.set_term(KITAP, "Blessing Dusk", "Alacakaranlık Lütfu")
    conn = glossary._connect()
    conn.execute("UPDATE glossary SET first_chapter = CASE source WHEN 'Blessing Dusk' THEN 9 ELSE 1 END")
    conn.commit()
    conn.close()
    library.upsert_book(KITAP, "Kitap", f"https://y/{KITAP}/2", "2", 2)
    uc = f"/api/book/{KITAP}/glossary/review"
    assert "Lütfu" not in TestClient(server.app).get(uc).text
    assert "Lütfu" in TestClient(server.app).get(uc + "?spoiler=true").text


# ---------- sözlüğe bağlantı ----------
def test_kapiya_takilan_aday_tutulur_prompta_girmez():
    eklenen = glossary.merge_terms(KITAP, {"Weaver": "Weaver’s", "Abyss": "Uçurum"}, "auto", 5)
    assert eklenen == {"Abyss": "Uçurum"}  # künye yalnız etkili olanı yazar
    satir = _satir("Weaver")
    assert satir["durum"] == glossary.TUTULDU and satir["inceleme"] == "bekliyor"
    assert json.loads(satir["kapi"])[0]["tur"] == sozluk_kapi.BICIM
    assert "Weaver" not in glossary.ceviri_sozlugu(KITAP)
    assert "Abyss" in glossary.ceviri_sozlugu(KITAP)
    # Tutulan aday sonraki bölümde yeniden eklenmez / tutulmaz (satır duruyor).
    assert glossary.merge_terms(KITAP, {"Weaver": "Weaver’s"}, "auto", 6) == {}


def test_onay_tutulani_kurala_cevirir_ve_surumu_artirir():
    glossary.merge_terms(KITAP, {"Weaver": "Weaver’s"}, "auto", 5)
    once = glossary.kitap_surumu(KITAP)
    assert glossary.onayla(KITAP, "Weaver")
    satir = _satir("Weaver")
    assert satir["durum"] is None and satir["inceleme"] == "onaylandi"
    assert "Weaver" in glossary.ceviri_sozlugu(KITAP)
    assert glossary.kitap_surumu(KITAP) > once
    assert glossary.gecmis(KITAP, "Weaver")[0]["islem"] == "guncelle"


def test_elle_duzeltme_tutulani_serbest_birakir():
    glossary.merge_terms(KITAP, {"Weaver": "Weaver’s"}, "auto", 5)
    glossary.terimi_yaz(KITAP, "Weaver", "Weaver")
    satir = _satir("Weaver")
    assert satir["durum"] is None and satir["kapi"] is None
    assert glossary.ceviri_sozlugu(KITAP)["Weaver"] == "Weaver"


def test_varyant_aday_mevcut_kayda_yazim_olarak_baglanir():
    glossary.set_term(KITAP, "Temple of Chalice", "Kadeh Tapınağı")
    eklenen = glossary.merge_terms(KITAP, {"Temple of the Chalice": "Kadeh Mabedi"}, "auto", 7)
    assert eklenen == {}
    assert _satir("Temple of the Chalice") is None
    assert glossary.ekler(KITAP)["Temple of Chalice"]["yazimlar"] == ["Temple of the Chalice"]
    assert glossary.ceviri_sozlugu(KITAP)["Temple of the Chalice"] == "Kadeh Tapınağı"


def test_ayni_yanittaki_iki_aday_birbirini_gorur():
    glossary.merge_terms(KITAP, {"Devil": "Şeytan", "daemon": "Şeytan"}, "auto", 3)
    assert _satir("Devil")["durum"] is None
    assert _satir("daemon")["durum"] == glossary.TUTULDU


def test_elle_ve_ice_aktarma_kapidan_gecmez():
    glossary.merge_terms(KITAP, {"Weaver": "Weaver’s"}, "import")
    assert _satir("Weaver")["durum"] is None


def test_kisi_adi_kapidan_gecer():
    assert glossary.merge_names(KITAP, ["Nephis", "Cassie"], "auto", 2) == {"Nephis": "Nephis", "Cassie": "Cassie"}


# ---------- yasak karşılık ----------
def test_isaret_glossary_ile_translate_ayni():
    assert glossary.YASAK_ISARETI == translate.YASAK_ISARETI


def test_yasak_prompta_cikar_ama_kaydi_kosullu_yapmaz():
    glossary.set_term(KITAP, "daemon", "daimon")
    assert glossary.yasaklari_yaz(KITAP, "daemon", ["Şeytan", "daimon"]) == ["Şeytan"]  # kendi karşılığı düşer
    kosullar = glossary.ceviri_kosullari(KITAP)
    assert translate._gercek_kosul(kosullar["daemon"]) == ""
    prompt = translate._build_user_prompt(["The daemon smiled."], glossary.ceviri_sozlugu(KITAP), "", kosullar)
    assert 'daemon -> daimon  [YASAK: "Şeytan"]' in prompt
    assert "ASLA yazılmaz" in prompt
    # Yasak taşıyan kayıt uyum denetiminde KALIR (koşullu sayılmaz).
    ihlal = translate.sozluk_ihlalleri(glossary.ceviri_sozlugu(KITAP), "The daemon smiled.",
                                       "The daemon gülümsedi.", kosullar)
    assert ihlal == {"daemon": "daimon"}


def test_yasak_yokken_prompt_bayt_bayt_ayni():
    glossary.set_term(KITAP, "Spell", "Büyü")
    sozluk = glossary.ceviri_sozlugu(KITAP)
    a = translate._build_user_prompt(["The Spell spoke."], sozluk, "", glossary.ceviri_kosullari(KITAP))
    b = translate._build_user_prompt(["The Spell spoke."], sozluk, "", {})
    assert a == b and "YASAK" not in a


def test_yasak_karsiligi_kapida_yeni_adaya_verilmez():
    glossary.set_term(KITAP, "Hollow Mountains", "Oyuk Dağlar")
    glossary.yasaklari_yaz(KITAP, "Hollow Mountains", ["Kovan Dağları"])
    glossary.merge_terms(KITAP, {"Hollow Range": "Kovan Dağları"}, "auto", 9)
    assert _satir("Hollow Range")["durum"] == glossary.TUTULDU


# ---------- politika ve inceleme ----------
def test_politika_yazimi_ve_dogrulamasi():
    assert glossary.politikalari_yaz(KITAP, {"kisi": "ingilizce"}) == {"kisi": "ingilizce"}
    assert glossary.politikalari_yaz(KITAP, {"kisi": None}) == {}
    import pytest
    with pytest.raises(ValueError):
        glossary.politikalari_yaz(KITAP, {"kisi": "almanca"})
    with pytest.raises(ValueError):
        glossary.politikalari_yaz(KITAP, {"uzayli": "turkce"})


def test_inceleme_listesi_kapi_dogrulama_politika_nedenlerini_gosterir():
    glossary.merge_terms(KITAP, {"Weaver": "Weaver’s"}, "auto", 5)
    glossary.merge_terms(KITAP, {"Weaver": "Weaver’s"}, "auto", 6)  # görülme eşiği: iki bölüm
    glossary.set_term(KITAP, "God of Death", "Savaş Tanrısı")
    glossary.dogrulama_yaz(KITAP, "God of Death", "sorunlu",
                           {"geri_ceviri": "God of War", "sorun": "Anlam kaymış.", "oneri": "Ölüm Tanrısı"})
    glossary.terimi_yaz(KITAP, "Changing Star", "Değişen Yıldız", tur="kisi")
    glossary.politikalari_yaz(KITAP, {"kisi": "ingilizce"})
    liste = {x["source"]: [n["tur"] for n in x["nedenler"]] for x in glossary.inceleme_listesi(KITAP)}
    assert liste["Weaver"] == [sozluk_kapi.BICIM]
    assert sozluk_kapi.DOGRULAMA in liste["God of Death"]
    assert sozluk_kapi.POLITIKA in liste["Changing Star"]
    # Biçim hatası listenin başında.
    assert glossary.inceleme_listesi(KITAP)[0]["source"] == "Weaver"


def test_dogrulama_onaylanmis_kaydi_yeniden_incelemeye_dusurmez():
    glossary.set_term(KITAP, "Fool", "Aptal")
    glossary.onayla(KITAP, "Fool")
    glossary.dogrulama_yaz(KITAP, "Fool", "sorunlu", {"sorun": "Sıradan sözcük"})
    assert _satir("Fool")["inceleme"] == "onaylandi"
    assert "Fool" not in {x["source"] for x in glossary.inceleme_listesi(KITAP)}


def test_tanim_yalniz_bossa_kullaniciyi_ezmez():
    glossary.set_term(KITAP, "Hollow", "Oyuk")
    glossary.tanim_yaz(KITAP, "Hollow", "Antarktika'daki dağ silsilesi", "yer")
    glossary.tanim_yaz(KITAP, "Hollow", "model tanımı", "nesne", yalniz_bossa=True)
    satir = _satir("Hollow")
    assert satir["tanim"] == "Antarktika'daki dağ silsilesi" and satir["tur"] == "yer"


def test_kapi_isaretle_kurali_prompttan_cikarmaz():
    glossary.set_term(KITAP, "Seven", "Yediler")
    glossary.kapi_isaretle(KITAP, {"Seven": [{"tur": "sayi_uyumsuzlugu", "aciklama": "x", "ilgili": []}]})
    satir = _satir("Seven")
    assert satir["durum"] is None and satir["inceleme"] == "bekliyor"
    assert "Seven" in glossary.ceviri_sozlugu(KITAP)


# ---------- ihlal şüphesi ----------
def test_ihlal_suphesi_bugunku_olcutle_yeniden_olcer():
    glossary.set_term(KITAP, "Fool", "Aptal")
    glossary.set_term(KITAP, "Saint", "Aziz")
    for no, model in ((1, "gemini-3.6-flash"), (2, "gemini-3.6-flash"), (3, "gemini-3.5-flash-lite")):
        cache.save_chapter(f"https://x/{no}", {
            "book_slug": KITAP, "book_title": "K", "title": f"B{no}", "chapter_no": no,
            "translation": "The Fool güldü.", "source": "The Fool laughed.", "model": model,
            # Saklı bayrak SAHTE bir ihlal de içeriyor: yeniden ölçümde düşmeli.
            "glossary_leaks": {"Fool": "Aptal", "Saint": "Aziz"},
        })
    sonuc = sozluk_kapi.ihlal_supheleri(KITAP)
    assert set(sonuc) == {"Fool"}  # lite kanıt sayılmaz, Saint bugün ihlal değil
    assert sonuc["Fool"]["bolumler"] == [1, 2]



# Toplama anında alınır: conftest her testte bunu aynı süreçteki hesaba çevirir.
GERCEK_AYRI_SUREC = glossary._ayri_surecte


# ---------- karşılık sapması şüphesi (Faz A2/A10) ----------
def _sapmali_bolum(no, ceviri, model="gemini-3.6-flash", kunye=True):
    cache.save_chapter(f"https://x/{no}", {
        "book_slug": KITAP, "book_title": "K", "title": f"B{no}", "chapter_no": no,
        "translation": ceviri, "source": "They climbed the Iron Ridge at dawn.", "model": model,
        "karsilik_sapmasi": {"Iron Ridge": "Demir Sırt"} if kunye else {},
    })


def test_agir_hesap_ayri_surecte_ayni_sonucu_verir():
    # Üründe inceleme listesinin ağır hesabı ayrı süreçte koşar (sunucunun GIL'ini tutmasın).
    glossary.set_term(KITAP, "Iron Ridge", "Demir Sırt")
    _sapmali_bolum(1, "Şafakta Demir Tepe'ye tırmandılar.")
    _sapmali_bolum(2, "Şafakta Demir Tepe'ye tırmandılar.")
    beklenen = sozluk_kapi.karsilik_supheleri(KITAP, {"Iron Ridge"})
    assert beklenen
    assert GERCEK_AYRI_SUREC(KITAP, ["karsilik"], {"Iron Ridge"}) == {"karsilik": json.loads(json.dumps(beklenen))}


def test_karsilik_suphesi_israrli_farkli_karsiligi_raporlar():
    glossary.set_term(KITAP, "Iron Ridge", "Demir Sırt")
    _sapmali_bolum(1, "Şafakta Demir Tepe'ye tırmandılar.")
    _sapmali_bolum(2, "Şafakta Demir Tepe'ye tırmandılar.")
    _sapmali_bolum(3, "Şafakta Demir Tepe'ye tırmandılar.", model="gemini-3.5-flash-lite")
    sonuc = sozluk_kapi.karsilik_supheleri(KITAP)
    assert set(sonuc) == {"Iron Ridge"} and sonuc["Iron Ridge"]["bolumler"] == [1, 2]
    assert sonuc["Iron Ridge"]["tur"] == sozluk_kapi.KARSILIK_SUPHESI


def test_karsilik_suphesi_bugunku_olcutle_yeniden_olcer():
    # Künye "sapma" diyor ama çeviri kayıtlı karşılığı taşıyor: bugünkü ölçüt düşürür.
    glossary.set_term(KITAP, "Iron Ridge", "Demir Sırt")
    _sapmali_bolum(1, "Şafakta Demir Sırt'a tırmandılar.")
    _sapmali_bolum(2, "Şafakta Demir Sırt'a tırmandılar.")
    assert sozluk_kapi.karsilik_supheleri(KITAP) == {}


def test_karsilik_suphesi_inceleme_listesine_girer():
    glossary.set_term(KITAP, "Iron Ridge", "Demir Sırt")
    _sapmali_bolum(1, "Şafakta Demir Tepe'ye tırmandılar.")
    _sapmali_bolum(2, "Şafakta Demir Tepe'ye tırmandılar.")
    liste = {x["source"]: x for x in glossary.inceleme_listesi(KITAP)}
    assert any(n["tur"] == "karsilik_suphesi" for n in liste["Iron Ridge"]["nedenler"])

def test_sozlugu_denetle_geriye_donuk_birlestirme_ve_bicim():
    satirlar = [_m("Fire", "Ateş"), _m("The Fire", "Ateş"), _m("Weaver", "Weaver’s"),
                _m("Devil", "Şeytan"), _m("daemon", "Şeytan")]
    sonuc = sozluk_kapi.sozlugu_denetle(satirlar)
    assert sozluk_kapi.YAKIN_YAZIM in [n["tur"] for n in sonuc["Fire"]]
    assert sozluk_kapi.BICIM in [n["tur"] for n in sonuc["Weaver"]]
    assert sozluk_kapi.KARSILIK_CAKISMASI in [n["tur"] for n in sonuc["daemon"]]


def test_genel_sozcuk_sikligi_kitabin_kaynagindan():
    korpus = "Seven days passed. The seven of them waited. Then the Seven arrived. " * 3
    kucuk, buyuk = sozluk_kapi.genel_sozcuk_sikligi("Seven", korpus)
    assert kucuk == 3 and buyuk == 3
    assert sozluk_kapi.genel_sozcuk_sikligi("Hollow Mountains", korpus) is None


# ---------- sıradan sözcük, küçük harf, -s ile biten adlar (2026-11-24 canlı ölçümü) ----------
def _kaynak_kaydet(metin, kitap=KITAP, no=1):
    cache.save_chapter(f"https://example.test/{kitap}/{no}", dict(
        book_slug=kitap, chapter_no=no, title=str(no), source=metin, translation="x"))


def test_s_ile_biten_ingilizce_ad_cogul_sayilmaz_duzensiz_cogul_sayilir():
    for ad in ("Achilles", "Cronos", "Hellas"):
        assert sozluk_kapi.COGUL_BICIM not in _neden_turleri(ad, ad)
    assert sozluk_kapi.COGUL_BICIM in _neden_turleri("Children", "Children")
    assert sozluk_kapi.COGUL_BICIM in _neden_turleri("Hunters", "Avcılar")


def test_kucuk_harfli_aday_tutulur_rutbe_basamagi_haric():
    assert sozluk_kapi.KUCUK_HARF in _neden_turleri("outskirts", "Varoşlar")
    assert sozluk_kapi.KUCUK_HARF in _neden_turleri("naughty", "yaramaz")
    assert sozluk_kapi.KUCUK_HARF not in _neden_turleri("dormant", "uykuda", tur="rutbe")
    assert sozluk_kapi.KUCUK_HARF not in _neden_turleri("Abyss", "Uçurum")


def test_genel_sozcuk_cogul_ozel_ad_onayini_asar():
    turler = _neden_turleri("Hunters", "Avcılar", genel=(12, 1), cogul_ozel_ad=True)
    assert sozluk_kapi.GENEL_SOZCUK in turler and sozluk_kapi.COGUL_BICIM not in turler


def test_rutbe_basamagi_siradan_sozcuk_sayilmaz():
    # Canlı: `Divine -> İlahi`, `Cursed -> Lanetli` küçük harfle de sık geçer ama rütbedir.
    assert sozluk_kapi.GENEL_SOZCUK not in _neden_turleri("Divine", "İlahi", genel=(40, 30), tur="rutbe")


def test_kitapta_siradan_sozcuk_olan_aday_tutulur_ad_olan_gecer():
    metin = ("Well, the south wind blew. The well was deep, so he went south. "
             "Sunny looked at the Abyss. The well dried. Well, south again. ") * 3
    _kaynak_kaydet(metin)
    assert set(sozluk_kapi.genel_sozcukler(KITAP, ["Well", "South", "Abyss", "Iron Hall"])) == {"Well", "South"}
    glossary.merge_terms(KITAP, {"Well": "Kuyu", "Abyss": "Uçurum"}, "auto", 1)
    assert json.loads(_satir("Well")["kapi"])[0]["tur"] == sozluk_kapi.GENEL_SOZCUK
    assert "Well" not in glossary.ceviri_sozlugu(KITAP)
    assert "Abyss" in glossary.ceviri_sozlugu(KITAP)


def test_genel_sozcuk_sayaci_yeni_bolumle_tazelenir(monkeypatch):
    monkeypatch.setattr(sozluk_kapi, "TAZELIK_SN", 0.0)
    _kaynak_kaydet("Sunny met the Hand. The Hand nodded.", no=1)
    assert sozluk_kapi.genel_sozcukler(KITAP, ["Hand"]) == {}
    _kaynak_kaydet("He raised his hand. " * 6, no=2)
    assert "Hand" in sozluk_kapi.genel_sozcukler(KITAP, ["Hand"])


def test_sayac_genel_sozcuk_sikligi_ile_ayni_sayar():
    metin = ("Well, the south wind blew. Then Well said: the well! Moon and the moon. "
             "“Well,” he said. WELL done, well. ") * 3
    _kaynak_kaydet(metin)
    sayac = sozluk_kapi.kitap_sayaci(KITAP)
    for w in ("Well", "Moon", "south"):
        assert tuple(sayac.get(w.casefold(), (0, 0))) == sozluk_kapi.genel_sozcuk_sikligi(w, metin)


def test_okuma_yolu_sayaci_beklemez_arka_planda_kurar():
    import time
    _kaynak_kaydet("The well was deep. " * 6)
    assert sozluk_kapi.genel_sozcukler(KITAP, ["Well"], bekle=False) == {}  # hazır değil: bekleme yok
    for _ in range(100):
        if not sozluk_kapi._KURULUYOR:
            break
        time.sleep(0.05)
    assert "Well" in sozluk_kapi.genel_sozcukler(KITAP, ["Well"], bekle=False)


# ---------- parçalardan kurulan ad ----------
def _r(kaynak, hedef, tur=None):
    return {"source": kaynak, "target": hedef, "tur": tur}


def test_sayi_ile_kayitli_rutbenin_duz_birlesimi_parcali_addir():
    mevcut = [_r("Tier", "Kademe", "rutbe"), _r("Category", "Kategori", "rutbe"), _r("Rib", "Kaburga", "yer")]
    assert sozluk_kapi.parcali_ad("Third Tier", "Üçüncü Kademe", mevcut)
    assert sozluk_kapi.parcali_ad("Category One", "Birinci Kategori", mevcut)
    assert not sozluk_kapi.parcali_ad("Third Tier", "Üçüncü Basamak", mevcut)  # farklı karşılık
    assert not sozluk_kapi.parcali_ad("First Rib", "Birinci Kaburga", mevcut)  # rütbe değil: gerçek yer adı


def test_aynen_kalan_ad_ile_kayitli_unvan_parcali_addir():
    mevcut = [_r("Night", "Night", "kisi"), _r("Saint", "Aziz", "diger"), _r("Sunny", "Sunny", "kisi")]
    assert sozluk_kapi.parcali_ad("Night Saint", "Night Azizi", mevcut)
    assert not sozluk_kapi.parcali_ad("Night Saint", "Gece Azizi", mevcut)
    assert not sozluk_kapi.parcali_ad("Sunny Night", "Sunny Night", mevcut)  # iki ad: unvan yok
    assert not sozluk_kapi.parcali_ad("Hermit Saint of Godgrave", "Münzevi Aziz", mevcut)


def test_parcali_aday_sozluge_hic_yazilmaz():
    glossary.terimi_yaz(KITAP, "Tier", "Kademe", tur="rutbe")
    assert glossary.merge_terms(KITAP, {"Third Tier": "Üçüncü Kademe"}, "auto", 3) == {}
    assert _satir("Third Tier") is None


def test_inceleme_ornekleri_turkce_tek_cumle():
    # Kullanıcı kararı (2026-11-24): örnek Türkçe ve yalnız terimin geçtiği cümle.
    satir = {"source": "Dread Wolf", "target": "Dehşet Kurdu", "kaynak_cumle": None, "first_chapter": 379,
             "dogrulama_notu": json.dumps({"baglamlar": [
                 {"id": "379:1:ab", "metin": "The pack ran. A Dread Wolf howled. Night fell."}]})}
    ceviriler = {379: ["İlk paragraf.", "Sürü koştu. Bir Dehşet Kurdu'nun uluması duyuldu. Gece çöktü."]}
    ornek = glossary.inceleme_ornekleri(satir, ceviriler)
    assert ornek == [{"bolum": 379, "metin": "Bir Dehşet Kurdu'nun uluması duyuldu.",
                      "vurgu": "Dehşet Kurdu'nun", "dil": "tr"}]
    # 2026-12-14: Türkçede bulunamazsa İngilizce cümle GÖSTERİLMEZ, kart alıntısız kalır.
    assert glossary.inceleme_ornekleri(satir, {379: ["x", "Sürü koştu."]}) == []
    # Başka bölümdeki geçiş alıntı olmaz: kayıt 379'da eklendi.
    assert glossary.inceleme_ornekleri(satir, {380: ["Bir Dehşet Kurdu geldi."]}) == []


def test_gorulme_esigi_ikinci_bolume_kadar_aday_gizli(monkeypatch):
    """2026-12-15: otomatik aday iki FARKLI bölümde önerilmeden incelemeye ve doğrulamaya girmez."""
    monkeypatch.setattr(glossary, "bekleme_acik", lambda: True)
    glossary.merge_terms(KITAP, {"Gloom Spire": "Kasvet Kulesi"}, chapter_no=5)
    r = _satir("Gloom Spire")
    assert r["durum"] == glossary.TUTULDU and json.loads(r["oneri_bolumleri"]) == [5]
    assert glossary.esik_altinda(r)
    assert "Gloom Spire" not in {x["source"] for x in glossary.inceleme_listesi(KITAP)}
    glossary.merge_terms(KITAP, {"Gloom Spire": "Kasvet Kulesi"}, chapter_no=5)  # aynı bölüm sayılmaz
    assert glossary.esik_altinda(_satir("Gloom Spire"))
    glossary.merge_terms(KITAP, {"Gloom Spire": "Kasvet Kulesi"}, chapter_no=6)
    r = _satir("Gloom Spire")
    assert json.loads(r["oneri_bolumleri"]) == [5, 6] and not glossary.esik_altinda(r)
    assert r["surum"] == 1  # sayım prompt alanı değil
    assert "Gloom Spire" in {x["source"] for x in glossary.inceleme_listesi(KITAP)}
    # Eşikten önceki eski kayıt (sayım yok) ve elle eklenen kayıt eşiğe tabi değil.
    assert not glossary.esik_altinda({"origin": "auto", "durum": glossary.TUTULDU, "oneri_bolumleri": None})
    glossary.merge_terms(KITAP, {"Ash Gate": "Kül Kapısı"}, origin="manual", chapter_no=7)
    assert _satir("Ash Gate")["oneri_bolumleri"] is None
