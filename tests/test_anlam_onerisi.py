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
