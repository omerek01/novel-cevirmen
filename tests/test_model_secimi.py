"""Çeviri modeli SEÇİMİ: ayar deposu, zincir kurulumu ve uçlar.

Seçim zincirin YERİNİ ALMAZ, BAŞINA geçer. Ölçüldü (2026-09-02) ki 3.7 ve 3.8 bu
projenin uzunluktaki isteklerini sık sık 503 ile reddediyor; seçim "yalnız bunu
kullan" diye yorumlansaydı o modeli seçen kullanıcının okuması modelin kapasitesi
daraldığı anda TÜMDEN dururdu.
"""
import pytest
from fastapi.testclient import TestClient

import server
from core import settings, translate


@pytest.fixture(autouse=True)
def _varsayilana_don():
    """Ayar DB'de kalıcı; testler arası sızarsa iddialar sıraya bağımlı olur."""
    settings.set(translate.MODEL_AYAR_ANAHTARI, translate.VARSAYILAN_MODEL)
    yield
    settings.set(translate.MODEL_AYAR_ANAHTARI, translate.VARSAYILAN_MODEL)


def _client() -> TestClient:
    return TestClient(server.app)


# ---------- ayar deposu ----------

def test_ayar_yazilir_ve_okunur():
    settings.set("deneme", "bir")
    assert settings.get("deneme") == "bir"
    settings.set("deneme", "iki")  # UPSERT: ikinci yazma satırı günceller
    assert settings.get("deneme") == "iki"


def test_olmayan_ayar_varsayilani_doner():
    assert settings.get("hic-yazilmadi", "varsayilan") == "varsayilan"


# ---------- zincir kurulumu ----------

def test_secilen_model_zincirin_basina_gecer():
    zincir = translate.zincir_kur("gemini-3.8-flash")
    assert zincir[0] == "gemini-3.8-flash"
    # Gerisi YEDEK olarak korunur: seçilen model 503 verirse okuma durmamalı.
    assert zincir[1:] == translate.DEFAULT_MODELS


def test_zincirde_ayni_model_iki_kez_denenmez():
    """Zaten zincirde olan bir model seçilirse başa alınır ama TEKRAR ETMEZ —
    yoksa o model kotasını iki kez yakar ve alt halkalara geç inilirdi."""
    zincir = translate.zincir_kur("gemini-3.5-flash")
    assert zincir[0] == "gemini-3.5-flash"
    assert len(zincir) == len(set(zincir))
    assert set(zincir) == set(translate.DEFAULT_MODELS)


def test_varsayilan_secim_zinciri_degistirmez():
    """Ayara hiç dokunulmamışsa davranış birebir eskisi gibi kalmalı."""
    assert translate.zincir_kur(translate.VARSAYILAN_MODEL) == translate.DEFAULT_MODELS


@pytest.mark.parametrize("bozuk", ["", None, "gpt-5", "gemini-3.6-flash-lite"])
def test_taninmayan_secim_sessizce_varsayilana_duser(bozuk):
    """Ayar tablosunda elle bozulmuş bir değer, her isteği 404'e çarpan bir BİRİNCİ
    halka yaratırdı ve arıza "model meşgul" kılığına girerdi."""
    assert translate.zincir_kur(bozuk) == translate.DEFAULT_MODELS


