"""Anlam önerisi (`core.anlam_onerisi`) — çevrimdışı, sahte model.

Metinler testte yazılmış kısa sentetik paragraflardır (gerçek kitap metni değil)."""
from __future__ import annotations

import time

from core import anlam_onerisi as ao
from core import cache, glossary

KITAP = "anlam-kitap"


def _bolum(no, paragraflar, kitap=KITAP):
    conn = cache._connect()
    conn.execute(
        "INSERT INTO chapters (url, book_slug, chapter_no, translation, source_text, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (f"https://y/{kitap}/{no}", kitap, no, "\n\n".join("ç" for _ in paragraflar),
         "\n\n".join(paragraflar), time.time()),
    )
    conn.commit()
    conn.close()


def test_bicim_bes_bicimi_ayirir():
    assert ao.bicim("Saint", "He fed them to ", " and left.", "Saint") == "yalın"
    assert ao.bicim("Saint", "and the ", " was", "Saint") == "artikelli"
    assert ao.bicim("Saint", "and his ", " was", "Saint") == "artikelli"
    assert ao.bicim("Saint", "the ", " Tyris came", "Saint") == "bileşik"
    assert ao.bicim("Saint", "", " was standing.", "Saint") == "cümle başı"
    assert ao.bicim("Saint", "He left. ", " was standing.", "Saint") == "cümle başı"
    assert ao.bicim("saint", "a ", " of old", "Saint") == "küçük harf"


def test_uzun_kayit_ve_cogulu_sayilmaz():
    kap = ao.kapsayan_desenler(["Great", "Great Clan"], "Great")
    g = ao.gecisler("The Great Clans met.\n\nGreat one, he said.", "Great", kap)
    assert [b for b, *_ in g] == ["cümle başı"]


def test_ornek_sec_okur_konumunu_asmaz():
    glossary.set_term(KITAP, "Saint", "Aziz")
    _bolum(1, ["The Saint walked in.", "He bowed to the Saint again."])
    _bolum(2, ["He fed them to Saint and left.", "Saint was standing there."])
    _bolum(3, ["Later, Saint smiled at the saint of old."])
    ornekler = ao.ornek_sec(KITAP, "Saint", 2)
    assert ornekler and all(o["bolum"] <= 2 for o in ornekler)
    assert len({o["bicim"] for o in ornekler}) >= 2
    assert len({o["metin"] for o in ornekler}) == len(ornekler)


def test_toparla_kayitli_karsilik_sabit_ayni_karsiliklar_birlesir():
    veri = {"kayitli": {"ne_zaman": "rütbe", "ornek": 1},
            "diger": [{"ne_zaman": "x", "karsilik": "Habis"}, {"ne_zaman": "kişi", "karsilik": "Kraliçe"},
                      {"ne_zaman": "kişi 2", "karsilik": "kraliçe"}]}
    p = ao.toparla(veri, "Habis", [{"bolum": 3, "bicim": "yalın", "metin": "m"}], korunuyor=False)
    assert [s["karsilik"] for s in p["satirlar"]] == ["Habis", "Kraliçe"]
    assert p["satirlar"][0]["ornek"]["bolum"] == 3 and not p["tek_anlam"]


def test_toparla_gundelik_satir_alt_nota_iner_ve_tek_anlamda_her_yerde():
    p = ao.toparla({"kayitli": {"ne_zaman": "ad"}, "diger": []}, "Aziz", [], korunuyor=False)
    assert p["tek_anlam"] and p["satirlar"][0]["ne_zaman"] == "her yerde"
    p = ao.toparla({"kayitli": {}, "diger": [{"ne_zaman": "sıfat", "karsilik": None, "olasi": ["büyük"]}]},
                   "Habis", [], korunuyor=False)
    assert p["gundelik"][0]["olasi"] == ["büyük"] and len(p["satirlar"]) == 1


def test_toparla_kural1_olasi_kayitli_karsilikla_ayniysa_ayni_anlam():
    p = ao.toparla({"kayitli": {}, "diger": [{"ne_zaman": "g", "karsilik": None, "olasi": ["habis"]}]},
                   "Habis", [], korunuyor=False)
    assert p["tek_anlam"]


