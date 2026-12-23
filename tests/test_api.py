"""HTTP katmanı: fetch/çeviri gerektirmeyen endpoint'ler (TestClient).

/api/chapter ve /api/.../bulk başlatma Playwright+Gemini çağırdığı için burada
test edilmez; konum, kütüphane listesi ve iş durumu endpoint'leri kapsanır.
"""
import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402


def _client():
    import server  # env (NOVEL_DB_PATH) fixture tarafından ayarlandıktan sonra import
    return TestClient(server.app)


def test_books_empty():
    res = _client().get("/api/books")
    assert res.status_code == 200
    assert res.json() == {"books": []}


def test_position_roundtrip_via_api():
    from core import library

    library.upsert_book("s", "Kitap", "u1", "B1", 1)
    client = _client()
    res = client.post("/api/book/s/position", json={"url": "u1", "ratio": 0.55})
    assert res.status_code == 200 and res.json()["ok"] is True

    books = client.get("/api/books").json()["books"]
    assert abs(books[0]["current_ratio"] - 0.55) < 1e-9


def test_bulk_status_not_found():
    res = _client().get("/api/bulk/yokboyle")
    assert res.status_code == 404


def test_bulk_stop_unknown_returns_false():
    res = _client().post("/api/bulk/yokboyle/stop")
    assert res.status_code == 200 and res.json()["ok"] is False


def test_book_job_empty():
    res = _client().get("/api/book/yok/job")
    assert res.status_code == 200
    assert res.json() == {"job": None}


def test_clearance_refresh_is_mocked_offline(monkeypatch):
    import server

    monkeypatch.setattr(server, "refresh_clearance", lambda: {"ok": True, "mode": "test"})
    res = _client().post("/api/clearance/refresh")
    assert res.status_code == 200
    assert res.json() == {"ok": True, "mode": "test"}


def test_delete_chapter_clears_reading_position():
    """DELETE /api/chapter: bölüm silinir; 'kaldığın yer' o bölümse temizlenir."""
    from core import cache, library

    cache.save_chapter("uSil", {
        "book_slug": "s", "book_title": "K", "title": "B2", "chapter_no": 2,
        "translation": "x", "next_url": None, "prev_url": None,
        "detected_names": [], "chunk_count": 1,
    })
    library.upsert_book("s", "K", "uSil", "B2", 2)
    client = _client()

    res = client.delete("/api/chapter", params={"url": "uSil"})
    assert res.status_code == 200 and res.json()["ok"] is True
    assert cache.get_chapter("uSil") is None
    book = library.get_book("s")
    assert book["current_url"] is None  # devam-et işareti silinen bölümü göstermez
    assert book["chapter_no"] is None

    # Olmayan bölüm: sessiz, ok=False (hata değil).
    res = client.delete("/api/chapter", params={"url": "yok"})
    assert res.status_code == 200 and res.json()["ok"] is False


def test_chapter_endpoint_maps_typed_errors_to_error_class(monkeypatch):
    """Frontend hata kartı error_class'a dallanır: 502/503 + doğru sınıf adı."""
    import server
    from core.fetch import CloudflareChallenge, FetchError
    from core.translate import TranslateError

    client = _client()

    def _raise(exc):
        def fake(url, api_key, refresh=False, want_source=False, **kw):
            raise exc
        return fake

    monkeypatch.setattr(server, "API_KEY", "anahtar")

    monkeypatch.setattr(
        server.pipeline, "get_or_translate", _raise(CloudflareChallenge("cf"))
    )
    res = client.get("/api/chapter", params={"url": "u1"})
    assert res.status_code == 502
    assert res.json()["detail"]["error_class"] == "CloudflareChallenge"

    monkeypatch.setattr(
        server.pipeline, "get_or_translate",
        _raise(FetchError("Kaynak site yanıt vermiyor (HTTP 522).")),
    )
    res = client.get("/api/chapter", params={"url": "u1"})
    assert res.status_code == 502
    assert res.json()["detail"]["error_class"] == "OriginError"

    monkeypatch.setattr(
        server.pipeline, "get_or_translate", _raise(FetchError("içerik yok"))
    )
    res = client.get("/api/chapter", params={"url": "u1"})
    assert res.status_code == 502
    assert res.json()["detail"]["error_class"] == "FetchError"

    monkeypatch.setattr(
        server.pipeline, "get_or_translate", _raise(TranslateError("model hata"))
    )
    res = client.get("/api/chapter", params={"url": "u1"})
    assert res.status_code == 503
    assert res.json()["detail"]["error_class"] == "TranslateError"

    # HİÇBİR anahtar yoksa TranslateError 500'e düşer (kurulum hatası, geçici değil).
    # Ölçüt tek bir değişken DEĞİL, anahtar HAVUZU. Anahtar değişkenleri AÇIKÇA ve
    # TÜRETİLEREK siliniyor: `server` importu `.env`i pytest sürecine yüklüyor, adları
    # tek tek yazmak testi geliştiricinin makinesine bağımlı kılardı.
    from core import translate as _t
    for _ad in _t.anahtar_degiskenleri():
        monkeypatch.delenv(_ad, raising=False)
    monkeypatch.setattr(server, "API_KEY", None)
    res = client.get("/api/chapter", params={"url": "u1"})
    assert res.status_code == 500

    # Ortamda duran İKİNCİ anahtar da kurulumu tamamlar → 503 (geçici hata).
    # `server.API_KEY` hâlâ None: kapı tek değişkene bakıyor olsaydı burada
    # yanıltıcı bir 500 dönerdi.
    monkeypatch.setenv("GEMINI2_API_KEY", "ikinci-anahtar")
    res = client.get("/api/chapter", params={"url": "u1"})
    assert res.status_code == 503
    assert res.json()["detail"]["error_class"] == "TranslateError"


