"""Sözlük YAZMA KAPISI ve tutarlılık denetimleri — deterministik, API'siz.

Neden var (2026-10-06, `SOZLUK-SISTEMI-ARASTIRMA.md`): Shadow Slave sözlüğünün
1100 kaydı incelendi ve hataların ortak paydası çıktı: bütün denetimler çeviriden
SONRA ve RAPOR olarak çalışıyordu (`--cakisan`, `--kardes`, `uyum_denetle`).
Sözlüğe YAZMA anında hiçbir kapı yoktu; model ne önerirse `merge_terms` onu
ekliyor ve eklenen prompt'ta KURAL oluyordu. Somut vakalar:

* `Hollow` ve `Stone Hive` ikisi de "Kovan", `Devil` ve `daemon` ikisi de
  "Şeytan" — iki ayrı kavram aynı Türkçe karşılığı aldı (ters benzersizlik).
* `Weaver -> Weaver’s` (177 geçiş), `Kızıl Kule'nin Dehşet'i` — biçim bozuk.
* `Seven -> Yediler`, `Lost -> Kayıplar` — tekil, sıradan bir sözcük çoğul bir
  grup adına bağlandı ve 143 / 320 bölümün prompt'una "seven"/"lost" geçtiği
  her yerde girdi.
* `Temple of Chalice` / `Temple of the Chalice`, `Locomotive Chiffonier` /
  `Chiffonnier` — aynı adın yazımları ayrı satır oldu ve karşılıkları ayrıştı.

Profesyonel terim yönetiminde (TBX/ISO 30042, Xbench "inconsistency in source")
bu denetimler GİRİŞTE yapılır. Burada da öyle: `glossary.merge_terms` her yeni
otomatik kaydı `kapi_denetle`den geçirir; takılan kayıt sözlüğe "tutuldu"
olarak yazılır — prompt'a GİRMEZ, inceleme listesinde sebebiyle bekler.

Kalibrasyon ilkesi (projenin `ISLEV_SOZCUKLERI` dersi): her şeye uyaran kapı
görmezden gelinir. Her kural gerçek sözlükte ölçülmüş bir hata sınıfına karşılık
gelir ve meşru kayıtları ölçülmüş istisnalarla dışarıda bırakır.

Hiçbir fonksiyon sözlüğe YAZMAZ; yazma `glossary` modülündedir.
"""
from __future__ import annotations

import json
import sqlite3
import re
import threading
import time
from collections import Counter, defaultdict
from functools import lru_cache

from . import db
from . import glossary
from . import turkce_eslesme

# ---------- neden türleri (inceleme ekranı etiketleri bunlarla eşleşir) ----------
KARSILIK_CAKISMASI = "karsilik_cakismasi"
YAKIN_YAZIM = "yakin_yazim"
SAYI_UYUMSUZLUGU = "sayi_uyumsuzlugu"
BICIM = "bicim"
YASAK_KARSILIK = "yasak_karsilik"
POLITIKA = "politika"
KALIP = "kalip_tutarsizligi"
AD_CELISKISI = "ad_celiskisi"
IHLAL_SUPHESI = "ihlal_suphesi"
DOGRULAMA = "dogrulama"
COGUL_BICIM = "cogul_bicim"
PARCA_CELISKISI = "parca_celiskisi"
GENEL_SOZCUK = "genel_sozcuk"
KUCUK_HARF = "kucuk_harf"

# ---------- normalizasyon ----------
_BASTAKI_BELIRTEC = re.compile(r"^(?:the|a|an)\s+", re.IGNORECASE)
_OF_THE = re.compile(r"\bof\s+the\b", re.IGNORECASE)


@lru_cache(maxsize=16384)
def varyant_anahtari(kaynak: str) -> str:
    """Aynı adın ZARARSIZ yazım farklarını tek anahtara indirir.

    `fold_term`'ün ötesinde iki fark daha katlanır, ikisi de gerçek sözlükte
    ayrı satır açmıştı ve ikisi de anlamı değiştirmez:
      * baştaki belirteç: `The Lord of the Dead` ~ `Lord of the Dead`,
        `The One in the North` ~ `One in the North`
      * `of the` ~ `of`: `Temple of the Chalice` ~ `Temple of Chalice`,
        `Seed of the Nightmare` ~ `Seed of Nightmare`

    Tek harf farkı BİLEREK katlanmaz: `Orc Empire` / `Ore Empire` vakası bunun
    gerçek bir anlam farkı olabileceğini gösterdi (bkz. `glossary.yakin_terimler`).
    """
    k = _BASTAKI_BELIRTEC.sub("", (kaynak or "").strip())
    k = _OF_THE.sub("of", k)
    k = _ICTEKI_IYELIK.sub("", k)  # `Puppeteer's Shroud` ~ `Puppeteer Shroud`
    return glossary.fold_term(k)


_ICTEKI_IYELIK = re.compile(r"['’]s\b", re.IGNORECASE)
_ICERIK_DISI = frozenset({"the", "a", "an", "of"})


def _sozcukler(kaynak: str) -> list[str]:
    metin = _ICTEKI_IYELIK.sub("", glossary.normalize_source(kaynak or ""))
    return [s for s in re.split(r"[\s\-_]+", metin.casefold()) if s and s not in _ICERIK_DISI]


def _tekil(sozcuk: str) -> str:
    if len(sozcuk) > 3 and sozcuk.endswith("s") and not sozcuk.endswith(_COGUL_DEGIL_SONLAR):
        return sozcuk[:-1]
    return sozcuk


@lru_cache(maxsize=16384)
def icerik_anahtari(kaynak: str) -> tuple[str, ...]:
    """Sözcük SIRASINDAN bağımsız içerik: `Song clan` ~ `clan Song`, `Sea of Soul` ~
    `Soul Sea`, `Kingdom of Hope` ~ `Hope's Kingdom`. Ölçülen sözlükte bu çiftlerin
    hepsi aynı karşılığı taşıyordu — aynı şeyin iki dizilişi."""
    return tuple(sorted(_sozcukler(kaynak)))


@lru_cache(maxsize=16384)
def tekil_anahtari(kaynak: str) -> tuple[str, ...]:
    """İçerik anahtarı, her sözcük tekile indirilmiş: `Seeds of Nightmares` ~
    `Nightmare Seeds`, `Shadows Sense` ~ `Shadow Sense`. Tekil/çoğul farkı ANLAMLI
    olabilir (`Seed` / `Seeds`); çağıran karşılıkların sayısına da bakar."""
    return tuple(sorted(_tekil(s) for s in _sozcukler(kaynak)))


