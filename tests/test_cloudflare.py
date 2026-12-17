"""Cloudflare Workers AI seçenekleri (Qwen 3.8 27B, Gemma 4 26B; ücretsiz günlük kota, 2026-12-17).

OpenRouter ile aynı akışlı yol; burada yalnız bu sağlayıcıya özgü olanlar sınanır: hesaba özgü uç,
token + hesap kimliği kapısı, düşünmesiz gövde ve günlük kotanın (iç kod 3036) bitişinin
"geçici hata"dan ayrı yazılması. Testler çevrimdışı.
"""
import pytest

from core import api_durum, sozluk_dogrulama, translate
from test_nvidia_halkasi import _akis_satirlari, _fabrika_kullanilmamali, _SahteAkis

QWEN = "cloudflare/qwen3.8-27b"
GEMMA = "cloudflare/gemma-4-26b-a4b-it"
KOTA_BITTI = ('{"errors":[{"message":"You have used up your daily free allocation of 10,000 '
              'neurons.","code":3036}],"success":false}')
KAPASITE = '{"errors":[{"message":"Capacity temporarily exceeded","code":3040}],"success":false}'


@pytest.fixture(autouse=True)
def _temiz_ortam(monkeypatch):
    """`server` importu `.env`i sürece yüklüyor: geliştiricinin anahtarı görünmesin."""
    for ad in translate.anahtar_degiskenleri():
        monkeypatch.delenv(ad, raising=False)
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)


def _anahtarli(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf_test")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "hesap123")


def test_ucretsiz_uc_listede_secilebilir_varsayilan_zincirde_yok():
    kalite = {m["ad"] for m in translate.kalite_secenekleri()}
    dogrulama = {m["ad"] for m in sozluk_dogrulama.dogrulama_secenekleri()}
    for ad in (QWEN, GEMMA):
        secenek = [m for m in translate.SECILEBILIR_MODELLER if m["ad"] == ad]
        assert len(secenek) == 1 and not secenek[0].get("ucretli")
        assert secenek[0]["grup"] == translate.GRUP_CLOUDFLARE
        assert ad in kalite and ad in dogrulama
        assert ad not in translate.DEFAULT_MODELS and translate.zincir_kur(ad)[0] == ad
        assert not translate.gemini_modeli(ad) and translate.motor_adi(ad) == "cloudflare"
    # Clef-2 sohbet modeli değil (yoklama 2026-12-17: 400 "model, state, questions"): girmez.
    assert not any("clef" in b["api_model"] for b in translate.CLOUDFLARE_MODELLER.values())


def test_token_tek_basina_yetmez_hesap_kimligi_de_gerekir(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf_test")
    assert not translate.cloudflare_anahtari()
    assert not translate.ceviri_anahtari_var_mi(None)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "hesap123")
    assert translate.ceviri_anahtari_var_mi(None)
    assert {"CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"} <= set(translate.anahtar_degiskenleri())


def test_istek_hesap_ucuna_api_adiyla_dusunmesiz_gider_ve_kayda_girer(monkeypatch):
    _anahtarli(monkeypatch)
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": ', '"merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append(a))
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (QWEN,), "p")
    assert model == QWEN and yanit.text == '{"translation": "merhaba"}'
    url, kw = istekler[0]
    assert url == "https://api.cloudflare.com/client/v4/accounts/hesap123/ai/v1/chat/completions"
    assert kw["headers"]["Authorization"] == "Bearer cf_test"
    govde = kw["json"]
    assert govde["model"] == "@cf/qwen/qwen3.8-27b"
    assert govde["chat_template_kwargs"] == {"enable_thinking": False}
    assert govde["stream_options"] == {"include_usage": True}
    assert [k[:4] for k in kayitlar] == [(api_durum.CLOUDFLARE_KIMLIGI, 0, QWEN, api_durum.BASARI)]


@pytest.mark.parametrize("govde, sinif, gunluk", [
    (KOTA_BITTI, api_durum.KOTA_GUNLUK, True),
    (KAPASITE, api_durum.GECICI, False),
])
def test_429_gunluk_kota_mi_gecici_mi_ayrilir(monkeypatch, govde, sinif, gunluk):
    _anahtarli(monkeypatch)
    monkeypatch.setattr(translate.httpx, "stream", lambda *a, **k: _SahteAkis(kod=429, govde=govde))
    with pytest.raises(translate._KodluHata) as hata:
        translate._akisli_uret(GEMMA, "p", "s", 100)
    assert hata.value.code == 503 and hata.value.gunluk_kota is gunluk
    assert ("günlük ücretsiz kota" in str(hata.value)) is gunluk
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append(a))
    with pytest.raises(translate.TranslateError):
        translate._generate_with_fallback(_fabrika_kullanilmamali, (GEMMA,), "p")
    assert kayitlar[0][:4] == (api_durum.CLOUDFLARE_KIMLIGI, 0, GEMMA, sinif)
