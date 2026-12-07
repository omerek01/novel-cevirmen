"""SandBase seçeneği (`deepseek-v4.1-flash:free`): ücretsiz, Google dışı, yalnız seçilince (2026-12-07).

NVIDIA ile aynı üretim yolu; burada yalnız SandBase'e özgü olanlar sınanır: ayrı anahtar,
ayrı uç, `sandbase/` önekinin API'ye gitmemesi. Testler çevrimdışı: `httpx.stream` sahtelenir.
"""
import pytest

from core import api_durum, translate
from test_nvidia_halkasi import _akis_satirlari, _fabrika_kullanilmamali, _SahteAkis

DS = "sandbase/deepseek/deepseek-v4.1-flash:free"


@pytest.fixture(autouse=True)
def _temiz_ortam(monkeypatch):
    """`server` importu `.env`i sürece yüklüyor: geliştiricinin anahtarı görünmesin."""
    for ad in translate.anahtar_degiskenleri():
        monkeypatch.delenv(ad, raising=False)
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)


def test_ucretsiz_secilebilir_ve_varsayilan_zincirde_yok():
    secenek = [m for m in translate.SECILEBILIR_MODELLER if m["ad"] == DS]
    assert len(secenek) == 1 and not secenek[0].get("ucretli")
    assert DS not in translate.DEFAULT_MODELS
    zincir = translate.zincir_kur(DS)
    assert zincir[0] == DS and set(zincir[1:]) == set(translate.DEFAULT_MODELS)
    assert not translate.gemini_modeli(DS)
    assert translate.motor_adi(DS) == "sandbase"


def test_anahtar_kapidan_gecirir(monkeypatch):
    assert not translate.ceviri_anahtari_var_mi(None)
    monkeypatch.setenv("SANDBASE_API_KEY", "sk-test")
    assert translate.ceviri_anahtari_var_mi(None)
    assert "SANDBASE_API_KEY" in translate.anahtar_degiskenleri()


def test_istek_sandbase_ucuna_oneksiz_model_ve_kendi_anahtariyla_gider(monkeypatch):
    monkeypatch.setenv("SANDBASE_API_KEY", "sk-test")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": ', '"merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append(a))
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (DS,), "p")
    assert model == DS and yanit.text == '{"translation": "merhaba"}'
    url, kw = istekler[0]
    assert url == translate.SANDBASE_URL
    assert kw["headers"]["Authorization"] == "Bearer sk-test"
    assert kw["json"]["model"] == "deepseek/deepseek-v4.1-flash:free"
    assert kw["json"]["thinking"] == {"type": "disabled"}  # açıkken analiz adımı 480 sn'yi aştı
    assert kayitlar == []  # Gemini anahtar x model tablosuna girmez


def test_anahtarsiz_istek_atilmaz(monkeypatch):
    monkeypatch.setattr(translate.httpx, "stream", lambda *a, **k: pytest.fail("istek atıldı"))
    with pytest.raises(translate.TranslateError) as hata:
        translate._generate_with_fallback(_fabrika_kullanilmamali, (DS,), "p")
    assert str(hata.value) == translate.ANAHTAR_YOK_MESAJI


def test_yogunluk_gecici_ve_TEK_deneme(monkeypatch):
    monkeypatch.setenv("SANDBASE_API_KEY", "sk-test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append(url)
        return _SahteAkis(kod=429, govde="yogun")

    monkeypatch.setattr(translate.httpx, "stream", stream)
    with pytest.raises(translate.TranslateError) as hata:
        translate._generate_with_fallback(_fabrika_kullanilmamali, (DS,), "p")
    assert "meşgul" in str(hata.value)
    assert len(istekler) == 1
