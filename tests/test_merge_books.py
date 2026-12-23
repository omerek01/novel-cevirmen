"""library.merge_books: bölüm + sözlük taşıma, alias çözümü, zincir düzleme."""
import pytest

from core import cache, glossary, kalip_kurali, karakter_defteri, kitap_profili, library, reading_log, varlik_grafigi


def _seed_book(slug, url):
    cache.save_chapter(url, {
        "book_slug": slug, "book_title": slug.title(), "title": "B1",
        "chapter_no": 1, "translation": "x", "next_url": None, "prev_url": None,
        "detected_names": [], "chunk_count": 1,
    })
    library.upsert_book(slug, slug.title(), url, "B1", 1)


def test_merge_moves_chapters_and_glossary():
    _seed_book("src", "uSrc")
    _seed_book("dst", "uDst")
    glossary.set_term("src", "Sky", "Gökyüzü")

    canonical = library.merge_books("src", "dst")

    assert canonical == "dst"
    # bölüm dst'ye taşındı
    assert any(c["url"] == "uSrc" for c in cache.list_chapters("dst"))
    # sözlük dst'ye taşındı
    assert glossary.get_glossary("dst").get("Sky") == "Gökyüzü"
    assert glossary.get_glossary("src") == {}
    # src kitabı listeden kalktı
    assert library.get_book("src") is None
    # src slug'ı artık dst'ye çözülüyor
    assert library.resolve_slug("src") == "dst"


def test_merge_preserves_existing_dst_glossary():
    _seed_book("src", "uSrc")
    _seed_book("dst", "uDst")
    glossary.set_term("src", "Name", "KaynakKarşılık")
    glossary.set_term("dst", "Name", "HedefKarşılık")  # dst düzenlemesi korunmalı

    library.merge_books("src", "dst")

    assert glossary.get_glossary("dst")["Name"] == "HedefKarşılık"


def test_merge_into_alias_follows_to_canonical():
    _seed_book("a", "uA")
    _seed_book("b", "uB")
    _seed_book("c", "uC")
    library.merge_books("a", "b")  # a -> b
    # b'yi c'ye birleştir; a artık c'ye çözülmeli (zincir düzlenir)
    library.merge_books("b", "c")
    assert library.resolve_slug("a") == "c"
    assert library.resolve_slug("b") == "c"


def test_merge_noop_on_same_or_empty():
    assert library.merge_books("x", "x") == "x"
    assert library.merge_books("", "y") == "y"


def test_delete_book_removes_chapters_glossary_and_row():
    _seed_book("gid", "uGid")
    glossary.set_term("gid", "Sky", "Gökyüzü")
    assert library.delete_book("gid") is True
    assert library.get_book("gid") is None
    assert cache.list_chapters("gid") == []
    assert glossary.get_glossary("gid") == {}


def test_delete_empty_book_and_unknown():
    # Bölümü olmayan kitap (mükerrer içe aktarım kalıntısı) da silinebilir.
    library.upsert_book("bos", "Boş", "uBos", "B1", 1)
    assert library.delete_book("bos") is True
    assert library.get_book("bos") is None
    # Bilinmeyen kitap → False (endpoint bunu 404'e çevirir).
    assert library.delete_book("yok-boyle-kitap") is False


def test_delete_book_clears_alias():
    _seed_book("s1", "uS1")
    _seed_book("s2", "uS2")
    library.merge_books("s1", "s2")  # s1 -> s2 alias
    library.delete_book("s2")
    # Kanonik gidince alias da kalkar; s1 artık kendine çözülür (sarkık alias yok).
    assert library.resolve_slug("s1") == "s1"


