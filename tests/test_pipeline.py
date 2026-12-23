"""pipeline: önbellek seçimi ve çek-çevir-kaydet yan etkileri."""
import pytest

from core import api_durum, cache, glossary, library, pipeline


def _cached(url="u1", source=None):
    cache.save_chapter(url, {
        "book_slug": "roman",
        "book_title": "Example Novel",
        "title": "Chapter 1",
        "chapter_no": 1,
        "translation": "Eski çeviri",
        "source": source,
        "next_url": "u2",
        "prev_url": None,
        "detected_names": ["Alice"],
        "chunk_count": 1,
    })


def _chapter():
    return {
        "book_slug": "roman",
        "book_title": "Example Novel",
        "title": "Chapter 1",
        "chapter_no": 1,
        "text": "Source text",
        "next_url": "u2",
        "prev_url": None,
    }


def _translation():
    return {
        "translation": "Yeni çeviri",
        "source": "Alice met Bob.",
        "detected_names": ["Alice", "Bob"],
        "chunk_count": 1,
    }


def test_cache_hit_needs_no_key_or_network(monkeypatch):
    _cached()
    monkeypatch.setattr(pipeline, "fetch_chapter", lambda url, **kw: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: (_ for _ in ()).throw(AssertionError()))

    result = pipeline.get_or_translate("u1", None)

    assert result["cached"] is True
    assert result["translation"] == "Eski çeviri"


def test_refresh_bypasses_cache(monkeypatch):
    _cached()
    calls = []
    monkeypatch.setattr(pipeline, "fetch_chapter", lambda url, **kw: calls.append(url) or _chapter())
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())

    result = pipeline.get_or_translate("u1", "anahtar", refresh=True)

    assert calls == ["u1"]
    assert result["cached"] is False
    assert result["translation"] == "Yeni çeviri"


def test_want_source_hizasiz_bolumu_yeniden_cevirmez(monkeypatch):
    # 2026-12-14 (2167): kaynak istemek okunan çeviriyi sessizce değiştirmez.
    _cached(source=None)
    monkeypatch.setattr(pipeline, "fetch_chapter", lambda *a, **kw: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: (_ for _ in ()).throw(AssertionError()))

    result = pipeline.get_or_translate("u1", "anahtar", want_source=True)

    assert result["cached"] is True
    assert not result.get("source")


def test_fresh_translate_updates_cache_library_and_glossary(monkeypatch):
    monkeypatch.setattr(pipeline, "fetch_chapter", lambda url, **kw: _chapter())
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())

    result = pipeline.get_or_translate("u1", "anahtar")

    assert result["cached"] is False
    assert cache.get_chapter("u1")["translation"] == "Yeni çeviri"
    assert library.get_book("roman")["current_url"] == "u1"
    assert glossary.get_glossary("roman") == {"Alice": "Alice", "Bob": "Bob"}


def test_background_translate_keeps_reading_position(monkeypatch):
    """Toplu iş bölüm hazırlarken 'kaldığın yer' İLERLEMEZ (okuma bozulmaz)."""
    library.upsert_book("roman", "Example Novel", "u1", "Chapter 1", 1)
    ch2 = _chapter() | {"title": "Chapter 2", "chapter_no": 2, "next_url": "u3"}
    monkeypatch.setattr(pipeline, "fetch_chapter", lambda url, **kw: ch2)
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())

    result = pipeline.get_or_translate("u2", "anahtar", background=True)

    assert result["cached"] is False
    assert cache.get_chapter("u2")["translation"] == "Yeni çeviri"  # bölüm hazır
    book = library.get_book("roman")
    assert book["current_url"] == "u1"  # okuma konumu yerinde
    assert book["chapter_no"] == 1


def test_background_cache_hit_keeps_reading_position(monkeypatch):
    """Önbellekten dönen toplu bölüm de konumu ilerletmez."""
    library.upsert_book("roman", "Example Novel", "u1", "Chapter 1", 1)
    _cached(url="u5")

    pipeline.get_or_translate("u5", None, background=True)

    assert library.get_book("roman")["current_url"] == "u1"


def test_background_translate_adds_missing_book(monkeypatch):
    """Kitap kütüphanede hiç yoksa toplu iş yine de görünür kılar."""
    monkeypatch.setattr(pipeline, "fetch_chapter", lambda url, **kw: _chapter())
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())

    pipeline.get_or_translate("u1", "anahtar", background=True)

    assert library.get_book("roman") is not None


