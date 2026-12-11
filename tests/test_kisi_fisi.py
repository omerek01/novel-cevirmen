"""Kişi fişi (2026-12-11): bir kişinin adları, ad türleri, geçerlilik ve spoiler gizleme."""
from __future__ import annotations

from fastapi.testclient import TestClient

from core import glossary, library, varlik_grafigi as vg

KITAP = "shadow-slave"


def _kur():
    kayitlar = {  # kaynak: (karşılık, tür, ilk bölüm)
        "Anvil": ("Anvil", "kisi", 367), "Warden": ("Muhafız", None, 2152),
        "King of Swords": ("Kılıçların Kralı", "rutbe", 1108), "Guardian": ("Muhafız", "rutbe", 492),
        "Mordret": ("Mordret", "kisi", 900), "Secret": ("Sır", "kisi", 3000),
    }
    for kaynak, (hedef, _, _) in kayitlar.items():
        glossary.set_term(KITAP, kaynak, hedef)
    conn = glossary._connect()
    for kaynak, (_, tur, bolum) in kayitlar.items():
        conn.execute("UPDATE glossary SET tur = ?, first_chapter = ? WHERE book_slug = ? AND source = ?",
                     (tur, bolum, KITAP, kaynak))
    conn.commit()
    conn.close()
    return vg.DugumCozucu(KITAP).coz


def _fis(k, bolum=None):
    return vg.kisi_fisi(KITAP, k("Anvil"), bolum)


def test_ad_baglanir_tur_degisir_ve_kaldirilir():
    k = _kur()
    vg.bag_ekle(KITAP, k("Anvil"), "takma_adi", k("Warden"), 2152, "x", "model", 0.8)  # aday öneri
    assert [o["source"] for o in _fis(k)["oneriler"]] == ["Warden"]

    vg.ad_bagla(KITAP, k("Anvil"), k("Warden"), "donem_adi", 2153, baslangic=2152, donem=" Geçmiş  hayat ")
    fis = _fis(k)
    assert fis["oneriler"] == []  # aynı çiftin öteki türdeki önerisi reddedildi
    [ad] = fis["adlar"]
    assert (ad["source"], ad["target"], ad["tur"], ad["tur_ad"]) == ("Warden", "Muhafız", "donem_adi", "Dönem adı")
    assert (ad["baslangic"], ad["bitis"], ad["donem"]) == (2152, None, "Geçmiş hayat")

    # Düzenleme: bitiş eklenir, sonra None ile temizlenir.
    vg.ad_bagla(KITAP, k("Anvil"), k("Warden"), "donem_adi", 2153, baslangic=2152, bitis=2160, donem="Geçmiş hayat")
    assert _fis(k)["adlar"][0]["bitis"] == 2160
    vg.ad_bagla(KITAP, k("Anvil"), k("Warden"), "donem_adi", 2153, baslangic=2152)
    assert _fis(k)["adlar"][0]["bitis"] is None

    # Kaldırma reddeder; model önerisi geri gelmez, elle bağlama diriltir (geri al).
    assert vg.ad_bagini_kaldir(KITAP, k("Anvil"), k("Warden")) >= 1
    assert _fis(k)["adlar"] == []
    assert vg.bag_ekle(KITAP, k("Anvil"), "takma_adi", k("Warden"), 2152, "x", "model") is False
    vg.ad_bagla(KITAP, k("Anvil"), k("Warden"), "donem_adi", 2153)
    assert [a["source"] for a in _fis(k)["adlar"]] == ["Warden"]


def test_karar_verilmis_cift_sorulmaz_ayni_ad_tek_soru():
    k = _kur()
    vg.ad_bagla(KITAP, k("Anvil"), k("Warden"), "donem_adi", 2152)
    # Onaydan sonra gelen ters yönlü model önerisi aynı çift için: sorulmaz.
    vg.bag_ekle(KITAP, k("Warden"), "takma_adi", k("Anvil"), 2160, "y", "model", 0.8)
    # Aynı ada iki türde öneri: tek soru, listedeki sayı da 1.
    vg.bag_ekle(KITAP, k("Anvil"), "takma_adi", k("King of Swords"), 1108, "z", "model", 0.8)
    vg.bag_ekle(KITAP, k("Anvil"), "unvani", k("King of Swords"), 1108, "z", "model", 0.8)
    assert [o["source"] for o in _fis(k)["oneriler"]] == ["King of Swords"]
    assert {x["source"]: x["oneri"] for x in vg.kisiler(KITAP)}["Anvil"] == 1

    # Öneriyi kabul edip geri almak: yeniden öneri olur (reddedilmiş sayılmaz).
    vg.ad_bagla(KITAP, k("Anvil"), k("King of Swords"), "unvani", 1108)
    assert _fis(k)["oneriler"] == []
    assert vg.ad_bagini_kaldir(KITAP, k("Anvil"), k("King of Swords"), oneriye=True) == 2
    assert [o["source"] for o in _fis(k)["oneriler"]] == ["King of Swords"]
    assert [a["source"] for a in _fis(k)["adlar"]] == ["Warden"]