# ---------- sayı (tekil/çoğul) ----------
# Çoğul gibi biten ama çoğul OLMAYAN İngilizce sonlar. `Eyeless`, `Sunless`,
# `Doubtless` (-ss), `Tenacious`/`Sonorous` (-ous), `Erebus` (-us), `Nephis` (-is),
# `Northern Quadrant Corps` (corps tekildir).
_COGUL_DEGIL_SONLAR = ("ss", "us", "is", "ous", "ics", "sis", "news", "corps", "series", "species")
_DUZENSIZ_COGULLAR = frozenset("children women men people feet teeth mice geese oxen".split())
# Ad öbeğinde başı sağdan ayıran edatlar: `Raised by Wolves` başı `Raised`,
# `One in the North` başı `One`.
_EDAT = r"of|by|in|from|with|for|to|on|at|under|beyond"
# Türkçe çoğul: son sözcük -lar/-ler ile biter ya da arkasından iyelik/belirtme
# eki gelir (`Mahlukları`, `Bakireleri`, `Tohumları`).
_TR_COGUL = re.compile(r"l[ae]r(?:[ıiuü]|[ıiuü]n|n[ıiuü]n|[ıi]n[ıi])?$", re.IGNORECASE)
_SOZCUK = re.compile(r"[^\s\-–—/]+")
_SAYI_ILE_BASLAR = re.compile(
    r"^(?:the\s+)?(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|thirteen|hundred|thousand)\b", re.IGNORECASE)


def _bas_sozcuk(kaynak: str) -> str:
    """İngilizce ad öbeğinin BAŞ sözcüğü: `X of Y` yapısında X, değilse son sözcük.

    `Chains of Longing` çoğuldur (baş: Chains), `Lake of Bones` tekildir (baş:
    Lake). Son sözcüğe bakmak ikisini de ters sınıflandırırdı.
    """
    metin = glossary.normalize_source(kaynak)
    parca = re.split(rf"\s+(?:{_EDAT})\s+", metin, maxsplit=1, flags=re.IGNORECASE)[0]
    sozcukler = _SOZCUK.findall(parca)
    return sozcukler[-1] if sozcukler else ""


@lru_cache(maxsize=16384)
def kaynak_cogul_mu(kaynak: str) -> bool:
    bas = _bas_sozcuk(kaynak).casefold().strip("'’")
    if bas in _DUZENSIZ_COGULLAR:
        return True
    if len(bas) <= 3 or not bas.endswith("s"):
        return False
    return not bas.endswith(_COGUL_DEGIL_SONLAR)


def cogul_kural_disi(kaynak: str, hedef: str) -> bool:
    """Sıradan çoğul politikasına giren kaynak mı.

    İngilizce KORUNAN kayıt girmez: -s ile biten kişi/yer adları (`Achilles`, `Cronos`,
    `Hellas`, `Erlas`) çoğul değildir ve aynen kalan ad hiçbir sıradan geçişi bozamaz
    (canlı, 2026-11-24: bu adların hepsi "çoğul" diye incelemeye düşmüştü). Düzensiz çoğul
    (`Children`, `Men`) aynen kalsa da çoğuldur, istisnaya girmez.
    """
    if not kaynak_cogul_mu(kaynak):
        return False
    return not ingilizce_korunan(kaynak, hedef) or _bas_sozcuk(kaynak).casefold() in _DUZENSIZ_COGULLAR


def rutbe_sinif_birlesimi(kaynak: str, hedef: str, mevcut: list[dict], book_slug: str,
                         tur: str | None = None) -> bool:
    """Kayıtlı rütbe + sınıfın düz birleşimi; gerçek adları parçalamaz.

    Düzen adları kitabın mevcut profilinden gelir; başka kitaba liste taşınmaz.
    İki bileşen de kayıtlı ve karşılık düz birleşim olmalı. Açık özel ad türü
    veya farklı karşılık varsa sessizce eleme yapılmaz.
    """
    if tur and tur not in ("rutbe", "diger"):
        return False
    from . import varlik_grafigi  # tek okuma noktası: profil DB'den (Faz 1)
    diziler = (varlik_grafigi.profil(book_slug) or {}).get("diziler", {})
    rutbeler = {glossary.fold_term(x) for ad, dizi in diziler.items() if "rutbe" in ad for x in dizi}
    siniflar = {glossary.fold_term(x) for ad, dizi in diziler.items() if "sinif" in ad for x in dizi}
    parcalar = kaynak.split()
    if len(parcalar) != 2:
        return False
    a, b = map(glossary.fold_term, parcalar)
    if a not in rutbeler or b not in siniflar:
        return False
    kayitlar = {glossary.fold_term(r["source"]): r for r in mevcut}
    if a not in kayitlar or b not in kayitlar:
        return False
    return glossary.fold_term(hedef) == glossary.fold_term(
        kayitlar[a]["target"] + " " + kayitlar[b]["target"])


# ---------- parçalardan kurulan ad ----------
PARCALI_AD = "parcali_ad"
_SAYI_TR = {
    "one": ("Bir", "Birinci"), "first": ("Bir", "Birinci"), "two": ("İki", "İkinci"),
    "second": ("İki", "İkinci"), "three": ("Üç", "Üçüncü"), "third": ("Üç", "Üçüncü"),
    "four": ("Dört", "Dördüncü"), "fourth": ("Dört", "Dördüncü"), "five": ("Beş", "Beşinci"),
    "fifth": ("Beş", "Beşinci"), "six": ("Altı", "Altıncı"), "sixth": ("Altı", "Altıncı"),
    "seven": ("Yedi", "Yedinci"), "seventh": ("Yedi", "Yedinci"), "eight": ("Sekiz", "Sekizinci"),
    "eighth": ("Sekiz", "Sekizinci"), "nine": ("Dokuz", "Dokuzuncu"), "ninth": ("Dokuz", "Dokuzuncu"),
    "ten": ("On", "Onuncu"), "tenth": ("On", "Onuncu"),
}
_IYELIK = ("", "ı", "i", "u", "ü", "sı", "si", "su", "sü")


def parcali_ad(kaynak: str, hedef: str, mevcut: list[dict]) -> bool:
    """Kayıtlı parçaların düz birleşimi mi (ayrı kayda gerek yok, parçalar zaten prompt'ta).

    KeywordGacha'nın terim sınırı kuralı: unvan, rütbe ve sayı terimin İÇİNE katılmaz. Canlı
    vakalar (2026-11-24): `Third Tier -> Üçüncü Kademe`, `Category One -> Birinci Kategori`
    (sayı + kayıtlı RÜTBE), `Night Saint -> Night Azizi` (aynen kalan kayıtlı ad + kayıtlı unvan).
    Dar tutulur: yalnız iki sözcük, iki parça da kayıtlı (sayı hariç) ve karşılık TAM düz
    birleşim. `First Rib` gibi rütbe olmayan sıralı yer adları bu kurala girmez.
    """
    parcalar = kaynak.split()
    if len(parcalar) != 2:
        return False
    kayitlar = {glossary.fold_term(r["source"]): r for r in mevcut if r.get("target")}
    h = glossary.fold_term(hedef)
    a, b = map(glossary.fold_term, parcalar)
    for sayi, terim in ((a, b), (b, a)):
        if sayi in _SAYI_TR and terim in kayitlar and kayitlar[terim].get("tur") == "rutbe":
            t = kayitlar[terim]["target"]
            if h in {glossary.fold_term(f"{s} {t}") for s in _SAYI_TR[sayi]} | {
                    glossary.fold_term(f"{t} {s}") for s in _SAYI_TR[sayi]}:
                return True
    if a in kayitlar and b in kayitlar:
        ad, unvan = kayitlar[a], kayitlar[b]
        if (ingilizce_korunan(ad["source"], ad["target"])
                and not ingilizce_korunan(unvan["source"], unvan["target"])):
            return h in {glossary.fold_term(f"{ad['target']} {unvan['target']}{e}") for e in _IYELIK}
    return False


