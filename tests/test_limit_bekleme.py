"""Abonelik limiti dolunca iş bekler ve kaybolmaz; önden çeviri boşuna yeniden başlamaz.

Sözleşme: docs/superpowers/specs/2026-12-23-limit-bekleme-ve-model-listesi-design.md (bölüm 1, 2, 4).
Çevrimdışı: çeviri, abonelik programı, uyku ve saat sahtedir.
"""
from __future__ import annotations

import queue
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait

import pytest
from fastapi.testclient import TestClient

import server
from core import api_durum, jobs, settings, synthetic, translate
from core.fetch import FetchError
from test_abonelik import NEON, OPUS, agy, calistir  # noqa: F401 - fikstürler
from test_jobs import _wait, clean_job_memory  # noqa: F401 - iş belleği her testte temiz

LIMIT = "Claude kullanım limiti doldu: You've hit your limit, resets 5pm"


# ---------- 1. limit hatası ayrı sınıf ----------

def _uret(*zincir):
    return translate._generate_with_fallback(None, zincir, "metin", "sistem")


@pytest.mark.parametrize("model, metin, kod", [
    (OPUS, "You've hit your limit, resets 5pm", 429),
    (OPUS, "You've hit your limit, resets 5pm", None),
    (NEON, "You've reached your quota limit. Resets in 3h 12m.", None),
    (NEON, "You have exhausted your quota on this model.", None),
    (NEON, "5-hour usage limit reached", None),
    (NEON, "RESOURCE_EXHAUSTED", None),
    (NEON, "HTTP 429: Too Many Requests", None),
])
def test_abonelik_limiti_ayri_sinif_iletisi_ayni(agy, model, metin, kod):
    agy(is_error=True, result=metin, api_error_status=kod, status="ERROR", error=metin)
    with pytest.raises(translate.LimitDoldu) as hata:
        _uret(model)
    onek = "Claude kullanım limiti doldu: " if model == OPUS else "Gemini aboneliği hatası: "
    assert str(hata.value) == onek + metin
    assert hata.value.tekrar_denebilir is False


@pytest.mark.parametrize("model, yanit, ek", [
    (NEON, None, {"status": "ERROR", "error": "token limit reached"}),
    (NEON, None, {"status": "ERROR", "error": "step limit reached"}),
    (OPUS, None, {"is_error": True, "api_error_status": 400, "result": "Prompt is too long (limit 200000)"}),
    (NEON, None, {"response": '{"translation": "[[1]] Yarım kal'}),
    (NEON, subprocess.TimeoutExpired("agy", 1), {}),
], ids=["token", "adim", "uzun-istek", "kesik", "sure"])
def test_kota_olmayan_hata_limit_sayilmaz(agy, model, yanit, ek):
    """Limit sayılsaydı iş açılmayacak bir kotayı bekler, okur yanlış sebep görürdü."""
    agy(yanit, **ek)
    with pytest.raises(translate.TranslateError) as hata:
        _uret(model)
    assert not isinstance(hata.value, translate.LimitDoldu)


def test_sinifi_zincirin_son_halkasi_belirler(calistir, monkeypatch):
    calistir(is_error=True, result="You've hit your limit, resets 5pm", api_error_status=429)

    def mesgul(*a):
        raise translate._KodluHata(503, "meşgul")

    monkeypatch.setattr(translate, "_akisli_uret", mesgul)
    yedek = "bedrock/google.gemma-4-31b"
    for zincir, limit in (((yedek, OPUS), True), ((OPUS, yedek), False)):
        with pytest.raises(translate.TranslateError) as hata:
            _uret(*zincir)
        assert isinstance(hata.value, translate.LimitDoldu) is limit, zincir


# ---------- 2. iş durumu `paused` ----------