def test_secilebilir_modeller_kullanicinin_istedikleri():
    """Kullanıcı kararı: altı Gemini + iki Claude seçilebilir.

    2026-09-06'da `gemini-2.5-flash` eklendi. Sıra SÜRÜM sırasıdır (yeniden
    eskiye); okuyucu listeyi olduğu gibi çiziyor, karıştırmak kullanıcıyı "hangisi
    daha yeni" sorusuyla baş başa bırakırdı.
    """
    assert translate.SECILEBILIR_ADLAR == (
        "abonelik/claude-opus-5-6",  # 2026-12-22: Claude Code, abonelik limitinden
        "abonelik/claude-sonnet-5-6",
        "abonelik/gemini-4-neon",  # 2026-12-22: Antigravity CLI, Google AI Pro kotasından
        "abonelik/gemini-helium",
        "wayfinder/ucretsiz",  # 2026-12-08: çok modelli ücretsiz çeviri (B seçeneği)
        "gemini-4-helium",  # 2026-12-19: ücretsiz katmanda, Hydrogen'in yerine çıktı, düşünme kapalı
        "gemini-4-hydrogen",  # 2026-12-08: ücretsiz katmanda, Gemini 4'ün tek ücretsizi
        "gemma-4-31b-it",  # 2026-12-11: Google'ın açık modeli, yalnız ücretsiz sürümü var
        "gemma-4-26b-a4b-it",  # 2026-12-11: aynı ailenin hızlı (MoE) sürümü
        "gemini-3.8-flash",
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-2.5-flash",
        "moonshotai/kimi-k3.1-pro",  # 2026-12-08: ücretsiz, NVIDIA üzerinden
        "nvidia/nemotron-3-ultra-550b-a55b",  # 2026-12-17: ücretsiz, NVIDIA kataloğundan
        "z-ai/glm-5.3-flash",
        "stepfun-ai/step-5-preview",
        "qwen/qwen4-35b-a3b",
        "thinkingmachines/inkling-2-small",
        "sandbase/deepseek/deepseek-v4.1-flash:free",  # 2026-12-07: ücretsiz, SandBase üzerinden
        "orca/tencent/hy4-preview-free",  # 2026-12-08: ücretsiz, OrcaRouter üzerinden
        "orca/tencent/hy3-free",
        "cohere/command-a-translate-08-2025",  # 2026-12-08: ücretsiz deneme anahtarı, Cohere
        "cohere/command-a-plus-05-2026",
        "explabs/gpt-6-luna:free",  # 2026-12-08: ücretsiz plan, Experiential Labs
        "explabs/deepseek-v4.1-flash-1214-uncensored:free",  # 2026-12-18: 1017/1214 ücretsizi hesaba kapalı (403)
        "openrouter/google/gemma-4-31b-it:free",  # 2026-12-11: ücretsiz, OpenRouter, düşünme kapalı
        "openrouter/google/gemma-4-26b-a4b-it:free",
        "openrouter/meta/muse-ember-1.1:free",  # 2026-12-15: ücretsiz, Meta, düşünme düşük
        "openrouter/z-ai/glm-5.3:free",  # 2026-12-15: ücretsiz, Z.ai, kalite denetimi için
        "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",  # 2026-12-17: ücretsiz, NVIDIA'dan ayrı kota
        "openrouter/prime-intellect/intellect-4:free",  # 2026-12-19: ücretsiz, Prime Intellect, düşünme minimal
        "cloudflare/qwen3.8-27b",  # 2026-12-17: ücretsiz günlük kota, Cloudflare, düşünme kapalı
        "cloudflare/gemma-4-26b-a4b-it",
        "openai/gpt-5.4",  # 2026-12-18: veri paylaşımı karşılığı ücretsiz günlük kota, düşünme kapalı
        "openai/gpt-5.2",
        "openai/gpt-5.1",
        "openai/gpt-5.4-mini",
        "openai/gpt-5.4-nano",
        "openrouter/google/gemma-4-31b-it",  # 2026-12-15: ÜCRETLİ, yalnız OpenInference (bf16)
        "openrouter/qwen/qwen4-35b-a3b",  # 2026-12-15: ÜCRETLİ, önce bf16 (Featherless), sonra fp8
        "openrouter/deepseek/deepseek-v4.1-flash-1017",  # 2026-12-16: ÜCRETLİ, yalnız fp8
        "openrouter/deepseek/deepseek-v4.1-flash-1214",
        "openrouter/google/gemini-helium",  # 2026-12-19: ÜCRETLİ, yalnız Google'ın uçları, düşünme minimal
        "openrouter/google/gemini-4-neon",
        "openrouter/mistralai/mistral-5-flash",  # 2026-12-19: ÜCRETLİ, yalnız Mistral'in API'si
        "bedrock/google.gemma-4-31b",  # 2026-12-12: AWS kredisinden (ücretli), düşünme orta
        "bedrock/google.gemma-4-26b-a4b",
        "bedrock/google.gemma-4-e2b",
        "bedrock/qwen.qwen3-235b-a22b-2507",
        "bedrock/qwen.qwen3-235b-a22b-2507+gemma-onarim",
        "bedrock/qwen.qwen3-coder-480b-a35b-instruct",  # 2026-12-20: düşünmesiz
        "bedrock/openai.gpt-oss-120b",
        "bedrock/xai.grok-4.3",  # 2026-12-20: düşünme `none`, yalnız /openai yolu
        "vertex/gemini-4-neon",  # 2026-11-27: ÜCRETLİ, çıkış tarihine göre yeniden eskiye
        "vertex/gemini-4-hydrogen",
        "vertex/gemini-4-carbon",
        "vertex/gemini-4-argon",  # 2026-10-21: ÜCRETLİ, yalnız Vertex (ücretsiz katmanda yok)
        "vertex/gemini-3.8-flash",  # 2026-09-30: ÜCRETLİ, Cloud deneme kredisinden
        "vertex/gemini-3.7-flash",
        "vertex/gemini-3.6-flash",  # 2026-09-26
        "vertex/gemini-3.1-pro-preview",  # 2026-11-20: ÜCRETLİ, ücretsiz katmanda yok
        "vertex/gemini-2.5-pro",  # 2026-11-20: ÜCRETLİ; ücretsiz katmanda 404/limit 0
        "claude-haiku-4-5",
        "claude-sonnet-5",
        "claude-sonnet-5-6",  # 2026-12-22: ÜCRETLİ, düşünme hep açık
        "claude-fable-5-2",  # 2026-11-21: ÜCRETLİ, düşünme hep açık
    )
    for m in translate.SECILEBILIR_MODELLER:
        assert m["etiket"] and m["not"], m  # etiket ve ölçüm notu okuyucuya çıkıyor


