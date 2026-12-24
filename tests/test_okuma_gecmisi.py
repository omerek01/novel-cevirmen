"""Okuma geçmişi, okundu/yeni işareti, bekleme ölçümü ve ayarlardaki durum bölümü (2026-12-24)."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from core import cache, db, jobs, library, media, reading_log, synthetic

GUN = "2026-12-24"


@pytest.fixture()
def c():
    import server

    return TestClient(server.app)


def _bolum(no, slug="kitap"):
    url = f"https://ornek.test/{slug}/{no}"
    cache.save_chapter(url, {"book_slug": slug, "book_title": "Kitap", "title": f"Chapter {no}",
                             "chapter_no": no, "translation": "metin", "source": "text"})
    return url


def test_gecmis_yeniden_eskiye_adlariyla_ve_sayfa_sayfa(c):
    library.upsert_book("kitap", "Gümüş Kule", "u", "B", 1)
    simdi = time.time()
    for no in (1, 2, 3):
        r = c.post("/api/reading-log", json={"day": GUN, "slug": "kitap", "url": _bolum(no), "ts": simdi - 100 + no})
        assert r.json() == {"ok": True}
    ilk = c.get("/api/reading-log", params={"limit": 2}).json()
    assert [(k["bolum_no"], k["bolum"], k["kitap"], k["gun"]) for k in ilk["kayitlar"]] == [
        (3, "Chapter 3", "Gümüş Kule", GUN), (2, "Chapter 2", "Gümüş Kule", GUN)]
    assert ilk["devami"] is True
    son = c.get("/api/reading-log", params={"limit": 2, "atla": 2}).json()
    assert [k["bolum_no"] for k in son["kayitlar"]] == [1] and son["devami"] is False


def test_silinen_bolum_gecmiste_kalir_ama_acilmaz(c):
    url = _bolum(1)
    reading_log.log_read(GUN, "kitap", url)
    cache.delete_chapter(url)
    k = c.get("/api/reading-log").json()["kayitlar"][0]
    assert (k["url"], k["bolum"], k["var"]) == (url, None, False)


def test_bagimsiz_veritabaninda_gecmis_bos_doner(c):
    assert c.get("/api/reading-log").json() == {"kayitlar": [], "devami": False}


def test_cevrimdisi_okuma_kendi_zamaniyla_yazilir_gelecek_zaman_yazilmaz(c):
    """Çevrimdışı okunan bölüm bağlantı gelince gönderilir: gönderildiği an değil okunduğu an geçerli."""
    dun = time.time() - 86400
    reading_log.log_read("2026-12-23", "kitap", "u1", ts=dun)
    reading_log.log_read(GUN, "kitap", "u2", ts=time.time() + 9999)
    ileri, eski = c.get("/api/reading-log").json()["kayitlar"]
    assert abs(eski["ts"] - dun) < 1 and ileri["ts"] <= time.time()


def _isaretler(c):
    return {b["chapter_no"]: (bool(b["okundu"]), b["yeni"])
            for b in c.get("/api/book/kitap/chapters").json()["chapters"]}


def test_okunan_bolum_okundu_sonradan_gelen_bolum_yeni(c):
    u1 = _bolum(1)
    _bolum(2)
    assert _isaretler(c) == {1: (False, False), 2: (False, False)}  # okumaya başlanmadı: hiçbiri yeni değil
    reading_log.log_read(GUN, "kitap", u1)
    u3 = _bolum(3)
    assert _isaretler(c) == {1: (True, False), 2: (False, False), 3: (False, True)}
    cache.save_chapter("https://ornek.test/kitap/2", {"book_slug": "kitap", "chapter_no": 2, "translation": "yeniden"})
    assert _isaretler(c)[2] == (False, False)  # yeniden çevirmek bölümü yeni yapmaz
    reading_log.log_read(GUN, "kitap", u3)
    assert _isaretler(c)[3] == (True, False)


def test_eskiyen_ve_sutun_oncesi_bolum_yeni_sayilmaz(c):
    reading_log.log_read("2026-11-01", "kitap", _bolum(1), ts=time.time() - 60 * 86400)
    _bolum(2)
    _bolum(3)
    conn = db.connect()
    conn.execute("UPDATE chapters SET eklendi = ? WHERE chapter_no = 2", (time.time() - 8 * 86400,))
    conn.execute("UPDATE chapters SET eklendi = NULL WHERE chapter_no = 3")
    conn.commit()
    conn.close()
    assert _isaretler(c) == {1: (True, False), 2: (False, False), 3: (False, False)}


def test_yapistirilan_bolum_de_yeni_sayilir(c):
    ilk = synthetic.append_chapter("kitap", "Kitap", "Bir", "text")
    reading_log.log_read(GUN, "kitap", ilk["url"])
    synthetic.append_chapter("kitap", "Kitap", "İki", "text")
    assert _isaretler(c) == {1: (True, False), 2: (False, True)}


def test_bekleme_olculdugu_gunden_beri_okuma_suresiyle_birlikte_doner(c):
    def hiz(gun, n):
        reading_log.log_speed(f"oturum-{n:04d}", gun, "kitap", f"u{n}", "serbest", 3000, 460, 600_000, True)

    hiz("2026-12-10", 1)  # ölçüm başlamadan önceki okuma karşılaştırmaya girmez
    assert c.get("/api/reading-speed/stats", params={"day": GUN}).json()["bekleme"] is None
    hiz("2026-12-20", 2)
    for i, (gun, ms) in enumerate([("2026-12-20", 30_000), ("2026-12-22", 90_000), (GUN, 60_000)]):
        r = c.post("/api/reading-wait", json={"day": gun, "slug": "kitap", "url": f"u{i}", "ms": ms})
        assert r.json() == {"ok": True}
    assert c.get("/api/reading-speed/stats", params={"day": GUN}).json()["bekleme"] == {
        "bas_gun": "2026-12-20", "sayi": 3, "toplam_ms": 180_000, "ortanca_ms": 60_000, "okuma_ms": 600_000}


def test_bekleme_gecersiz_girdiyi_reddeder_kitapla_birlikte_silinir(c):
    iyi = {"day": GUN, "slug": "kitap", "url": "u", "ms": 5000}
    for bozuk in ({"day": "dün"}, {"ms": -1}, {"ms": 86_400_001}, {"slug": ""}, {"url": ""}):
        assert c.post("/api/reading-wait", json={**iyi, **bozuk}).status_code == 422, bozuk
    library.upsert_book("kitap", "Kitap", "u", "B", 1)
    c.post("/api/reading-wait", json=iyi)
    library.delete_book("kitap")
    assert reading_log.bekleme_ozeti(GUN) is None


def test_durum_bekleyen_isleri_ve_veri_boyutunu_soyler(c):
    library.upsert_book("kitap", "Gümüş Kule", "u", "B", 1)
    _bolum(1)
    media.write_bytes("kitap", "s.png", b"x" * 5000)
    for no, (slug, hal) in enumerate([("kitap", "paused"), ("biten", "done")]):
        jobs._persist({"id": f"is{no}", "slug": slug, "start_url": "u", "count": 10, "done": 4, "translated": 4,
                       "state": hal, "message": "", "next_url": None, "updated_at": time.time(),
                       "type": "bulk", "params": None})
    r = c.get("/api/settings/durum")
    assert r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["isler"] == [{"kitap": "Gümüş Kule", "durum": "paused", "done": 4, "total": 10}]
    assert d["bolum"] == 1 and d["gorsel_bayt"] == 5000 and d["veritabani_bayt"] > 0


def test_yepyeni_veritabanina_eszamanli_ilk_baglantilar_kilitlenmez(tmp_path, monkeypatch):
    hatalar = []

    def baglan(kapi):
        try:
            kapi.wait()
            db.connect().close()
        except Exception as exc:  # noqa: BLE001 - her hata sınamayı düşürür
            hatalar.append(repr(exc))

    for i in range(20):
        monkeypatch.setenv("NOVEL_DB_PATH", str(tmp_path / f"{i}.db"))
        kapi = threading.Barrier(4)
        isler = [threading.Thread(target=baglan, args=(kapi,)) for _ in range(4)]
        for t in isler:
            t.start()
        for t in isler:
            t.join()
    assert not hatalar
