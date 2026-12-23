"""Günlük yedek (`scripts/yedek_al.py`): tek kopya tutulur, yenisi doğrulanmadan eskisi silinmez. Ağ yok."""
import os
import sqlite3
import time
from datetime import date

import pytest

import yedek_al

DUN, BUGUN = date(2026, 12, 22), date(2026, 12, 23)


def _db(yol, bolum=100, terim=100):
    c = sqlite3.connect(yol)
    c.execute("CREATE TABLE chapters (url TEXT)")
    c.execute("CREATE TABLE glossary (source TEXT)")
    c.executemany("INSERT INTO chapters VALUES (?)", [(f"u{i}" * 50,) for i in range(bolum)])
    c.executemany("INSERT INTO glossary VALUES (?)", [(f"t{i}" * 50,) for i in range(terim)])
    c.commit()
    c.close()


def _getiren(**kw):
    return lambda hedef: _db(hedef, **kw)


def _dosyalar(klasor):
    return sorted(p.name for p in klasor.glob("*.db"))


@pytest.fixture
def klasor(tmp_path):
    yedek_al.yedekle(tmp_path, _getiren(), DUN)
    assert _dosyalar(tmp_path) == ["chapters-2026-12-22.db"]
    return tmp_path


def test_yeni_yedek_dogrulaninca_eskisi_silinir(klasor):
    yedek_al.yedekle(klasor, _getiren(bolum=101), BUGUN)
    assert _dosyalar(klasor) == ["chapters-2026-12-23.db"]
    assert yedek_al.say(klasor / "chapters-2026-12-23.db") == {"bölüm": 101, "terim": 100}


def _yarim(hedef):
    _db(hedef)
    with open(hedef, "r+b") as f:
        f.truncate(os.path.getsize(hedef) // 2)  # bağlantı aktarımın ortasında koptu


def _tablosuz(hedef):
    sqlite3.connect(hedef).close()


def _ulasilamaz(hedef):
    raise OSError("ssh: Could not resolve hostname")


@pytest.mark.parametrize("getir", [_yarim, _tablosuz, _ulasilamaz])
def test_bozuk_ya_da_alinamayan_yedek_eskisine_dokunmaz(klasor, getir):
    with pytest.raises((OSError, sqlite3.Error)):
        yedek_al.yedekle(klasor, getir, BUGUN)
    assert [p.name for p in klasor.iterdir()] == ["chapters-2026-12-22.db"]  # yarım dosya da kalmaz


@pytest.mark.parametrize("kw", [{"bolum": 50}, {"terim": 50}])
def test_belirgin_kucuk_yedekte_eski_kopya_saklanir(klasor, kw):
    """Tek kopya var: sunucuda veri kaybolduysa kayıplı hâl sağlam yedeğin yerine geçmemeli."""
    sonuc = yedek_al.yedekle(klasor, _getiren(**kw), BUGUN)
    assert "saklandı" in sonuc
    assert _dosyalar(klasor) == ["chapters-2026-12-22-saklandi.db", "chapters-2026-12-23.db"]
    yedek_al.yedekle(klasor, _getiren(**kw), date(2026, 12, 24))
    assert _dosyalar(klasor) == ["chapters-2026-12-22-saklandi.db", "chapters-2026-12-24.db"]


@pytest.fixture
def calistir(monkeypatch, tmp_path):
    bildirimler, cagrilar = [], []
    monkeypatch.setattr(yedek_al, "bildir", bildirimler.append)

    def kos(getir=_ulasilamaz):
        def sayan(hedef):
            cagrilar.append(hedef)
            getir(hedef)
        monkeypatch.setattr(yedek_al, "sunucudan_al", sayan)
        return yedek_al.main(tmp_path)
    kos.klasor, kos.bildirimler, kos.cagrilar = tmp_path, bildirimler, cagrilar
    return kos


def _yaslandir(klasor, gun):
    for p in klasor.glob("chapters-*.db"):
        os.utime(p, (time.time() - gun * 86400,) * 2)


def test_gunde_bir_kez_alinir(calistir):
    assert calistir(_getiren()) == 0
    assert calistir(_getiren()) == 0
    assert len(calistir.cagrilar) == 1
    _yaslandir(calistir.klasor, 1)
    calistir(_getiren())
    assert len(calistir.cagrilar) == 2 and not calistir.bildirimler


def test_uzun_sure_alinamazsa_gunde_bir_uyarir(calistir):
    calistir(_getiren())
    _yaslandir(calistir.klasor, 2)
    assert calistir() == 1 and not calistir.bildirimler  # bir iki gün kapalı kalmak olağan
    _yaslandir(calistir.klasor, 4)
    assert calistir() == 1 and calistir() == 1
    assert len(calistir.bildirimler) == 1 and "4 gün" in calistir.bildirimler[0]
    assert "resolve" in (calistir.klasor / "durum.txt").read_text(encoding="utf-8")


def test_hic_yedek_yokken_alinamazsa_uyarir(calistir):
    assert calistir() == 1
    assert len(calistir.bildirimler) == 1


def test_yedek_klasoru_depoya_girmez(calistir):
    calistir(_getiren())
    assert (calistir.klasor / ".gitignore").read_text() == "*\n"


def test_ayni_gun_ucuncu_yedek_saklanan_saglam_kopyayi_ezmez(tmp_path):
    for bolum in (100, 50, 40):
        yedek_al.yedekle(tmp_path, _getiren(bolum=bolum), BUGUN)
    assert yedek_al.say(tmp_path / "chapters-2026-12-23-saklandi.db")["bölüm"] == 100
    assert yedek_al.say(tmp_path / "chapters-2026-12-23.db")["bölüm"] == 40


def test_saklanan_kopya_durdukca_her_gun_uyarir(calistir, monkeypatch):
    """Tek pencere süre sınırında kapanabilir; okur sunucudaki kaybı öğrenmeli."""
    calistir(_getiren())
    _yaslandir(calistir.klasor, 4)
    calistir()  # aynı gün başka bir uyarı kapatılmış olsa da
    assert len(calistir.bildirimler) == 1
    calistir(_getiren(bolum=50))
    calistir(_getiren(bolum=50))  # yedek taze: yeniden alınmaz, uyarı günde bir
    assert len(calistir.bildirimler) == 2 and "saklandi" in calistir.bildirimler[1]
    (calistir.klasor / "uyari.txt").write_text("dun")
    calistir(_getiren(bolum=50))
    assert len(calistir.bildirimler) == 3
    next(calistir.klasor.glob("*-saklandi.db")).unlink()  # okur gördü, sildi
    (calistir.klasor / "uyari.txt").write_text("dun")
    calistir(_getiren(bolum=50))
    assert len(calistir.bildirimler) == 3


def test_saat_ileriyken_alinan_yedek_sonrakini_durdurmaz(calistir):
    calistir(_getiren())
    _yaslandir(calistir.klasor, -30)
    calistir(_getiren())
    assert len(calistir.cagrilar) == 2