def test_secilebilir_liste_zincire_KENDILIGINDEN_girmez():
    """Ayrım load-bearing: seçilebilir liste bir TEKLİFTİR, zincir ise hiç kimse
    seçim yapmadığında herkesin düştüğü yoldur. Ölçülmemiş bir modeli zincire
    koymak, ayarı hiç açmamış bir kullanıcının çevirisini sessizce değiştirirdi.

    Yani listeye eklemek zincire eklemek DEĞİLDİR; zincire giriş ayrı bir karar
    ister (ölçüm + gerekçe). Bugün listede olup zincirde OLMAYAN modeller bunun
    kanıtı: 3.8 ve 3.7 uzun bölümleri 503 ile reddediyor, Claude ise ÜCRETLİ ve
    asla yedek halka olamaz.
    """
    for ad in ("gemini-4-helium", "gemini-4-hydrogen", "gemma-4-31b-it", "gemma-4-26b-a4b-it", "gemini-3.8-flash", "gemini-3.7-flash",
               "claude-haiku-4-5", "claude-sonnet-5"):
        assert ad in translate.SECILEBILIR_ADLAR
        assert ad not in translate.DEFAULT_MODELS


def test_2_5_flash_zincire_YEDEK_halka_olarak_girdi():
    """2026-09-15, kullanıcı kararı: 2.5 listeden ZİNCİRE terfi etti.

    Gerekçe bir arıza: zincirin iki halkası da 3.x ailesindendi ve aile 404
    dönmeye başlayınca çeviri tümden durdu. 2.5 farklı nesil, kotası ayrı.

    SONDA olması şart — 3.6-flash ölçümde hâlâ daha iyi (uzunluk oranı 0,972 /
    0,932). Başa alınsaydı 3.x geri geldiğinde herkesin çevirisi sessizce daha
    kötü bir modele kayardı ve bunu fark etmek zor olurdu.
    """
    gemini = [m for m in translate.DEFAULT_MODELS if translate.gemini_modeli(m)]
    assert gemini[-1] == "gemini-2.5-flash"  # SON Gemini halkası
    assert translate.VARSAYILAN_MODEL == "gemini-3.6-flash"  # ilk halka DEĞİŞMEDİ


def test_zincirdeki_model_secilince_basa_gecer_ve_TEKRARLAMAZ():
    """Seçilince başa geçer; zincirde zaten varsa ikinci kez denenmez — yoksa o
    model kotasını iki kez yakar ve alt halkalara geç inilirdi."""
    zincir = translate.zincir_kur("gemini-2.5-flash")
    assert zincir[0] == "gemini-2.5-flash"
    assert len(zincir) == len(set(zincir))
    assert set(zincir) == set(translate.DEFAULT_MODELS)


def test_gemini_3_onizleme_LISTEDE_DEGIL():
    """Tel tuzağı: `gemini-3-flash-preview` ölçülerek ELENDİ, geri gelmemeli.

    Ölçüm (2026-09-06): hizalamayı 3/3 kaybetti, uzunluk oranı 0,436 — metnin
    yarısını atıp özetliyor. Zincir bunu kurtaramaz (düşme yalnız HATADA olur,
    başarılı ama kötü yanıtta olmaz), yani seçilseydi iki dilli okuma ve
    İngilizce-kalıntı denetimi o bölümlerde tümden ölürdü.

    `gemini-3-flash` / `gemini-3.0-flash` adları da API'de YOK (404).
    """
    for ad in ("gemini-3-flash-preview", "gemini-3-flash", "gemini-3.0-flash"):
        assert ad not in translate.SECILEBILIR_ADLAR
        assert ad not in translate.DEFAULT_MODELS


