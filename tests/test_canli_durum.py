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