@lru_cache(maxsize=16384)
def hedef_cogul_mu(hedef: str) -> bool:
    sozcukler = _SOZCUK.findall((hedef or "").strip())
    if not sozcukler:
        return False
    son = re.sub(r"['’].*$", "", sozcukler[-1])  # `PTV'ler` -> `PTV` değil: ek sonra
    if son != sozcukler[-1]:
        # Kesmeli çoğul (`PTV'ler`, `gargoyle'lar`): ek kesmeden sonradır.
        return bool(re.search(r"['’]l[ae]r", sozcukler[-1], re.IGNORECASE))
    return bool(_TR_COGUL.search(son))


def ingilizce_korunan(kaynak: str, hedef: str) -> bool:
    return glossary.fold_term(kaynak) == glossary.fold_term(hedef or "")


def sayi_uyumsuzlugu(kaynak: str, hedef: str) -> str | None:
    """Tekil kaynak çoğul karşılık (ya da tersi) — açıklama metni ya da None.

    Ölçülen vakalar: `Seven -> Yediler`, `Lost -> Kayıplar`, `Unknown ->
    Bilinmeyenler` (sıradan sözcük bir grup adına bağlanmış; `seven days` de
    "Yediler"e zorlanır), `Chained Island -> Zincirli Adalar`, `abominations ->
    ucube`. İngilizce korunan kayıt denetim dışıdır.
    """
    if not hedef or ingilizce_korunan(kaynak, hedef):
        return None
    k_cogul, h_cogul = kaynak_cogul_mu(kaynak), hedef_cogul_mu(hedef)
    if k_cogul and not h_cogul and _SAYI_ILE_BASLAR.match(kaynak.strip()):
        return None  # Türkçede sayıdan sonra ad tekildir: `Five Plagues -> Beş Bela`
    if not k_cogul and h_cogul:
        return ("Tekil kaynak çoğul karşılığa bağlanmış. Sıradan bir sözcükse "
                "(seven, lost) metindeki her geçişi grup adına çevirir; grup adıysa "
                "koşul ekle (ör. 'yalnız grup adı olarak: the Seven').")
    if k_cogul and not h_cogul:
        return "Çoğul kaynak tekil karşılığa bağlanmış (çoğul eki eksik olabilir)."
    return None


# ---------- biçim ----------
# Karşılığın SONUNDA kesmeyle ayrılmış hâl/iyelik eki: kayıt yalın hâlde değil.
# Ölçülen: `Kızıl Kule'nin Dehşet'i`, `Valor'un Anvil'i`. Kesmeli ÇOĞUL eki
# (`PTV'ler`) meşrudur ve bilerek listede yok.
_SONDA_HAL_EKI = re.compile(
    r"['’](?:[ıiuü]|[sy][ıiuü]|n[ıiuü]n|[ıiuü]n|[dt][ae]n?|[ae]|y[ae]|[dt][ae]ki|l[ae]r[ıi])$",
    re.IGNORECASE,
)
# Türkçe karşılıkta İngilizce İŞLEV sözcüğü: çeviri değil, kaynak kopyalanmış.
# Liste DAR: Türkçede de yazımı olan sözcükler (not, has, of) yok.
_INGILIZCE_ISLEV = frozenset(
    "the and of what wait is are was were my your his her their with from".split()
)
_INGILIZCE_IYELIK = re.compile(r"['’]s\b", re.IGNORECASE)


def bicim_sorunlari(kaynak: str, hedef: str) -> list[str]:
    """Karşılığın biçim sorunları (açıklamalar). İngilizce korunan kayıt dışarıda."""
    if not hedef or ingilizce_korunan(kaynak, hedef):
        return []
    out = []
    if _INGILIZCE_IYELIK.search(hedef):
        out.append("Karşılıkta İngilizce iyelik eki ('s) var. İngilizce kalacaksa "
                   "karşılık kaynağın AYNISI olmalı; Türkçeyse Türkçe ek almalı "
                   "(Weaver'ın Maskesi).")
    if _SONDA_HAL_EKI.search(hedef.strip()):
        out.append("Karşılık yalın hâlde değil (sonda kesmeli ek var). Sözlük "
                   "karşılığı yalın yazılır, eki cümle getirir.")
    sozcukler = {s.casefold().strip("?!.,;:") for s in hedef.split()}
    islev = sorted(sozcukler & _INGILIZCE_ISLEV)
    if islev:
        out.append(f"Türkçe karşılıkta İngilizce işlev sözcüğü var ({', '.join(islev)}): "
                   "çeviri değil, kaynak kopyalanmış olabilir.")
    return out


# ---------- mevcut kayıtlarla karşılaştırma ----------
# Tek harf yakınlığı yalnız bu uzunluktan itibaren anlamlı. Ölçüm (shadow-slave,
# 1100 kayıt): kısa adlarda uyarıların TAMAMI meşru ayrı adlardı (Abel/Obel,
# Dale/Gale/Vale, Fool/Tool, Host/Lost, Knight/Night); 7+ harfte kalanlar gerçek
# yazım varyantı (Chiffonier/Chiffonnier, Autumn Lead/Leaf) ya da incelenmeye değer.
YAKIN_MIN_UZUNLUK = 7


def _tek_harf_yakin(a: str, b: str) -> bool:
    """Katlanmış iki anahtar arasında tek harf farkı (tekil/çoğul ve rakam hariç)."""
    if min(len(a), len(b)) < YAKIN_MIN_UZUNLUK:
        return False
    yer = glossary._fark_yeri(a, b)
    if not yer or glossary._cogul_cifti(a, b):
        return False
    i = yer[0]
    return not (a[i:i + 1].isdigit() or b[i:i + 1].isdigit())


ZARARSIZ = "zararsiz"        # the / of the / iyelik farkı — aynı ad
DIZILIS = "dizilis"          # aynı sözcükler, farklı sıra — aynı ad
SAYI_CIFTI = "sayi_cifti"    # tekil/çoğul çifti, karşılıklar da öyle — MEŞRU ayrı kayıt
TEKIL_VARYANT = "tekil_varyant"  # tekile indirince aynı, karşılık sayısı aynı — aynı ad
TEK_HARF = "tek_harf"        # tek harf farkı — yazım hatası olabilir


def varyant_iliskisi(a_kaynak: str, a_hedef: str, b_kaynak: str, b_hedef: str) -> str | None:
    """İki kaydın kaynakları arasındaki yazım ilişkisi (yukarıdaki sabitler) ya da None."""
    if glossary.fold_term(a_kaynak) == glossary.fold_term(b_kaynak):
        return None  # aynı kayıt
    if varyant_anahtari(a_kaynak) == varyant_anahtari(b_kaynak):
        return ZARARSIZ
    if icerik_anahtari(a_kaynak) == icerik_anahtari(b_kaynak):
        return DIZILIS
    if tekil_anahtari(a_kaynak) == tekil_anahtari(b_kaynak):
        if hedef_cogul_mu(a_hedef) != hedef_cogul_mu(b_hedef) or (
            kaynak_cogul_mu(a_kaynak) != kaynak_cogul_mu(b_kaynak)
            and ingilizce_korunan(a_kaynak, a_hedef) and ingilizce_korunan(b_kaynak, b_hedef)
        ):
            return SAYI_CIFTI
        return TEKIL_VARYANT
    if _tek_harf_yakin(glossary.fold_term(a_kaynak), glossary.fold_term(b_kaynak)):
        return TEK_HARF
    return None