class SahteCeviri:
    """`pipeline.get_or_translate` yerine. `engel`: bölüm -> verilecek hata; `kapi` kapalıyken istek sürer."""

    def __init__(self):
        self.istekler, self.anahtarlar, self.engel = [], [], {}
        self.isciler = queue.Queue()
        self.kapi = threading.Event()
        self.kapi.set()

    def __call__(self, url, api_key, *a, **kw):
        api_durum.canli_guncelle(asama="hazirlik")  # gerçek yol da böyle kaydolur: iptal edilebilir
        self.istekler.append(url)
        self.anahtarlar.append(api_key)
        if kw.get("background"):
            self.isciler.put(threading.current_thread())
        self.kapi.wait(5)
        api_durum.iptal_kontrol()
        if url in self.engel:
            raise self.engel[url]
        sonraki = f"u{int(url[1:]) + 1}" if url[0] == "u" else None
        return {"title": url, "cached": False, "source": "x", "next_url": sonraki}


@pytest.fixture
def ceviri(monkeypatch):
    sahte = SahteCeviri()
    monkeypatch.setattr(jobs.pipeline, "get_or_translate", sahte)
    yield sahte
    sahte.kapi.set()  # düşen testte bekleyen iş parçacığı kalmasın


@pytest.fixture
def uykular(monkeypatch):
    """İş parçacığının beklemeleri: kaydedilir, uyunmaz."""
    kayit, asil = [], time.sleep
    monkeypatch.setattr(time, "sleep", lambda sn: (
        kayit.append if threading.current_thread() in jobs._THREADS.values() else asil)(sn))
    return kayit


@pytest.fixture
def istemci(monkeypatch):
    monkeypatch.setattr(server, "API_KEY", "anahtar")
    return TestClient(server.app)


def _son(kimlik):
    """İşçi kapanınca işin son hâli."""
    isci = jobs._THREADS.get(kimlik)
    if isci:
        isci.join(5)
    return jobs.get_status(kimlik)


def _kayitli_is(kimlik="is", **alanlar):
    jobs._persist({"id": kimlik, "slug": "kitap", "start_url": "u1", "count": 3, "done": 1, "translated": 1,
                   "state": "paused", "message": "m", "next_url": "u2", "type": "bulk", "params": None,
                   "updated_at": time.time()} | alanlar)


def _limit_iletisi(mesaj, sayi):
    return re.search(rf"\b{sayi[0]}\s*/\s*{sayi[1]}\b", mesaj) and "resets 5pm" in mesaj


def test_limitte_is_beklemeden_durur_ilerlemesi_yeniden_baslatmada_kalir(ceviri, uykular):
    ceviri.engel["u3"] = translate.LimitDoldu(LIMIT)
    kimlik = jobs.start_bulk("kitap", "u1", 5, "k")
    _son(kimlik)
    assert ceviri.istekler == ["u1", "u2", "u3"] and uykular == []
    jobs._JOBS.clear()  # sunucu yeniden başladı
    assert jobs.resume_running("k") == []
    s = jobs.get_status(kimlik)
    assert (s["state"], s["done"], s["translated"], s["next_url"]) == ("paused", 2, 2, "u3")
    assert _limit_iletisi(s["message"], (2, 5)), s["message"]


def test_yeniden_ceviride_limit_bolume_hata_yazmaz_surunce_hepsi_tamamlanir(ceviri, uykular):
    ceviri.engel["u2"] = translate.LimitDoldu(LIMIT)
    kimlik = jobs.start_retranslate("kitap", ["u1", "u2", "u3"], "k")
    s = _son(kimlik)
    assert ceviri.istekler == ["u1", "u2"] and uykular == []
    assert (s["state"], s["done"], list(s["params"]["sonuclar"])) == ("paused", 1, ["u1"])
    assert _limit_iletisi(s["message"], (1, 3)), s["message"]
    ceviri.engel.clear()
    assert jobs.resume(kimlik, "k") is True
    s = _son(kimlik)
    assert ceviri.istekler == ["u1", "u2", "u2", "u3"]
    assert (s["state"], s["done"], s["translated"]) == ("done", 3, 3)
    assert {u: r["durum"] for u, r in s["params"]["sonuclar"].items()} == dict.fromkeys(["u1", "u2", "u3"], "tamam")


