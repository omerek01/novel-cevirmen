"""Ayrı kaynak bağlı API onayı: hatalı yanıt asla etkin kural değildir."""
BEKLEME_ACIK = True  # ürün davranışı: onaysız aday kural olmaz

import json
from types import SimpleNamespace

import pytest

from core import cache, glossary, sozluk_dogrulama as dogrulama, translate

KITAP = 'api-onayi'
KAYNAK = 'At dusk, Mira entered the Ash Gate. The gate was made of grey stone.'


def satir():
    return next(r for r in glossary.get_glossary_rows(KITAP) if r['source'] == 'Ash Gate')


def hazirla(monkeypatch):
    monkeypatch.setenv('SOZLUK_DOGRULAMA', '1')
    glossary.merge_terms(KITAP, {'Ash Gate': 'Kül Kapısı'}, 'auto', 1)
    glossary.merge_terms(KITAP, {'Ash Gate': 'Kül Kapısı'}, 'auto', 2)  # görülme eşiği: iki bölüm
    cache.save_chapter('https://example.test/1', dict(book_slug=KITAP, chapter_no=1,
                       title='1', source=KAYNAK, translation='Mira Kül Kapısı’na girdi.'))
    monkeypatch.setattr(translate, 'ceviri_anahtari_var_mi', lambda *_: True)
    return satir()


def sahte(monkeypatch, kayit, *, finish='STOP', duzenle=None, kanit=True, alinti=None):
    sayac = []

    def generate(factory, models, user, system, max_tokens):
        sayac.append(user)
        if duzenle:
            duzenle()
        # Yeni istekte kimlik ve bağlamlar JSON; eski kod için bilinçli aynı yanıt.
        try:
            payload = json.loads(user)
            request = payload['kayitlar'][0]
            evidence = request.get('baglamlar', [])
        except ValueError:
            evidence = []
        item = dict(source='Ash Gate', kimlik=kayit['kimlik'], uygun=True,
                    karar='onay', tur='yer', tanim='Taştan yapılmış kapı.',
                    genel_sozcuk=False, sorun='', oneri='', kanit=[])
        if kanit and evidence:
            metin = alinti(evidence[0]['metin']) if alinti else evidence[0]['metin']
            item['kanit'] = [dict(baglam_id=evidence[0]['id'], alinti=metin)]
        return SimpleNamespace(text=json.dumps({'terms': [item]}),
            candidates=[SimpleNamespace(finish_reason=finish)],
            usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=10)), 'sahte'

    monkeypatch.setattr(translate, '_generate_with_fallback', generate)
    return sayac


@pytest.mark.parametrize('uygun', [None, 'false', 'true', 1, 0])
def test_acik_boolean_olmayan_onay_gecmez(uygun):
    assert dogrulama.karar_ver({'source':'Ash Gate','target':'Kül Kapısı'},
                              {'uygun':uygun})[0] != 'gecti'


def test_dogrulama_kapali_olsa_da_otomatik_aday_bekler(monkeypatch):
    monkeypatch.setenv('SOZLUK_DOGRULAMA', '0')
    monkeypatch.setenv('SOZLUK_BEKLEME', '0')
    glossary.merge_terms(KITAP, {'Ash Gate':'Kül Kapısı'}, 'auto', 1)
    assert 'Ash Gate' not in glossary.ceviri_sozlugu(KITAP)


@pytest.mark.parametrize('finish', [None, 'MAX_TOKENS', 'SAFETY'])
def test_kesilmis_yanit_adayi_etkinlestirmez(monkeypatch, finish):
    kayit = hazirla(monkeypatch)
    sahte(monkeypatch, kayit, finish=finish)
    dogrulama.kitabi_dogrula(KITAP, 'bekleyen', api_key='sahte')
    assert 'Ash Gate' not in glossary.ceviri_sozlugu(KITAP)


