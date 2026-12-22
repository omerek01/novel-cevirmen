"""Türkçe cilalama turu (CEVIRI_CILALA): ağsız, sahte model çağrısıyla."""
import json

import pytest

from core import ceviri_cilala as cc

EN = ["He was tired.", "She smiled at him suddenly.", "The Spell faded."]
TR = ["O yorgundu.", "Kadın ona aniden gülümsedi.", "Büyü söndü."]


class _Yanit:
    def __init__(self, metin):
        self.text = metin
        self.finish_reason = "STOP"


def _uret(paragraflar):
    def uret(user, system, asama):
        assert asama == "cilalama" and "CİLALAMAK" in system
        veri = json.loads(user)
        assert [p["n"] for p in veri["paragraflar"]] == [0, 1, 2]
        return _Yanit(json.dumps({"paragraflar": paragraflar}, ensure_ascii=False)), "vertex/gemini-3.8-flash"
    return uret


def _temiz(_):
    return set()


def test_cilalanan_paragraflar_yerine_yazilir():
    tr = list(TR)
    m = cc.cilala(tr, EN, {"Spell": "Büyü"}, _uret([{"n": 0, "tr": "Yorgundu."}, {"n": 1, "tr": TR[1]}, {"n": 2, "tr": TR[2]}]), _temiz)
    assert tr == ["Yorgundu.", TR[1], TR[2]]
    assert m["durum"] == "cilalandi" and m["degisen"] == 1


def test_eksik_paragraf_ozgun_kalir():
    tr = list(TR)
    cc.cilala(tr, EN, {}, _uret([{"n": 0, "tr": "Yorgundu."}]), _temiz)
    assert tr[1:] == TR[1:]


def test_ihlal_getiren_paragraf_geri_alinir():
    tr = list(TR)

    def ihlaller(paras):
        return {2} if "Spell" in paras[2] else set()

    m = cc.cilala(tr, EN, {"Spell": "Büyü"}, _uret([{"n": 2, "tr": "Spell söndü."}, {"n": 0, "tr": "Yorgundu."}]), ihlaller)
    assert tr[2] == TR[2] and tr[0] == "Yorgundu."
    assert m["geri_alinan"] == [2]


def test_asiri_kisalan_paragraf_kabul_edilmez():
    tr = list(TR)
    cc.cilala(tr, EN, {}, _uret([{"n": 1, "tr": "Gülümsedi."}]), _temiz)
    assert tr[1] == TR[1]


def test_model_hatasi_ceviriyi_degistirmez():
    tr = list(TR)

    def bozuk(user, system, asama):
        raise RuntimeError("429")

    m = cc.cilala(tr, EN, {}, bozuk, _temiz)
    assert tr == TR and m["durum"] == "cilalanamadi"


def test_korunacak_terimler_yalniz_bolumde_gecenler():
    assert cc.korunacak_terimler({"Spell": "Büyü", "Aspect": "Görünüş", "Sunny": ""}, ["The Spell faded, Sunny said."]) == ["Büyü", "Sunny"]


def test_kaynak_yazim_varyanti_da_korunacak_terimdir():
    assert cc.korunacak_terimler({"Ore Empire": "Ore Empire", "Nephis": "Nephis"},
                                ["Ore-Empire stood silent."]) == ["Ore Empire"]


def test_ozel_adi_silen_paragraf_geri_alinir_ek_degisebilir():
    en = ["Sunny waited. Sunny sighed.", "Sunny looked at Sunny.", "Sunless waited."]
    eski = ["Sunny bekledi. Sunny iç çekti.", "Sunny, Sunny'ye baktı.", "Sunless bekledi."]
    aday = ["Sunny bekledi ve iç çekti.", "Sunny, Sunny’nin yüzüne baktı.", "Sunless sessizce bekledi."]
    tr = list(eski)
    def uret(*args):
        return _cevap({"paragraflar": [{"n": i, "tr": p} for i, p in enumerate(aday)]}), "model"
    sonuc = cc.cilala(tr, en, {"Sunny": "Sunny"}, uret, _temiz)
    assert tr == [eski[0], aday[1], aday[2]]
    assert sonuc["geri_alinan"] == [0]


@pytest.mark.parametrize("bitis", [None, "MAX_TOKENS", "SAFETY"])
def test_tamamlanmamis_model_yaniti_ceviriyi_degistirmez(bitis):
    tr = list(TR)
    def uret(*args):
        yanit = _cevap({"paragraflar": [{"n": 0, "tr": "Yorgundu."}]})
        yanit.candidates[0].finish_reason = bitis
        return yanit, "model"
    sonuc = cc.cilala(tr, EN, {}, uret, _temiz)
    assert tr == TR
    assert sonuc["durum"] == "cilalanamadi"


# ------------------------------------------------ çeviri akışı (CEVIRI_CILALA bayrağı)
from types import SimpleNamespace

from core import translate


def _cevap(veri):
    return SimpleNamespace(text=json.dumps(veri, ensure_ascii=False),
                           candidates=[SimpleNamespace(finish_reason="STOP")])