def test_flash_lite_SECILEBILIR_LISTEDE_DEGIL():
    """Lite yalnız zincirden değil, TEKLİF listesinden de çıktı.

    Seçenek listesi bir TEKLİFTİR: kaliteyi ölçülerek en kötü çıkan halkayı
    teklif etmek, `gemini-3-flash-preview` kararıyla aynı hatayı tekrarlamak
    olurdu. Zincirden çıkarıp listede bırakmak da tutarsız olurdu — kullanıcı
    seçer, zincir onu ilk halka yapar ve kaldırılmış model geri gelirdi.
    """
    assert "gemini-3.5-flash-lite" not in translate.SECILEBILIR_ADLAR
    assert translate.zincir_kur("gemini-3.5-flash-lite") == translate.DEFAULT_MODELS


def test_ucretli_modeller_isaretli():
    """Okuyucu ücretliyi ücretsizden AYIRT edebilmeli: rozetsiz bir liste,
    kullanıcının farkında olmadan para harcayan bir model seçmesine yol açardı."""
    ucretli = {m["ad"] for m in translate.SECILEBILIR_MODELLER if m.get("ucretli")}
    claude = {ad for ad, b in translate.CLAUDE_MODELLER.items()
              if not b.get("yalniz_kalite") and not b.get("abonelik")}
    bedrock = {ad for ad, b in translate.BEDROCK_MODELLER.items() if not b.get("yalniz_kalite")}
    assert ucretli == (claude | set(translate.VERTEX_MODELLER) | bedrock
                       | set(translate.OPENROUTER_UCRETLI_MODELLER))
    for m in translate.SECILEBILIR_MODELLER:
        if m.get("ucretli"):
            assert "ÜCRETLİ" in m["not"], m  # not da açıkça söylemeli


def test_varsayilan_model_secilebilirler_arasinda():
    """Aksi hâlde okuyucu hiçbir düğmeyi basılı gösteremez ve kullanıcı seçili
    modeli göremezdi."""
    assert translate.VARSAYILAN_MODEL in translate.SECILEBILIR_ADLAR


# ---------- Claude: ÜCRETLİ, yalnız açıkça seçilince, yedeksiz ----------

def test_claude_secilince_zincir_TEK_HALKA():
    """İşin emniyet kilidi. Ücretli bir halkanın ALTINA ücretsiz yedek koymak cazip
    ama iki şeyi birden bozardı: künye "Claude" derken bölümü Gemini çevirmiş
    olabilirdi, ve daha kötüsü tersi yönde "Gemini'nin altına Claude koyalım"
    demenin önü açılırdı — sessiz harcamanın kapısı."""
    for ad in translate.CLAUDE_MODELLER:
        if ad in translate.SECILEBILIR_ADLAR:
            assert translate.zincir_kur(ad) == (ad,), ad


def test_ucretsiz_zincir_ASLA_claude_a_inmez():
    """Sürpriz harcama YAPISAL olarak imkânsız olmalı: Gemini seçiliyken kota
    dolsa bile ücretli halkaya inilmez. Bu projede bir kez ödenmiş ders —
    OpenRouter'ın `:free` soneki düştüğünde istek 200 dönüyor, çeviri çalışıyor,
    hiçbir hata görünmüyor, yalnız fatura işliyordu."""
    assert not any(translate._claude_modeli(m) for m in translate.DEFAULT_MODELS)
    for ad in translate.SECILEBILIR_ADLAR:
        if translate._claude_modeli(ad):
            continue
        zincir = translate.zincir_kur(ad)
        assert not any(translate._claude_modeli(m) for m in zincir), zincir


def test_claude_kunyede_kendi_adiyla_gorunur():
    """Rozet "GEMINI" deseydi hangi motorun para harcadığı gizlenmiş olurdu."""
    assert translate.motor_adi("claude-haiku-4-5") == "claude"
    assert translate.motor_adi("claude-sonnet-5") == "claude"
    assert translate.motor_adi("gemini-3.6-flash") == "gemini"


