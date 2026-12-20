"""Bedrock seçeneği (Gemma 4, AWS kredisinden): OpenAI uyumlu `bedrock-mantle` ucu (2026-12-12).

OpenRouter ile aynı üretim yolu; burada yalnız bu sağlayıcıya özgü olanlar sınanır: ayrı anahtar,
uç, düşünme düzeyi, ücretli işareti ve 503'te ikinci deneme. Testler çevrimdışı.
"""
import pytest

from core import api_durum, translate
from test_nvidia_halkasi import _akis_satirlari, _fabrika_kullanilmamali, _SahteAkis

GEMMA = "bedrock/google.gemma-4-31b"


@pytest.fixture(autouse=True)
def _temiz_ortam(monkeypatch):
    """`server` importu `.env`i sürece yüklüyor: geliştiricinin anahtarı görünmesin."""
    for ad in translate.anahtar_degiskenleri():
        monkeypatch.delenv(ad, raising=False)
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)


def test_ucretli_secilebilir_ve_varsayilan_zincirde_yok():
    secenekler = {m["ad"]: m for m in translate.SECILEBILIR_MODELLER if m["ad"].startswith("bedrock/")}
    assert set(secenekler) == {ad for ad, b in translate.BEDROCK_MODELLER.items() if not b.get("yalniz_kalite")}
    assert translate.ONARIM_YEDEK_MODELI not in secenekler  # yalnız onarılamayanın son turu
    assert all(m.get("ucretli") for m in secenekler.values())
    assert not set(secenekler) & set(translate.DEFAULT_MODELS)
    assert translate.zincir_kur(GEMMA)[0] == GEMMA
    assert not translate.gemini_modeli(GEMMA)
    assert translate.motor_adi(GEMMA) == "bedrock"


@pytest.mark.parametrize("ad", translate.BEDROCK_ANAHTAR_ENVLERI)
def test_anahtar_kapidan_gecirir(monkeypatch, ad):
    assert not translate.ceviri_anahtari_var_mi(None)
    monkeypatch.setenv(ad, "br_test")
    assert translate.ceviri_anahtari_var_mi(None)
    assert ad in translate.anahtar_degiskenleri()


def test_istek_mantle_ucuna_oneksiz_model_ve_orta_dusunme_ile_gider(monkeypatch):
    monkeypatch.setenv("BEDROCK_API_KEY", "br_test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": ', '"merhaba"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    yanit, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (GEMMA,), "p")
    assert model == GEMMA and yanit.text == '{"translation": "merhaba"}'
    url, kw = istekler[0]
    assert url == translate.BEDROCK_URL
    assert kw["headers"]["Authorization"] == "Bearer br_test"
    assert kw["json"]["model"] == "google.gemma-4-31b"
    assert kw["json"]["reasoning_effort"] == "medium"  # Gemini'deki `minimal` zayıf bulundu
    assert (kw["json"]["temperature"], kw["json"]["top_p"]) == (1.0, 0.95)  # Gemma model kartı


@pytest.mark.parametrize("ad", ["bedrock/qwen.qwen3-235b-a22b-2507", "bedrock/openai.gpt-oss-120b",
                                "bedrock/qwen.qwen3-coder-480b-a35b-instruct"])
def test_qwen_ve_gpt_oss_v1_yoluna_dusunme_alanisiz_gider(monkeypatch, ad):
    """Qwen3 235B ve gpt-oss eski yolda 400 verdi; Gemma da yeni yolda. Yol modele göre seçilir."""
    monkeypatch.setenv("BEDROCK_API_KEY", "br_test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": "x"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    _, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (ad,), "p")
    url, kw = istekler[0]
    assert model == ad and url == translate.BEDROCK_URL_V1
    assert kw["json"]["model"] == ad.removeprefix("bedrock/")
    assert "reasoning_effort" not in kw["json"]


def test_grok_eski_yola_dusunme_kapali_gider(monkeypatch):
    """Grok 4.3 v1 yolunda 400 veriyor; düşünme alanı yokken çıktısı boş kaldı (2026-12-20)."""
    monkeypatch.setenv("BEDROCK_API_KEY", "br_test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": "x"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    ad = "bedrock/xai.grok-4.3"
    _, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (ad,), "p")
    url, kw = istekler[0]
    assert model == ad and url == translate.BEDROCK_URL
    assert kw["json"]["model"] == "xai.grok-4.3"
    assert kw["json"]["reasoning_effort"] == "none"
    assert kw["json"]["temperature"] == 0.3


def test_503te_bir_kez_daha_denenir(monkeypatch):
    monkeypatch.setenv("BEDROCK_API_KEY", "br_test")
    yanitlar = iter([_SahteAkis(kod=503), _SahteAkis(satirlar=_akis_satirlari('{"translation": "x"}'))])
    monkeypatch.setattr(translate.httpx, "stream", lambda *a, **k: next(yanitlar))
    _, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (GEMMA,), "p")
    assert model == GEMMA