def test_gercek_zincirdeki_limit_yapistirilan_bolumun_isini_bekletir(calistir, monkeypatch):
    """Limit sınıfı çeviri hattından işe kadar bozulmadan gelmeli; arada sarmalanırsa iş hataya düşer."""
    cagrilar = calistir(is_error=True, result="You've hit your limit, resets 5pm", api_error_status=429)
    monkeypatch.setenv("CEVIRI_ANALIZ", "1")  # üründe açık: ilk model isteği bölüm analizidir
    settings.set(translate.MODEL_AYAR_ANAHTARI, OPUS)
    bolum = synthetic.append_chapter("paste-k", "K", "B1", "One paragraph.")
    s = _son(jobs.start_bulk("paste-k", bolum["url"], 1, "k", job_type="paste-import"))
    assert (s["state"], s["done"], len(cagrilar)) == ("paused", 0, 1)
    assert _limit_iletisi(s["message"], (0, 1)), s["message"]


@pytest.mark.parametrize("hata, durum", [("limit", "paused"), ("site", "error")])
def test_cift_dokunus_tek_isciyle_kaldigi_bolumden_surer(ceviri, hata, durum):
    ceviri.engel["u3"] = translate.LimitDoldu(LIMIT) if hata == "limit" else FetchError("site kapalı")
    kimlik = jobs.start_bulk("kitap", "u1", 4, "k")
    assert _son(kimlik)["state"] == durum
    ceviri.engel.clear()
    ceviri.kapi.clear()  # sürdürülen bölümün çevirisi uzun sürüyor
    with ThreadPoolExecutor(4) as dokunuslar:
        assert list(dokunuslar.map(lambda _: jobs.resume(kimlik, "k"), range(4))) == [True] * 4
    assert jobs.get_status(kimlik)["state"] == "running"
    ceviri.kapi.set()
    s = _son(kimlik)
    assert ceviri.istekler == ["u1", "u2", "u3", "u3", "u4"]
    assert (s["state"], s["done"], s["translated"]) == ("done", 4, 4)


def test_eski_isci_kapanirken_surdurulen_is_askida_kalmaz(monkeypatch, ceviri):
    """`paused` yazıldığında eski iş parçacığı henüz canlıdır. O anda dokunulan iş, yeni işçi
    açılmadığı için "sürüyor" görünüp hiç ilerlemeyebilirdi."""
    asil, durdu, birak = jobs._run, threading.Event(), threading.Event()

    def gec_kapanan(*a):
        asil(*a)
        durdu.set()
        birak.wait(5)

    monkeypatch.setattr(jobs, "_run", gec_kapanan)
    ceviri.engel["u1"] = translate.LimitDoldu(LIMIT)
    kimlik = jobs.start_bulk("kitap", "u1", 1, "k")
    assert durdu.wait(5)
    ceviri.engel.clear()
    with ThreadPoolExecutor(1) as havuz:
        surdurme = havuz.submit(jobs.resume, kimlik, "k")
        wait([surdurme], timeout=0.3)  # eski işçiyi bekleyen çözüm de geçerlidir
        birak.set()
        assert surdurme.result(5) is True
    _wait(kimlik, {"done"})


@pytest.mark.parametrize("tur, surer", [("bulk", False), ("retranslate", True)])
def test_ayni_turde_baska_is_surerken_eski_is_surdurulmez(ceviri, tur, surer):
    """Aynı kitapta iki toplu iş yarışırsa bölümler iki kez çevrilir."""
    ceviri.engel["u1"] = translate.LimitDoldu(LIMIT)
    eski = jobs.start_bulk("kitap", "u1", 1, "k")
    _son(eski)
    ceviri.engel.clear()
    ceviri.kapi.clear()
    yeni = (jobs.start_bulk("kitap", "u5", 1, "k") if tur == "bulk"
            else jobs.start_retranslate("kitap", ["u5"], "k"))
    assert jobs.resume(eski, "k") is surer
    assert jobs.get_status(eski)["state"] == ("running" if surer else "paused")
    ceviri.kapi.set()
    _son(yeni)
    _son(eski)
    assert sorted(ceviri.istekler) == (["u1", "u1", "u5"] if surer else ["u1", "u5"])


@pytest.mark.parametrize("once, sonra", [("paused", "stopped"), ("error", "stopped"), ("done", "done")])
def test_vazgecilen_is_geri_gelmez_biten_is_degismez(once, sonra):
    _kayitli_is(state=once)
    jobs.stop("is")
    jobs._JOBS.clear()  # karar yalnız bellekte kalmamalı
    assert jobs.get_book_job("kitap")["state"] == sonra


