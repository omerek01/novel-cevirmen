"""OrcaRouter seçenekleri (Tencent Hy4 preview / Hy3, ücretsiz): Google dışı, yalnız seçilince (2026-12-08).

SandBase ile aynı üretim yolu; burada yalnız OrcaRouter'a özgü olanlar sınanır: ayrı anahtar,
ayrı uç, `orca/` önekinin API'ye gitmemesi, akıl yürütmenin kapalı (`none`) gitmesi. Testler çevrimdışı.
"""
import pytest

from core import api_durum, translate
from test_nvidia_halkasi import _akis_satirlari, _fabrika_kullanilmamali, _SahteAkis

HY4 = "orca/tencent/hy4-preview-free"
HY3 = "orca/tencent/hy3-free"


@pytest.fixture(autouse=True)
def _temiz_ortam(monkeypatch):
    """`server` importu `.env`i sürece yüklüyor: geliştiricinin anahtarı görünmesin."""
    for ad in translate.anahtar_degiskenleri():
        monkeypatch.delenv(ad, raising=False)
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)


@pytest.mark.parametrize("model", [HY4, HY3])
def test_ucretsiz_secilebilir_ve_varsayilan_zincirde_yok(model):
    secenek = [m for m in translate.SECILEBILIR_MODELLER if m["ad"] == model]
    assert len(secenek) == 1 and not secenek[0].get("ucretli")
    assert model not in translate.DEFAULT_MODELS
    assert translate.zincir_kur(model)[0] == model
    assert not translate.gemini_modeli(model)
    assert translate.motor_adi(model) == "orca"


@pytest.mark.parametrize("ad", translate.ORCA_ANAHTAR_ENVLERI)
def test_anahtar_kapidan_gecirir(monkeypatch, ad):
    assert not translate.ceviri_anahtari_var_mi(None)
    monkeypatch.setenv(ad, "sk-orca-test")
    assert translate.ceviri_anahtari_var_mi(None)
    assert ad in translate.anahtar_degiskenleri()


def test_istek_orca_ucuna_oneksiz_model_ve_kendi_anahtariyla_gider(monkeypatch):
    monkeypatch.setenv("ORCAROUTER_API_KEY", "sk-orca-test")
    monkeypatch.setenv("SANDBASE_API_KEY", "sk-sandbase")
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": ', '"merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append(a))
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (HY4,), "p")
    assert model == HY4 and yanit.text == '{"translation": "merhaba"}'
    url, kw = istekler[0]
    assert url == translate.ORCA_URL
    assert kw["headers"]["Authorization"] == "Bearer sk-orca-test"
    assert kw["json"]["model"] == "tencent/hy4-preview-free"
    assert kw["json"]["reasoning_effort"] == "none"  # `low` ile tek paragraf ~3 dk sürdü
    assert kayitlar == []  # Gemini anahtar x model tablosuna girmez


def test_yogunluk_gecici_ve_TEK_deneme(monkeypatch):
    monkeypatch.setenv("ORCAROUTER_API_KEY", "sk-orca-test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append(url)
        return _SahteAkis(kod=429, govde="yogun")

    monkeypatch.setattr(translate.httpx, "stream", stream)
    with pytest.raises(translate.TranslateError) as hata:
        translate._generate_with_fallback(_fabrika_kullanilmamali, (HY3,), "p")
    assert "meşgul" in str(hata.value)
    assert len(istekler) == 1