KARMA = "bedrock/qwen.qwen3-235b-a22b-2507+gemma-onarim"


def test_karma_secenek_qwen_olarak_v1_yoluna_gider(monkeypatch):
    """Seçenek adı API'ye gitmez: istek Qwen'in gerçek adıyla, Qwen'in yoluna atılır."""
    monkeypatch.setenv("BEDROCK_API_KEY", "br_test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append((url, kw))
        return _SahteAkis(satirlar=_akis_satirlari('{"translation": "x"}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    _, model = translate._generate_with_fallback(_fabrika_kullanilmamali, (KARMA,), "p")
    url, kw = istekler[0]
    assert model == KARMA and url == translate.BEDROCK_URL_V1
    assert kw["json"]["model"] == "qwen.qwen3-235b-a22b-2507"
    assert kw["json"]["temperature"] == 0.3 and "top_p" not in kw["json"]  # adında gemma geçse de Qwen


def _sahte_ceviri(monkeypatch, yanitlar, cikarilan=None):
    """`_generate_with_fallback`'i sahteler: çeviri istekleri sırayla `yanitlar`ı, ayrı terim
    çıkarma isteği `cikarilan`ı döner. Çağrılar (zincir, istem, sistem) olarak kaydedilir."""
    import json
    cagrilar = []

    def sahte(client_factory, models, user, system=None, max_tokens=None):
        cagrilar.append((models, user, system))
        if system == translate.TERIM_CIKARMA_INSTRUCTION:
            govde = cikarilan or {}
        else:
            ceviri = [c for c in cagrilar if c[2] != translate.TERIM_CIKARMA_INSTRUCTION]
            govde = {"translation": yanitlar[min(len(ceviri), len(yanitlar)) - 1],
                     "detected_names": ["Knights"], "detected_terms": {"Throne room": "Taht odası"}}

        class _Y:
            text = json.dumps(govde)
        return _Y(), models[0]

    monkeypatch.setattr(translate, "_generate_with_fallback", sahte)
    monkeypatch.setattr(translate.genai, "Client", lambda api_key=None: object())
    return cagrilar


KAYNAK = "Master Wake of Ruin ground his teeth.\n\nThe sky was empty."
SOZLUK = {"Wake of Ruin": "Yıkım İzi"}
ILK = "[[1]] Efendi Wake of Ruin dişlerini gıcırdattı.\n\n[[2]] Gökyüzü boştu."


def test_karma_secenekte_sozluk_onarimini_gemma_yapar(monkeypatch):
    """2167 vakası: Qwen terimi İngilizce bıraktı; onarım turu Gemma zinciriyle koşar."""
    cagrilar = _sahte_ceviri(monkeypatch, [ILK, "[[1]] Efendi Yıkım İzi dişlerini gıcırdattı."])
    out = translate.translate_chapter(KAYNAK, api_key="k", glossary=SOZLUK, models=(KARMA,))
    assert cagrilar[0][0][0] == KARMA
    assert cagrilar[1][0][0] == GEMMA, "onarım çevirenle aynı modele gitmemeli"
    assert out["glossary_leaks"] == {}
    assert out["translation"].startswith("Efendi Yıkım İzi")


@pytest.mark.parametrize("model", [GEMMA, KARMA])
def test_cevrilecek_terim_her_modelde_istemin_sonunda_adiyla_anilir(monkeypatch, model):
    """Kullanıcı kararı (2026-12-14): sözlük öncelik listesi bütün modellerde."""
    cagrilar = _sahte_ceviri(monkeypatch, ["[[1]] Efendi Yıkım İzi dişlerini gıcırdattı.\n\n[[2]] Gökyüzü boştu."])
    translate.translate_chapter(KAYNAK, api_key="k", glossary=SOZLUK, models=(model,))
    sonu = cagrilar[0][1].rsplit("SON HATIRLATMA", 1)[1]
    assert "İngilizce BIRAKILMAZ" in sonu and "Wake of Ruin -> Yıkım İzi" in sonu


def test_kosullu_kayit_listeye_girmez(monkeypatch):
    cagrilar = _sahte_ceviri(monkeypatch, ["[[1]] Efendi Yıkım İzi dişlerini gıcırdattı.\n\n[[2]] Gökyüzü boştu."])
    translate.translate_chapter(KAYNAK, api_key="k", glossary=SOZLUK, models=(GEMMA,),
                                kosullar={"Wake of Ruin": "yalnız unvan anlamında"})
    assert "İngilizce BIRAKILMAZ" not in cagrilar[0][1]


def test_duz_qwen_onarimi_ve_terimleri_kendisi_yapar(monkeypatch):
    """Düz Qwen seçeneğinde zincir değişmez, ayrı terim çıkarma isteği atılmaz."""
    qwen = "bedrock/qwen.qwen3-235b-a22b-2507"
    cagrilar = _sahte_ceviri(monkeypatch, [ILK, "[[1]] Efendi Yıkım İzi dişlerini gıcırdattı."])
    translate.translate_chapter(KAYNAK, api_key="k", glossary=SOZLUK, models=(qwen,))
    assert cagrilar[1][0][0] == qwen
    assert all(c[2] != translate.TERIM_CIKARMA_INSTRUCTION for c in cagrilar)


def test_karma_secenekte_terimleri_gemma_cikarir(monkeypatch):
    """2166 vakası: Qwen'in önerdiği sıradan sözcükler değil, Gemma'nın listesi kullanılır."""
    kaynak = "Gwyn entered the throne room.\n\nThe Knights bowed."
    ceviri = "[[1]] Gwyn taht odasına girdi.\n\n[[2]] Şövalyeler eğildi."
    cagrilar = _sahte_ceviri(monkeypatch, [ceviri], {"detected_names": ["Gwyn"], "detected_terms": {}})
    out = translate.translate_chapter(kaynak, api_key="k", glossary={}, models=(KARMA,))
    cikarma = [c for c in cagrilar if c[2] == translate.TERIM_CIKARMA_INSTRUCTION]
    assert len(cikarma) == 1 and cikarma[0][0][0] == GEMMA
    assert "Gwyn taht odasına girdi." in cikarma[0][1], "Gemma çeviriyi de görmeli"
    assert out["detected_names"] == ["Gwyn"] and out["detected_terms"] == {}


def test_karma_secenekte_terim_cikarma_bozuksa_cevirmenin_listesi_kalir(monkeypatch):
    kaynak = "Gwyn entered the throne room.\n\nThe Knights bowed."
    ceviri = "[[1]] Gwyn taht odasına girdi.\n\n[[2]] Şövalyeler eğildi."
    _sahte_ceviri(monkeypatch, [ceviri], {"baska": 1})
    out = translate.translate_chapter(kaynak, api_key="k", glossary={}, models=(KARMA,))
    assert out["detected_terms"] == {"Throne room": "Taht odası"}
    assert out["terim_alani_eksik"] == 1


def test_bedrock_istegi_kunye_icin_kaydedilir(monkeypatch):
    # 2026-12-14: Bedrock istekleri api_olay'a yazılmıyordu; künyenin süre dökümü ve
    # "Kullanılan model" satırı bu yüzden boş kalıyordu.
    from core import api_durum
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append((a, k)))
    monkeypatch.setattr(translate, "_akisli_uret",
                        lambda model, user, system, max_tokens: translate._MetinYanit("tamam", "STOP"))
    translate._tek_anahtarla_uret(lambda i: None, 0, "bedrock/google.gemma-4-31b", "u", "s", 100)
    (a, k), = kayitlar
    assert a[:4] == (api_durum.BEDROCK_KIMLIGI, 0, "bedrock/google.gemma-4-31b", api_durum.BASARI)



def test_openrouter_istegi_kunye_icin_kaydedilir(monkeypatch):
    # 2026-12-15: OpenRouter istekleri yazılmadığından ücretli Gemma bölümlerinde süre dökümü boştu.
    from core import api_durum
    kayitlar = []
    monkeypatch.setattr(api_durum, "istek_kaydet", lambda *a, **k: kayitlar.append((a, k)))
    monkeypatch.setattr(translate, "_akisli_uret",
                        lambda model, user, system, max_tokens: translate._MetinYanit("tamam", "STOP"))
    model = "openrouter/google/gemma-4-31b-it"
    translate._tek_anahtarla_uret(lambda i: None, 0, model, "u", "s", 100)
    (a, k), = kayitlar
    assert a[:4] == (api_durum.OPENROUTER_KIMLIGI, 0, model, api_durum.BASARI)

def test_token_sayisi_ve_bitis_nedeni_istek_kaydina_yazilir(monkeypatch, temp_db):
    # 2167'deki 107 sn'lik doğrulama çağrısında token sayısı yoktu; sınıra mı dayandı,
    # Bedrock mu yavaşladı anlaşılamadı. Sayı yalnız `include_usage` istenince gelir.
    import json, sqlite3
    from core import db
    monkeypatch.setenv("BEDROCK_API_KEY", "br_test")
    istekler = []
    satirlar = _akis_satirlari('{"translation": "x"}')
    satirlar.insert(-1, "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "length"}]}))
    satirlar.insert(-1, "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 41, "completion_tokens": 6144}}))

    def stream(method, url, **kw):
        istekler.append(kw)
        return _SahteAkis(satirlar=satirlar)

    monkeypatch.setattr(translate.httpx, "stream", stream)
    yanit, _ = translate._generate_with_fallback(_fabrika_kullanilmamali, (GEMMA,), "p")
    assert istekler[0]["json"]["stream_options"] == {"include_usage": True}
    assert translate._token_sayilari(yanit) == (41, 6144)
    with sqlite3.connect(db.db_path()) as c:
        satir = c.execute("SELECT giris_token, cikis_token, bitis FROM api_olay WHERE tur='istek'"
                          " ORDER BY id DESC LIMIT 1").fetchone()
    assert satir == (41, 6144, "length")
