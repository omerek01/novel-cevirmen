"""OpenAI seçenekleri (veri paylaşımı karşılığı ücretsiz günlük token, 2026-12-18).

Öteki OpenAI uyumlu sağlayıcılarla aynı akışlı yol; burada yalnız ücrete düşmemeyi sağlayan
kilitler sınanır: panel listesi dışında model yok, anahtar yalnız kendi adından okunur, gövde
düşünmesiz, standart katmanlı ve araçsız gider, yerel sayaç kotayı aşacak isteği ATMADAN
sıradaki modele düşer. Testler çevrimdışı.
"""
import json
import sqlite3

import httpx
import pytest

from core import api_durum, db, openai_kota, sozluk_dogrulama, translate
from test_nvidia_halkasi import _akis_satirlari, _fabrika_kullanilmamali, _SahteAkis

BUYUK = "openai/gpt-5.4"
KUCUK = "openai/gpt-5.4-mini"
# Kullanıcının paneli (Data controls -> Sharing, 2026-12-18): ücretsiz kapsamın TAMAMI.
PANEL = {"gpt-5.4", "gpt-5.2", "gpt-5.1", "gpt-5", "gpt-4.1", "gpt-4o", "o1", "o3",
         "gpt-5.4-mini", "gpt-5.4-nano", "gpt-5-mini", "gpt-5-nano", "gpt-4.1-mini",
         "gpt-4.1-nano", "gpt-4o-mini", "o3-mini", "o4-mini"}


@pytest.fixture(autouse=True)
def _temiz_ortam(monkeypatch):
    """`server` importu `.env`i sürece yüklüyor: geliştiricinin anahtarı görünmesin."""
    for ad in translate.anahtar_degiskenleri():
        monkeypatch.delenv(ad, raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)


def _anahtarli(monkeypatch):
    monkeypatch.setenv("NOVELLINK_OPENAI_API_KEY", "sk-test")


def _sayac(grup: str) -> int:
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT COALESCE(SUM(token), 0) FROM openai_kota WHERE grup = ?", (grup,)
        ).fetchone()[0]
    finally:
        conn.close()


def test_yalniz_panel_listesindeki_modeller_ucretsiz_secilebilir():
    kalite = {m["ad"] for m in translate.kalite_secenekleri()}
    dogrulama = {m["ad"] for m in sozluk_dogrulama.dogrulama_secenekleri()}
    assert {ad.removeprefix("openai/") for ad in translate.OPENAI_MODELLER} <= PANEL
    for ad, bilgi in translate.OPENAI_MODELLER.items():
        secenek = [m for m in translate.SECILEBILIR_MODELLER if m["ad"] == ad]
        assert len(secenek) == 1 and not secenek[0].get("ucretli")
        assert secenek[0]["grup"] == translate.GRUP_OPENAI
        assert ad in kalite and ad in dogrulama
        assert ad not in translate.DEFAULT_MODELS and translate.zincir_kur(ad)[0] == ad
        assert not translate.gemini_modeli(ad) and translate.motor_adi(ad) == "openai"
        assert bilgi["kota"] in openai_kota.KOTA and bilgi["dusunme"] == "none"
    # Kota dolunca inilen halkalar da ücretsiz: zincir ücretli bir modele düşmez.
    assert not any(translate._ucretli_modeli(m) for m in translate.zincir_kur(BUYUK)[1:])