def test_ozel_tur_eklenir_ve_listede_gorunur():
    k = _kur()
    vg.ad_bagla(KITAP, k("Anvil"), k("King of Swords"), "ozel:  Eski   lakap ", 1200)
    assert {"kod": "ozel:Eski lakap", "ad": "Eski lakap", "ozel": True} in vg.ad_turleri(KITAP)
    [ad] = _fis(k)["adlar"]
    assert (ad["tur"], ad["tur_ad"]) == ("ozel:Eski lakap", "Eski lakap")
    for yanlis in ("ozel:", "adi", "dusmani"):
        try:
            vg.ad_bagla(KITAP, k("Anvil"), k("Guardian"), yanlis, 1200)
        except ValueError:
            continue
        raise AssertionError(yanlis)


def test_kisiler_listesi_ve_spoiler():
    k = _kur()
    vg.ad_bagla(KITAP, k("Anvil"), k("Warden"), "donem_adi", 2152)
    vg.ad_bagla(KITAP, k("Anvil"), k("King of Swords"), "unvani", 1108)
    kisiler = {x["source"]: x for x in vg.kisiler(KITAP)}
    assert set(kisiler) == {"Anvil", "Mordret", "Secret"}  # Warden ad oldu, ayrı kişi değil
    assert [a["source"] for a in kisiler["Anvil"]["adlar"]] == ["King of Swords", "Warden"]

    # 2000. bölümdeki okur: Warden (2152) ve Secret (3000) gizli.
    kisiler = {x["source"]: x for x in vg.kisiler(KITAP, 2000)}
    assert set(kisiler) == {"Anvil", "Mordret"}
    assert [a["source"] for a in kisiler["Anvil"]["adlar"]] == ["King of Swords"]
    assert [a["source"] for a in _fis(k, 2000)["adlar"]] == ["King of Swords"]
    assert vg.kisi_fisi(KITAP, k("Secret"), 2000) is None


def test_model_istemi_elle_turleri_gormez():
    assert {"asil_adi", "donem_adi", "adi"} <= set(vg.ILISKILER)
    assert not {"asil_adi", "donem_adi", "adi"} & set(vg.MODEL_ILISKILERI)


def test_uc_noktalar():
    import server

    k = _kur()
    library.upsert_book(KITAP, "Shadow Slave", "https://x/ch-2153", "B2153", 2153)
    c = TestClient(server.app)
    r = c.post(f"/api/book/{KITAP}/kisi/ad", json={"kisi": k("Anvil"), "ad_kaynak": "Warden",
                                                    "tur": "donem_adi", "donem": "Geçmiş hayat"})
    assert r.status_code == 200, r.text
    fis = r.json()
    assert fis["bolum"] == 2153 and fis["adlar"][0]["ilk_bolum"] == 2153
    # Sözlük kaynağı sadeleştirir: "King of Swords's" kayıtlı "King of Swords"u bulur.
    r = c.post(f"/api/book/{KITAP}/kisi/ad", json={"kisi": k("Anvil"), "ad_kaynak": "King of Swords's",
                                                    "tur": "unvani"})
    assert r.status_code == 200, r.text
    assert {a["source"] for a in r.json()["adlar"]} == {"Warden", "King of Swords"}
    kisiler = c.get(f"/api/book/{KITAP}/kisiler").json()
    assert "Secret" not in {x["source"] for x in kisiler["kisiler"]}  # konum 2153 < 3000
    assert any(t["kod"] == "donem_adi" for t in kisiler["ad_turleri"])
    assert c.get(f"/api/book/{KITAP}/kisi", params={"kimlik": k("Secret")}).status_code == 404
    assert c.post(f"/api/book/{KITAP}/kisi/ad", json={"kisi": k("Anvil"), "ad": k("Anvil"),
                                                       "tur": "takma_adi"}).status_code == 400
    assert c.post(f"/api/book/{KITAP}/kisi/ad", json={"kisi": k("Anvil"), "ad_kaynak": "Yok",
                                                       "tur": "takma_adi"}).status_code == 404
    r = c.delete(f"/api/book/{KITAP}/kisi/ad", params={"kisi": k("Anvil"), "ad": k("Warden")})
    assert r.json()["kaldirilan"] == 1 and [a["source"] for a in r.json()["adlar"]] == ["King of Swords"]


def test_fis_adlara_ve_onerilere_turkce_ornek_cumle_koyar():
    # 2026-12-11 kullanıcı: ad ve önerilerde İngilizce kanıt değil, çevirideki cümle ve bağlantı.
    import time
    from core import cache
    k = _kur()
    conn = cache._connect()
    for no, tr in ((2152, ["Önce bir şey oldu.", "Sonra Muhafız'ın gözleri parladı. Herkes sustu."]),
                   (2200, ["Muhafız yine geldi."])):
        conn.execute("INSERT INTO chapters (url, book_slug, chapter_no, translation, source_text, created_at) "
                     "VALUES (?, ?, ?, ?, ?, ?)", (f"https://x/{no}", KITAP, no, "\n\n".join(tr), "en", time.time()))
    conn.commit()
    conn.close()
    vg.bag_ekle(KITAP, k("Anvil"), "takma_adi", k("Warden"), 2152, "The Warden's eyes shone.", "model", 0.8)
    [o] = _fis(k)["oneriler"]
    assert o["ornek"] == {"bolum": 2152, "metin": "Sonra Muhafız'ın gözleri parladı.", "vurgu": "Muhafız'ın"}
    vg.ad_bagla(KITAP, k("Anvil"), k("Warden"), "takma_adi", 2152)
    assert _fis(k)["adlar"][0]["ornek"]["bolum"] == 2152
    assert _fis(k, 2100)["kisi"]["ornek"] is None  # okunmamış bölümden cümle gösterilmez