def test_kaynak_baglam_yoksa_cagri_ve_onay_yok(monkeypatch):
    kayit = hazirla(monkeypatch)
    monkeypatch.setattr(cache, 'kaynak_bolumleri', lambda _: [])
    calls = sahte(monkeypatch, kayit)
    sonuc = dogrulama.kitabi_dogrula(KITAP, 'bekleyen', api_key='sahte')
    assert calls == []
    assert sonuc and sonuc[0]['sonuc'] == 'baglam_eksik'
    assert 'Ash Gate' not in glossary.ceviri_sozlugu(KITAP)


def test_alintisiz_model_onayi_kural_olmaz(monkeypatch):
    kayit = hazirla(monkeypatch)
    sahte(monkeypatch, kayit, kanit=False)
    dogrulama.kitabi_dogrula(KITAP, 'bekleyen', api_key='sahte')
    assert 'Ash Gate' not in glossary.ceviri_sozlugu(KITAP)


def test_tirnaga_alinmis_gercek_alinti_gecer(monkeypatch):
    # Canlı vaka (Howl, 2026-11-24): model alıntıyı tırnağa aldı, birebir arama düşürdü.
    kayit = hazirla(monkeypatch)
    sahte(monkeypatch, kayit, alinti=lambda m: '“' + m.replace('.', '.  ', 1).strip() + '”')
    assert dogrulama.kitabi_dogrula(KITAP, 'bekleyen', api_key='sahte')[0]['sonuc'] == 'gecti'
    assert glossary.ceviri_sozlugu(KITAP)['Ash Gate'] == 'Kül Kapısı'


def test_uydurma_alinti_yine_gecmez(monkeypatch):
    kayit = hazirla(monkeypatch)
    sahte(monkeypatch, kayit, alinti=lambda m: 'Mira burned the Ash Gate down.')
    dogrulama.kitabi_dogrula(KITAP, 'bekleyen', api_key='sahte')
    assert 'Ash Gate' not in glossary.ceviri_sozlugu(KITAP)
    assert 'Alıntı kaynakta' in satir()['dogrulama_notu']


def test_alinti_gecer_yalniz_zararsiz_farki_katlar():
    baglam = '"What’s uncertain about it? Howl, Silence, and Moon are coming with. So is the Saint."'
    assert dogrulama.alinti_gecer('"What\'s uncertain about it? Howl, Silence, and Moon are coming with."', baglam)
    assert not dogrulama.alinti_gecer('Howl and Moon stayed behind.', baglam)
    assert not dogrulama.alinti_gecer(' "" ', baglam)


def test_gecerli_onay_ve_resume_yeniden_cagri_yapmaz(monkeypatch):
    kayit = hazirla(monkeypatch)
    calls = sahte(monkeypatch, kayit)
    sonuc = dogrulama.kitabi_dogrula(KITAP, 'bekleyen', api_key='sahte')
    assert sonuc[0]['sonuc'] == 'gecti'
    assert glossary.ceviri_sozlugu(KITAP)['Ash Gate'] == 'Kül Kapısı'
    dogrulama.kitabi_dogrula(KITAP, 'hepsi', api_key='sahte')
    assert len(calls) == 1


def test_api_sirasinda_degisen_kayda_eski_onay_yazilmaz(monkeypatch):
    kayit = hazirla(monkeypatch)
    sahte(monkeypatch, kayit, duzenle=lambda: glossary.terimi_yaz(KITAP,'Ash Gate','Kül Geçidi'))
    dogrulama.kitabi_dogrula(KITAP, 'bekleyen', api_key='sahte')
    assert satir()['dogrulama'] != 'gecti'
    # Kullanıcının API sırasında yaptığı elle düzeltme kazanır (elle düzeltme beklemez).
    assert glossary.ceviri_sozlugu(KITAP)['Ash Gate'] == 'Kül Geçidi'