def test_merge_sozlugun_kosul_ve_kokenini_tasir():
    """Birleştirme yalnız (kaynak, karşılık) taşıyordu: koşul (prompt'ta kural) ve
    köken sessizce kayboluyordu — birleşen kitabın rütbe terimi ertesi bölümde
    ünlemleri de "Ulu!" yapardı."""
    _seed_book("src", "uSrc")
    _seed_book("dst", "uDst")
    glossary.merge_terms("src", {"Great": "Ulu"}, "auto", 12, {"Great": "Ulu bir canavar."})
    glossary.set_kosul("src", "Great", "yalnız rütbe")

    library.merge_books("src", "dst")

    satir = {r["source"]: r for r in glossary.get_glossary_rows("dst")}["Great"]
    assert satir["kosul"] == "yalnız rütbe"
    assert satir["first_chapter"] == 12
    assert satir["origin"] == "auto"
    assert satir["kaynak_cumle"] == "Ulu bir canavar."


def test_merge_yazim_varyanti_hedefte_ikinci_satir_acmaz():
    _seed_book("src", "uSrc")
    _seed_book("dst", "uDst")
    glossary.set_term("dst", "Ore Empire", "Ork İmparatorluğu")
    glossary.set_term("src", "OreEmpire", "Maden İmparatorluğu")

    library.merge_books("src", "dst")

    assert glossary.get_glossary("dst") == {"Ore Empire": "Ork İmparatorluğu"}
    assert glossary.get_glossary("src") == {}


def _tum_semalari_kur():
    """Uygulamanın kurduğu her tablo: modüller şemayı tembel kurar (`_connect`)."""
    import importlib
    import pkgutil

    import core

    for m in pkgutil.iter_modules(core.__path__):
        try:
            mod = importlib.import_module(f"core.{m.name}")
        except ImportError:
            continue
        kur = getattr(mod, "_connect", None)
        if callable(kur):
            try:
                kur().close()
            except Exception:  # şeması olmayan modül (_connect başka iş yapıyor)
                pass


def _tohum_satir(conn, tablo, slug):
    """book_slug'ı `slug` olan, NOT NULL sütunları sahte değerle dolu bir satır."""
    sutunlar = conn.execute(f"PRAGMA table_info({tablo})").fetchall()
    rowid_pk = [s for s in sutunlar if s[5]]
    rowid_pk = rowid_pk[0][1] if len(rowid_pk) == 1 and "INT" in (rowid_pk[0][2] or "").upper() else None
    adlar, degerler = [], []
    for _cid, ad, tur, notnull, varsayilan, pk in sutunlar:
        if ad == "book_slug":
            adlar.append(ad)
            degerler.append(slug)
        elif (notnull or pk) and varsayilan is None and ad != rowid_pk:
            adlar.append(ad)
            degerler.append(0 if any(t in (tur or "").upper() for t in ("INT", "REAL")) else f"x-{ad}")
    conn.execute(f"INSERT INTO {tablo} ({', '.join(adlar)}) VALUES ({', '.join('?' * len(adlar))})",
                 degerler)


def test_delete_book_kitaba_bagli_hicbir_satir_ve_medya_birakmaz():
    """Silinen kitabın defteri, grafiği, profili, özetleri kalıyordu; aynı roman yeniden
    eklenince (slug başlıktan türer) eski bağlam yeni kitabın çeviri istemine sızıyordu."""
    import sqlite3

    from core import db, media

    _seed_book("gid", "uGid")
    _tum_semalari_kur()
    conn = sqlite3.connect(db.db_path())
    tablolar = [t for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
                if "book_slug" in {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}]
    assert len(tablolar) > 20, tablolar
    for t in tablolar:
        if not conn.execute(f"SELECT 1 FROM {t} WHERE book_slug = 'gid'").fetchone():
            _tohum_satir(conn, t, "gid")
    conn.commit()
    conn.close()
    media.write_bytes("gid", "src-1", b"\x89PNG")

    assert library.delete_book("gid")

    conn = sqlite3.connect(db.db_path())
    kalan = [t for t in tablolar
             if conn.execute(f"SELECT COUNT(*) FROM {t} WHERE book_slug = 'gid'").fetchone()[0]]
    conn.close()
    assert kalan == []
    assert not (media.media_root() / "gid").exists()


