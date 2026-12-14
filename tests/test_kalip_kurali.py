"""Kalıp kuralları: ihlal sayımı, istem notu ve kalite katmanında onarım/ret."""
from core import kalip_kurali
from test_ceviri_kalite import asamali, kalite, temiz


def kurallar(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVEL_DB_PATH", str(tmp_path / "k.db"))
    return kalip_kurali.kurallar("kitap")


def test_bas_sallama_iki_yana_sayilir(tmp_path, monkeypatch):
    k = kurallar(tmp_path, monkeypatch)
    en = "He shook his head. Then she shook her head too."
    assert kalip_kurali.ihlaller(en, "Başını salladı. Sonra o da başını salladı.", k)
    # İki kalıp, tek karşılık: sayı tutmadığı için yine ihlal.
    assert kalip_kurali.ihlaller(en, "Başını iki yana salladı. O da başını salladı.", k)
    assert not kalip_kurali.ihlaller(en, "Başını iki yana salladı. O da başını SAĞA SOLA salladı.", k)
    assert not kalip_kurali.ihlaller("He nodded.", "Başını salladı.", k)


def test_kahkaha_bastirma_gulumseme_olmaz(tmp_path, monkeypatch):
    k = kurallar(tmp_path, monkeypatch)
    en = "Sunny swallowed a laugh."
    assert kalip_kurali.ihlaller(en, "Sunny gülümsemesini bastırdı.", k)
    assert not kalip_kurali.ihlaller(en, "Sunny gülmesini bastırdı.", k)


def test_istem_notu_yalniz_gecen_kalip(tmp_path, monkeypatch):
    k = kurallar(tmp_path, monkeypatch)
    assert kalip_kurali.istem_notu(["He nodded."], k) == ""
    notu = kalip_kurali.istem_notu(["It came out of nowhere."], k)
    assert "hiçbir yerden" in notu and "shake" not in notu


def test_kural_ihlali_denetci_bulmasa_da_onarilir_ve_uymayan_onarim_reddedilir(tmp_path, monkeypatch):
    k = kurallar(tmp_path, monkeypatch)
    q = kalite()
    en = ["He shook his head slowly, without a word."]
    tr = ["Tek kelime etmeden başını yavaşça salladı."]
    uymayan = "Hiç konuşmadan başını yavaşça salladı."
    uyan = "Tek kelime etmeden başını yavaşça iki yana salladı."
    uret = asamali(kalite_denetimi=[temiz()],
                   kalite_onarimi=[{"duzeltmeler": [{"paragraf": 0, "ceviri": uymayan}]},
                                   {"duzeltmeler": [{"paragraf": 0, "ceviri": uyan}]}],
                   kalite_dogrulama=[temiz()])
    iz = {}
    r = q.denetle_ve_onar(tr, en, {}, {}, uret, iz=iz,
                          kural_denetimi=lambda i, m: kalip_kurali.ihlaller(en[i], m, k))
    assert tr == [uyan] and r["onarilan"] == [0] and r["durum"] == "denetlendi"
    assert "kalıp kuralına uymadı" in iz["onarim_kaniti"][0]["neden"]
    ilk = [v for a, v in uret.cagrilar if a == "kalite_onarimi"][0]["hedefler"][0]
    assert ilk["kural_ihlali"]


def test_onarilamayan_kural_ihlali_isaretlenir(tmp_path, monkeypatch):
    k = kurallar(tmp_path, monkeypatch)
    q = kalite(); n = q.MAX_ONARIM_TURU
    en = ["He shook his head."]; tr = ["Başını salladı."]
    uret = asamali(kalite_denetimi=[temiz()],
                   kalite_onarimi=[{"duzeltmeler": [{"paragraf": 0, "ceviri": "Kafasını salladı."}]}] * n)
    r = q.denetle_ve_onar(tr, en, {}, {}, uret,
                          kural_denetimi=lambda i, m: kalip_kurali.ihlaller(en[i], m, k))
    assert tr == ["Başını salladı."] and r["onarilamayan"] == [0] and r["durum"] == "supheli"
    assert r["supheli"][0]["tur"] == "kural"
