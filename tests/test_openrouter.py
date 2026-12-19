"""OpenRouter seçeneği (Gemma 4 31B, `:free`): Google dışı geçit, yalnız seçilince (2026-12-11).

OrcaRouter ile aynı üretim yolu; burada yalnız bu sağlayıcıya özgü olanlar sınanır: ayrı anahtar,
geçit ucu, düşünmenin kapalı ve fiyat tavanının 0 gitmesi, `:free` kilidi. Testler çevrimdışı.
"""
import pytest

from core import api_durum, translate
from test_nvidia_halkasi import _akis_satirlari, _fabrika_kullanilmamali, _SahteAkis

GEMMA = "openrouter/google/gemma-4-31b-it:free"


@pytest.fixture(autouse=True)
def _temiz_ortam(monkeypatch):
    """`server` importu `.env`i sürece yüklüyor: geliştiricinin anahtarı görünmesin."""
    for ad in translate.anahtar_degiskenleri():
        monkeypatch.delenv(ad, raising=False)
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)


def test_ucretsiz_secilebilir_ve_varsayilan_zincirde_yok():
    secenek = [m for m in translate.SECILEBILIR_MODELLER if m["ad"] == GEMMA]
    assert len(secenek) == 1 and not secenek[0].get("ucretli")
    assert GEMMA not in translate.DEFAULT_MODELS
    assert translate.zincir_kur(GEMMA)[0] == GEMMA
    assert not translate.gemini_modeli(GEMMA)
    assert translate.motor_adi(GEMMA) == "openrouter"


@pytest.mark.parametrize("ad", translate.OPENROUTER_ANAHTAR_ENVLERI)
def test_anahtar_kapidan_gecirir(monkeypatch, ad):
    assert not translate.ceviri_anahtari_var_mi(None)
    monkeypatch.setenv(ad, "or_test")
    assert translate.ceviri_anahtari_var_mi(None)
    assert ad in translate.anahtar_degiskenleri()


def test_istek_gecit_ucuna_oneksiz_model_ile_gider(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": ', '"merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append(a))
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (GEMMA,), "p")
    assert model == GEMMA and yanit.text == '{"translation": "merhaba"}'
    url, kw = istekler[0]
    assert url == translate.OPENROUTER_URL
    assert kw["headers"]["Authorization"] == "Bearer or_test"
    assert kw["json"]["model"] == "google/gemma-4-31b-it:free"
    # Gemini anahtar satırına değil, kendi sabit kimliğiyle (sıra 0) girer: künye süresi için.
    assert [k[:2] for k in kayitlar] == [(api_durum.OPENROUTER_KIMLIGI, 0)]
    assert kw["json"]["reasoning"] == {"enabled": False, "exclude": True}  # kullanıcı: düşünme kapalı
    assert kw["json"]["provider"] == {"max_price": {"prompt": 0, "completion": 0}}


def test_ucretsiz_olmayan_ad_istek_atmadan_reddedilir(monkeypatch):
    # 2026-09-02 dersi: `:free` düşerse istek 200 döner, fatura işler. Kilit isteği hiç atmaz.
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_test")
    ucretli = "openrouter/google/gemma-4-26b-a4b-it"  # kilitli ücretli kayıtta OLMAYAN soneksiz ad
    monkeypatch.setitem(translate.OPENROUTER_MODELLER, ucretli, {"etiket": "x", "not": "x"})
    monkeypatch.setattr(translate.httpx, "stream", lambda *a, **k: pytest.fail("istek atıldı"))
    with pytest.raises(Exception):
        translate._akisli_uret(ucretli, "p", "s", 100)