def test_anahtar_yalniz_kendi_adindan_okunur(monkeypatch):
    """Kabuktaki `OPENAI_API_KEY` başka bir aracın (ücretli) anahtarı olabilir: okunmaz."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-baska-arac")
    assert not translate.openai_anahtari() and not translate.ceviri_anahtari_var_mi(None)
    _anahtarli(monkeypatch)
    assert translate.openai_anahtari() == "sk-test" and translate.ceviri_anahtari_var_mi(None)
    assert "NOVELLINK_OPENAI_API_KEY" in translate.anahtar_degiskenleri()


def test_govde_dusunmesiz_standart_aracsiz_gider_sayac_gercege_cekilir(monkeypatch):
    _anahtarli(monkeypatch)
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        satirlar = _akis_satirlari('{"translation": ', '"merhaba"}')
        kullanim = {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150}
        satirlar.insert(-1, "data: " + json.dumps({"choices": [], "usage": kullanim}))
        return _SahteAkis(satirlar=satirlar)

    monkeypatch.setattr(translate.httpx, "stream", stream)
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append((a, k)))
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (KUCUK,), "p")
    assert model == KUCUK and yanit.text == '{"translation": "merhaba"}'
    url, kw = istekler[0]
    assert url == "https://api.openai.com/v1/chat/completions"
    assert kw["headers"]["Authorization"] == "Bearer sk-test"
    govde = kw["json"]
    assert govde["model"] == "gpt-5.4-mini" and govde["reasoning_effort"] == "none"
    assert govde["service_tier"] == "default" and "tools" not in govde
    assert 0 < govde["max_completion_tokens"] <= translate.MAX_OUTPUT_TOKENS and "max_tokens" not in govde
    assert govde["stream_options"] == {"include_usage": True}
    assert [a[:4] for a, _ in kayitlar] == [(api_durum.OPENAI_KIMLIGI, 0, KUCUK, api_durum.BASARI)]
    assert (kayitlar[0][1]["giris"], kayitlar[0][1]["cikis"]) == (120, 30)
    assert _sayac("kucuk") == 150  # en kötü durum için ayrılan pay gerçek kullanıma indi


def test_kota_dolacaksa_istek_atilmaz_siradaki_modele_dusulur(monkeypatch):
    _anahtarli(monkeypatch)
    sinir = int(openai_kota.KOTA["buyuk"] * openai_kota.PAY)
    assert openai_kota.ayir("buyuk", sinir - 1000)  # günün kotası neredeyse bitmiş
    monkeypatch.setattr(translate.httpx, "stream", lambda *a, **k: pytest.fail("istek atılmamalıydı"))
    with pytest.raises(translate._KodluHata) as hata:
        translate._akisli_uret(BUYUK, "p", "s", 2000)
    assert hata.value.code == 503 and hata.value.gunluk_kota
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append(a))
    with pytest.raises(translate.TranslateError):
        translate._generate_with_fallback(_fabrika_kullanilmamali, ("openai/gpt-5.2",), "p")
    assert kayitlar[0][:4] == (api_durum.OPENAI_KIMLIGI, 0, "openai/gpt-5.2", api_durum.KOTA_GUNLUK)
    assert _sayac("buyuk") == sinir - 1000  # reddedilen istek pay ayırmadı
    assert openai_kota.ayir("kucuk", 1000)  # öteki grubun kotası ayrı


def test_cikis_tavani_girisle_olceklenir_kucuk_onarim_gunun_sonunda_da_gider(monkeypatch):
    """32K tavan tek paragraflık onarımı ~35K ayırtıyordu: 2191'de (2026-12-18) günün 25K boş
    kotası varken GPT-5.2 reddedildi. Düşünme kapalı yanıt girişin iki katını geçmez."""
    _anahtarli(monkeypatch)
    sinir = int(openai_kota.KOTA["buyuk"] * openai_kota.PAY)
    assert openai_kota.ayir("buyuk", sinir - 25_000)
    gorulen = []

    def stream(method, url, **kw):
        gorulen.append((kw["json"]["max_completion_tokens"], _sayac("buyuk")))
        return _SahteAkis(satirlar=_akis_satirlari('{"ceviri": ', '"tamam"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    translate._akisli_uret("openai/gpt-5.2", "u" * 4500, "s" * 1500, translate.MAX_OUTPUT_TOKENS)
    assert gorulen[0] == (2 * 2000 + 1024, sinir - 25_000 + 2000 + 5024)  # ~7K ayrıldı, 35K değil
    translate._akisli_uret(KUCUK, "u" * 60_000, "", translate.KALITE_DENETIM_TOKEN)
    assert gorulen[1][0] == translate.KALITE_DENETIM_TOKEN  # tavan istenen sınırı aşmaz


def test_reddedilen_istek_payi_iade_eder_kopan_akis_etmez(monkeypatch):
    _anahtarli(monkeypatch)
    monkeypatch.setattr(translate.httpx, "stream", lambda *a, **k: _SahteAkis(
        kod=429, govde='{"error": {"code": "rate_limit_exceeded"}}'))
    with pytest.raises(translate._KodluHata):
        translate._akisli_uret(KUCUK, "p", "s", 100)
    assert _sayac("kucuk") == 0
    # Kopan akışın üretilen kısmı faturalanmış olabilir: pay yerinde kalır.
    monkeypatch.setattr(translate.httpx, "stream", lambda *a, **k: _SahteAkis(hata=httpx.ReadTimeout("x")))
    with pytest.raises(translate._KodluHata):
        translate._akisli_uret(KUCUK, "p", "s", 100)
    assert _sayac("kucuk") == 100


def test_sayac_sinirda_durur_okunamazsa_istek_atilmaz(monkeypatch):
    sinir = int(openai_kota.KOTA["buyuk"] * openai_kota.PAY)
    assert openai_kota.ayir("buyuk", sinir + 1) is None  # tek başına sınırı aşan istek
    gun = openai_kota.ayir("buyuk", sinir)
    assert gun and openai_kota.ayir("buyuk", 1) is None
    openai_kota.duzelt(gun, "buyuk", -10)
    assert openai_kota.ayir("buyuk", 10) == gun and openai_kota.ayir("buyuk", 1) is None

    def bozuk():
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(db, "connect", bozuk)
    assert openai_kota.ayir("kucuk", 1) is None
