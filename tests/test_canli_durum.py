"""Okuyucunun yükleme ekranı için canlı çeviri durumu (2026-12-11): hangi model, hangi aşama."""
from core import api_durum

URL = "https://x/canli/1"


def test_islem_suresince_model_ve_asama_gorunur_bitince_silinir():
    assert api_durum.canli_durum(URL) is None
    with api_durum.islem("okuma", URL):
        api_durum.canli_guncelle(parca="1/2")
        with api_durum.baglam(asama="bolum_analizi"):
            api_durum.canli_guncelle(model="gemma-4-31b-it", deneme=1)
        d = api_durum.canli_durum(URL)
        assert (d["model"], d["asama"], d["parca"], d["amac"]) == ("gemma-4-31b-it", "bolum_analizi", "1/2", "okuma")
    assert api_durum.canli_durum(URL) is None


def test_urlsiz_islem_yazilmaz_ve_eski_islem_yeni_kaydi_silmez():
    with api_durum.islem("sozluk_onerisi"):
        api_durum.canli_guncelle(model="m")
    assert api_durum._CANLI == {} or URL not in api_durum._CANLI
    with api_durum.islem("prefetch", URL):
        api_durum.canli_guncelle(model="a")
        with api_durum.islem("okuma", URL):  # aynı url'de yeni işlem kaydı devralır
            api_durum.canli_guncelle(model="b")
            assert api_durum.canli_durum(URL)["model"] == "b"
        api_durum.canli_guncelle(model="a")  # ön çeviri sürüyor: kaydı yeniden yazar
        assert api_durum.canli_durum(URL)["amac"] == "prefetch"
    assert api_durum.canli_durum(URL) is None


def test_iptal_edilen_islem_sonraki_adimda_durur_ve_kaydi_birakir():
    import pytest
    onceki = set(api_durum._IPTAL)  # aynı süreçte önce koşan testlerden iz kalmış olabilir
    with api_durum.islem("prefetch", URL):
        api_durum.canli_guncelle(model="gemma-4-31b-it")
        assert api_durum.iptal_et(URL) is True
        assert api_durum.canli_durum(URL) is None  # okur beklemeyi hemen bırakabilsin
        with pytest.raises(api_durum.Iptal):
            api_durum.canli_guncelle(model="gemini-3.6-flash")
        with pytest.raises(api_durum.Iptal):
            api_durum.iptal_kontrol()
    assert api_durum._IPTAL == onceki  # işlem bitince iz kalmaz
    assert api_durum.iptal_et(URL) is False


def test_iptal_edilen_cevirinin_sonucu_kaydedilmez_yenisi_acilir(monkeypatch):
    import threading
    from core import pipeline
    kaydedilen, basladi, birak = [], threading.Event(), threading.Event()

    def sahte_is(url, api_key, background, ticket, refetch):
        api_durum.canli_guncelle(model="gemma-4-31b-it")
        basladi.set()
        birak.wait(5)
        api_durum.iptal_kontrol()  # gerçek yoldaki kayıt öncesi denetim
        kaydedilen.append(url)
        return {"ok": True}

    monkeypatch.setattr(pipeline, "_do_fetch_translate_save", sahte_is)
    hatalar = []

    def eski():
        try:
            with api_durum.islem("prefetch", URL):
                pipeline._fetch_translate_save(URL, "k", True)
        except api_durum.Iptal as e:
            hatalar.append(e)

    t = threading.Thread(target=eski)
    t.start()
    assert basladi.wait(5)
    assert api_durum.iptal_et(URL)
    pipeline.ucusu_birak(URL)
    assert URL not in pipeline._FLIGHTS  # yeni istek beklemeden kendi uçuşunu açar
    birak.set()
    t.join(5)
    assert kaydedilen == [] and len(hatalar) == 1


def test_okur_modeli_degistirince_eski_ceviriye_katilmaz(monkeypatch):
    import threading
    from core import pipeline, translate
    secim = ["gemma-4-31b-it"]
    monkeypatch.setattr(translate, "secili_zincir", lambda: (secim[0],))
    kaydedilen, basladi, birak = [], threading.Event(), threading.Event()

    def sahte_is(url, api_key, background, ticket, refetch):
        api_durum.canli_guncelle(model=secim[0])
        if background:
            basladi.set()
            birak.wait(5)
        api_durum.iptal_kontrol()
        kaydedilen.append("arka" if background else "okur")
        return {"model": secim[0]}

    monkeypatch.setattr(pipeline, "_do_fetch_translate_save", sahte_is)

    def onden():
        try:
            with api_durum.islem("prefetch", URL):
                pipeline._fetch_translate_save(URL, "k", True)
        except api_durum.Iptal:
            pass

    t = threading.Thread(target=onden)
    t.start()
    assert basladi.wait(5)
    secim[0] = "openrouter/google/gemma-4-31b-it:free"
    with api_durum.islem("okuma", URL):
        sonuc = pipeline._fetch_translate_save(URL, "k", False)
    birak.set()
    t.join(5)
    assert sonuc["model"] == secim[0]
    assert kaydedilen == ["okur"]  # eski seçimle süren önden çeviri kaydedilmedi