def test_claude_ornekleme_parametresi_TASIMAZ():
    """Gemini yolundaki `temperature=0.3` Claude'a KOPYALANMAZ.

    İki bağımsız sebep: SDK'nın akış yardımcısı örnekleme parametrelerini hiç
    kabul etmiyor (`stream()` imzasında yok — ilk gerçek çağrı `TypeError` ile
    patladı) ve Sonnet 5 onları zaten 400 ile reddediyor."""
    for bilgi in translate.CLAUDE_MODELLER.values():
        assert "temperature" not in bilgi, bilgi


def test_sonnet5_dusunmeyi_ACIKCA_kapatir():
    """Sonnet 5'te `thinking` HİÇ verilmezse adaptif düşünme AÇIK gelir ve düşünme
    çıktısı da ÇIKIŞ tokenı olarak faturalanır ($10/M). Çeviri mekanik bir iş:
    kazanç belirsiz, maliyet düzenli."""
    assert translate.CLAUDE_MODELLER["claude-sonnet-5"]["dusunme"] == {
        "type": "disabled"
    }


def _sahte_claude(monkeypatch, stop_reason, metin="yarım çeviri"):
    """`anthropic.Anthropic`'i taklit eder; gönderilen gövdeyi döndürür."""
    import anthropic
    from types import SimpleNamespace

    gonderilen = {}

    class _Akis:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=metin)],
                stop_reason=stop_reason,
                usage=SimpleNamespace(input_tokens=1, output_tokens=1),
            )

    class _Istemci:
        def __init__(self, **_):
            self.messages = SimpleNamespace(stream=lambda **g: (gonderilen.update(g), _Akis())[1])

    monkeypatch.setenv("CLAUDE_API_KEY", "k")
    monkeypatch.setattr(anthropic, "Anthropic", _Istemci)
    return gonderilen


@pytest.mark.parametrize("model", ["claude-fable-5-2", "claude-sonnet-5-6"])
def test_dusunmesi_kapanmayan_claude_yalniz_dusuk_efor_gonderir(monkeypatch, model):
    """Bu modellerde `thinking: disabled` 400 verir; derinlik yalnız eforla iner.
    Düşünme çıkış tokenı olarak faturalandığı için efor `low`."""
    govde = _sahte_claude(monkeypatch, "end_turn")
    yanit = translate._claude_uret(model, "u", "s", 32768)
    assert govde["model"] == model and govde["max_tokens"] == 32768
    assert "thinking" not in govde
    assert govde["output_config"] == {"effort": "low"}
    assert yanit.text == "yarım çeviri" and yanit.finish_reason == "STOP"


@pytest.mark.parametrize("model, tavan", [
    ("claude-fable-5-2", 8192), ("claude-sonnet-5-6", 8192), ("claude-sonnet-5", 512)])
def test_dusunen_claude_kisa_istekte_dusunme_payi_alir(monkeypatch, model, tavan):
    """Düşünme `max_tokens`tan yer: "Öner" 512 tokenla ister, hepsi düşünmeye giderse
    yanıt boş ya da yarım JSON gelir. Düşünmesi kapalı modelin sınırı değişmez."""
    govde = _sahte_claude(monkeypatch, "end_turn")
    translate._claude_uret(model, "u", "s", 512)
    assert govde["max_tokens"] == tavan


def test_secilebilir_claude_modellerinin_fiyati_var():
    """Fiyatı yazılmayan model maliyet tahmininde 0 $ sayılır (`kullanim._maliyet`)."""
    claude = {ad for ad in translate.SECILEBILIR_ADLAR
              if translate._claude_modeli(ad) and not translate.CLAUDE_MODELLER[ad].get("abonelik")}
    assert "claude-sonnet-5-6" in claude and claude <= set(translate.kullanim.FIYAT)


def test_claude_reti_yarim_metni_basari_saymaz(monkeypatch):
    """Ret HTTP 200 döner ve metin yarım kalabilir; yarım çeviri kaydedilmemeli."""
    _sahte_claude(monkeypatch, "refusal")
    yanit = translate._claude_uret("claude-fable-5-2", "u", "s", 32768)
    assert yanit.text == ""