def _akis(monkeypatch, bayrak, ad_sil=False, kalite_acik=False):
    monkeypatch.setenv("CEVIRI_KALITE", "1" if kalite_acik else "0")
    if bayrak is None:
        monkeypatch.delenv("CEVIRI_CILALA", raising=False)
    else:
        monkeypatch.setenv("CEVIRI_CILALA", bayrak)
    monkeypatch.setattr(translate, "_gemini_fabrikasi", lambda key: object())
    asamalar = []

    def uret(*args, **kwargs):
        asama = translate.api_durum.mevcut_baglam().get("asama") or "ceviri"
        asamalar.append(asama)
        if asama == "kalite_denetimi":
            return _cevap({"denetlenen": [0], "hatalar": []}), "gemini-3.6-flash"
        if asama == "cilalama":
            metin = "Taş kıyıya sessizce çıktı." if ad_sil else "Sunny taş kıyıya sessizce çıktı."
            return _cevap({"paragraflar": [{"n": 0, "tr": metin}]}), "gemini-3.6-flash"
        return _cevap({"translation": "[[1]] Sunny sessizce taş kıyıya çıktı.", "detected_names": ["Sunny"],
                       "detected_terms": {}}), "gemini-3.6-flash"

    monkeypatch.setattr(translate, "_generate_with_fallback", uret)
    sonuc = translate.translate_chapter("Sunny quietly reached the stone shore.", "test", models=("gemini-3.6-flash",))
    return sonuc, asamalar


def test_bayrak_kapaliyken_cilalama_cagrisi_yok(monkeypatch):
    sonuc, asamalar = _akis(monkeypatch, None)
    assert "cilalama" not in asamalar
    assert sonuc["translation"] == "Sunny sessizce taş kıyıya çıktı."


def test_bayrak_acikken_okur_cilali_metni_gorur(monkeypatch):
    sonuc, asamalar = _akis(monkeypatch, "1")
    assert asamalar.count("cilalama") == 1
    assert sonuc["translation"] == "Sunny taş kıyıya sessizce çıktı."


def test_yeni_bulunan_ad_da_cilalamada_korunur(monkeypatch):
    sonuc, asamalar = _akis(monkeypatch, "1", ad_sil=True)
    assert asamalar.count("cilalama") == 1
    assert sonuc["translation"] == "Sunny sessizce taş kıyıya çıktı."


def test_ceviri_akisi_cilalama_oncesini_kaliteye_tasir(monkeypatch):
    from core import ceviri_kalite
    asil = ceviri_kalite.denetle_ve_onar
    gorulen = []

    def kaydet(tr, *args, **kwargs):
        gorulen.append((list(tr), kwargs.get("onceki_tr")))
        return asil(tr, *args, **kwargs)

    monkeypatch.setattr(ceviri_kalite, "denetle_ve_onar", kaydet)
    sonuc, asamalar = _akis(monkeypatch, "1", kalite_acik=True)
    assert gorulen == [(["Sunny taş kıyıya sessizce çıktı."], ["Sunny sessizce taş kıyıya çıktı."])]
    assert asamalar.count("kalite_denetimi") == 1
    assert sonuc["translation"] == gorulen[0][0][0]


def test_abonelik_limiti_dolunca_cilasiz_metin_kalir_baska_model_denenmez(monkeypatch):
    translate._ayarlar.set(translate.CILALAMA_AYAR_ANAHTARI, "abonelik/claude-sonnet-5-6")
    asil, denenen = translate._izli_uret, []

    def uret(f, models, *a, **k):
        if translate.api_durum.mevcut_baglam().get("asama") == "cilalama":
            denenen.append(tuple(models))
            raise translate._abonelik_hatasi("Claude kullanım limiti doldu")
        return asil(f, models, *a, **k)

    monkeypatch.setattr(translate, "_izli_uret", uret)
    sonuc, _ = _akis(monkeypatch, "1")
    assert sonuc["translation"] == "Sunny sessizce taş kıyıya çıktı."
    assert denenen == [("abonelik/claude-sonnet-5-6",)]


def test_secili_cilalama_modeli_yalniz_cilalamayi_yapar(monkeypatch):
    """2026-12-22: cilalama modeli ayrı seçilir; çeviri kendi zincirinde kalır."""
    from fastapi.testclient import TestClient

    import server

    c, sonnet = TestClient(server.app), "abonelik/claude-sonnet-5-6"
    uc, zincir = "/api/settings/cilalama-modeli", ("gemini-3.6-flash",)
    assert c.get("/api/settings/model").json()["cilalama_secili"] == ""
    assert translate.cilalama_zinciri(zincir) == zincir
    assert c.post(uc, json={"model": "uydurma"}).status_code == 400
    assert c.post(uc, json={"model": sonnet}).json() == {"cilalama_secili": sonnet}
    assert c.get("/api/settings/model").json()["cilalama_secili"] == sonnet

    gelen = {}
    asil = translate._izli_uret
    monkeypatch.setattr(translate, "_izli_uret", lambda f, models, *a, **k: (
        gelen.setdefault(translate.api_durum.mevcut_baglam().get("asama") or "ceviri", tuple(models)),
        asil(f, models, *a, **k))[1])
    _akis(monkeypatch, "1")
    assert gelen["cilalama"] == (sonnet,)  # abonelik limiti dolunca ücretli modele düşmez
    assert gelen["ceviri"] == zincir
    c.post(uc, json={"model": "claude-sonnet-5"})
    assert translate.cilalama_zinciri(zincir) == ("claude-sonnet-5", *zincir)
    c.post(uc, json={"model": ""})
    assert translate.cilalama_zinciri(zincir) == zincir