def test_background_fetch_uses_bulk_priority(monkeypatch):
    """background=True çekimi düşük öncelikle (priority='bulk') yapar."""
    seen = {}

    def fake_fetch(url, **kw):
        seen.update(kw)
        return _chapter()

    monkeypatch.setattr(pipeline, "fetch_chapter", fake_fetch)
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())

    pipeline.get_or_translate("u1", "anahtar", background=True)
    assert seen.get("priority") == "bulk"

    # İlk çağrı bölümü önbelleğe KAYNAĞIYLA yazdı; sade `refresh` artık siteye
    # inmiyor (aşağıdaki testler). Öncelik kuralını görmek için indirmeyi zorla.
    seen.clear()
    pipeline.get_or_translate("u1", "anahtar", refresh=True, refetch=True)
    assert seen.get("priority") == "interactive"


# ---------- "yeniden çevir" siteye inmiyor ----------
# Ölçülen vaka: Shadow Slave 1. bölüm "yeniden çevir" 1-2 dakika sürdü. `refresh`
# önbelleği atlayınca doğrudan Playwright + Cloudflare'e iniyordu; oysa kullanıcı
# genellikle SÖZLÜĞÜ değiştirmiş oluyor ve İngilizce kaynak aynı kalıyor.


def test_yeniden_cevir_onbellekteki_kaynaktan_cevirir(monkeypatch):
    """Kaynak önbellekte varsa `refresh` web'e HİÇ gitmemeli."""
    _cached(source="Cached source text")
    monkeypatch.setattr(
        pipeline, "fetch_chapter",
        lambda url, **kw: (_ for _ in ()).throw(AssertionError("siteye inildi")),
    )
    gorulen = {}

    def sahte_ceviri(text, **kw):
        gorulen["text"] = text
        return _translation()

    monkeypatch.setattr(pipeline, "translate_chapter", sahte_ceviri)

    sonuc = pipeline.get_or_translate("u1", "anahtar", refresh=True)

    assert gorulen["text"] == "Cached source text"  # önbellekteki kaynak çevrildi
    assert sonuc["translation"] == "Yeni çeviri"


def test_refetch_siteye_inmeye_zorlar(monkeypatch):
    """Kaynağın KENDİSİ bozuksa ("Bölüm Boş" kartı) indirme şart."""
    _cached(source="Cached source text")
    cagrildi = []
    monkeypatch.setattr(
        pipeline, "fetch_chapter", lambda url, **kw: cagrildi.append(url) or _chapter()
    )
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())

    pipeline.get_or_translate("u1", "anahtar", refresh=True, refetch=True)

    assert cagrildi == ["u1"]


def test_hizalamasiz_onbellek_siteye_iner(monkeypatch):
    """Hizalama tutmadıysa `source` NULL — çevrilecek kaynak yok, indirmek gerekir."""
    _cached(source=None)
    cagrildi = []
    monkeypatch.setattr(
        pipeline, "fetch_chapter", lambda url, **kw: cagrildi.append(url) or _chapter()
    )
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())

    pipeline.get_or_translate("u1", "anahtar", refresh=True)

    assert cagrildi == ["u1"]


def test_onbellekte_olmayan_bolum_yine_indirilir(monkeypatch):
    """Kendini seçen dal: kayıt yoksa `_onbellek_kaynagi` None döner, akış fetch'e düşer."""
    cagrildi = []
    monkeypatch.setattr(
        pipeline, "fetch_chapter", lambda url, **kw: cagrildi.append(url) or _chapter()
    )
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())

    pipeline.get_or_translate("yeni-url", "anahtar")

    assert cagrildi == ["yeni-url"]


def test_onbellek_yolu_gezinme_bilgisini_tasir(monkeypatch):
    """Bu yol next/prev'i önbellekten TAŞIR, tazelemez — tazeleme `refresh_metadata`nın işi."""
    _cached(source="Cached source text")
    monkeypatch.setattr(
        pipeline, "fetch_chapter",
        lambda url, **kw: (_ for _ in ()).throw(AssertionError("siteye inildi")),
    )
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())

    sonuc = pipeline.get_or_translate("u1", "anahtar", refresh=True)

    assert sonuc["next_url"] == "u2"


# ---------- uç sözleşmesi: refetch pipeline'a ULAŞIYOR mu ----------
# Bayrak uçta düşerse davranış sessizce eski hâline döner ("yeniden çevir" yine
# siteye iner) ve bunu yalnız süre farkından anlarız — o yüzden sabitleniyor.


def _api(monkeypatch):
    import pytest

    pytest.importorskip("httpx")
    import server

    monkeypatch.setattr(server, "API_KEY", "test-key")
    return server


