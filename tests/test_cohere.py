"""Cohere seçeneği (Command A Translate, ücretsiz deneme anahtarı): Google dışı, yalnız seçilince (2026-12-08).

OrcaRouter ile aynı üretim yolu; burada yalnız Cohere'e özgü olanlar sınanır: ayrı anahtar,
uyumluluk ucu, `cohere/` önekinin API'ye gitmemesi, çıkış tavanının 8000'e kısılması
(modelin sınırı) ve düşünme alanının gönderilmemesi. Testler çevrimdışı.
"""
import pytest

from core import api_durum, translate
from test_nvidia_halkasi import _akis_satirlari, _fabrika_kullanilmamali, _SahteAkis

CAT = "cohere/command-a-translate-08-2025"


@pytest.fixture(autouse=True)
def _temiz_ortam(monkeypatch):
    """`server` importu `.env`i sürece yüklüyor: geliştiricinin anahtarı görünmesin."""
    for ad in translate.anahtar_degiskenleri():
        monkeypatch.delenv(ad, raising=False)
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)


def test_ucretsiz_secilebilir_ve_varsayilan_zincirde_yok():
    secenek = [m for m in translate.SECILEBILIR_MODELLER if m["ad"] == CAT]
    assert len(secenek) == 1 and not secenek[0].get("ucretli")
    assert CAT not in translate.DEFAULT_MODELS
    assert translate.zincir_kur(CAT)[0] == CAT
    assert not translate.gemini_modeli(CAT)
    assert translate.motor_adi(CAT) == "cohere"


@pytest.mark.parametrize("ad", translate.COHERE_ANAHTAR_ENVLERI)
def test_anahtar_kapidan_gecirir(monkeypatch, ad):
    assert not translate.ceviri_anahtari_var_mi(None)
    monkeypatch.setenv(ad, "co-test")
    assert translate.ceviri_anahtari_var_mi(None)
    assert ad in translate.anahtar_degiskenleri()


def test_istek_cohere_ucuna_oneksiz_model_ve_8000_tavanla_gider(monkeypatch):
    monkeypatch.setenv("COHERE_API_KEY", "co-test")
    monkeypatch.setenv("ORCAROUTER_API_KEY", "sk-orca")
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": ', '"merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append(a))
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (CAT,), "p")
    assert model == CAT and yanit.text == '{"translation": "merhaba"}'
    url, kw = istekler[0]
    assert url == translate.COHERE_URL
    assert kw["headers"]["Authorization"] == "Bearer co-test"
    assert kw["json"]["model"] == "command-a-translate-08-2025"
    assert kw["json"]["max_tokens"] == 8000  # modelin çıkış sınırı; 32768 gitse istek reddedilir
    assert "reasoning_effort" not in kw["json"]  # uyumluluk ucu yalnız none/high kabul ediyor
    assert kayitlar == []  # Gemini anahtar x model tablosuna girmez


def test_yogunluk_gecici_ve_TEK_deneme(monkeypatch):
    monkeypatch.setenv("COHERE_API_KEY", "co-test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append(url)
        return _SahteAkis(kod=429, govde="yogun")

    monkeypatch.setattr(translate.httpx, "stream", stream)
    with pytest.raises(translate.TranslateError) as hata:
        translate._generate_with_fallback(_fabrika_kullanilmamali, (CAT,), "p")
    assert "meşgul" in str(hata.value)
    assert len(istekler) == 1


def test_command_a_plus_dusunme_alansiz_ve_tavansiz_gider(monkeypatch):
    monkeypatch.setenv("COHERE_API_KEY", "co-test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append(kw)
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": ', '"merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, ("cohere/command-a-plus-05-2026",), "p")
    govde = istekler[0]["json"]
    assert model == "cohere/command-a-plus-05-2026" and govde["model"] == "command-a-plus-05-2026"
    assert "reasoning_effort" not in govde  # `none` bu modelde 422 veriyor
    assert govde["max_tokens"] == translate.MAX_OUTPUT_TOKENS  # 64K çıkışlı, 8000 tavanı yalnız Translate'te
