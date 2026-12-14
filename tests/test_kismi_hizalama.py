"""Kısmi paragraf eşleşmesi onarımı (2026-12-14, shadow-slave 2167).

Gemma 68 paragraflık bölümde birkaç [[n]] işaretini düşürünce bütün bölüm eşleşmesiz kaldı:
kalite denetimi koşmadı, İngilizce paragraflar kaydedilmedi. Artık yalnız bozuk paragraflar
yeniden çevrilir; sağlam olanlar ilk yanıttan alınır."""
from core import translate

N = 8
KAYNAK = "\n\n".join(f"Paragraph {i} " + "word " * 40 for i in range(1, N + 1))


def _tr(i):
    return f"Paragraf {i} " + "sözcük " * 40


def _cevir(monkeypatch, *yanitlar):
    cagrilar = []

    def sahte(cf, models, en_paras, *a, **k):
        cagrilar.append(len(en_paras))
        metin = yanitlar[len(cagrilar) - 1](en_paras)
        return {"translation": metin, "detected_names": [], "detected_terms": {}, "model": "m"}

    monkeypatch.setattr(translate, "_translate_chunk", sahte)
    monkeypatch.setattr(translate, "_split_paragraphs", lambda t: [t])
    return translate.translate_chapter(KAYNAK, "anahtar", models=("m",)), cagrilar


def test_yalniz_bozuk_paragraflar_yeniden_cevrilir(monkeypatch):
    # 4. işaret düştü: 4'ün metni 3'e yapıştı. 3 ve 4 yeniden çevrilir.
    ilk = lambda en: "".join(f"[[{i}]] {_tr(i)} " for i in range(1, N + 1) if i != 4)
    onarim = lambda en: f"[[1]] {_tr(3)} [[2]] {_tr(4)}"
    sonuc, cagrilar = _cevir(monkeypatch, ilk, onarim)
    assert cagrilar == [N, 2]
    assert sonuc["source"] is not None  # eşleşme kuruldu
    assert sonuc["translation"].split("\n\n") == [_tr(i).strip() for i in range(1, N + 1)]


def test_kismi_onarim_da_tutmazsa_butun_parca_denenir(monkeypatch):
    ilk = lambda en: "".join(f"[[{i}]] {_tr(i)} " for i in range(1, N + 1) if i != 4)
    bozuk = lambda en: "işaretsiz metin"
    tam = lambda en: "".join(f"[[{i}]] {_tr(i)} " for i in range(1, N + 1))
    sonuc, cagrilar = _cevir(monkeypatch, ilk, bozuk, tam)
    assert cagrilar == [N, 2, N]
    assert sonuc["source"] is not None


def test_cok_yaygin_bozuklukta_kismi_onarim_yapilmaz():
    metin = "[[1]] a [[8]] h"
    assert translate._kismi_isaretler(metin, 8) is None
    assert translate._kismi_isaretler("[[1]] a [[2]] b [[4]] d", 4) == ({1: "a", 4: "d"}, [2, 3])


def test_kalite_kabul_denetimi_yalniz_degisen_paragrafa_bakar(monkeypatch):
    # 2167: 1664 kayıtlık sözlükle bütün bölüm aday başına 2,3 sn sürüyordu. Değişmeyen
    # paragraftaki eski ihlal yeni onarımı düşürmez; değişende yeni ihlal düşürür.
    from core import ceviri_kalite
    yakalanan = {}

    def denetle(tr, en, sozluk, kosullar, uret, ek_kontrol=None, **k):
        yakalanan["kontrol"], yakalanan["tr"] = ek_kontrol, list(tr)
        return {"durum": "temiz", "supheli": [], "onarim_modelleri": []}

    monkeypatch.setattr(ceviri_kalite, "denetle_ve_onar", denetle)
    monkeypatch.setenv("CEVIRI_KALITE", "1")
    en = ["The Silver Tower stood.", "Mira waited."]
    tr = ["Silver Tower duruyordu.", "Mira bekledi."]
    monkeypatch.setattr(translate, "_translate_chunk", lambda *a, **k: {
        "translation": "".join(f"[[{i + 1}]] {t} " for i, t in enumerate(tr)),
        "detected_names": [], "detected_terms": {}, "model": "m"})
    monkeypatch.setattr(translate, "_split_paragraphs", lambda t: [t])
    translate.translate_chapter("\n\n".join(en), "anahtar", models=("m",),
                                glossary={"Silver Tower": "Gümüş Kule"})
    kontrol, simdi = yakalanan["kontrol"], yakalanan["tr"]
    assert kontrol(simdi[:1] + ["Mira sessizce bekledi."])
    assert not kontrol(["Silver Tower hâlâ duruyordu."] + simdi[1:])
    assert kontrol(["Gümüş Kule duruyordu."] + simdi[1:])