def _cogul_cifti_mi(a_kaynak: str, b_kaynak: str) -> bool:
    a, b = varyant_anahtari(a_kaynak), varyant_anahtari(b_kaynak)
    kisa, uzun = (a, b) if len(a) <= len(b) else (b, a)
    return uzun in (kisa + "s", kisa + "es")


def kapi_denetle(
    kaynak: str,
    hedef: str,
    mevcut: list[dict],
    yasaklar: dict[str, list[str]] | None = None,
    politikalar: dict[str, str] | None = None,
    tur: str | None = None,
    geriye_donuk: bool = False,
    cogul_ozel_ad: bool = False,
    genel: tuple[int, int] | None = None,
) -> dict:
    """Yeni (ya da denetlenen) bir kaydı kapıdan geçir.

    `geriye_donuk`: sözlükte ZATEN duran bir kaydı denetle. Varyant bulununca
    erken dönmez; "birleştir" nedeni yazıp öteki denetimlere devam eder.

    `mevcut`: kitabın ÖTEKİ kayıtları (`source`, `target`, ... satırları).
    `yasaklar`: {kaynak: [yasak karşılıklar]} — herhangi bir kavramın yasakladığı
    karşılık bu kayda da verilemez.

    Döner: ``{"yazim_of": kaynak | None, "nedenler": [...]}``
      * ``yazim_of``: kayıt mevcut bir kaydın yazım varyantı — ayrı satır açılmaz,
        o kayda alternatif yazım olarak bağlanır (neden listesi boştur). Zararsız
        fark (`the`, `of the`, iyelik) her zaman bağlanır; sözcük sırası ya da
        tekil/çoğul yazımı farkı YALNIZ karşılıklar da aynıysa bağlanır.
      * ``nedenler``: takılma sebepleri. Boşsa kayıt kapıdan geçer.

    `genel`: tek sözcüklü kaynağın kitaptaki (küçük harf, cümle içi büyük harf) sayısı,
    yalnız sıradan sözcükse verilir (`genel_sozcukler`). Kapı metne bakmaz: tarama
    çağıranda, yazma kilidinin DIŞINDA yapılır.
    """
    nedenler: list[dict] = []
    # Canlı ölçüm (2026-11-24, shadow-slave): 174 tek sözcüklü otomatik kuralın önemli kısmı
    # sıradan sözcüktü (`South -> Güney`, `Well -> Kuyu`, `Hand -> El`, `Wolves -> Kurtlar`).
    # Kural her geçişe dayatılır ("Well, ..." -> "Kuyu, ..."); karşılığı belli sözcüğün
    # kayda ihtiyacı da yok (ranobe-tl, KeywordGacha istemleri aynı ölçütü koyar). Doğrulamanın
    # "çoğul özel ad" onayı bunu AŞMAZ: `Hunters` metinde çoğunlukla sıradan çoğuldur.
    # Rütbe basamağı (`Divine`, `Cursed`, `Fallen`) küçük harfle de terimdir (istemin HİYERARŞİ
    # İSTİSNASI); sıklık onu ayırt edemez, dışarıda kalır.
    if genel and tur != "rutbe":
        nedenler.append({"tur": GENEL_SOZCUK, "aciklama":
            f"Kitapta çoğunlukla sıradan sözcük olarak geçiyor (küçük harfle {genel[0]}, cümle "
            f"içinde büyük harfle {genel[1]} kez). Karşılığı belli sıradan sözcük sözlük kuralı "
            "olmaz; gerçekten bir adsa onayla.", "ilgili": []})
    # `outskirts`, `bone scythes`, `naughty`, `profane`: küçük harfli aday ad değildir. İstemin
    # HİYERARŞİ İSTİSNASI (küçük harfle yazılan rütbe basamağı) `rutbe` türüyle dışarıda kalır.
    if kaynak[:1].islower() and tur != "rutbe":
        nedenler.append({"tur": KUCUK_HARF, "aciklama":
            "Kaynak küçük harfle başlıyor: özel ad değil, sıradan ifade olabilir. Kitaba özgü "
            "bir terimse (rütbe basamağı, yaratık türü) onayla.", "ilgili": []})
    if cogul_kural_disi(kaynak, hedef) and not cogul_ozel_ad:
        nedenler.append({"tur": COGUL_BICIM, "aciklama":
            "Sıradan çoğul ayrı sözlük kuralı olmaz. Tekil biçimi kullan; bu ifade "
            "gerçek bir canavar, topluluk, nitelik veya efsun adıysa kaynak kanıtıyla "
            "özel ad olarak doğrula ya da inceleyip onayla.", "ilgili": []})
    korunan = ingilizce_korunan(kaynak, hedef)
    hedef_anahtari = glossary.fold_term(hedef)

    iliskiler: dict[str, str] = {}
    birlesecek: list[str] = []
    for r in mevcut:
        iliski = varyant_iliskisi(kaynak, hedef, r["source"], r.get("target") or r["source"])
        if not iliski:
            continue
        iliskiler[r["source"]] = iliski
        ayni_karsilik = glossary.fold_term(r.get("target") or "") == hedef_anahtari
        if iliski == ZARARSIZ and not ayni_karsilik and geriye_donuk:
            continue  # aşağıda "farklı karşılık" olarak raporlanır
        if iliski == ZARARSIZ or (iliski in (DIZILIS, TEKIL_VARYANT) and ayni_karsilik):
            if not geriye_donuk:
                return {"yazim_of": r["source"], "nedenler": nedenler}
            birlesecek.append(r["source"])
    if birlesecek:
        nedenler.append({
            "tur": YAKIN_YAZIM,
            "aciklama": (f"Aynı adın yazımı ayrı kayıt olarak duruyor (aynı karşılık): "
                         f"{', '.join(birlesecek)}. Tek kayıtta birleştir (alternatif yazım)."),
            "ilgili": birlesecek,
        })
    varyant_farkli = [
        k for k, i in iliskiler.items()
        if i in (DIZILIS, TEKIL_VARYANT, ZARARSIZ) and k not in birlesecek
    ]
    if varyant_farkli:
        nedenler.append({
            "tur": YAKIN_YAZIM,
            "aciklama": (f"Aynı adın başka bir yazımı FARKLI karşılıkla kayıtlı: "
                         + ", ".join(f"{k} → {next(r['target'] for r in mevcut if r['source'] == k)}"
                                     for k in varyant_farkli)
                         + ". Birini seç, ötekini alternatif yazım yap."),
            "ilgili": varyant_farkli,
        })

    for metin in bicim_sorunlari(kaynak, hedef):
        nedenler.append({"tur": BICIM, "aciklama": metin, "ilgili": []})
    sayi = sayi_uyumsuzlugu(kaynak, hedef)
    if sayi:
        nedenler.append({"tur": SAYI_UYUMSUZLUGU, "aciklama": sayi, "ilgili": []})

    if not korunan:
        # Yazım ilişkisi olan kayıtlar (varyant, tekil/çoğul çifti, tek harf)
        # çakışma sayılmaz: onları yukarıdaki/aşağıdaki YAKIN_YAZIM nedeni anlatır.
        cakisan = [
            r["source"] for r in mevcut
            if r.get("target") and glossary.fold_term(r["target"]) == hedef_anahtari
            and not ingilizce_korunan(r["source"], r["target"])
            and r["source"] not in iliskiler
            and not _cogul_cifti_mi(r["source"], kaynak)
        ]
        if cakisan:
            nedenler.append({
                "tur": KARSILIK_CAKISMASI,
                "aciklama": (f"Aynı karşılık '{hedef}' zaten başka kaynakta kullanılıyor: "
                             f"{', '.join(cakisan)}. Aynı şeyse alternatif yazım yap; "
                             "değilse karşılıklar ayrışmalı (okur ikisini ayırt edemez)."),
                "ilgili": cakisan,
            })
        for yasak_sahibi, liste in (yasaklar or {}).items():
            if any(glossary.fold_term(y) == hedef_anahtari for y in liste):
                nedenler.append({
                    "tur": YASAK_KARSILIK,
                    "aciklama": f"'{hedef}' karşılığı '{yasak_sahibi}' kaydında YASAK olarak işaretli.",
                    "ilgili": [yasak_sahibi],
                })

    if korunan:
        # `Aletheia of the Nine -> Aletheia of the Nine` (2026-11-04): `Nine -> Dokuzlar`
        # kayıtlıyken bileşik İngilizce kalınca model parçayı da İngilizce bıraktı.
        # Ölçüm (1209 kayıt): yalnız 5 isabet, 4'ü elle onaylı (kapı elle kayda uygulanmaz).
        parcalar = _sozcukler(kaynak)
        celisen = []
        for r in mevcut:
            p = _sozcukler(r["source"])
            if (p and len(p) < len(parcalar) and r.get("target")
                    and not ingilizce_korunan(r["source"], r["target"])
                    and any(parcalar[i:i + len(p)] == p for i in range(len(parcalar) - len(p) + 1))):
                celisen.append(r["source"])
        if celisen:
            nedenler.append({
                "tur": PARCA_CELISKISI,
                "aciklama": ("İngilizce bırakılan adın parçası sözlükte Türkçe kayıtlı: "
                             + ", ".join(f"{k} → {next(r['target'] for r in mevcut if r['source'] == k)}"
                                         for k in celisen)
                             + ". Bileşik ayrı kayıt olmadan parçalar ekleriyle çevrilir; "
                             "gerçekten İngilizce kalacak bir özel adsa onayla."),
                "ilgili": celisen,
            })

    yakin = [k for k, i in iliskiler.items() if i == TEK_HARF]
    if yakin:
        nedenler.append({
            "tur": YAKIN_YAZIM,
            "aciklama": (f"'{', '.join(yakin)}' ile tek harf farklı — biri yazım hatası "
                         "olabilir. Aynı adsa alternatif yazım olarak bağla."),
            "ilgili": yakin,
        })

    politika = politika_ihlali(tur, kaynak, hedef, politikalar)
    if politika:
        nedenler.append({"tur": POLITIKA, "aciklama": politika, "ilgili": []})
    return {"yazim_of": None, "nedenler": nedenler}


