"""Abonelik seçiliyken yedek ücretsizdir; listelerde abonelik başta, kapanan Vertex gizlidir.

Sözleşme: docs/superpowers/specs/2026-12-23-limit-bekleme-ve-model-listesi-design.md (bölüm 5, 6).
Çevrimdışı.
"""
import pytest
from fastapi.testclient import TestClient

import server
from core import settings, sozluk_dogrulama, translate

OPUS, SONNET = "abonelik/claude-opus-5-6", "abonelik/claude-sonnet-5-6"
GLM = "openrouter/z-ai/glm-5.3:free"
VERTEX = "vertex/gemini-3.8-flash"
ABONELIK = [ad for ad, b in translate.CLAUDE_MODELLER.items() if b.get("abonelik")]
LISTELER = {"secenekler", "kalite_secenekler", "dogrulama_secenekler", "yedek_secenekler"}
# Kayıt anahtarı, kaydı bildiren alan, seçildiği liste, adımın fiilen kullandığı zincir
ADIMLAR = [
    (translate.MODEL_AYAR_ANAHTARI, "secili", "secenekler", translate.secili_zincir),
    (translate.ONERI_AYAR_ANAHTARI, "oneri_secili", "secenekler", translate.oneri_zinciri),
    (translate.KALITE_AYAR_ANAHTARI, "kalite_secili", "kalite_secenekler", lambda: translate.kalite_zinciri(("m",))),
    (translate.PARAGRAF_ONARIM_AYAR_ANAHTARI, "onarim_secili", "kalite_secenekler",
     lambda: translate.paragraf_onarim_zinciri(("m",))),
    (translate.CILALAMA_AYAR_ANAHTARI, "cilalama_secili", "kalite_secenekler",
     lambda: translate.cilalama_zinciri(("m",))),
    (sozluk_dogrulama.DOGRULAMA_AYAR_ANAHTARI, "dogrulama_secili", "dogrulama_secenekler",
     sozluk_dogrulama.cevirinin_zinciri),
    (translate.YEDEK_AYAR_ANAHTARI, "yedek_secili", "yedek_secenekler", lambda: translate.yedek_zinciri(("m",))),
]


def _ayar():
    return TestClient(server.app).get("/api/settings/model").json()


def _vertex(liste):
    return [m["ad"] for m in liste if m["ad"] in translate.VERTEX_MODELLER]


@pytest.mark.parametrize("anahtar, zincir", [
    (translate.KALITE_AYAR_ANAHTARI, translate.kalite_zinciri),
    (translate.PARAGRAF_ONARIM_AYAR_ANAHTARI, translate.paragraf_onarim_zinciri)], ids=["kalite", "onarim"])
def test_abonelik_seciliyken_yedekte_ucretli_model_yok(anahtar, zincir):
    """Kullanıcı kararı: limit dolunca para harcanmaz. Başka abonelik modeli ücretli sayılmaz."""
    assert zincir((OPUS, "claude-sonnet-5")) == (OPUS, "claude-sonnet-5")  # seçim yoksa zincir aynen kalır
    settings.set(anahtar, OPUS)
    ceviri = ("claude-sonnet-5", "vertex/gemini-4-neon", "bedrock/google.gemma-4-31b",
              "openrouter/google/gemma-4-31b-it", SONNET, GLM, "gemini-3.5-flash")
    assert zincir(ceviri) == tuple(dict.fromkeys((OPUS, SONNET, GLM, "gemini-3.5-flash", *translate.DEFAULT_MODELS)))


def test_listelerde_abonelik_basta_vertex_yok():
    assert [m["ad"] for m in translate.SECILEBILIR_MODELLER][:len(ABONELIK)] == ABONELIK
    veri = _ayar()
    for ad in LISTELER:
        assert [m["ad"] for m in veri[ad]][:len(ABONELIK)] == ABONELIK, ad
        assert _vertex(veri[ad]) == [], ad
    # Gizlenen yalnız Vertex'tir.
    assert {m["ad"] for m in veri["secenekler"]} == set(translate.SECILEBILIR_ADLAR) - set(translate.VERTEX_MODELLER)


@pytest.mark.parametrize("anahtar, alan, liste, zincir", ADIMLAR, ids=[a[1] for a in ADIMLAR])
def test_kayitli_vertex_gorunur_kalir_secim_degismez(anahtar, alan, liste, zincir):
    settings.set(anahtar, VERTEX)
    veri = _ayar()
    assert (veri[alan], settings.get(anahtar)) == (VERTEX, VERTEX)
    assert _vertex(veri[liste]) == [VERTEX]
    assert not any(_vertex(veri[oteki]) for oteki in LISTELER - {liste})
    assert zincir()[0] == VERTEX  # listeden gizlenen ad "tanınmıyor" sayılıp sessizce atlanmaz


def test_terim_onerisi_modeli_secilir_bos_ad_ceviri_modeline_doner():
    sec = lambda ad: TestClient(server.app).post("/api/settings/oneri-modeli", json={"model": ad}).status_code
    assert _ayar()["oneri_secili"] == ""
    assert sec(GLM) == 200
    # İkincisi yalnız kalite listesindedir: kabul edilseydi öneri onu sessizce kullanmazdı.
    for ad in ("uydurma", "bedrock/anthropic.claude-sonnet-5"):
        assert sec(ad) == 400, ad
    assert _ayar()["oneri_secili"] == GLM and translate.oneri_zinciri()[0] == GLM
    assert sec("") == 200
    assert _ayar()["oneri_secili"] == "" and translate.oneri_zinciri() == translate.secili_zincir()
