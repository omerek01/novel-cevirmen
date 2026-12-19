"""Kalıp kuralları: ihlal sayımı, istem notu ve kalite katmanında onarım/ret."""
import json

from core import kalip_kurali
from test_ceviri_kalite import asamali, cevap, kalite, temiz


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


def test_kural_dogrulama_ornekte_sinar(tmp_path, monkeypatch):
    kurallar(tmp_path, monkeypatch)
    en = "He shrugged his shoulders."
    eski, yeni = "Omuzlarını kaldırdı.", "Omuz silkti."
    iyi = {"desen": r"\bshrug", "gerekli": [r"omuz silk"], "yasak": [], "aciklama": "shrug = omuz silkmek."}
    assert kalip_kurali.kural_dogrula(iyi, en, eski, yeni) is None
    assert kalip_kurali.kural_dogrula(dict(iyi, desen=r"\bnod"), en, eski, yeni) == "kalıp bu paragrafın kaynağında bulunmadı"
    assert kalip_kurali.kural_dogrula(dict(iyi, gerekli=[r"omuz"]), en, eski, yeni) == "kural eski hatayı yakalamıyor"
    assert kalip_kurali.kural_dogrula(dict(iyi, gerekli="omuz silk"), en, eski, yeni) == "kural deseni geçersiz"
    assert kalip_kurali.kural_dogrula(dict(iyi, desen="("), en, eski, yeni) == "kural deseni geçersiz"
    kimlik = kalip_kurali.kural_kaydet("kitap", iyi)
    assert kimlik and any(k["id"] == kimlik for k in kalip_kurali.kurallar("kitap"))
    assert all(k["id"] != kimlik for k in kalip_kurali.kurallar("baska-kitap"))


def test_geri_bildirim_kitaba_ozel_ve_alarm_eslesir(tmp_path, monkeypatch):
    kurallar(tmp_path, monkeypatch)
    kalip_kurali.geri_bildirim_ekle("kitap", "yanlis_alarm", "Anvil of Valor", "Valor'un Anvil'i", "Ad çevrilmiş.")
    kalip_kurali.geri_bildirim_ekle("kitap", "yanlis_oneri", "He laughed.", "Gülümsedi.", "laugh gülmektir")
    kalip_kurali.geri_bildirim_ekle("kitap", "yanlis_oneri", "He laughed.", "Sırıttı.")
    gb = kalip_kurali.geri_bildirim("kitap")
    assert kalip_kurali.alarm_mi({"kaynak": "anvil of  valor", "ceviri": "Valor'un Anvil'i"}, gb["yanlis_alarmlar"])
    assert not kalip_kurali.alarm_mi({"kaynak": "Anvil of Valor", "ceviri": "Valor'lu Anvil"}, gb["yanlis_alarmlar"])
    assert gb["dersler"] == ["laugh gülmektir"]
    assert sorted(kalip_kurali.reddedilenler(gb, "He  laughed.")) == ["Gülümsedi.", "Sırıttı."]
    assert kalip_kurali.geri_bildirim("baska-kitap")["yanlis_alarmlar"] == []


def test_yanlis_alarm_bulgusu_denetimde_dusulur_ve_dersler_istemde(tmp_path, monkeypatch):
    kurallar(tmp_path, monkeypatch)
    from test_ceviri_kalite import temiz
    q = kalite()
    en = ["Anvil of Valor slowly opened his eyes inside the sleeping pod that morning."]
    tr = ["Valor'un Anvil'i o sabah uyku kapsülünün içinde yavaşça gözlerini açtı."]
    h = {"paragraf": 0, "tur": "anlam", "kaynak": "Anvil of Valor", "ceviri": "Valor'un Anvil'i",
         "aciklama": "Ad yanlış.", "guven": 0.95}
    uret = asamali(kalite_denetimi=[{"denetlenen": [0], "hatalar": [h]}])
    okur = {"yanlis_alarmlar": [{"kaynak": "Anvil of Valor", "ceviri": "Valor'un Anvil'i", "aciklama": "x"}],
            "dersler": ["Unvanlar çevrilmez."], "reddedilen": {}}
    r = q.denetle_ve_onar(tr, en, {}, {}, uret, paragraf_denetimi=True, okur=okur)
    assert r["durum"] == "denetlendi" and r["supheli"] == []
    veri = uret.cagrilar[0][1]
    assert veri["okur_geri_bildirimi"]["dersler"] == ["Unvanlar çevrilmez."]


def test_denetciye_yalniz_paketin_metnine_dokunan_yanlis_alarm_gider():
    # 2026-12-19 token tasarrufu: alarm listesinin tamamı her pakete gidiyordu (2193: paket başına
    # ~620 token, 6 paketin 5'inde ilgili alarm yoktu). Ders her pakete gider.
    q = kalite(); cagrilar = []
    en = ["Anvil of Valor opened his eyes.", "Sunny left the hall."]
    tr = ["Valor'un Anvil'i gözlerini açtı.", "Sunny salondan çıktı."]
    alarm = lambda k, c: {"kaynak": k, "ceviri": c, "aciklama": "x"}
    alarmlar = [alarm("Anvil of Valor", "Valor'un Anvil'i"),  # kaynak alıntısı pakette
                alarm("He smiled.", "salondan"),                # çeviri alıntısı pakette
                alarm("Master Wake", "Efendi Yıkım")]           # pakette yok

    def uret(user, system, asama):
        cagrilar.append((system, user))
        return cevap(temiz(2)), "model"
    q.denetle_ve_onar(list(tr), en, {}, {}, uret, paragraf_denetimi=True,
                      okur={"yanlis_alarmlar": alarmlar, "dersler": ["Unvanlar çevrilmez."]})
    system, user = cagrilar[-1]
    gb = json.loads(user)["okur_geri_bildirimi"]
    assert [a["kaynak"] for a in gb["yanlis_alarmlar"]] == ["Anvil of Valor", "He smiled."]
    assert gb["dersler"] == ["Unvanlar çevrilmez."]
    assert system == q.PARAGRAF_DENETIM_TALIMATI + q.OKUR_DENETIM_KURALI
    assert user == json.dumps(json.loads(user), ensure_ascii=False, separators=(",", ":"))  # sıkı JSON
    # İlgili alarm ve ders yoksa ne geri bildirim ne de onun kuralı gider.
    q.denetle_ve_onar(list(tr), en, {}, {}, uret, paragraf_denetimi=True, okur={"yanlis_alarmlar": alarmlar[2:]})
    system, user = cagrilar[-1]
    assert "okur_geri_bildirimi" not in json.loads(user) and system == q.PARAGRAF_DENETIM_TALIMATI
    # Alıntının kenarındaki noktalama eşleşmeyi bozmaz; boş kalan alıntı her yere uymaz.
    assert kalip_kurali.ilgili_alarmlar([alarm("And she was merely a Saint...", "Aziz")],
                                        "And she was merely a Saint.", "")
    assert not kalip_kurali.ilgili_alarmlar([alarm("...", "“”")], "Wait...", "“Bekle”")