# ---------- kategori politikası ----------
POLITIKA_DEGERLERI = ("ingilizce", "turkce")


def politika_ihlali(
    tur: str | None, kaynak: str, hedef: str, politikalar: dict[str, str] | None
) -> str | None:
    """Kaydın türü için kitapta bir politika varsa ve kayıt ona uymuyorsa açıklama.

    Ölçülen tutarsızlık: Gerçek İsimlerin bir kısmı Türkçe (`Changing Star`,
    `Song of the Fallen`), bir kısmı İngilizce (`Sunless`, `Nightingale`); her kayıt
    öbüründen habersiz karar verilmişti. Tür düzeyinde tek kural bunu önler.
    """
    if not tur or not politikalar or tur not in politikalar or not hedef:
        return None
    kural = politikalar[tur]
    korunan = ingilizce_korunan(kaynak, hedef)
    if kural == "ingilizce" and not korunan:
        return f"Kitap politikası: '{tur}' türü İngilizce kalır; bu kayıt Türkçeleştirilmiş."
    if kural == "turkce" and korunan:
        return f"Kitap politikası: '{tur}' türü Türkçeye çevrilir; bu kayıt İngilizce kalmış."
    return None


# ---------- kalıp (aile) tutarlılığı ----------
# Aynı sözcüğün iki biçimi arasında yalnız bu ekler varsa bu bir YAZIM tercihi
# ayrışmasıdır, anlam farkı değil (`Uykuda` / `Uykudaki`).
_SIFAT_EKLERI = ("ki", "daki", "deki", "taki", "teki")
_YUMUSAMA = {("k", "ğ"), ("ğ", "k"), ("t", "d"), ("d", "t"), ("p", "b"), ("b", "p"), ("ç", "c"), ("c", "ç")}


def _yumusama_cifti(a: str, b: str) -> bool:
    """Yalnız ünsüz yumuşamasıyla ayrışan iki biçim (`mahluku` / `mahluğu`)."""
    if len(a) != len(b) or a == b:
        return False
    farklar = [(x, y) for x, y in zip(a, b) if x != y]
    return len(farklar) == 1 and farklar[0] in _YUMUSAMA


