"""UYGULAMA HATALARI: bu testler bugünkü kodda DÜŞER. Projeye eklenmedi."""
import threading

import pytest
from core import cache, glossary, jobs, kalip_kurali, kitap_profili, library


def _kitap(slug, url):
    cache.save_chapter(url, {
        "book_slug": slug, "book_title": slug, "title": "B1", "chapter_no": 1, "translation": "x",
        "next_url": None, "prev_url": None, "detected_names": [], "chunk_count": 1})
    library.upsert_book(slug, slug, url, "B1", 1)


@pytest.fixture
def birlesik():
    _kitap("src", "uS")
    _kitap("dst", "uD")
    glossary.set_term("src", "Saint", "Azize")
    glossary.yasaklari_yaz("src", "Saint", ["Aziz"])
    kod = glossary.tur_ekle("src", "Gemi")
    glossary.politikalari_yaz("src", {kod: "ingilizce"})
    kalip_kurali.kural_kaydet("src", {"desen": "x", "gerekli": [], "yasak": ["y"], "aciklama": "a"})
    kitap_profili.yaz("src", "anlatici", "deneme")
    assert glossary.yasaklar("src") and glossary.politikalar("src")
    assert library.merge_books("src", "dst") == "dst"
    return kod


def test_birlestirmede_yasak_karsiliklar_tasinir(birlesik):
    assert "Aziz" in str(glossary.yasaklar("dst"))


def test_birlestirmede_kitaba_eklenen_tur_tasinir(birlesik):
    assert birlesik in [t["kod"] for t in glossary.turler("dst")]


def test_birlestirmede_tur_politikasi_tasinir(birlesik):
    assert glossary.politikalar("dst").get(birlesik) == "ingilizce"


def test_birlestirmede_ceviri_kurallari_tasinir(birlesik):
    assert any(not k["genel"] for k in kalip_kurali.liste("dst")["kurallar"])


def test_birlestirmede_kitap_profili_tasinir(birlesik):
    assert kitap_profili.satirlar("dst")


def test_silinen_kitabin_toplu_cevirisi_durur(monkeypatch):
    _kitap("k", "u1")
    basladi, birak, istenen = threading.Event(), threading.Event(), []

    def sahte(url, api_key, **kw):
        istenen.append(url)
        if url == "u1":
            basladi.set()
            birak.wait(5)
        _kitap("k", url)  # gerçek yol da bölümü ve kitabı kaydeder
        return {"title": url, "cached": False, "next_url": {"u1": "u2", "u2": "u3"}.get(url)}

    monkeypatch.setattr(jobs.pipeline, "get_or_translate", sahte)
    jobs._JOBS.clear()
    is_ = jobs.start_bulk("k", "u1", 3, "anahtar")
    worker = jobs._THREADS[is_]
    assert basladi.wait(5)
    assert library.delete_book("k")
    birak.set()
    worker.join(5)
    assert istenen == ["u1"], "silinen kitap için çeviri sürdü"
