"""Claude aboneliği (sunucudaki Claude Code): ayrı anahtar, API anahtarı sızmaz, yedeksiz. Çevrimdışı."""
import json
import subprocess
from types import SimpleNamespace

import pytest

from core import api_durum, ceviri_asamalari, translate

OPUS = "abonelik/claude-opus-5-6"


@pytest.fixture
def calistir(monkeypatch):
    """`subprocess.run` taklidi: verilen yanıtı döndürür, çağrıları kaydeder."""
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "abone")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ucretli")
    monkeypatch.setenv("CLAUDE_API_KEY", "ucretli")
    monkeypatch.setattr(translate.shutil, "which", lambda ad, path=None: f"/bin/{ad}")
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)
    cagrilar = []

    def kur(yanit=None, **ek):
        veri = {"is_error": False, "result": "merhaba", "stop_reason": "end_turn",
                "usage": {"input_tokens": 2, "cache_creation_input_tokens": 10, "output_tokens": 5}} | ek

        def run(komut, **kw):
            cagrilar.append((komut, kw))
            if isinstance(yanit, Exception):
                raise yanit
            return SimpleNamespace(stdout=json.dumps(veri) if yanit is None else yanit, returncode=1)

        monkeypatch.setattr(translate.subprocess, "run", run)
        return cagrilar
    return kur


def _uret():
    return translate._generate_with_fallback(None, translate.zincir_kur(OPUS), "metin", "sistem")