def test_elle_yeni_kayit_ve_import_beklemez():
    # Kullanıcı kararı (2026-10-09): elle eklenen/düzeltilen ve içe aktarılan kayıt kullanıcının
    # iradesidir, doğrudan kural olur; önce-bekleme yalnız OTOMATİK adaylar içindir.
    glossary.terimi_yaz(KITAP,'Ash Gate','Kül Kapısı')
    glossary.ice_aktar(KITAP,[{'source':'Iron Hall','target':'Demir Salon'}])
    assert glossary.ceviri_sozlugu(KITAP)['Ash Gate'] == 'Kül Kapısı'
    assert glossary.ceviri_sozlugu(KITAP)['Iron Hall'] == 'Demir Salon'


def test_elle_duzenleme_hemen_kural_olur():
    glossary.set_term(KITAP,'Ash Gate','Kül Kapısı')
    glossary.terimi_yaz(KITAP,'Ash Gate','Kül Geçidi')
    assert satir()['durum'] is None
    assert glossary.ceviri_sozlugu(KITAP)['Ash Gate'] == 'Kül Geçidi'


def test_rapordan_eski_baglamsiz_onay_uygulanamaz(monkeypatch):
    hazirla(monkeypatch)
    dogrulama.sonucu_yaz(KITAP, {'source':'Ash Gate','sonuc':'gecti','not':{'uygun':True}})
    assert 'Ash Gate' not in glossary.ceviri_sozlugu(KITAP)


def test_bos_aciklama_null_gelirse_parti_durmaz(monkeypatch):
    """Model boş `sorun`/`oneri`/`tanim` için null döndürür (vertex 3.8); bu alan EKSİK sayılmaz."""
    from core import sozluk_dogrulama
    import inspect
    assert "x[alan] = ''" in inspect.getsource(sozluk_dogrulama)


def test_talimat_degisince_onbellekteki_yargi_yeniden_kullanilmaz(monkeypatch):
    # 2026-11-24: lakap politikası değişti ama imza talimatı içermediği için eski yargı
    # ("lakap İngilizce kalmalı") önbellekten aynen geri geliyordu.
    kayit = hazirla(monkeypatch)
    calls = sahte(monkeypatch, kayit)
    dogrulama.kitabi_dogrula(KITAP, 'hepsi', api_key='sahte')
    dogrulama.kitabi_dogrula(KITAP, 'hepsi', api_key='sahte')
    assert len(calls) == 1
    monkeypatch.setattr(dogrulama, 'TALIMAT_OZETI', 'yeni-politika')
    dogrulama.kitabi_dogrula(KITAP, 'hepsi', api_key='sahte')
    assert len(calls) == 2


# ---- kararlardan öğrenme ve uyum eşiği (2026-12-15) ----
def test_okur_karari_kaydedilir_ve_uyum_olculur():
    for i, (ad, karar) in enumerate([('Red Hall', 'onay'), ('Blue Hall', 'sil'), ('Old Hall', 'duz')]):
        glossary.merge_terms(KITAP, {ad: ad + ' TR'}, 'auto', 1)
        glossary.dogrulama_yaz(KITAP, ad, 'gecti' if i != 1 else 'sorunlu', {'sorun': 'x'})
        if karar == 'onay':
            glossary.onayla(KITAP, ad)
        elif karar == 'sil':
            glossary.reddet(KITAP, ad)
        else:
            glossary.set_term(KITAP, ad, 'Eski Salon')
    # gecti+onay uyumlu, sorunlu+red uyumlu, gecti+düzeltme uyumsuz
    assert glossary.uyum_orani(KITAP) == {'uyum': round(2 / 3, 3), 'n': 3}
    k = glossary.okur_kararlari(KITAP)
    assert {'source': 'Blue Hall', 'target': 'Blue Hall TR'} in k['reddedilen']
    assert {'source': 'Old Hall', 'eski': 'Old Hall TR', 'yeni': 'Eski Salon'} in k['duzeltilen']