def kalip_tutarsizliklari(satirlar: list[dict]) -> dict[str, dict]:
    """Aynı ailedeki terimlerin Türkçe yazımı ayrışıyor: {kaynak: neden}.

    İki ölçüt, ikisi de gerçek sözlükte ölçülmüş vakadan:
      1. AYNI İngilizce ilk sözcük, yalnız sıfat ekiyle ayrışan Türkçe ilk sözcük:
         `Dormant -> Uykuda`, `Dormant Memory -> Uykuda Anı` ama
         `Dormant Ability -> Uykudaki Yetenek`. Azınlık biçim işaretlenir.
      2. Aynı Türkçe sözcüğün yalnız ünsüz yumuşamasıyla ayrışan iki yazımı:
         `Ayna Mahluğu` / `Ruh Mahluku`. Azınlık biçim işaretlenir.

    Anlam farkı olabilecek ayrışmalar BİLEREK dışarıda: `Great -> Ulu` ile
    `Great Clan -> Büyük Klan` ortak kök taşımaz (iki anlam), `Gölge Rütbesi` ile
    `Yüce Rütbe` ad tamlaması / sıfat tamlaması farkıdır — ikisi de doğru Türkçe.
    """
    turkce = [r for r in satirlar if r.get("target") and not ingilizce_korunan(r["source"], r["target"])]
    out: dict[str, dict] = {}

    gruplar: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for r in turkce:
        ks, hs = r["source"].split(), r["target"].split()
        if ks and hs:
            gruplar[ks[0].casefold()].append((r["source"], hs[0]))
    for _ilk, uyeler in gruplar.items():
        if len(uyeler) < 3:
            continue
        sayac = Counter(h.casefold() for _k, h in uyeler)
        if len(sayac) < 2:
            continue
        cogunluk = sayac.most_common(1)[0][0]
        for kaynak, h in uyeler:
            bicim = h.casefold()
            if bicim == cogunluk:
                continue
            kisa, uzun = sorted((bicim, cogunluk), key=len)
            if uzun.startswith(kisa) and uzun[len(kisa):] in _SIFAT_EKLERI:
                out.setdefault(kaynak, {
                    "tur": KALIP,
                    "aciklama": (f"Aynı ailenin {sayac[cogunluk]} kaydı '{cogunluk}' yazıyor, "
                                 f"bu kayıt '{bicim}'. Aileyi tek biçime çek."),
                    "ilgili": [k for k, x in uyeler if x.casefold() == cogunluk][:5],
                })

    biçimler: dict[str, list[str]] = defaultdict(list)
    for r in turkce:
        for s in r["target"].split():
            biçimler[s.casefold().strip("'’")].append(r["source"])
    # Her biçim çiftini denemek (n²) sunucuda 3 sn sürüyordu. Yumuşama çifti tek bir
    # yumuşayan harfte ayrışır: o harf maskelenince iki biçim aynı anahtara düşer.
    # Yalnız aynı anahtarı paylaşanlar, eski taramanın sırasıyla denenir.
    harfler = {x for x, _ in _YUMUSAMA}
    sira = {w: i for i, w in enumerate(biçimler)}
    maskeler: dict[str, list[str]] = defaultdict(list)
    for w in biçimler:
        for i, ch in enumerate(w):
            if ch in harfler:
                maskeler[w[:i] + "*" + w[i + 1:]].append(w)
    komsular: dict[str, set[str]] = defaultdict(set)
    for kova in maskeler.values():
        for w in kova:
            komsular[w].update(kova)
    for a, kaynaklar_a in biçimler.items():
        for b in sorted(komsular.get(a, ()), key=sira.__getitem__):
            kaynaklar_b = biçimler[b]
            if a >= b or not _yumusama_cifti(a, b):
                continue
            azinlik, cogunluk = (a, b) if len(kaynaklar_a) < len(kaynaklar_b) else (b, a)
            if len(kaynaklar_a) == len(kaynaklar_b):
                azinlik = None  # eşitlikte ikisi de işaretlenir
            for bicim, sahipler in ((a, kaynaklar_a), (b, kaynaklar_b)):
                if azinlik is not None and bicim != azinlik:
                    continue
                for kaynak in sahipler:
                    out.setdefault(kaynak, {
                        "tur": KALIP,
                        "aciklama": (f"'{a}' ve '{b}' aynı sözcüğün iki yazımı "
                                     f"({len(kaynaklar_a)} / {len(kaynaklar_b)} kayıt). Tek yazıma çek."),
                        "ilgili": [x for x in (kaynaklar_b if bicim == a else kaynaklar_a)][:5],
                    })
    return out


# ---------- aynı ad, iki ayrı çeviri ----------
_TR_EK = re.compile(r"(?:l[ae]r)?(?:[ıiuü]|s[ıiuü]|[ny]?[ıiuü]n)?$")


@lru_cache(maxsize=16384)
def olasi_kokler(sozcuk: str) -> frozenset[str]:
    """Sözcüğün çoğul/iyelik/tamlayan eki atılmış olası kökleri (`geçitleri` ~ `geçidi`, `oğlu` ~
    `oğulları`). Bilerek geniş: fazla kök en çok bir uyarıyı kaçırtır, eksik kök boş uyarı üretir."""
    s = re.sub(r"['’].*$", "", turkce_eslesme.tr_kucuk(sozcuk))
    kokler = {s} | {s[:i] for i in range(2, len(s)) if _TR_EK.fullmatch(s, i)}
    sert = {k[:-1] + turkce_eslesme._SERTLESME.get(k[-1], k[-1]) for k in kokler if k}
    return frozenset(sert | {re.sub(r"[ıiuü](?=[^aeıioöuü]$)", "", k) for k in sert if len(k) > 3})


def _ayni_ceviri(a: str, b: str) -> bool:
    """İki karşılık aynı sözcüklerden mi kurulu (ek ve sözcük sırası farkı sayılmaz)."""
    kalan = [olasi_kokler(s) for s in b.split()]
    for s in a.split():
        es = next((k for k in kalan if k & olasi_kokler(s)), None)
        if es is None:
            return False
        kalan.remove(es)
    return not kalan


def ad_celiskileri(satirlar: list[dict]) -> list[dict]:
    """Aynı ad iki kayıtta BAŞKA SÖZCÜKLERLE çevrilmiş: [{"kaynaklar", "anahtar"}].

    Ölçülen (canlı, 2026-12-21): `Hollows of the First Rib -> Birinci Kaburga Çukurları` ile
    `First Rib Hollow -> Birinci Kaburga Oyuğu`, `Prince of War -> Savaş Prensi` ile
    `Princes of War -> Savaş Prensesi`. Çoğul (`Hunter`/`Hunters`) ve diziliş
    (`Lord Shadow`/`Shadow Lord`) çiftleri aynı köklerden kurulduğu için işaretlenmez.
    `anahtar` çelişkinin kimliğidir: karşılıklardan biri değişirse yeni çelişki sayılır."""
    gruplar: dict[tuple[str, ...], list[dict]] = defaultdict(list)
    for r in satirlar:
        if r.get("target"):
            gruplar[tekil_anahtari(r["source"])].append(r)
    out = []
    for grup in gruplar.values():
        ilk = grup[0]
        if any(not _ayni_ceviri(ilk["target"], r["target"])
               and not (ingilizce_korunan(ilk["source"], ilk["target"]) and ingilizce_korunan(r["source"], r["target"]))
               for r in grup[1:]):
            out.append({"kaynaklar": [r["source"] for r in grup],
                        "anahtar": "\n".join(sorted(f"{r['source']}={r['target']}" for r in grup))})
    return out


# ---------- ihlal şüphesi (denetim geri beslemesi) ----------
# Bu modellerin "ihlali" kanıt sayılmaz: zincirden kalite gerekçesiyle çıkarıldılar
# (lite 4 bölümde 30 ihlal; OpenRouter/Mistral önekli eski kayıtlar).
def _guvenilir_model(model: str | None) -> bool:
    m = model or ""
    return bool(m) and "lite" not in m and ":" not in m


SUPHE_MIN_BOLUM = 2