def test_bekleyen_is_bitenin_onunde_surenin_ardinda_verilir():
    simdi = time.time()
    _kayitli_is("bekleyen", updated_at=simdi - 100)
    _kayitli_is("yeniden", type="retranslate", state="done", updated_at=simdi - 50)
    assert jobs.get_book_job("kitap")["id"] == "bekleyen"
    _kayitli_is("yeniden", type="retranslate", state="running", updated_at=simdi - 200)  # uzun süren bölüm
    assert jobs.get_book_job("kitap")["id"] == "yeniden"
    _kayitli_is("yeni", state="done", updated_at=simdi)  # okur toplu çeviriyi baştan koşup bitirdi
    assert jobs.get_book_job("kitap", "bulk")["id"] == "yeni"


@pytest.mark.parametrize("durum, kod", [
    ("paused", 200), ("error", 200), ("done", 409), ("stopped", 409), (None, 404)])
def test_surdurme_ucu(ceviri, istemci, durum, kod):
    if durum:
        _kayitli_is(state=durum)
    yanit = istemci.post("/api/bulk/is/resume")
    assert yanit.status_code == kod
    if kod == 200:
        assert yanit.json() == {"ok": True}
        assert _son("is")["state"] == "done"
        assert ceviri.istekler == ["u2", "u3"] and set(ceviri.anahtarlar) == {"anahtar"}
    elif durum:
        assert jobs.get_status("is")["state"] == durum and not ceviri.istekler


# ---------- 4. önden çeviri ----------

@pytest.fixture
def ileri_sar(monkeypatch):
    """Saati ileri alır; duvar saati ile tekdüze saat birlikte kayar."""
    kayma = [0.0]
    for ad in ("time", "monotonic"):
        monkeypatch.setattr(time, ad, lambda asil=getattr(time, ad): asil() + kayma[0])

    def sar(saniye):
        kayma[0] += saniye
    return sar


@pytest.fixture
def isit(istemci, ceviri):
    """Önden çeviri ister. Yeni çeviri başladıysa onu yapan iş parçacığını, başlamadıysa None döndürür."""
    def iste(url):
        if istemci.post("/api/prefetch", json={"url": url}).json()["queued"]:
            return ceviri.isciler.get(timeout=5)
    return iste


@pytest.mark.parametrize("hata, bekleme", [("limit", 600), ("mesgul", 120)])
def test_dusen_onden_ceviri_suresi_dolunca_yeniden_baslar(ceviri, istemci, isit, ileri_sar, hata, bekleme):
    """Okuyucu bölüm hazır olana dek yoklar; her yoklama yeni çeviri başlatırsa dolu limite vurulur."""
    url, baska = f"https://site/{hata}/2", f"https://site/{hata}/3"
    ceviri.engel[url] = (translate.LimitDoldu if hata == "limit" else translate.TranslateError)("olmadı")
    isit(url).join(5)
    ileri_sar(bekleme - 5)
    assert isit(url) is None
    isit(baska).join(5)  # bekleme bölüme özeldir
    ceviri.engel.clear()
    assert istemci.get("/api/chapter", params={"url": url}).status_code == 200  # okurun açması beklemez
    assert ceviri.istekler == [url, baska, url]
    ileri_sar(10)
    isit(url).join(5)
    assert ceviri.istekler == [url, baska, url, url]


def test_okurun_iptal_ettigi_onden_ceviri_10_dakika_baslamaz(ceviri, istemci, isit, ileri_sar):
    """Süren model isteği kesilemez, dakikalar sonra döner. O arada gelen yoklama ikinci çeviriyi açmamalı."""
    url = "https://site/iptal/2"
    ceviri.kapi.clear()
    isci = isit(url)
    assert istemci.post("/api/chapter/iptal", json={"url": url}).json()["iptal"] is True
    assert isit(url) is None
    ceviri.kapi.set()
    isci.join(5)
    ileri_sar(595)
    assert isit(url) is None
    ileri_sar(10)
    isit(url).join(5)
    assert ceviri.istekler == [url, url]