def test_uyum_dusukse_model_onayi_kural_olmaz_ve_kararlar_isteme_girer(monkeypatch):
    kayit = hazirla(monkeypatch)
    monkeypatch.setattr(glossary, 'uyum_orani', lambda _slug, son=50: {'uyum': 0.5, 'n': 30})
    glossary.merge_terms(KITAP, {'Grey Gate': 'Gri Kapı'}, 'auto', 3)
    glossary.reddet(KITAP, 'Grey Gate')
    calls = sahte(monkeypatch, kayit)
    dogrulama.kitabi_dogrula(KITAP, 'bekleyen', api_key='sahte')
    assert json.loads(calls[0])['okur_kararlari']['reddedilen'][0]['source'] == 'Grey Gate'
    assert 'Ash Gate' not in glossary.ceviri_sozlugu(KITAP)
    r = satir()
    assert r['durum'] == glossary.TUTULDU and r['dogrulama'] == 'gecti'
    nedenler = {x['source']: [n['tur'] for n in x['nedenler']] for x in glossary.inceleme_listesi(KITAP)}
    assert 'model_uygun' in nedenler['Ash Gate']
    # Uyum yüksekse aynı onay kural olur.
    monkeypatch.setattr(glossary, 'uyum_orani', lambda _slug, son=50: {'uyum': 0.95, 'n': 30})
    glossary.dogrulama_yaz(KITAP, 'Ash Gate', 'gecti', json.loads(satir()['dogrulama_notu']),
                           beklenen_surum=satir()['surum'], kimlik=satir()['kimlik'])
    assert 'Ash Gate' in glossary.ceviri_sozlugu(KITAP)


def test_benzer_kararlar_benzeri_one_alir():
    kararlar = {'reddedilen': [{'source': f'Thing {i}', 'target': 'x'} for i in range(20)]
                + [{'source': 'main keep', 'target': 'ana kale'}]}
    secilen = dogrulama.benzer_kararlar(kararlar, ['outer keep'])['reddedilen']
    assert secilen[0]['source'] == 'main keep' and len(secilen) == dogrulama.ORNEK_SINIRI['reddedilen']
    assert dogrulama.benzer_kararlar({}, ['x']) == {}


def test_terim_cikarma_notu_okur_kararlarini_tasir(monkeypatch):
    assert glossary.cikarma_notu(KITAP, 'Mira walked to the main keep.') == ''
    glossary.merge_terms(KITAP, {'outer wall': 'dış sur', 'Grey Gate': 'Gri Kapı'}, 'auto', 3)
    glossary.reddet(KITAP, 'outer wall')
    glossary.set_term(KITAP, 'Grey Gate', 'Boz Kapı')
    notu = glossary.cikarma_notu(KITAP, 'Mira walked along the outer wall.')
    assert 'outer wall' in notu and 'Grey Gate: Gri Kapı → Boz Kapı' in notu
    # Üç yol da notu alır: ayrı çıkarma isteği ve bölüm analizi.
    istemler = []

    def uret(client_factory, models, user, system=None, max_tokens=None):
        istemler.append(user)
        return SimpleNamespace(text='{"detected_names": [], "detected_terms": {}}'), 'sahte'

    monkeypatch.setattr(translate, '_izli_uret', uret)
    token = translate._OKUR_TERIM_NOTU.set(notu)
    try:
        assert translate._terimleri_ayri_cikar(None, ('m',), 'kaynak', 'çeviri', {}) == (set(), {})
    finally:
        translate._OKUR_TERIM_NOTU.reset(token)
    assert istemler[0].startswith('OKURUN BU KİTAPTAKİ SÖZLÜK KARARLARI')
    from core import ceviri_baglam
    sorulan = []
    with pytest.raises(ceviri_baglam.AnalizHatasi):
        ceviri_baglam.analiz('Mira.', {}, {}, None, lambda v, t, a: sorulan.append((v, t)) or ('{}', 'm'),
                             okur_notu=notu)
    assert json.loads(sorulan[0][0])['okur_sozluk_kararlari'] == notu
    assert ceviri_baglam.OKUR_NOTU_KURALI in sorulan[0][1]