def test_dusus_nedeni_gecis_kaydina_yazilir(monkeypatch):
    # 2026-12-11: Gemma (OpenRouter) 429 verdi, 3.6'ya inildi; özet nedeni boş bırakıyordu.
    from core import api_durum
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_test")
    monkeypatch.setenv("EXPLABS_API_KEY", "xpl_test")

    def stream(method, url, **kw):
        if url == translate.OPENROUTER_URL:
            return _SahteAkis(kod=429)
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": "merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    gecisler = []
    monkeypatch.setattr(api_durum, "gecis_kaydet", lambda t, k, d: gecisler.append((t, k, d)))
    _, model = translate._generate_with_fallback(
        _fabrika_kullanilmamali, (GEMMA, "explabs/gpt-6-luna:free"), "p")
    assert model == "explabs/gpt-6-luna:free"
    [(tercih, kullanilan, denemeler)] = gecisler
    # Her gerçek deneme kendi kaydından tek satır gelir (özet satırı artık eklenmez).
    assert denemeler and all(d == {"model": GEMMA, "sira": 0, "kod": 429, "sonuc": api_durum.GECICI}
                             for d in denemeler)
    assert "(HTTP 429)" in api_durum.gecis_ozeti(tercih, kullanilan, denemeler)


UCRETLI = "openrouter/google/gemma-4-31b-it"


def test_ucretli_bf16_secenegi_isaretli_ve_zincirde_yok():
    # 2026-12-15: Bedrock kapalıyken bf16 Gemma; ücretli olarak işaretlenir, kendiliğinden zincire girmez.
    [secenek] = [m for m in translate.SECILEBILIR_MODELLER if m["ad"] == UCRETLI]
    assert secenek["ucretli"] and secenek["grup"] == translate.GRUP_OPENROUTER_UCRETLI
    assert UCRETLI not in translate.DEFAULT_MODELS
    assert translate._ucretli_modeli(UCRETLI) and translate.motor_adi(UCRETLI) == "openrouter"


_GOOGLE = ["google-vertex", "google-ai-studio"]


@pytest.mark.parametrize("ad, saglayicilar, tavan", [
    ("openrouter/google/gemini-helium", _GOOGLE, {"prompt": 1.5, "completion": 7.5}),
    ("openrouter/google/gemini-4-neon", _GOOGLE, {"prompt": 3, "completion": 15}),
    ("openrouter/mistralai/mistral-5-flash", ["mistral"], {"prompt": 0.105, "completion": 0.30}),
])
def test_sahibinin_ucuna_giden_ucretliler_en_dusuk_dusunmeyle_gider(monkeypatch, ad, saglayicilar, tavan):
    # 2026-12-19: üçünde de `reasoning.enabled=false` 400 ("Reasoning is mandatory"); en düşüğü `minimal`.
    # Modelin sahibi nicemlemeyi açıklamıyor: bf16/fp8 süzgeci bu kayıtlarda yok, yoksa her uç düşerdi.
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append(kw["json"])
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": "merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (ad,), "p")
    assert model == ad and yanit.text == '{"translation": "merhaba"}'
    [govde] = istekler
    assert govde["model"] == ad.removeprefix("openrouter/")
    assert govde["provider"] == {"order": saglayicilar, "only": saglayicilar,
                                 "allow_fallbacks": False, "max_price": tavan}
    assert govde["reasoning"] == {"effort": "minimal", "exclude": True}
    assert ad not in translate.DEFAULT_MODELS and translate._ucretli_modeli(ad)


def test_ucretli_istek_tek_saglayiciya_fiyat_tavaniyla_gider(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append(kw["json"])
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": "merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (UCRETLI,), "p")
    assert model == UCRETLI and yanit.text == '{"translation": "merhaba"}'
    [govde] = istekler
    assert govde["model"] == "google/gemma-4-31b-it"
    saglayicilar = ["open-inference", "deepinfra", "parasail"]  # önce bf16, doluysa fp8
    assert govde["provider"] == {
        "order": saglayicilar, "only": saglayicilar, "quantizations": ["bf16", "fp8"],
        "allow_fallbacks": False, "max_price": {"prompt": 0.16, "completion": 0.40}}
    assert govde["reasoning"] == {"effort": "medium", "exclude": True}
    assert govde["temperature"] == 1.0 and govde["top_p"] == 0.95  # Gemma model kartı önerisi