def test_toparla_kural2_ingilizce_kayitta_kucuk_harfli_gundelik_atilir():
    o = [{"bolum": 1, "bicim": "küçük harf", "metin": "a queen bee"}]
    p = ao.toparla({"kayitli": {}, "diger": [{"ne_zaman": "g", "karsilik": None, "ornek": 1}]},
                   "Queen", o, korunuyor=True)
    assert p["tek_anlam"]


def test_kapsanmis_mi_dort_kural():
    k = {"target": "Aziz", "kosul": "Sunny yankısı için Saint olacak. Kraliçe değil", "ek": [("Kayıp", "x")]}
    assert ao.kapsanmis_mi("Kayıplar", k, "Saint", "yalın")
    assert ao.kapsanmis_mi("Kraliçe", k, "Saint", "yalın")
    assert ao.kapsanmis_mi("Saint", {**k, "kosul": "İngilizce yazılır"}, "Saint", "yalın")
    assert ao.kapsanmis_mi("Saint", {**k, "kosul": ""}, "Saint", "artikelli")
    assert not ao.kapsanmis_mi("Saint", {**k, "kosul": ""}, "Saint", "yalın")


def test_anlam_onerisi_ucu_sahte_modelle(monkeypatch):
    import json as _json

    from fastapi.testclient import TestClient

    import server
    from core import library, translate

    glossary.set_term(KITAP, "Great", "Habis")
    _bolum(1, ["He reached the Great rank.", "The Great one rose."])
    _bolum(2, ["Great, he muttered."])
    _bolum(9, ["A Great thing from the future."])
    library.upsert_book(KITAP, "Kitap", f"https://y/{KITAP}/2", "2", 2)
    istemler = []

    class Yanit:
        text = _json.dumps({"kayitli": {"ne_zaman": "rütbe olarak", "ornek": 1},
                            "diger": [{"ne_zaman": "aile adı", "karsilik": "Büyük", "ornek": 2}]})

    def sahte(fab, zincir, user, **k):
        istemler.append(user)
        return Yanit(), "m"

    monkeypatch.setattr(translate, "_izli_uret", sahte)
    r = TestClient(server.app).post(f"/api/book/{KITAP}/glossary/anlam-onerisi", json={"source": "Great"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["satirlar"][0]["karsilik"] == "Habis" and v["satirlar"][1]["karsilik"] == "Büyük"
    assert not v["tek_anlam"] and v["son_bolum"] == 2
    assert "future" not in istemler[0]


def test_anlam_onerisi_ucu_bozuk_yanit_hata_doner(monkeypatch):
    from fastapi.testclient import TestClient

    import server
    from core import translate

    glossary.set_term(KITAP, "Great", "Habis")

    class Yanit:
        text = "{bozuk"

    monkeypatch.setattr(translate, "_izli_uret", lambda *a, **k: (Yanit(), "m"))
    r = TestClient(server.app).post(f"/api/book/{KITAP}/glossary/anlam-onerisi", json={"source": "Great"})
    assert r.status_code >= 500
    r = TestClient(server.app).post(f"/api/book/{KITAP}/glossary/anlam-onerisi", json={"source": "Yok"})
    assert r.status_code == 400


def test_anlam_onerisi_ucu_okuma_konumu_yokken_ileriyi_gostermez(monkeypatch):
    from fastapi.testclient import TestClient

    import server
    from core import translate

    glossary.set_term(KITAP, "Great", "Habis")
    _bolum(9, ["A Great thing from the future."])
    istemler = []

    class Yanit:
        text = '{"kayitli": {"ne_zaman": "her yerde", "ornek": null}, "diger": []}'

    monkeypatch.setattr(translate, "_izli_uret", lambda fab, zincir, user, **k: istemler.append(user) or (Yanit(), "m"))
    r = TestClient(server.app).post(f"/api/book/{KITAP}/glossary/anlam-onerisi", json={"source": "Great"})
    assert r.status_code == 200, r.text
    assert "future" not in istemler[0]