# ---------- birleştirme: kitaba bağlı her şey taşınır, çakışmada hedef kazanır ----------
def _baglan():
    import sqlite3

    from core import db

    return sqlite3.connect(db.db_path())


def _kitap_tablolari(conn):
    return [t for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            if "book_slug" in {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}]


@pytest.fixture
def birlesik():
    _seed_book("src", "uS")
    _seed_book("dst", "uD")
    glossary.set_term("src", "Saint", "Azize")
    glossary.yasaklari_yaz("src", "Saint", ["Aziz"])
    kod = glossary.tur_ekle("src", "Gemi")
    glossary.politikalari_yaz("src", {kod: "ingilizce"})
    kalip_kurali.kural_kaydet("src", {"desen": "x", "gerekli": [], "yasak": ["y"], "aciklama": "a"})
    kitap_profili.yaz("src", "anlatici", "deneme")
    assert kitap_profili.profil("dst") is None  # okunan profil bellekte tutulur, taşıma onu tazelemeli
    assert library.merge_books("src", "dst") == "dst"
    return kod


def test_birlestirmede_okurun_kitap_ayarlari_tasinir(birlesik):
    assert glossary.yasaklar("dst") == {"Saint": ["Aziz"]}
    assert birlesik in [t["kod"] for t in glossary.turler("dst")]
    assert glossary.politikalar("dst") == {birlesik: "ingilizce"}
    assert [k["desen"] for k in kalip_kurali.liste("dst")["kurallar"] if not k["genel"]] == ["x"]
    assert kitap_profili.profil("dst") == {"anlatici": "deneme"}


def test_birlestirme_kitaba_bagli_hicbir_satiri_geride_birakmaz():
    """Elle tutulan tablo listesi yeni tabloyu unutuyordu: 21 tablo eski adreste kalıyordu."""
    _seed_book("src", "uS")
    _seed_book("dst", "uD")
    _tum_semalari_kur()
    conn = _baglan()
    tablolar = _kitap_tablolari(conn)
    for t in tablolar:
        if not conn.execute(f"SELECT 1 FROM {t} WHERE book_slug = 'src'").fetchone():
            _tohum_satir(conn, t, "src")
    conn.commit()
    conn.close()
    reading_log.log_read("2026-12-23", "src", "uS")

    library.merge_books("src", "dst")

    conn = _baglan()
    kalan = [t for t in tablolar if conn.execute(f"SELECT 1 FROM {t} WHERE book_slug = 'src'").fetchone()]
    # Sözlük kaydı olmayan yazım ve ek anlam satırı sahipsizdir, taşınmaz; sayım sıfırdan yapılır.
    gelmeyen = {t for t in tablolar
                if not conn.execute(f"SELECT 1 FROM {t} WHERE book_slug = 'dst'").fetchone()}
    assert conn.execute("SELECT slug FROM reading_log").fetchall() == [("dst",)]
    conn.close()
    assert kalan == []
    assert gelmeyen <= {"sozluk_yazim", "sozluk_anlam", "sozluk_kullanim"}


def test_birlestirmede_cakisan_ayarda_hedef_kazanir():
    _seed_book("src", "uS")
    _seed_book("dst", "uD")
    for slug, karsilik, yasak, kural, gerekli in (
            ("src", "Azize", "Aziz", "ingilizce", ["kaynak"]), ("dst", "Aziz", "Ermiş", "turkce", ["hedef"])):
        glossary.set_term(slug, "Saint", karsilik)
        glossary.yasaklari_yaz(slug, "Saint", [yasak])
        glossary.politikalari_yaz(slug, {"kisi": kural})
        kalip_kurali.kural_kaydet(slug, {"desen": "x", "gerekli": gerekli, "yasak": [], "aciklama": "a"})
    kitap_profili.yaz("dst", "anlatici", "hedef", origin="model")
    kitap_profili.yaz("src", "anlatici", "kaynak", origin="manual")  # elle yazılan normalde üstün gelir

    library.merge_books("src", "dst")

    # Kaynağın yasağı hedefin KENDİ karşılığını yasaklardı ("Aziz" yaz, "Aziz" yazma).
    assert glossary.yasaklar("dst") == {"Saint": ["Ermiş"]}
    assert glossary.politikalar("dst") == {"kisi": "turkce"}
    assert [k["gerekli"] for k in kalip_kurali.liste("dst")["kurallar"] if not k["genel"]] == [["hedef"]]
    assert kitap_profili.profil("dst") == {"anlatici": "hedef"}


