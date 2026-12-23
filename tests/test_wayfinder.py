"""Wayfinder (ücretsiz çok modelli çeviri, B seçeneği, 2026-12-08). Testler çevrimdışı:
aday çevirileri `_translate_chapter_impl` taklidiyle, hakem `_generate_with_fallback` taklidiyle gelir."""
import json
import time
from types import SimpleNamespace

import pytest

from core import translate

EN = "One.\n\nTwo.\n\nThree."
HYD, HY4, KIMI = translate.WAYFINDER_ADAYLARI


def _ceviri(model, paragraflar, source=EN):
    return {"translation": "\n\n".join(paragraflar), "source": source, "detected_names": [],
            "detected_terms": {}, "model": model, "engine": translate.motor_adi(model),
            "chunk_count": 1, "uzunluk_orani": 1.0}


@pytest.fixture
def adaylar(monkeypatch):
    """Her aday için dönecek sonuç (ya da fırlatılacak hata) ve çağrılan zincirler."""
    tablo = {HYD: _ceviri(HYD, ["Bir.", "İki yanlış.", "Üç."]),
             HY4: _ceviri(HY4, ["Bir!", "İki.", "Üç!"]),
             KIMI: RuntimeError("meşgul")}
    cagrilar = []

    def sahte_impl(text, api_key, glossary, models, *a, **kw):
        cagrilar.append(tuple(models))
        sonuc = tablo.get(models[0], _ceviri(models[0], ["Y1.", "Y2.", "Y3."]))
        if isinstance(sonuc, Exception):
            raise sonuc
        return dict(sonuc)

    monkeypatch.setattr(translate, "_translate_chapter_impl", sahte_impl)
    return SimpleNamespace(tablo=tablo, cagrilar=cagrilar)


@pytest.fixture
def hakem(monkeypatch):
    """Hakem yanıtı; `istemler` hakeme giden metni tutar."""
    durum = SimpleNamespace(yanit={"degisiklikler": []}, istemler=[], hata=None)

    def sahte_uret(factory, models, user, system=None, max_tokens=None):
        if models == translate.WAYFINDER_HAKEM_ZINCIRI:
            durum.istemler.append(user)
            if durum.hata:
                raise durum.hata
            return SimpleNamespace(text=json.dumps(durum.yanit)), models[0]
        raise AssertionError(f"beklenmeyen üretim: {models}")

    monkeypatch.setattr(translate, "_generate_with_fallback", sahte_uret)
    return durum


def _cevir():
    return translate.translate_chapter(EN, "k", {}, translate.zincir_kur(translate.WAYFINDER_MODELI))


def test_secilebilir_zincir_ve_gemini_degil():
    abonelik_sayisi = sum(1 for b in translate.CLAUDE_MODELLER.values() if b.get("abonelik"))
    assert translate.SECILEBILIR_MODELLER[abonelik_sayisi]["ad"] == translate.WAYFINDER_MODELI
    zincir = translate.zincir_kur(translate.WAYFINDER_MODELI)
    assert zincir[:2] == (translate.WAYFINDER_MODELI, HYD)
    assert not translate.gemini_modeli(translate.WAYFINDER_MODELI)


def test_esas_korunur_hakem_yalniz_hatali_paragrafi_degistirir(adaylar, hakem):
    hakem.yanit = {"degisiklikler": [{"p": 1, "aday": "B", "neden": "esasta anlam hatası"}]}
    sonuc = _cevir()
    assert sonuc["translation"] == "Bir.\n\nİki.\n\nÜç."
    assert sonuc["model"] == f"{HYD} + {HY4}"
    assert sonuc["engine"] == "explabs + orca"
    assert sonuc["wayfinder"]["esas"] == HYD
    assert sonuc["wayfinder"]["degisiklikler"] == [{"paragraf": 1, "aday": HY4, "neden": "esasta anlam hatası"}]
    # Hakeme yalnız hizalı ve başarılı adaylar gider; hatalı olanlar sessizce düşer.
    assert "B: İki." in hakem.istemler[0] and "C:" not in hakem.istemler[0]
    assert sorted(c[0] for c in adaylar.cagrilar) == sorted(translate.WAYFINDER_ADAYLARI)


