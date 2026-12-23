"""Okurun kendi duraklattığı iş: süren bölüm biter, iş `paused` olur, kaldığı yerden sürer."""
from __future__ import annotations

import time

import pytest

from core import jobs, translate
from test_jobs import clean_job_memory  # noqa: F401 - iş belleği her testte temiz
from test_limit_bekleme import _kayitli_is, _son, ceviri, istemci  # noqa: F401 (fixture)


def _basla(tur, adet):
    urller = [f"u{i + 1}" for i in range(adet)]
    return (jobs.start_bulk("kitap", "u1", adet, "k") if tur == "bulk"
            else jobs.start_retranslate("kitap", urller, "k"))


@pytest.mark.parametrize("tur", ["bulk", "retranslate"])
def test_suren_bolum_biter_kalani_surdurulunce_tamamlanir(ceviri, istemci, tur):
    ceviri.kapi.clear()
    kimlik = _basla(tur, 3)
    ceviri.isciler.get(timeout=5)  # u1 çevriliyor
    assert istemci.post(f"/api/bulk/{kimlik}/pause").json() == {"ok": True}
    s = jobs.get_status(kimlik)
    assert s["state"] == "running" and "duraklatılacak" in s["message"]
    ceviri.kapi.set()
    s = _son(kimlik)
    assert (s["state"], s["done"], s["message"]) == ("paused", 1, "Duraklatıldı, 1 / 3 bitti.")
    jobs._JOBS.clear()  # sunucu yeniden başladı: duraklatılan iş kendiliğinden sürmez
    assert jobs.resume_running("k") == []
    assert jobs.resume(kimlik, "k") is True
    s = _son(kimlik)
    assert (s["state"], s["done"], s["translated"]) == ("done", 3, 3)
    assert ceviri.istekler == ["u1", "u2", "u3"]


@pytest.mark.parametrize("sonra, durum", [("resume", "done"), ("stop", "stopped")])
def test_bolum_bitmeden_vazgecilen_duraklatma(ceviri, sonra, durum):
    ceviri.kapi.clear()
    kimlik = _basla("bulk", 2)
    ceviri.isciler.get(timeout=5)
    jobs.pause(kimlik)
    jobs.resume(kimlik, "k") if sonra == "resume" else jobs.stop(kimlik)
    ceviri.kapi.set()
    assert _son(kimlik)["state"] == durum
    assert ceviri.istekler == (["u1", "u2"] if durum == "done" else ["u1"])


@pytest.mark.parametrize("tur", ["bulk", "retranslate"])
def test_model_mesgulken_duraklatma_beklemenin_bitmesini_beklemez(ceviri, monkeypatch, tur):
    ceviri.engel["u1"] = translate.TranslateError("meşgul")
    uykular = []

    def uyku(sn):
        uykular.append(sn)
        jobs.pause(kimlik)

    asil = jobs._bekle

    def bekle(*a):
        with monkeypatch.context() as m:
            m.setattr(jobs.time, "sleep", uyku)
            return asil(*a)

    monkeypatch.setattr(jobs, "_bekle", bekle)
    with jobs._LOCK:  # `kimlik` atanmadan işçi beklemeye giremesin
        kimlik = _basla(tur, 2)
    s = _son(kimlik)
    assert (s["state"], s["done"], len(uykular)) == ("paused", 0, 1)
    assert ceviri.istekler == ["u1"]


def test_hatayla_biten_isin_eski_duraklatma_istegi_surdurmeyi_kesmez(ceviri):
    ceviri.engel["u1"] = translate.LimitDoldu("resets 5pm")
    ceviri.kapi.clear()
    kimlik = _basla("bulk", 2)
    ceviri.isciler.get(timeout=5)
    jobs.pause(kimlik)
    ceviri.kapi.set()
    assert _son(kimlik)["state"] == "paused"
    ceviri.engel.clear()
    jobs.resume(kimlik, "k")
    assert _son(kimlik)["state"] == "done"


@pytest.mark.parametrize("durum, kod", [("paused", 200), ("done", 409), ("stopped", 409), (None, 404)])
def test_duraklatma_ucu_surmeyen_iste(istemci, durum, kod):
    if durum:
        _kayitli_is(state=durum)
    assert istemci.post("/api/bulk/is/pause").status_code == kod
    if durum:
        assert jobs.get_status("is")["state"] == durum


@pytest.mark.parametrize("tur", ["bulk", "retranslate"])
def test_bekleme_biterken_surdurulen_is_kalici_durmaz(ceviri, monkeypatch, tur):
    """Bekleme duraklatma için kesildi, karar yazılmadan okur sürdürdü: iş `stopped` olmamalı."""
    ceviri.engel["u1"] = translate.TranslateError("meşgul")
    asil = jobs._bekle

    def bekle(kimlik, saniye):
        jobs.pause(kimlik)
        sonuc = asil(kimlik, saniye)
        ceviri.engel.clear()
        jobs.resume(kimlik, "k")
        return sonuc

    monkeypatch.setattr(jobs, "_bekle", bekle)
    s = _son(_basla(tur, 2))
    assert (s["state"], s["done"], s["translated"]) == ("done", 2, 2)


def test_iscisi_olmus_is_hemen_duraklar():
    """Yoksa "Bu bölüm bitince duraklatılacak…" sonsuza dek ekranda kalırdı."""
    _kayitli_is(state="running")
    assert jobs.pause("is") is True
    assert jobs.get_status("is")["state"] == "paused"


def test_bekleyen_is_budanmaz_yerini_yenisine_birakan_budanir():
    _kayitli_is("yerine_yenisi_gelen", slug="a", updated_at=1)
    _kayitli_is("yeni", slug="a", state="done", updated_at=2)
    _kayitli_is("bekleyen", slug="b", updated_at=3)
    for no in range(jobs._MAX_JOBS):
        _kayitli_is(f"j{no}", slug=f"k{no}", state="done", updated_at=10 + no)
    jobs._prune()
    assert [jobs.get_status(k) is not None for k in ("bekleyen", "yerine_yenisi_gelen", "yeni", "j0", "j1")] == [
        True, False, False, False, True]


def test_yeni_is_baslayinca_bekleyen_eskisi_bir_daha_one_cikmaz(ceviri):
    """Kitabın işi sorulunca eski iş dönseydi "Kalanı sürdür" kartı geri gelirdi."""
    _kayitli_is("eski")
    ceviri.kapi.clear()
    yeni = _basla("bulk", 1)
    assert jobs.get_book_job("kitap")["id"] == yeni
    ceviri.kapi.set()
    _son(yeni)
    assert jobs.get_book_job("kitap")["id"] == yeni


def test_ekranda_gorunmeyen_eski_hata_bekleyen_isi_ortmez():
    simdi = time.time()
    _kayitli_is("bekleyen", updated_at=simdi - 26 * 3600)
    _kayitli_is("hatali", type="paste-import", state="error", updated_at=simdi - 25 * 3600)
    assert jobs.get_book_job("kitap")["id"] == "bekleyen"
    _kayitli_is("hatali", type="paste-import", state="error", updated_at=simdi - 3600)
    assert jobs.get_book_job("kitap")["id"] == "hatali"
