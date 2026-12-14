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
    assert set(secenekler) == set(translate.BEDROCK_MODELLER)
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
    # Kullanıcı isteği (2026-12-14): Gemma 4 model kartının örneklemesi, JSON'suz çeviri.
    assert kw["json"]["temperature"] == 1.0 and kw["json"]["top_p"] == 0.95
    assert "response_format" not in kw["json"]
    sistem = kw["json"]["messages"][0]["content"]
    assert translate.DUZ_METIN_TALIMATI in sistem and "detected_" not in sistem
    assert sistem.endswith(translate.ROMAN_DILI)


def test_gemmada_ceviri_disi_json_gorevi_json_kalir(monkeypatch):
    """Ayrı terim çıkarma gibi görevler aynı modelde JSON kipinde, talimatı değişmeden gider."""
    monkeypatch.setenv("BEDROCK_API_KEY", "br_test")
    istekler = []

    def stream(method, url, **kw):
        istekler.append(kw)
        return _SahteAkis(satirlar=_akis_satirlari('{"detected_names": []}'))

    monkeypatch.setattr(translate.httpx, "stream", stream)
    translate._generate_with_fallback(_fabrika_kullanilmamali, (GEMMA,), "p",
                                      system=translate.TERIM_CIKARMA_INSTRUCTION)
    govde = istekler[0]["json"]
    assert govde["response_format"] == {"type": "json_object"}
    assert govde["messages"][0]["content"] == translate.TERIM_CIKARMA_INSTRUCTION


@pytest.mark.parametrize("ad", ["bedrock/qwen.qwen3-235b-a22b-2507", "bedrock/openai.gpt-oss-120b"])
def test_qwen_ve_gpt_oss_v1_yoluna_dusunme_alanisiz_gider(monkeypatch, ad):
    """Bu iki model eski yolda 400 veriyor; Gemma da yeni yolda. Yol modele göre seçilir."""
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
    # Gemma'nın düz metin ve sıcaklık ayarı ötekilere sızmaz.
    assert kw["json"]["response_format"] == {"type": "json_object"} and kw["json"]["temperature"] == 0.3
    assert kw["json"]["messages"][0]["content"] == translate.SYSTEM_INSTRUCTION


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


def _sahte_ceviri(monkeypatch, yanitlar, cikarilan=None, duz=False):
    """`_generate_with_fallback`'i sahteler: çeviri istekleri sırayla `yanitlar`ı (`duz` ise
    JSON'suz), ayrı terim çıkarma isteği `cikarilan`ı döner. Çağrılar (zincir, istem, sistem)
    olarak kaydedilir."""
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
            text = govde["translation"] if duz and "translation" in govde else json.dumps(govde)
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


def test_gemma_duz_metin_cevirir_terimleri_ayri_cagri_cikarir(monkeypatch, caplog):
    """Gemma düz metin döner: çeviri alınır, ad/terimleri Gemma'nın ayrı çağrısı verir, eksik alan uyarısı çıkmaz."""
    kaynak = "Gwyn entered the throne room.\n\nThe Knights bowed."
    ceviri = "[[1]] Gwyn taht odasına girdi.\n\n[[2]] Şövalyeler eğildi."
    cagrilar = _sahte_ceviri(monkeypatch, [ceviri], {"detected_names": ["Gwyn"], "detected_terms": {}},
                             duz=True)
    out = translate.translate_chapter(kaynak, api_key="k", glossary={}, models=(GEMMA,))
    assert out["translation"] == "Gwyn taht odasına girdi.\n\nŞövalyeler eğildi."
    cikarma = [c for c in cagrilar if c[2] == translate.TERIM_CIKARMA_INSTRUCTION]
    assert len(cikarma) == 1 and cikarma[0][0][0] == GEMMA
    assert out["detected_names"] == ["Gwyn"] and out["detected_terms"] == {}
    assert not out.get("terim_alani_eksik")
    assert "ad/terim alanları yok" not in caplog.text


def test_duz_metin_talimati_yalniz_ceviri_sozlesmesini_degistirir():
    duz = translate._duz_metin_sistemi(translate.SYSTEM_INSTRUCTION)
    assert duz.startswith(translate.SYSTEM_INSTRUCTION.split(translate._JSON_CAPASI, 1)[0][:200])
    assert translate._CEVIRI_JSON_CAPASI not in duz and "detected_" not in duz
    assert translate._duz_metin_sistemi(translate.TERIM_CIKARMA_INSTRUCTION) is None