def test_uc_refetch_bayragini_gecirir(monkeypatch):
    server = _api(monkeypatch)
    from fastapi.testclient import TestClient

    gorulen = {}
    monkeypatch.setattr(
        server.pipeline, "get_or_translate",
        lambda *a, **k: gorulen.update(k) or {"translation": "ç"},
    )
    istemci = TestClient(server.app)

    istemci.get("/api/chapter", params={"url": "u1", "refresh": 1})
    assert gorulen["refetch"] is False       # varsayılan: önbellekteki kaynaktan

    gorulen.clear()
    istemci.get("/api/chapter", params={"url": "u1", "refresh": 1, "refetch": 1})
    assert gorulen["refetch"] is True        # zorlanınca siteye iner



def test_yan_is_hatasi_odenmis_ceviriyi_kaybettirmez(monkeypatch):
    """Sözlük işleme / süre dökümü kayıttan ÖNCE koşuyor; biri patlarsa (kilitli DB)
    çeviri yine kaydedilmeli — yoksa her yeniden deneme çeviriyi baştan öder."""
    import sqlite3

    from core import ceviri_asamalari

    def kilitli(*a, **k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(pipeline, "fetch_chapter", lambda url, **kw: _chapter())
    monkeypatch.setattr(pipeline, "translate_chapter", lambda *a, **k: _translation())
    monkeypatch.setattr(pipeline, "_sozluge_isle", kilitli)
    monkeypatch.setattr(pipeline, "_uyum_denetimi", kilitli)
    monkeypatch.setattr(ceviri_asamalari, "sure_dokumu", kilitli)

    result = pipeline.get_or_translate("u1", "anahtar")

    assert result["translation"] == "Yeni çeviri"
    assert cache.get_chapter("u1")["translation"] == "Yeni çeviri"


def _ceviri_surerken(monkeypatch, olay):
    """Uçuştaki çeviri: `olay` model çalışırken olur (çeviri dakikalar sürer)."""
    monkeypatch.setattr(pipeline, "fetch_chapter", lambda url, **kw: _chapter())

    def ceviri(*a, **k):
        olay()
        return _translation()

    monkeypatch.setattr(pipeline, "translate_chapter", ceviri)


def test_ceviri_surerken_birlesen_kitap_rafa_geri_gelmez(monkeypatch):
    _cached("u0")
    library.upsert_book("roman", "Example Novel", "u0", "Chapter 0", 0)
    library.upsert_book("asil", "Asıl Kitap", "a1", "Chapter 1", 1)
    _ceviri_surerken(monkeypatch, lambda: library.merge_books("roman", "asil"))

    result = pipeline.get_or_translate("u1", "anahtar", background=True)

    assert result["book_slug"] == "asil"
    assert [(b["slug"], b["title"]) for b in library.list_books()] == [("asil", "Asıl Kitap")]
    assert "u1" in [c["url"] for c in cache.list_chapters("asil")]
    assert glossary.get_glossary("roman") == {} and "Bob" in glossary.get_glossary("asil")


def test_ceviri_surerken_silinen_kitap_iz_birakmaz(monkeypatch):
    cache.save_chapter("u0", {**_chapter(), "translation": "x", "next_url": "u1",
                              "detected_names": [], "chunk_count": 1})
    library.upsert_book("roman", "Example Novel", "u0", "Chapter 0", 0)
    _ceviri_surerken(monkeypatch, lambda: library.delete_book("roman"))

    with pytest.raises(api_durum.Iptal), api_durum.islem("prefetch", "u1"):
        pipeline.get_or_translate("u1", "anahtar", background=True)

    assert library.list_books() == [] and cache.get_chapter("u1") is None
    assert glossary.get_glossary("roman") == {}  # terimler de yazılmaz


@pytest.mark.parametrize("olay", ["sil", "birlestir"])
def test_webden_devam_surerken_silinen_ya_da_birlesen_kitap_rafa_gelmez(monkeypatch, olay):
    _cached("u0")
    library.upsert_book("roman", "Example Novel", "u0", "Chapter 0", 0)
    library.upsert_book("asil", "Asıl Kitap", "a1", "Chapter 1", 1)
    _ceviri_surerken(monkeypatch, lambda: library.delete_book("roman") if olay == "sil"
                     else library.merge_books("roman", "asil"))
    if olay == "sil":
        with pytest.raises(pipeline.TranslateError, match="silin"):
            pipeline.fetch_into_book("https://site/9", "roman", "anahtar")
    else:
        pipeline.fetch_into_book("https://site/9", "roman", "anahtar")
    assert [b["slug"] for b in library.list_books()] == ["asil"]
    assert ("https://site/9" in [c["url"] for c in cache.list_chapters("asil")]) is (olay == "birlestir")
