"""Terim alanı onarımı: model yanıtta ad/terim alanlarını hiç yazmazsa parça bir kez daha denenir.

Gerçek vaka (2026-10-17, vertex/gemini-3.8-flash, shadow-slave #1021): yanıt yalnız
`translation` taşıdı, `detected_names`/`detected_terms` alanları HİÇ yoktu. Ayrıştırma
eksik alanı boş sayıyordu; bölümde öldürülen Dehşet'in adı (Sybil of the Fallen Grace)
sessizce sözlüğe hiç önerilmedi. "Alan var ama boş" (bölümde yeni ad yok) meşrudur,
"alan yok" ise modelin talimatı atladığıdır."""
from core import translate


class _Sahte:
    """Her çağrıda sıradaki yanıtı döner; `None` terim = alanlar eksik yanıt."""

    def __init__(self, *ciktilar):
        self.ciktilar = list(ciktilar)
        self.cagri = 0

    def __call__(self, *a, **k):
        self.cagri += 1
        cikti = self.ciktilar.pop(0) if self.ciktilar else ("", None)
        if isinstance(cikti, Exception):
            raise cikti
        metin, terimler = cikti
        out = {"translation": metin, "detected_names": [], "detected_terms": terimler or {},
               "model": f"sahte-{self.cagri}"}
        if terimler is None:
            out["alan_eksik"] = True
        return out


KAYNAK = "\n\n".join(f"P{i} Sybil of the Fallen Grace " + "x" * 300 for i in range(3))
TERIM = {"Sybil of the Fallen Grace": "Düşmüş Lütuf Kâhini"}


def _hizali(oran=1.0):
    # Türkçe metin: kaynağı aynen döndürmek İngilizce kalıntı onarımını tetikler
    # ve çağrı sayıları bu testin ölçtüğü şeyden kopar.
    tr = [f"P{i} Düşmüş Lütuf Kâhini " + "x" * 300 for i in range(3)]
    return "\n\n".join(f"[[{i + 1}]] " + p[: max(1, int(len(p) * oran))]
                       for i, p in enumerate(tr))


class _Cikarici:
    """Ayrı terim çıkarma isteği (2026-12-14): sıradaki (adlar, terimler) ya da None/hata."""

    def __init__(self, *ciktilar):
        self.ciktilar = list(ciktilar)
        self.cagri = 0

    def __call__(self, *a, **k):
        self.cagri += 1
        cikti = self.ciktilar.pop(0) if self.ciktilar else None
        if isinstance(cikti, Exception):
            raise cikti
        return cikti


