"""Yazım şüphesi: hunspell çıktısının paragraflara dağıtılması ve kalite katmanına ipucu olarak gitmesi."""
import subprocess
from types import SimpleNamespace

from core import yazim_denetimi
from test_ceviri_kalite import asamali, kalite


def sahte_hunspell(monkeypatch, bilinmeyen):
    girdiler = []
    monkeypatch.setattr(yazim_denetimi, "acik", lambda: True)
    def run(komut, input, **kw):
        girdiler.append(input)
        return SimpleNamespace(stdout="\n".join(bilinmeyen))
    monkeypatch.setattr(subprocess, "run", run)
    return girdiler


def test_bilinmeyen_sozcuk_paragrafina_duser_kaynak_ve_ek_haric(monkeypatch):
    girdiler = sahte_hunspell(monkeypatch, ["ovdı", "Sunny", "hali", "Valor"])
    s = yazim_denetimi.supheler(["Sunny'nin elini ovdı.", "Hâli kötüydü.", "Valor geldi."],
                                ["Sunny rubbed his hand.", "He was in bad shape.", "Valor came."])
    assert s == [["ovdı"], [], []]
    assert "'nin" not in girdiler[0] and "Hali" in girdiler[0]


def test_hunspell_yoksa_bos(monkeypatch):
    monkeypatch.setattr(yazim_denetimi, "acik", lambda: False)
    assert yazim_denetimi.supheler(["ovdı"], ["rubbed"]) == [[]]


def test_yazim_ipucu_denetime_ve_karsilastirmaya_gider():
    q = kalite()
    en = ["He rubbed his tired eyes slowly and sighed deeply before he spoke again."]
    tr = ["Yorgun gözlerini yavaşça ovdı ve yeniden konuşmadan önce derin bir iç çekti."]
    aday = "Yorgun gözlerini yavaşça ovdu ve yeniden konuşmadan önce derin bir iç çekti."
    h = {"paragraf": 0, "tur": "dilbilgisi", "kaynak": "rubbed", "ceviri": "ovdı",
         "aciklama": "Yazım: ovdu.", "guven": 0.95}
    uret = asamali(kalite_denetimi=[{"denetlenen": [0], "hatalar": [h]}],
                   kalite_onarimi=[{"duzeltmeler": [{"paragraf": 0, "ceviri": aday}]}],
                   kalite_dogrulama=[{"denetlenen": [0], "hatalar": []}],
                   kalite_karsilastirma=[{"kararlar": [{"paragraf": 0, "tercih": "yeni"}]}])
    yazim = lambda p, k: [["ovdı"] if "ovdı" in x else ["yepyenisözcük"] for x in p]
    r = q.denetle_ve_onar(tr, en, {}, {}, uret, paragraf_denetimi=True, yazim=yazim)
    assert tr == [aday] and r["onarilan"] == [0]
    denetim = [v for a, v in uret.cagrilar if a == "kalite_denetimi"][0]
    assert denetim["hedefler"][0]["yazim_suphesi"] == ["ovdı"]
    kars = [v for a, v in uret.cagrilar if a == "kalite_karsilastirma"][0]["adaylar"][0]
    assert kars["yeni_yazim_suphesi"] == ["yepyenisözcük"]