def test_abonelik_anahtariyla_aracsiz_calisir_api_anahtari_gecmez(calistir):
    cagrilar = calistir()
    yanit, model = _uret()
    assert (yanit.text, yanit.finish_reason, model) == ("merhaba", "STOP", OPUS)
    assert translate._token_sayilari(yanit) == (12, 5)
    komut, kw = cagrilar[0]
    assert komut[:4] == ["/bin/choom", "-n", "1000", "--"]
    assert komut[komut.index("--model") + 1] == "claude-opus-5-6"
    assert komut[komut.index("--system-prompt") + 1] == "sistem" and komut[komut.index("--tools") + 1] == ""
    assert kw["input"] == "metin" and kw["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "abone"
    assert "ucretli" not in kw["env"].values()
    assert kw["env"]["CLAUDE_CODE_MAX_RETRIES"] == "1"  # iç tekrar dışarıdakiyle çarpılmasın


def test_abonelik_kendi_grubunda_ve_yedeksiz():
    secenek = {m["ad"]: m for m in translate.SECILEBILIR_MODELLER}[OPUS]
    assert secenek["grup"] == translate.GRUP_ABONELIK and not secenek.get("ucretli")
    assert translate.zincir_kur(OPUS) == (OPUS,) and translate.motor_adi(OPUS) == "claude"
    assert ceviri_asamalari._model_etiketi(OPUS) == "Opus 5.6 · abonelik"


@pytest.mark.parametrize("ek", [{"api_error_status": 429}, {"api_error_status": None}])
def test_limit_dolunca_tek_istek_ve_sebep_gorunur(calistir, ek):
    cagrilar = calistir(is_error=True, result="You've hit your limit, resets 5pm", **ek)
    with pytest.raises(translate.TranslateError, match="resets 5pm"):
        _uret()
    assert len(cagrilar) == 1


def test_sure_asimi_tekrarlanmaz(calistir):
    cagrilar = calistir(subprocess.TimeoutExpired("claude", 1))
    with pytest.raises(translate.TranslateError):
        _uret()
    assert len(cagrilar) == 1


def test_sunucu_hatasi_yeniden_denenir(calistir):
    cagrilar = calistir(is_error=True, result="Overloaded", api_error_status=529)
    with pytest.raises(translate.TranslateError):
        _uret()
    assert len(cagrilar) == translate.MAX_RETRIES


@pytest.mark.parametrize("yanit, ek, mesaj", [
    ("", {}, "yanıt vermeden kapandı"),
    (None, {"is_error": True, "result": "Invalid token", "api_error_status": 401}, "Invalid token"),
    (None, {"is_error": True, "result": "Prompt is too long (limit 200000)", "api_error_status": 400},
     "Claude Code hatası: Prompt"),
    (None, {"num_turns": 2}, "sığmadı")])  # `result` yalnız son parçadır
def test_bozuk_yanit_ve_giris_hatasi_acik_soylenir(calistir, yanit, ek, mesaj):
    cagrilar = calistir(yanit, **ek)
    with pytest.raises(translate.TranslateError, match=mesaj):
        _uret()
    assert len(cagrilar) == 1


def test_ret_yarim_metni_basari_saymaz(calistir):
    calistir(stop_reason="refusal", result="yarım")
    with pytest.raises(translate.TranslateError):
        _uret()


def test_anahtar_yoksa_surec_acilmaz(calistir, monkeypatch):
    cagrilar = calistir()
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    with pytest.raises(translate.TranslateError, match="bağlı değil"):
        _uret()
    assert not cagrilar


@pytest.mark.parametrize("yanit, ek", [
    ("", {}), (None, {"is_error": True, "result": "Invalid token", "api_error_status": 401}),
    (None, {"is_error": True, "result": "limit", "api_error_status": 429})])
def test_zincirde_yedek_varsa_ona_gecer(calistir, monkeypatch, yanit, ek):
    """Kalite ve onarım seçicilerinde çeviri zinciri yedektir; abonelik düşünce o çalışmalı."""
    calistir(yanit, **ek)
    monkeypatch.setattr(translate, "_akisli_uret", lambda m, *a: translate._MetinYanit("yedek", "STOP"))
    yedek = "bedrock/google.gemma-4-31b"
    yanit, model = translate._generate_with_fallback(None, (OPUS, yedek), "metin", "sistem")
    assert (yanit.text, model) == ("yedek", yedek)


def test_sirada_beklerken_iptal_edilen_istek_gonderilmez(calistir, monkeypatch):
    cagrilar = calistir()

    def iptal():
        raise api_durum.Iptal()

    monkeypatch.setattr(translate.api_durum, "iptal_kontrol", iptal)
    with pytest.raises(api_durum.Iptal):
        translate._abonelik_uret(OPUS, "metin", "sistem", 100)
    assert not cagrilar


NEON = "abonelik/gemini-4-neon"


@pytest.fixture
def agy(calistir, monkeypatch, tmp_path):
    ayar = tmp_path / "settings.json"
    ayar.write_text(json.dumps({"permissions": {"deny": sorted(translate._AGY_YASAKLARI)}}), encoding="utf-8")
    asil = translate.os.path.expanduser
    monkeypatch.setattr(translate.os.path, "expanduser",
                        lambda y: y.replace("~/.gemini/antigravity-cli", str(tmp_path))
                        .replace("~/.gemini", str(tmp_path)) if ".gemini" in y else asil(y))
    monkeypatch.setenv("GEMINI_API_KEY", "ucretli")

    def kur(yanit=None, **ek):
        return calistir(yanit, **({"status": "SUCCESS", "response": '```json\n{"a": 1}\n```',
                                   "usage": {"input_tokens": 7, "output_tokens": 3}} | ek))
    kur.ayar = ayar
    return kur


def _neon():
    return translate._generate_with_fallback(None, translate.zincir_kur(NEON), "metin", "sistem")


def test_gemini_aboneligi_yedeksiz_ve_api_anahtarsiz_calisir(agy):
    cagrilar = agy()
    yanit, model = _neon()
    assert (yanit.text, yanit.finish_reason, model) == ('{"a": 1}', "STOP", NEON)
    assert translate._token_sayilari(yanit) == (7, 3)
    komut, kw = cagrilar[0]
    assert komut[komut.index("--model") + 1] == "gemini-4-neon-medium" and kw["input"] == "sistem\n\nmetin"
    assert komut[komut.index("--agent") + 1] == "ceviri"
    ajan = (agy.ayar.parent / "config/agents/ceviri/agent.md").read_text(encoding="utf-8")
    assert "tools: []" in ajan and "excludeDefaultComponents: true" in ajan
    assert not {"ucretli", "abone"} & set(kw["env"].values()) and kw["env"]["SSH_CONNECTION"]
    assert translate.motor_adi(NEON) == "gemini" and translate.motor_adi(OPUS) == "claude"


@pytest.mark.parametrize("ayar", [
    "{}", "bozuk", '{"permissions": {"deny": ["command(*)"]}}',
    json.dumps({"permissions": {"deny": sorted(translate._AGY_YASAKLARI), "allow": ["command(ls)"]}})])
def test_arac_yasagi_eksikse_gemini_calismaz(agy, ayar):
    cagrilar = agy()
    agy.ayar.write_text(ayar, encoding="utf-8")
    with pytest.raises(translate.TranslateError, match="araç yasağı"):
        _neon()
    assert not cagrilar


@pytest.mark.parametrize("ek, mesaj", [
    ({"status": "ERROR", "error": "quota exhausted, resets 5pm"}, "resets 5pm"),
    ({"denied_actions": [{"action": "command"}]}, "araç kullanmaya"),
    ({"response": '```json\n{"translation": "[[1]] Bir. [[2]] Yarım kal'}, "yarıda kesildi")])
def test_gemini_hatasi_tek_istekte_gorunur(agy, ek, mesaj):
    cagrilar = agy(**ek)
    with pytest.raises(translate.TranslateError, match=mesaj):
        _neon()
    assert len(cagrilar) == 1


def test_gemini_yalniz_kendi_sohbet_kaydini_siler(agy, tmp_path):
    kimlik = "4acf0ec8-479b-4a59-968a-302bb0dae931"
    for ad in (kimlik, "baska"):
        (tmp_path / "brain" / ad).mkdir(parents=True)
        (tmp_path / "conversations").mkdir(exist_ok=True)
        (tmp_path / "conversations" / f"{ad}.db").write_text("x")
    agy(conversation_id=kimlik)
    _neon()
    assert [y.name for y in (tmp_path / "brain").iterdir()] == ["baska"]
    assert [y.name for y in (tmp_path / "conversations").iterdir()] == ["baska.db"]
    agy(conversation_id="../baska")
    _neon()
    assert (tmp_path / "brain" / "baska").exists()


def test_gemini_gecici_hatada_yeniden_dener(agy):
    cagrilar = agy(status="ERROR", error="503 Service Unavailable")
    with pytest.raises(translate.TranslateError):
        _neon()
    assert len(cagrilar) == translate.MAX_RETRIES