@pytest.mark.parametrize("yanit", [{"degisiklikler": [{"p": 9, "aday": "B"}, {"p": 0, "aday": "Z"}]},
                                   {"degisiklikler": []}])
def test_gecersiz_ya_da_bos_hakem_yaniti_esasi_birakir(adaylar, hakem, yanit):
    hakem.yanit = yanit
    sonuc = _cevir()
    assert sonuc["translation"] == "Bir.\n\nİki yanlış.\n\nÜç." and sonuc["model"] == HYD


def test_hakem_coker_esas_doner(adaylar, hakem):
    hakem.hata = translate.TranslateError("hepsi meşgul")
    sonuc = _cevir()
    assert sonuc["translation"] == "Bir.\n\nİki yanlış.\n\nÜç." and sonuc["model"] == HYD


def test_esas_duserse_siradaki_aday_esas_olur(adaylar, hakem):
    adaylar.tablo[HYD] = RuntimeError("503")
    sonuc = _cevir()
    assert sonuc["wayfinder"]["esas"] == HY4 and sonuc["model"] == HY4
    assert hakem.istemler == []  # tek başarılı aday: hakeme gerek yok


def test_hizalanmayan_aday_hakeme_gitmez(adaylar, hakem):
    adaylar.tablo[HY4] = _ceviri(HY4, ["Bir!", "İki.", "Üç!", "Uydurma."])
    sonuc = _cevir()
    assert hakem.istemler == [] and sonuc["model"] == HYD


def test_hicbir_aday_ceviremezse_yedek_zincir(adaylar, hakem):
    for a in translate.WAYFINDER_ADAYLARI:
        adaylar.tablo[a] = RuntimeError("yok")
    sonuc = _cevir()
    son = adaylar.cagrilar[-1]
    assert sonuc["translation"] == "Y1.\n\nY2.\n\nY3."
    assert translate.WAYFINDER_MODELI not in son and not set(son) & set(translate.WAYFINDER_ADAYLARI)


def test_sure_dolunca_bitmeyen_aday_beklenmez(adaylar, hakem, monkeypatch):
    monkeypatch.setattr(translate, "WAYFINDER_SURE_SN", 0.3)
    yavas = adaylar.tablo[HY4]
    asil = translate._translate_chapter_impl

    def gecikmeli(text, api_key, glossary, models, *a, **kw):
        if models[0] == HY4:
            time.sleep(1.5)
            return dict(yavas)
        return asil(text, api_key, glossary, models, *a, **kw)

    monkeypatch.setattr(translate, "_translate_chapter_impl", gecikmeli)
    bas = time.monotonic()
    sonuc = _cevir()
    assert time.monotonic() - bas < 1.2
    assert sonuc["model"] == HYD and hakem.istemler == []


def test_paragraf_onerisi_esas_zinciriyle_tek_model(adaylar):
    translate.translate_chapter(EN, "k", {}, translate.zincir_kur(translate.WAYFINDER_MODELI), hafif=True)
    assert adaylar.cagrilar == [translate.zincir_kur(translate.WAYFINDER_MODELI)[1:]]


def test_uretim_zinciri_sahte_halkayi_atar(monkeypatch):
    denenen = []

    def tek(factory, model, *a, **kw):
        denenen.append(model)
        return SimpleNamespace(text="{}"), model

    monkeypatch.setattr(translate, "_generate_once_with_retry", tek)
    _yanit, model = translate._generate_with_fallback(lambda: None, (translate.WAYFINDER_MODELI, HYD), "p")
    assert model == HYD and translate.WAYFINDER_MODELI not in denenen