def test_birlestirmede_hedefteki_aday_kaynagin_onayli_profilini_silmez():
    _seed_book("src", "uS")
    _seed_book("dst", "uD")
    kitap_profili.yaz("src", "anlatici", "onaylı", origin="model")
    kitap_profili.yaz("dst", "anlatici", "öneri", origin="model", durum="aday")
    library.merge_books("src", "dst")
    assert kitap_profili.profil("dst") == {"anlatici": "onaylı"}


def test_birlestirmede_kaynakta_gizlenen_hazir_tur_hedefte_gizlenmez():
    _seed_book("src", "uS")
    _seed_book("dst", "uD")
    glossary.tur_sil("src", "nesne")
    glossary.tur_adlandir("src", "orgut", "Klan")
    glossary.terimi_yaz("dst", "Sword", "Kılıç", tur="nesne")
    library.merge_books("src", "dst")
    assert {t["kod"]: t["ad"] for t in glossary.turler("dst")} == glossary.TUR_ADLARI


def test_birlestirmede_defter_hedefteki_kisiye_baglanir_ve_iki_kez_girmez():
    """İki kitapta da kayıtlı adın kimliği hedefinkidir; ikisinde de işlenmiş bölümün defteri hedefinkidir."""
    _seed_book("src", "uS")
    _seed_book("dst", "uD")
    glossary.set_term("src", "Sunny", "Sunny")
    glossary.set_term("dst", "Sunny", "Sunny")
    kimlik = {s: glossary.get_glossary_rows(s)[0]["kimlik"] for s in ("src", "dst")}
    karakter_defteri._connect().close()
    conn = _baglan()
    for slug, bolumler in (("src", (1, 2)), ("dst", (1,))):
        for b in bolumler:
            conn.execute("INSERT INTO defter_isleme (book_slug, bolum, durum, updated_at) VALUES (?, ?, 'tamam', 1)",
                         (slug, b))
            conn.execute("INSERT INTO defter_iddia (book_slug, bolum, tur, ozne_ad, ozne_kimlik, gecerli, created_at)"
                         " VALUES (?, ?, 'varlik', ?, ?, 1, 1)", (slug, b, slug, kimlik[slug]))
    conn.commit()
    conn.close()

    library.merge_books("src", "dst")

    conn = _baglan()
    satirlar = conn.execute("SELECT bolum, ozne_ad, ozne_kimlik FROM defter_iddia WHERE book_slug = 'dst' "
                            "ORDER BY bolum").fetchall()
    conn.close()
    assert satirlar == [(1, "dst", kimlik["dst"]), (2, "src", kimlik["dst"])]


def test_silinen_kitabin_profili_bellekte_kalmaz():
    _seed_book("gid", "uGid")
    kitap_profili.yaz("gid", "anlatici", "eski")
    assert kitap_profili.profil("gid")
    library.delete_book("gid")
    assert kitap_profili.profil("gid") is None


def test_takma_adi_baska_kitaba_giden_kopya_silinince_oteki_kitap_kalir():
    """"Web'den devam" sitenin adresini asıl kitaba bağlar. O adreste ayrı bir kopya da varsa kopyayı
    silmek asıl kitabı ve sözlüğünü siliyordu."""
    from fastapi.testclient import TestClient

    import server

    _seed_book("asil", "uA")
    _seed_book("kopya", "uK")
    library.set_alias("kopya", "asil")
    glossary.set_term("asil", "Sky", "Gökyüzü")
    assert TestClient(server.app).delete("/api/book/kopya").json() == {"ok": True}
    assert [b["slug"] for b in library.list_books()] == ["asil"]
    assert glossary.get_glossary("asil") == {"Sky": "Gökyüzü"}
    assert library.resolve_slug("kopya") == "asil"  # web'den devam bağı kopmaz


