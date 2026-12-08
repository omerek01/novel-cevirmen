"""Experiential Labs seçeneği (GPT-6 Luna, ücretsiz plan): Google dışı, yalnız seçilince (2026-12-08).

OrcaRouter ile aynı üretim yolu; burada yalnız bu sağlayıcıya özgü olanlar sınanır: ayrı anahtar,
geçit ucu ve `explabs/` önekinin API'ye gitmemesi. Testler çevrimdışı.
"""
import pytest

from core import api_durum, translate
from test_nvidia_halkasi import _akis_satirlari, _fabrika_kullanilmamali, _SahteAkis

LUNA = "explabs/gpt-6-luna:free"


@pytest.fixture(autouse=True)
def _temiz_ortam(monkeypatch):
    """`server` importu `.env`i sürece yüklüyor: geliştiricinin anahtarı görünmesin."""
    for ad in translate.anahtar_degiskenleri():
        monkeypatch.delenv(ad, raising=False)
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)


def test_ucretsiz_secilebilir_ve_varsayilan_zincirde_yok():
    secenek = [m for m in translate.SECILEBILIR_MODELLER if m["ad"] == LUNA]
    assert len(secenek) == 1 and not secenek[0].get("ucretli")
    assert LUNA not in translate.DEFAULT_MODELS
    assert translate.zincir_kur(LUNA)[0] == LUNA
    assert not translate.gemini_modeli(LUNA)
    assert translate.motor_adi(LUNA) == "explabs"


@pytest.mark.parametrize("ad", translate.EXPLABS_ANAHTAR_ENVLERI)
def test_anahtar_kapidan_gecirir(monkeypatch, ad):
    assert not translate.ceviri_anahtari_var_mi(None)
    monkeypatch.setenv(ad, "xpl_test")
    assert translate.ceviri_anahtari_var_mi(None)
    assert ad in translate.anahtar_degiskenleri()


def test_istek_gecit_ucuna_oneksiz_model_ile_gider(monkeypatch):
    monkeypatch.setenv("EXPLABS_API_KEY", "xpl_test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": ', '"merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append(a))
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (LUNA,), "p")
    assert model == LUNA and yanit.text == '{"translation": "merhaba"}'
    url, kw = istekler[0]
    assert url == translate.EXPLABS_URL
    assert kw["headers"]["Authorization"] == "Bearer xpl_test"
    assert kw["json"]["model"] == "gpt-6-luna:free"  # soneksiz ad ücretli kayıt
    assert kayitlar == []  # Gemini anahtar x model tablosuna girmez