def test_claude_anahtari_iki_adi_da_kabul_eder(monkeypatch):
    """`CLAUDE_API_KEY` kullanıcının bu projede yazdığı ad, `ANTHROPIC_API_KEY`
    SDK'nın kanonik adı. Birini dayatmak, diğerini yazan kurulumu sessizce
    anahtarsız gösterirdi."""
    for ad in translate.CLAUDE_ANAHTAR_ENVLERI:
        monkeypatch.delenv(ad, raising=False)
    assert translate.claude_anahtari() == ""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    assert translate.claude_anahtari() == "a"
    monkeypatch.setenv("CLAUDE_API_KEY", "c")
    assert translate.claude_anahtari() == "c"  # proje adı öncelikli


def test_claude_anahtari_yoksa_kapi_gemini_ile_acilir(monkeypatch):
    """Claude anahtarı olmayan kurulum (telefon, ikinci makine) bozulmamalı."""
    for ad in translate.CLAUDE_ANAHTAR_ENVLERI:
        monkeypatch.delenv(ad, raising=False)
    assert translate.ceviri_anahtari_var_mi("gemini-anahtari")


# ---------- zincir AYARDAN çözülür (tek nokta) ----------

def test_secili_zincir_ayari_okur():
    settings.set(translate.MODEL_AYAR_ANAHTARI, "gemini-3.7-flash")
    assert translate.secili_zincir()[0] == "gemini-3.7-flash"


def test_ceviri_yolu_secilen_modeli_kullanir(monkeypatch):
    """`translate_chapter` zinciri AYARDAN çözmeli.

    Zinciri çağrı yerlerine tek tek geçirmek yerine tek noktada çözülmesinin sebebi
    somut: zinciri kullanan BEŞ yol var (okuma, prefetch, toplu çeviri, içe
    aktarılan sayfa, terim önerisi) ve biri güncellenmeyi unutulursa kullanıcı
    "modeli değiştirdim ama bazı bölümler hâlâ eskisiyle çevriliyor" derdi.
    """
    settings.set(translate.MODEL_AYAR_ANAHTARI, "gemini-3.8-flash")
    gorulen = {}

    def sahte(client_factory, models, user, system=None, max_tokens=None):
        gorulen["models"] = models
        return type("Y", (), {"text": '{"translation": "[[1]] çeviri"}'})(), models[0]

    monkeypatch.setattr(translate, "_generate_with_fallback", sahte)
    s = translate.translate_chapter("Bir paragraf.", api_key="k")
    assert gorulen["models"][0] == "gemini-3.8-flash"
    assert s["model"] == "gemini-3.8-flash"


def test_acikca_verilen_zincir_ayari_ezer(monkeypatch):
    """Testler ve bakım araçları kendi zincirini geçebilmeli."""
    settings.set(translate.MODEL_AYAR_ANAHTARI, "gemini-3.8-flash")
    gorulen = {}

    def sahte(client_factory, models, user, system=None, max_tokens=None):
        gorulen["models"] = models
        return type("Y", (), {"text": '{"translation": "[[1]] x"}'})(), models[0]

    monkeypatch.setattr(translate, "_generate_with_fallback", sahte)
    translate.translate_chapter("Bir paragraf.", api_key="k", models=("ozel-model",))
    assert gorulen["models"] == ("ozel-model",)


# ---------- uçlar ----------

def test_get_secili_modeli_ve_secenekleri_doner():
    res = _client().get("/api/settings/model")
    assert res.status_code == 200
    data = res.json()
    assert data["secili"] == translate.VARSAYILAN_MODEL
    # Seçenekleri SUNUCU veriyor: okuyucuda ikinci bir liste tutulsaydı model
    # eklendiğinde ayrışır ve sunucunun tanımadığı bir ad gönderilebilirdi.
    assert [m["ad"] for m in data["secenekler"]] == [
        ad for ad in translate.SECILEBILIR_ADLAR if ad not in translate.VERTEX_MODELLER]


def test_post_modeli_kaydeder_ve_kalici_olur():
    client = _client()
    res = client.post("/api/settings/model", json={"model": "gemini-3.5-flash"})
    assert res.status_code == 200
    assert res.json()["secili"] == "gemini-3.5-flash"
    assert res.json()["zincir"][0] == "gemini-3.5-flash"
    # Yeni bir istek (yeni istemci) aynı seçimi görmeli — telefon ve PC ortak.
    assert _client().get("/api/settings/model").json()["secili"] == "gemini-3.5-flash"
    assert translate.secili_zincir()[0] == "gemini-3.5-flash"