def test_birlestirmede_anlam_sayimi_sifirdan_yapilir():
    """"Sayıldı" işareti taşınırsa öteki kitabın bölümlerinde her terim yeni sanılır ve model çağrısı açar."""
    from core import anlam_nobeti

    _seed_book("src", "uS")
    _seed_book("dst", "uD")
    anlam_nobeti._connect().close()
    conn = _baglan()
    for slug in ("src", "dst"):
        for bolum in (anlam_nobeti.TABAN, 1):
            conn.execute("INSERT INTO sozluk_kullanim (book_slug, kimlik, bolum) VALUES (?, ?, ?)", (slug, slug, bolum))
    conn.commit()
    conn.close()
    library.merge_books("src", "dst")
    conn = _baglan()
    assert conn.execute("SELECT COUNT(*) FROM sozluk_kullanim").fetchone() == (0,)
    conn.close()


@pytest.mark.parametrize("kaynak, hedef", [("kopya", "shadow-slave"), ("shadow-slave", "asil")])
def test_koddaki_profil_birlestirmede_onayli_sayilir(kaynak, hedef):
    """Shadow Slave profili veritabanında değil koddadır: hedefse korunmalı, kaynaksa taşınmalı."""
    kod = varlik_grafigi.KITAP_PROFILLERI["shadow-slave"]
    alan = next(iter(kod))
    _seed_book(kaynak, "uS")
    _seed_book(hedef, "uD")
    oteki = kaynak if hedef == "shadow-slave" else hedef
    kitap_profili.yaz(oteki, alan, ["ötekinin değeri"])
    library.merge_books(kaynak, hedef)
    beklenen = kod if hedef == "shadow-slave" else {**kod, alan: ("ötekinin değeri",)}
    assert kitap_profili.profil(hedef, varlik_grafigi.KITAP_PROFILLERI) == beklenen


def test_birlestirmede_onaysiz_aday_okurun_kaydini_dusurmez():
    _seed_book("src", "uS")
    _seed_book("dst", "uD")
    glossary.set_term("src", "Saint", "Azize")
    glossary.set_kosul("src", "Saint", "yalnız rütbe")
    glossary.yasaklari_yaz("src", "Saint", ["Aziz"])
    glossary.set_term("dst", "Saint", "Aziz", origin="auto")
    conn = _baglan()
    conn.execute("UPDATE glossary SET durum = 'tutuldu' WHERE book_slug = 'dst'")
    conn.commit()
    conn.close()
    library.merge_books("src", "dst")
    [satir] = glossary.get_glossary_rows("dst")
    assert (satir["target"], satir["kosul"], satir["durum"]) == ("Azize", "yalnız rütbe", None)
    assert glossary.yasaklar("dst") == {"Saint": ["Aziz"]}


def test_birlestirme_yazma_kilidini_bastan_alir(monkeypatch):
    """Okuyup sonra yazmaya geçerse, o sırada çeviri de yazınca beklemeden "database is locked" verir.
    Ölçüm (2026-12-23, sürekli yazan bağlantıyla 20 deneme): kilit sonradan alınınca 13 hata, baştan alınınca 0."""
    _seed_book("src", "uS")
    _seed_book("dst", "uD")
    asil, komutlar = library._connect, []

    def izlenen():
        conn = asil()
        conn.set_trace_callback(komutlar.append)
        return conn

    monkeypatch.setattr(library, "_connect", izlenen)
    library.merge_books("src", "dst")
    assert komutlar[0] == "BEGIN IMMEDIATE"