def _cevir(monkeypatch, sahte, cikarici=None, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(translate, "_translate_chunk", sahte)
    monkeypatch.setattr(translate, "_terimleri_ayri_cikar", cikarici or _Cikarici())
    monkeypatch.setattr(translate, "_split_paragraphs", lambda t: [t])
    return translate.translate_chapter(KAYNAK, "anahtar", models=("m",))


# --- ayrıştırma -----------------------------------------------------------------

def test_yalniz_ceviri_tasiyan_yanit_alan_eksik_isaretlenir():
    out = translate._parse_response('{"translation": "[[1]] Merhaba"}')
    assert out["alan_eksik"] is True
    assert out["detected_terms"] == {}


def test_bos_ama_var_olan_alanlar_isaretlenmez():
    out = translate._parse_response(
        '{"translation": "[[1]] Merhaba", "detected_names": [], "detected_terms": {}}')
    assert not out.get("alan_eksik")


def test_tek_alan_yeterlidir():
    out = translate._parse_response('{"translation": "[[1]] Merhaba", "detected_names": []}')
    assert not out.get("alan_eksik")


def test_eski_sema_alani_isaretlenmez():
    out = translate._parse_response(
        '{"translation": "[[1]] Merhaba", "detected_places": {"Ariel": "Ariel"}}')
    assert not out.get("alan_eksik")


def test_bozuk_json_kurtarmasinda_alan_yoksa_isaretlenir():
    out = translate._parse_response('{"translation": "[[1]] Merhaba')
    assert out["alan_eksik"] is True


def test_ret_yaniti_alan_eksik_sayilmaz():
    # Ret ayrı yolla (gecersiz) işlenir; iki onarım üst üste binmemeli.
    out = translate._parse_response("Bunu çeviremem, özetini sunabilirim.")
    assert out.get("gecersiz") and not out.get("alan_eksik")


# --- bölüm akışı -----------------------------------------------------------------

def test_alanlari_eksik_parcada_terimler_ayri_istekle_kurtulur(monkeypatch):
    # 2026-12-14 (2167): parça yeniden ÇEVRİLMEZ (40 sn boşa gidiyordu); kısa çıkarma isteği.
    sahte = _Sahte((_hizali(), None))
    cikarici = _Cikarici((set(), TERIM))
    sonuc = _cevir(monkeypatch, sahte, cikarici)
    assert sahte.cagri == 1 and cikarici.cagri == 1
    assert sonuc["detected_terms"] == TERIM
    assert sonuc["model"] == "sahte-1"
    assert sonuc["terim_alani_eksik"] == 0


def test_alanlari_tam_parcada_onarim_tetiklenmez(monkeypatch):
    sahte = _Sahte((_hizali(), {}))
    sonuc = _cevir(monkeypatch, sahte)
    assert sahte.cagri == 1
    assert sonuc["terim_alani_eksik"] == 0


def test_cikarma_da_basarisizsa_ceviri_kalir_ve_sayilir(monkeypatch):
    sahte = _Sahte((_hizali(), None))
    cikarici = _Cikarici(None)
    sonuc = _cevir(monkeypatch, sahte, cikarici)
    assert sahte.cagri == 1 and cikarici.cagri == 1
    assert sonuc["model"] == "sahte-1"
    assert sonuc["terim_alani_eksik"] == 1


def test_cikarma_ceviri_metnini_degistirmez(monkeypatch):
    sahte = _Sahte((_hizali(), None))
    sonuc = _cevir(monkeypatch, sahte, _Cikarici((set(), TERIM)))
    assert sonuc["translation"].split("\n\n") == translate._split_by_markers(_hizali(), 3)
    assert sonuc["source"] is not None


def test_cikarilan_liste_de_bozuksa_alinmaz(monkeypatch):
    sahte = _Sahte((_hizali(), None))
    sonuc = _cevir(monkeypatch, sahte, _Cikarici((set(), BOZUK)))
    assert sonuc["detected_terms"] == {}
    assert sonuc["terim_alani_eksik"] == 1


def test_yeniden_deneme_hatasi_ilk_ceviriyi_kaybettirmez(monkeypatch):
    sahte = _Sahte((_hizali(), None), RuntimeError("503"))
    sonuc = _cevir(monkeypatch, sahte)
    assert sonuc["translation"] and sonuc["model"] == "sahte-1"
    assert sonuc["terim_alani_eksik"] == 1


def test_bayrakla_kapatilir(monkeypatch):
    sahte = _Sahte((_hizali(), None), (_hizali(), TERIM))
    sonuc = _cevir(monkeypatch, sahte, CEVIRI_TERIM_ALANI_ONARIM="0")
    assert sahte.cagri == 1
    assert sonuc["terim_alani_eksik"] == 1


# --- bozuk (ters / Türkçe anahtarlı) liste ---------------------------------------
# Gerçek vakalar (vertex/gemini-3.8-flash): #1001 anahtarlar Türkçe, değerler İngilizce
# (18/20); #1026 iki taraf da Türkçe (48/48). Kaynakta geçmeyen anahtar uydurma diye
# elendiği için bölümün yeni terimleri sessizce kayboldu. 77 çağrıda sağlam listelerin
# en kötüsü %27 (3/11) kaynak dışı anahtar taşıyordu; bozuklar %90-100.

BOZUK = {"Düşmüş Lütuf Kâhini": "Sybil of the Fallen Grace", "Gölge Feneri": "Shadow Lantern",
         "Ateş Anısı": "Ateş Anısı", "Büyü": "Spell"}


def test_anahtarlarinin_yarisi_kaynakta_yoksa_liste_bozuktur():
    assert translate.terim_listesi_bozuk(BOZUK, KAYNAK)
    yarisi = {"Sybil of the Fallen Grace": "x", "P1": "y", "Gölge Feneri": "z", "Büyü": "w"}
    assert translate.terim_listesi_bozuk(yarisi, KAYNAK)


def test_az_sayida_kacak_bozuk_sayilmaz():
    # Tek tük Türkçeleştirilmiş ad (`LO49 Dehşeti`) ya da kaynakta başka biçimde geçen
    # ad (`Memory`) MEŞRU listenin parçası; tekrar tetiklenmemeli.
    uc_de_bir = {"Sybil of the Fallen Grace": "x", "P1": "y", "P2": "z", "Memory": "Anı"}
    assert not translate.terim_listesi_bozuk(uc_de_bir, KAYNAK)
    # Çok kısa listede oran oynak: 1/2 tek başına liste bozuk demek değildir.
    assert not translate.terim_listesi_bozuk({"Sybil of the Fallen Grace": "x", "Memory": "y"}, KAYNAK)
    assert not translate.terim_listesi_bozuk({}, KAYNAK)


def test_bozuk_listeli_parcada_terimler_ayri_istekle_kurtulur(monkeypatch):
    sahte = _Sahte((_hizali(), BOZUK))
    cikarici = _Cikarici((set(), TERIM))
    sonuc = _cevir(monkeypatch, sahte, cikarici)
    assert sahte.cagri == 1 and cikarici.cagri == 1
    assert sonuc["detected_terms"] == TERIM
    assert sonuc["terim_alani_eksik"] == 0


def test_cikarma_da_bozuksa_ilk_ceviri_kalir_ve_sayilir(monkeypatch):
    sahte = _Sahte((_hizali(), BOZUK))
    sonuc = _cevir(monkeypatch, sahte, _Cikarici((set(), BOZUK)))
    assert sahte.cagri == 1
    assert sonuc["model"] == "sahte-1"
    assert sonuc["terim_alani_eksik"] == 1


# --- analiz yolu -----------------------------------------------------------------

def test_analiz_yolunda_alan_istenmedigi_icin_isaret_dusurulur(monkeypatch):
    # CEVIRI_ANALIZ yolunda çıktı talimatı terim listesini YASAKLAR; terimler
    # analizden gelir. Orada eksik alan kusur değildir, yeniden deneme tetiklenmemeli.
    class _Yanit:
        text = '{"translation": "[[1]] Merhaba"}'

    monkeypatch.setattr(translate, "_izli_uret", lambda *a, **k: (_Yanit(), "m"))
    jeton = translate._ROMAN_URETIM.set("ROMAN BAĞLAMI")
    try:
        out = translate._translate_chunk(lambda: None, ("m",), ["Hello"], {}, "")
    finally:
        translate._ROMAN_URETIM.reset(jeton)
    assert not out.get("alan_eksik")


def test_normal_yolda_isaret_korunur(monkeypatch):
    class _Yanit:
        text = '{"translation": "[[1]] Merhaba"}'

    monkeypatch.setattr(translate, "_izli_uret", lambda *a, **k: (_Yanit(), "m"))
    out = translate._translate_chunk(lambda: None, ("m",), ["Hello"], {}, "")
    assert out["alan_eksik"] is True