def test_post_bilinmeyen_modeli_reddeder():
    """Sessizce yok saymak kullanıcıya "seçtim" dedirtip hiçbir şey değiştirmezdi."""
    res = _client().post("/api/settings/model", json={"model": "gpt-5"})
    assert res.status_code == 400
    assert _client().get("/api/settings/model").json()["secili"] == (
        translate.VARSAYILAN_MODEL
    )


def test_ucretsiz_hydrogen_istek_basina_uzun_sure_alir_ucretli_yedek_almaz():
    """Ücretsiz halkanın istemcisi 90 sn'lik; düşünmesi HIGH olan Hydrogen uzun parçada
    bunu aşıp sessizce 3.6'ya düşerdi. Süre yalnız ona verilir, öteki modeller aynı kalır.
    Ücretsiz Hydrogen seçimi ücretli 3.1 Pro yedeğini de ÇEKMEMELİ (o kural Vertex'e ait)."""
    assert translate._gemini_yapilandirmasi("s", 100, "gemini-4-hydrogen").http_options.timeout == 300_000
    assert translate._gemini_yapilandirmasi("s", 100, "gemini-3.6-flash").http_options is None
    assert translate.zincir_kur("gemini-4-hydrogen") == ("gemini-4-hydrogen", *translate.DEFAULT_MODELS)
    assert translate.gemini_modeli("gemini-4-hydrogen")


def test_ucretsiz_helium_her_cagrida_dusunmesiz_gider():
    """Kullanıcı isteği (2026-12-19): Helium düşünmesiz. Öteki Gemini 4'lerin reddettiği bütçe 0'ı
    kabul ediyor (yoklama: 0 düşünme tokeni); yan işin çağrı başına ayarı bunu açmaz. Ücretsiz
    seçim ücretli yedek çekmez, süre Hydrogen gibi 300 sn."""
    ayar = translate._gemini_yapilandirmasi("s", 100, "gemini-4-helium")
    assert ayar.thinking_config.thinking_budget == 0 and ayar.http_options.timeout == 300_000
    tok = translate._DUSUNME_AYARI.set({"thinking_level": "low"})
    try:
        assert translate._gemini_yapilandirmasi("s", 100, "gemini-4-helium").thinking_config.thinking_budget == 0
    finally:
        translate._DUSUNME_AYARI.reset(tok)
    assert translate.zincir_kur("gemini-4-helium") == ("gemini-4-helium", *translate.DEFAULT_MODELS)
    assert translate.gemini_modeli("gemini-4-helium") and translate.MODEL_DENEME_SINIRI["gemini-4-helium"] == 2


def test_gemma_ucretsiz_havuzdan_gecer_dusunme_alani_hic_gitmez():
    """Gemma 4 düşünme bütçesini de düzeyini de 400 ile reddediyor (yoklama 2026-12-11).
    Yan işlerin çağrı başına düşünme ayarı ona sızsaydı her çağrı düşer, seçim sessizce
    sıradaki modele inerdi. Kısa istek 24 sn sürdü: süresi Hydrogen gibi 300 sn."""
    for gemma in ("gemma-4-31b-it", "gemma-4-26b-a4b-it"):
        _gemma_dusunme_ayari_gitmez(gemma)


def _gemma_dusunme_ayari_gitmez(gemma):
    for ayar in ({"thinking_level": "low"}, {"thinking_budget": 0}, {"thinking_budget": 2048}):
        tok = translate._DUSUNME_AYARI.set(ayar)
        try:
            # `minimal` kaliteyi düşürdü (kullanıcı, 2026-12-11): model kendi ayarında düşünür.
            assert translate._gemini_yapilandirmasi("s", 100, gemma).thinking_config is None
            # Öteki modeller etkilenmez.
            assert translate._gemini_yapilandirmasi("s", 100, "gemini-3.6-flash").thinking_config
        finally:
            translate._DUSUNME_AYARI.reset(tok)
    assert translate._gemini_yapilandirmasi("s", 100, gemma).http_options.timeout == 480_000
    assert translate.gemini_modeli(gemma)
    assert translate.zincir_kur(gemma) == (gemma, *translate.DEFAULT_MODELS)
    secenek = next(m for m in translate.SECILEBILIR_MODELLER if m["ad"] == gemma)
    assert not secenek.get("ucretli") and secenek["grup"] == translate.GRUP_GEMINI


# ---------- Kalite denetimi modeli (2026-12-14) ----------

SONNET_BEDROCK = "bedrock/anthropic.claude-sonnet-5"