def ihlal_supheleri(
    book_slug: str, kaynaklar: set[str] | None = None, tam: bool = False
) -> dict[str, dict]:
    """İyi modellerin ısrarla UYMADIĞI kayıtlar: {kaynak: neden}.

    `uyum_denetle` bunu bir yan not olarak söylüyordu: iyi bir modelin bir terimi
    ısrarla "ihlal etmesi" genellikle kaydın yanlış olduğunu gösterir (gerçek
    bulgu: elle eklenmiş `Rock -> Taş`, oysa Rock bir karakter). Ölçülen güncel
    vakalar: `Fool -> Aptal` (3.6-flash, 5 bölüm), `Changing Star -> Değişen
    Yıldız` (2.5-flash, 2 bölüm). Eşik: en az `SUPHE_MIN_BOLUM` ayrı bölüm.

    Saklı bayrak (`chapters.glossary_leaks`) yalnız ADAY seçer, kanıt değildir:
    bayrağı eski ölçütle yazılmış bölümler var (sunucu kopyası 2026-10-06:
    `Saints` 44 bölümde "ihlal" — tekili kayıtlı çoğul düzeltmesinden ÖNCE
    yazılmış sahte bayraklar). Bayraklı bölümler BUGÜNKÜ ölçütle yeniden ölçülür
    (`uyum_denetle` ile aynı: o bölümdeki sözlük + bugünkü koşullar); yalnız
    bugün de ihlal sayılanlar kalır. Bayraklı bölüm az olduğu için ucuzdur.

    `tam=True`: bayrağa bakmadan kaynağı ve çevirisi olan HER bölüm ölçülür
    (bakım aracı). Bayrak yalnız ölçüm sütunu eklendikten sonra yazıldı; eski
    bölümlerde NULL olduğu için `Fool` (5 bölüm) bayrak seçimiyle görünmüyordu.
    Sözlük ekranı hızlı kipi kullanır.
    """
    from . import translate  # döngüsel içe aktarmayı önle (translate -> glossary)

    conn = db.connect()
    try:
        satirlar = conn.execute(
            "SELECT chapter_no, model, source_text, translation FROM chapters "
            "WHERE book_slug = ? AND source_text IS NOT NULL AND translation IS NOT NULL"
            + ("" if tam else " AND glossary_leaks IS NOT NULL AND glossary_leaks NOT IN ('', '{}')"),
            (book_slug,),
        ).fetchall()
    except sqlite3.OperationalError:  # tablo yoksa (boş DB) şüphe de yok
        return {}
    finally:
        conn.close()
    if not satirlar:
        return {}
    kosullar = glossary.ceviri_kosullari(book_slug)
    sozluk_satirlari = glossary.get_glossary_rows(book_slug)  # bir kez; bölüm başına süzülür
    bolumler: dict[str, set] = defaultdict(set)
    modeller: dict[str, Counter] = defaultdict(Counter)
    for no, model, kaynak_metin, ceviri in satirlar:
        if not _guvenilir_model(model):
            continue
        ihlal = translate.sozluk_ihlalleri(
            glossary.bolumdeki_sozluk(book_slug, no, sozluk_satirlari), kaynak_metin, ceviri, kosullar
        )
        for kaynak in ihlal:
            bolumler[kaynak].add(no)
            modeller[kaynak][model] += 1
    out: dict[str, dict] = {}
    for kaynak, nolar in bolumler.items():
        if len(nolar) < SUPHE_MIN_BOLUM or (kaynaklar is not None and kaynak not in kaynaklar):
            continue
        out[kaynak] = {
            "tur": IHLAL_SUPHESI,
            "aciklama": (f"İyi modeller bu karşılığa {len(nolar)} bölümde UYMADI "
                         f"({', '.join(f'{m} {n}' for m, n in modeller[kaynak].most_common(3))}). "
                         "Israrlı ihlal çoğu zaman kaydın yanlış olduğunu gösterir."),
            "ilgili": [],
            "bolumler": sorted(n for n in nolar if n is not None)[:10],
        }
    return out


KARSILIK_SUPHESI = "karsilik_suphesi"


def karsilik_supheleri(
    book_slug: str, kaynaklar: set[str] | None = None, tam: bool = False
) -> dict[str, dict]:
    """İyi modellerin ısrarla FARKLI Türkçe karşılık kullandığı kayıtlar: {kaynak: neden}.

    `ihlal_supheleri`nin karşılık sapması (Faz A2) eşi: o yalnız İngilizce KALAN terime
    bakar. Ölçülen vaka (SS sunucu kopyası): `Hollow Mountain -> Oyuk Dağı` 46 bölümde
    hiç kullanılmamış, çeviriler hep başka karşılık yazmış — kayıt mı yanlış, çeviri mi,
    kullanıcı karar verir. Kuralı DEĞİŞTİRMEZ.

    Hızlı kip künyesi dolu bölümlere bakar (`chapters.karsilik_sapmasi`) ve onları BUGÜNKÜ
    ölçütle yeniden ölçer (aynı gerekçe: saklı bayrak eski ölçütle yazılmış olabilir).
    Künye yalnız 2026-10-16 sonrası çevrilen bölümlerde dolu; eski bölümler `tam=True` ile."""
    from . import translate  # döngüsel içe aktarmayı önle

    conn = db.connect()
    try:
        satirlar = conn.execute(
            "SELECT chapter_no, model, source_text, translation FROM chapters "
            "WHERE book_slug = ? AND source_text IS NOT NULL AND translation IS NOT NULL"
            + ("" if tam else " AND karsilik_sapmasi IS NOT NULL AND karsilik_sapmasi NOT IN ('', '{}')"),
            (book_slug,),
        ).fetchall()
    except sqlite3.OperationalError:  # tablo ya da sütun yoksa şüphe de yok
        return {}
    finally:
        conn.close()
    if not satirlar:
        return {}
    kosullar = glossary.ceviri_kosullari(book_slug)
    sozluk_satirlari = glossary.get_glossary_rows(book_slug)  # bir kez; bölüm başına süzülür
    bolumler: dict[str, set] = defaultdict(set)
    for no, model, kaynak_metin, ceviri in satirlar:
        if not _guvenilir_model(model):
            continue
        en = [p for p in kaynak_metin.split("\n\n") if p.strip()]
        tr = [p for p in ceviri.split("\n\n") if p.strip()]
        sozluk = glossary.bolumdeki_sozluk(book_slug, no, sozluk_satirlari)
        for sapma in translate.karsilik_sapmasi_paragraflari(sozluk, tr, en, kosullar).values():
            for kaynak in sapma:
                bolumler[kaynak].add(no)
    out: dict[str, dict] = {}
    for kaynak, nolar in bolumler.items():
        if len(nolar) < SUPHE_MIN_BOLUM or (kaynaklar is not None and kaynak not in kaynaklar):
            continue
        out[kaynak] = {
            "tur": KARSILIK_SUPHESI,
            "aciklama": (f"Kayıtlı karşılık {len(nolar)} bölümde kullanılmamış; çeviriler başka "
                         "bir Türkçe karşılık yazmış. Kayıt mı yanlış, çeviri mi? Kayıt doğruysa "
                         "etkilenen bölümleri yeniden çevir; değilse karşılığı düzelt."),
            "ilgili": [],
            "bolumler": sorted(n for n in nolar if n is not None)[:10],
        }
    return out


# ---------- sıradan sözcük sıklığı (bilgi) ----------
def genel_sozcuk_sikligi(kaynak: str, korpus: str) -> tuple[int, int] | None:
    """Tek sözcüklü kaynağın korpusta (küçük harfli, cümle içi büyük harfli) sayısı.

    Sıradan bir İngilizce sözcük (`seven`, `lost`) küçük harfle sık geçer; bir ad
    çoğunlukla büyük harfle. Kitabın KENDİ kaynak metninden ölçülür — sabit bir
    sözcük listesi kitabın diline (`Hollow` bir yer adı) uymazdı.
    """
    if " " in kaynak.strip() or not korpus:
        return None
    desen = re.compile(r"\b" + re.escape(kaynak.strip()) + r"\b", re.IGNORECASE)
    kucuk = buyuk = 0
    for m in desen.finditer(korpus):
        if m.group(0).islower():
            kucuk += 1
        else:
            onceki = korpus[max(0, m.start() - 3):m.start()].rstrip()
            if onceki and onceki[-1] not in ".!?\"“”'’\n:":
                buyuk += 1
    return kucuk, buyuk