def test_reading_log_endpoint_dedups_per_day():
    """POST /api/reading-log: günde bölüm başına bir kayıt; istatistik yansır."""
    client = _client()
    body = {"day": "2026-07-18", "slug": "s", "url": "u1"}
    res = client.post("/api/reading-log", json=body)
    assert res.status_code == 200 and res.json()["ok"] is True
    res = client.post("/api/reading-log", json=body)
    assert res.status_code == 200 and res.json()["ok"] is False  # tekrar → no-op

    res = client.get("/api/stats", params={"day": "2026-07-18"})
    assert res.status_code == 200
    assert res.json() == {"today": 1, "total": 1}
    # Başka gün: bugün 0, toplam kalır (raf altı satır "TOPLAM 1" der).
    res = client.get("/api/stats", params={"day": "2026-07-19"})
    assert res.json() == {"today": 0, "total": 1}


def test_book_status_endpoint():
    """POST /api/book/{slug}/status: durum yazılır; books yanıtında görünür."""
    from core import library

    library.upsert_book("s", "K", "u1", "B1", 1)
    client = _client()

    res = client.post("/api/book/s/status", json={"status": "bitti"})
    assert res.status_code == 200 and res.json() == {"ok": True, "status": "bitti"}
    books = client.get("/api/books").json()["books"]
    assert books[0]["status"] == "bitti"

    # Geçersiz durum → 400 (frontend iyimser güncellemeyi geri alır).
    res = client.post("/api/book/s/status", json={"status": "rafta"})
    assert res.status_code == 400
    # Bilinmeyen kitap → 404.
    res = client.post("/api/book/yok/status", json={"status": "bitti"})
    assert res.status_code == 404


def test_books_default_status_okunuyor():
    """Eski satırlar (status NULL) yanıtla 'okunuyor' olarak döner."""
    from core import library

    library.upsert_book("s", "K", "u1", "B1", 1)
    books = _client().get("/api/books").json()["books"]
    assert books[0]["status"] == "okunuyor"


def test_static_shell_served_with_no_cache():
    """Kabuk bayatlaması koruması: statik dosyalar (sw.js dahil) no-cache ile
    servis edilir → tarayıcı her seferinde ETag'le doğrular; /api'ye dokunulmaz."""
    client = _client()
    for path in ("/", "/sw.js", "/app.js"):
        res = client.get(path)
        assert res.status_code == 200
        assert res.headers.get("cache-control") == "no-cache"
    res = client.get("/api/books")
    assert res.headers.get("cache-control") != "no-cache"


def test_medya_ucu_medya_klasorunun_disina_cikmaz():
    """Veritabanı medya klasörünün hemen yanındadır; adres oynayarak indirilememeli."""
    from core import cache, db, media

    cache.list_chapters("k")  # veritabanı dosyası oluşsun
    media.write_bytes("k", "sayfa.png", b"\x89PNG")
    kardes = media.media_root().with_name("media-yedek")  # adı "media" ile BAŞLAYAN komşu
    kardes.mkdir()
    (kardes / "gizli.txt").write_text("gizli", encoding="utf-8")
    client = _client()

    assert client.get("/media/k/sayfa.png").content == b"\x89PNG"
    for yol in (
        f"..%2F{db.db_path().name}", f"k%2F..%2F..%2F{db.db_path().name}",
        f"..%5C{db.db_path().name}", "..%2Fmedia-yedek%2Fgizli.txt",
        str(db.db_path()).replace("\\", "%5C").replace("/", "%2F"),
    ):
        assert client.get(f"/media/{yol}").status_code == 404, yol


def test_kitap_silme_ucu_birlesik_kitabi_eski_adresinden_de_siler():
    from core import cache, library

    for slug, url in (("eski", "uE"), ("asil", "uA")):
        cache.save_chapter(url, {
            "book_slug": slug, "book_title": slug, "title": "B1", "chapter_no": 1,
            "translation": "x", "next_url": None, "prev_url": None,
            "detected_names": [], "chunk_count": 1,
        })
        library.upsert_book(slug, slug, url, "B1", 1)
    library.merge_books("eski", "asil")
    client = _client()

    assert client.delete("/api/book/eski").json() == {"ok": True}
    assert cache.get_chapter("uE") is None and cache.get_chapter("uA") is None
    assert client.delete("/api/book/asil").status_code == 404


def test_iptal_ucu_suren_ceviriyi_durdurur_ve_yeni_istegi_bekletmez(monkeypatch):
    """İptal düğmesi: süren işlem durur, bölüm hemen yeniden istenebilir."""
    import pytest

    import server
    from core import api_durum, pipeline

    url = "https://ornek.test/iptal"
    client = _client()
    monkeypatch.setitem(pipeline._FLIGHTS, url, object())
    server._PREFETCH_INFLIGHT.add(url)
    try:
        with api_durum.islem("okuma", url):
            api_durum.canli_guncelle(model="m")
            r = client.post("/api/chapter/iptal", json={"url": url})
            assert r.json() == {"ok": True, "iptal": True}
            with pytest.raises(api_durum.Iptal):
                api_durum.iptal_kontrol()
        assert url not in pipeline._FLIGHTS
        assert url not in server._PREFETCH_INFLIGHT
    finally:
        server._PREFETCH_INFLIGHT.discard(url)
    assert client.post("/api/chapter/iptal", json={"url": url}).json()["iptal"] is False