def test_kalite_modeli_secilmezse_denetimi_ceviri_zinciri_yapar(temp_db):
    zincir = ("bedrock/google.gemma-4-31b",)
    assert translate.kalite_zinciri(zincir) == zincir
    settings.set(translate.KALITE_AYAR_ANAHTARI, "uydurma-model")  # tanınmayan ad: yok sayılır
    assert translate.kalite_zinciri(zincir) == zincir


def test_kalite_modeli_secilince_onde_ceviri_zinciri_yedekte(temp_db):
    settings.set(translate.KALITE_AYAR_ANAHTARI, SONNET_BEDROCK)
    assert translate.kalite_zinciri(("bedrock/google.gemma-4-31b",)) == (
        SONNET_BEDROCK, "bedrock/google.gemma-4-31b")


def test_bedrock_sonnet_ceviri_listesinde_yok():
    assert SONNET_BEDROCK not in translate.SECILEBILIR_ADLAR
    assert set(translate.KALITE_MODELLERI) <= set(translate.CLAUDE_MODELLER)


def test_bedrock_sonnet_mantle_istemcisi_ve_bedrock_anahtariyla_gider(monkeypatch):
    import anthropic
    gonderilen = _sahte_claude(monkeypatch, "end_turn", metin='{"ok": true}')
    kurulum = {}
    sahte = anthropic.Anthropic  # _sahte_claude'un taklidi
    monkeypatch.setattr(anthropic, "AnthropicBedrockMantle",
                        lambda **kw: (kurulum.update(kw), sahte())[1])
    monkeypatch.setenv("BEDROCK_API_KEY", "br_test")
    eklenen = []
    monkeypatch.setattr(translate.kullanim, "ekle", lambda *a: eklenen.append(a))
    yanit = translate._claude_uret(SONNET_BEDROCK, "u", "s", 1000)
    assert kurulum == {"api_key": "br_test", "aws_region": "us-east-1"}
    assert gonderilen["model"] == "anthropic.claude-sonnet-5"
    assert gonderilen["thinking"] == {"type": "disabled"} and "temperature" not in gonderilen
    assert yanit.text == '{"ok": true}' and yanit.usage_metadata.prompt_token_count == 1
    assert not eklenen  # AWS harcaması Google kredi göstergesine yazılmaz


def test_bedrock_sonnet_erisim_yoksa_zincir_siradakine_gecer(monkeypatch):
    """403 "not available for this account" (2026-12-14): kalite denetimi düşmemeli."""
    import anthropic
    import httpx

    class _Red:
        def __init__(self, **_):
            istek = httpx.Request("POST", "https://x")
            hata = anthropic.PermissionDeniedError(
                "erişim yok", response=httpx.Response(403, request=istek), body=None)
            def stream(**_):
                raise hata
            self.messages = type("M", (), {"stream": staticmethod(stream)})()

    monkeypatch.setattr(anthropic, "AnthropicBedrockMantle", _Red)
    monkeypatch.setenv("BEDROCK_API_KEY", "br_test")
    with pytest.raises(translate._KodluHata) as e:
        translate._claude_uret(SONNET_BEDROCK, "u", "s", 1000)
    assert e.value.code == 404


GLM = "openrouter/z-ai/glm-5.3:free"


def test_kalite_modeli_ayari_uctan_okunur_yazilir(temp_db):
    client = _client()
    veri = client.get("/api/settings/model").json()
    assert veri["kalite_secili"] == ""
    adlar = [m["ad"] for m in veri["kalite_secenekler"]]
    abonelik = [ad for ad, b in translate.CLAUDE_MODELLER.items() if b.get("abonelik")]
    one = abonelik + list(translate.KALITE_MODELLERI)
    assert adlar[:len(one)] == one  # abonelik, sonra Sonnet
    assert GLM in adlar and "gemini-3.6-flash" in adlar
    assert client.post("/api/settings/kalite-modeli", json={"model": SONNET_BEDROCK}).status_code == 200
    assert client.get("/api/settings/model").json()["kalite_secili"] == SONNET_BEDROCK
    assert client.post("/api/settings/kalite-modeli", json={"model": "uydurma"}).status_code == 400
    assert client.post("/api/settings/kalite-modeli", json={"model": GLM}).status_code == 200
    assert translate.kalite_zinciri(("a",)) == (GLM, "a")  # GLM düşerse çeviri zinciri sürer
    assert client.post("/api/settings/kalite-modeli", json={"model": ""}).status_code == 200
    assert translate.kalite_zinciri(("a",)) == ("a",)