def genel_sozcuk_mu(kaynak: str, korpus: str) -> bool:
    sayi = genel_sozcuk_sikligi(kaynak, korpus)
    return bool(sayi) and sayi[0] >= 5 and sayi[0] >= sayi[1]


# SÖZCÜK SAYACI: kitabın kaynağındaki her sözcüğün (küçük harf, cümle içi büyük harf) sayısı.
# Ölçüm (canlı, shadow-slave 1883 bölüm, 13 MB): metni yüklemek ~7 sn, aday başına regex ~0,8 sn;
# sayaç bir kez ~2,4 sn'de kurulur, sonra arama anlıktır ve `genel_sozcuk_sikligi` ile birebir
# aynı sayıyı verir. Kaynaklı bölüm sayısı değişince ve sayaç TAZELIK_SN'den eskiyse yenilenir.
# Okuma yolu (`merge_terms`) BEKLEMEZ: sayaç hazır değilse arka planda kurulur ve o an bilgi
# verilmez; kararı veren arka plan doğrulaması (`dogrulama_yaz`) bekler.
# shortcut: var olan bölümün kaynağı değişirse sayı değişmez, sayaç TAZELIK_SN sonra yenilenir.
TAZELIK_SN = 3600.0
_SAYAC: dict[tuple[str, str], tuple[float, int, dict[str, list[int]]]] = {}
_SAYAC_KILIDI = threading.Lock()
_KURULUYOR: set[tuple[str, str]] = set()
_SOZCUK_DESENI = re.compile(r"[^\W\d_]+")
_CUMLE_SONU = ".!?\"“”'’\n:"


def _sayac_kur(korpus: str) -> dict[str, list[int]]:
    say: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for m in _SOZCUK_DESENI.finditer(korpus):
        w = m.group(0)
        if w.islower():
            say[w.casefold()][0] += 1
        else:
            onceki = korpus[max(0, m.start() - 3):m.start()].rstrip()
            if onceki and onceki[-1] not in _CUMLE_SONU:  # `genel_sozcuk_sikligi` ile aynı
                say[w.casefold()][1] += 1
    return dict(say)


def _kaynakli_bolum_sayisi(book_slug: str) -> int:
    from . import cache  # geç yükleme: cache şemayı kurar, sozluk_kapi'yi içe aktarmaz

    conn = cache._connect()
    try:
        return conn.execute("SELECT COUNT(*) FROM chapters WHERE book_slug = ? AND source_text IS NOT NULL",
                            (book_slug,)).fetchone()[0]
    finally:
        conn.close()


def _yenile(anahtar: tuple[str, str], book_slug: str, sayi: int) -> dict[str, list[int]]:
    from . import cache

    _t, _k, korpus = cache.kaynak_kapsamasi(book_slug)
    sayac = _sayac_kur(korpus)
    with _SAYAC_KILIDI:
        _SAYAC[anahtar] = (time.time(), sayi, sayac)
        _KURULUYOR.discard(anahtar)
    return sayac


def kitap_sayaci(book_slug: str, bekle: bool = True) -> dict[str, list[int]] | None:
    """Kitabın sözcük sayacı; `bekle=False` iken hazır değilse None (arka planda kurulur)."""
    anahtar = (str(db.db_path()), book_slug)
    sayi = _kaynakli_bolum_sayisi(book_slug)
    with _SAYAC_KILIDI:
        kayit = _SAYAC.get(anahtar)
        taze = kayit and (kayit[1] == sayi or time.time() - kayit[0] < TAZELIK_SN)
        if taze:
            return kayit[2]
        if not bekle:
            if anahtar not in _KURULUYOR:
                _KURULUYOR.add(anahtar)
                threading.Thread(target=_yenile, args=(anahtar, book_slug, sayi),
                                 name="sozcuk-sayaci", daemon=True).start()
            return kayit[2] if kayit else None
    return _yenile(anahtar, book_slug, sayi)


def genel_sozcukler(book_slug: str, kaynaklar, bekle: bool = True) -> dict[str, tuple[int, int]]:
    """{kaynak: (küçük, büyük)} — kitabın kendi metninde sıradan sözcük olan TEK sözcüklü kaynaklar.

    Yazma kilidinin DIŞINDA çağrılır. Ölçüt `genel_sozcuk_mu` ile aynıdır.
    """
    adaylar = [k for k in kaynaklar if k and " " not in k.strip()]
    if not adaylar:
        return {}
    sayac = kitap_sayaci(book_slug, bekle=bekle)
    if not sayac:
        return {}
    out = {}
    for k in adaylar:
        kucuk, buyuk = sayac.get(k.strip().casefold(), (0, 0))
        if kucuk >= 5 and kucuk >= buyuk:
            out[k] = (kucuk, buyuk)
    return out


# ---------- tüm sözlüğü denetle (geriye dönük) ----------
def sozlugu_denetle(
    satirlar: list[dict],
    yasaklar: dict[str, list[str]] | None = None,
    politikalar: dict[str, str] | None = None,
    korpus: str = "",
) -> dict[str, list[dict]]:
    """Her kaydı ÖTEKİ kayıtlara karşı kapıdan geçir + aile denetimi: {kaynak: nedenler}.

    Geriye dönük kipte (`geriye_donuk=True`) varyantlar erken dönüş yerine
    "birleştir" nedeni olarak raporlanır. Sayı uyumsuzluğu taşıyan tek sözcüklü
    kayıtlara kitabın kendi kaynağındaki sıklık eklenir: sıradan sözcük olduğu
    ancak böyle görülür (`seven` küçük harfle 247 kez).
    """
    out: dict[str, list[dict]] = defaultdict(list)
    sayac = _sayac_kur(korpus) if korpus else {}  # kayıt başına regex 1440 kayıtta dakikalar sürerdi
    for i, r in enumerate(satirlar):
        digerleri = satirlar[:i] + satirlar[i + 1:]
        kucuk, buyuk = (sayac.get(r["source"].strip().casefold(), (0, 0))
                        if " " not in r["source"].strip() else (0, 0))
        genel = (kucuk, buyuk) if kucuk >= 5 and kucuk >= buyuk else None
        sonuc = kapi_denetle(
            r["source"], r.get("target") or "", digerleri, yasaklar, politikalar,
            r.get("tur"), geriye_donuk=True, genel=genel,
        )
        for n in sonuc["nedenler"]:
            if n["tur"] == SAYI_UYUMSUZLUGU and genel:
                n = {**n, "aciklama": n["aciklama"]
                     + f" Kitapta küçük harfle {kucuk}, cümle içinde büyük harfle {buyuk} kez geçiyor."}
            out[r["source"]].append(n)
        if r.get("target") and parcali_ad(r["source"], r["target"], digerleri):
            out[r["source"]].append({"tur": PARCALI_AD, "aciklama":
                "Kayıtlı parçaların düz birleşimi (sayı/unvan + kayıtlı terim). Parçalar zaten "
                "sözlükte; ayrı kayda gerek yoksa sil.", "ilgili": []})
    for kaynak, n in kalip_tutarsizliklari(satirlar).items():
        out[kaynak].append(n)
    return dict(out)
