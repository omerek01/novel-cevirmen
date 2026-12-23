"""Bölüm çekme + çeviri + önbellek boru hattı.

Hem HTTP endpoint (server.get_chapter) hem arka plan toplu-çeviri işi (jobs)
aynı mantığı kullanır (DRY). FetchError/TranslateError yukarı sızar; çağıran
(endpoint HTTP koduna, iş ise hata mesajına) çevirir.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
import time

from . import anlam_nobeti, api_durum, bilgi_delta, budget, cache, ceviri_asamalari, glossary, library, sozluk_dogrulama, synthetic, varlik_grafigi
from . import profil_cikarim, terim_ornek
from . import fetch as _fetch_mod
from . import translate as _translate_mod
# `_chapter_no`: URL'den bölüm numarası. TEK tanım fetch.py'de — ikinci bir
# regex yazmak, iki yerin zamanla ayrışması demek olurdu.
from .fetch import _chapter_no as _url_bolum_no
from .fetch import fetch_chapter
from .translate import TranslateError, ayikla_karakter_adlari, translate_chapter

# ---- URL-başına tek-uçuş (single-flight) — prefetch'in ön koşulu ----
# Aynı URL için ikinci çağrı ilkinin sonucunu bekler; aynı bölüm asla iki kez
# Gemini'ye gitmez. Paylaşılan kısım YALNIZ fetch+translate+cache.save (E-2);
# glossary/upsert yan etkileri her çağıranın kendi bayrağıyla ayrıca koşar.


class _Flight:
    def __init__(self, background: bool) -> None:
        self.event = threading.Event()
        self.result: dict | None = None
        self.exc: BaseException | None = None
        # E-1: uçuş kapıda beklerken interaktif katılımcı gelirse boost edilir.
        self.ticket = _fetch_mod._FETCH_GATE.ticket("bulk" if background else "interactive")
        # Uçuşu açarkenki seçili model: okur başka model seçtiyse yeni istek katılmaz.
        self.model = _translate_mod.secili_zincir()[0]


_FLIGHTS: dict[str, _Flight] = {}
_FLIGHTS_LOCK = threading.Lock()


def _finalize_cached(cached: dict, url: str, advance_position: bool = True) -> dict:
    """Önbellekten gelen bölümü kanonik slug'a hizala, kütüphane/sözlüğü güncelle."""
    canon = library.resolve_slug(cached["book_slug"])
    if canon != cached["book_slug"]:
        cached["book_slug"] = canon
        merged = library.get_book(canon)
        if merged and merged.get("title"):
            cached["book_title"] = merged["title"]
    # Önbellekteki `detected_names` HAM olabilir (süzgeçten önce yazılmış eski satır):
    # aynı süzgeçten geçmeden merge_names'e verilirse eski bölümü her açışta sözlüğe
    # yeniden İngilizce kayıt çakar. Cache'te `detected_terms` yok → boş eşleme.
    # `source` (İngilizce kaynak metin) süzgecin 4. elemesini besler; eski satırlarda
    # NULL olabilir ve o durumda eleme KOŞMAZ — doğrulanamayan kayıt atılmaz.
    glossary.merge_names(
        cached["book_slug"],
        ayikla_karakter_adlari(
            cached.get("detected_names") or [],
            {},
            cached.get("translation") or "",
            cached.get("source") or "",
        ),
        "auto",
        cached.get("chapter_no"),
    )
    library.upsert_book(
        cached["book_slug"], cached["book_title"], url,
        cached["title"], cached["chapter_no"],
        update_position=advance_position,
    )
    # KISALMA kararı okuma ANINDA türetilir, DB'de saklanmaz. DB'de duran ölçüm
    # (`uzunluk_orani`), burada duran eşik (`translate.KISALMA_ORANI`). Eşik
    # kalibre edilirse ESKİ satırlar da kendiliğinden doğru değerlendirilir —
    # kaydedilmiş bir karar ise o gün sessizce yanlışa dönerdi.
    cached["kisalmis"] = _translate_mod.kisalmis_mi(cached.get("uzunluk_orani"))
    # Aynı ilke: bölümün damgası saklanır, "eski sözlükle çevrildi" kararı okurken bugünkü
    # sözlükle kıyaslanarak türetilir (Ö3). None = damgasız eski bölüm.
    cached["sozluk_degisen"] = glossary.damga_farki(
        cached["book_slug"], cached.get("sozluk_damgasi"))
    return cached


def get_or_translate(
    url: str,
    api_key: str | None,
    refresh: bool = False,
    want_source: bool = False,
    background: bool = False,
    advance_position: bool | None = None,
    refetch: bool = False,
) -> dict:
    """Bölümü önbellekten döndür ya da çek+çevir+önbelleğe yaz.

    refresh=True önbelleği yok sayar (model zinciri her yolda AYNI: kalite öncelikli
    `translate.DEFAULT_MODELS`). Önbellek isabetinde API anahtarı gerekmez.
    want_source ARTIK yeniden çeviri tetiklemez (kullanıcı kararı, 2026-12-14): hizalı kaynak
    yoksa önbellek olduğu gibi döner (`source` boş). Eskiden bölüm sessizce baştan çevrilip
    değiştiriliyordu; okur eski Türkçeyi okurken yeni çevirinin İngilizcesini görüyor, dakikalarca
    bekliyordu (2167). Yeniden çeviri okurun açık kararıdır ("Yeniden çevir").
    FetchError / TranslateError fırlatabilir.

    background=True toplu çeviri işinden gelen çağrıları işaretler: çekim düşük
    öncelikle yapılır (okuyucu isteği kapıda öne geçer).

    refetch=True bölümü SİTEDEN yeniden indirmeye zorlar. Varsayılan False:
    önbellekte hizalı İngilizce kaynak varsa "yeniden çevir" web'e HİÇ gitmez
    (bkz. `_onbellek_kaynagi`). refetch, kaynağın KENDİSİ bozuk geldiğinde
    ("Bölüm Boş" kartı) gerekir.

    advance_position: kitabın "kaldığın yer" konumu bu bölüme ilerlesin mi. None ise
    `not background` (eski davranış). Sonsuz okumada okuyucu, akışa ÖNDEN eklenen
    (henüz okunmamış) bölümleri `advance_position=False` ile çeker — konumu yalnız
    AKTİF (okunan) bölümün position POST'u belirler; aksi halde önden-ekleme konumu
    okunmamış bölüme kaydırıp aktif-POST ile yarışır (gerçek bulgu: current_url 7'de
    takılırken cache'te bölüm 8 oluşuyordu).

    """
    adv = (not background) if advance_position is None else advance_position
    if not refresh:
        cached = cache.get_chapter(url)
        if cached is not None:
            # want_source yeniden çeviri tetiklemez (bkz. docstring).
            sonuc = _finalize_cached(cached, url, advance_position=adv)
            sonuc["kosullu_denetlenmeyen"] = kosullu_denetlenmeyen(
                sonuc["book_slug"], sonuc.get("source")
            )
            sonuc["yeni_kayitlar"] = bolumde_bulunan_kayitlar(
                sonuc["book_slug"], sonuc.get("chapter_no")
            )
            return sonuc

    if not _translate_mod.ceviri_anahtari_var_mi(api_key):
        raise TranslateError(_translate_mod.ANAHTAR_YOK_MESAJI)

    # Sözlüğe işleme ARTIK uçuşun içinde (`_do_fetch_translate_save`): eklenen
    # terimler künyenin parçası ve cache'e onunla birlikte yazılıyor. Burada tekrar
    # çağrılsaydı ikinci çağıran hep boş liste görürdü (ilk çağıran zaten eklemiş olur).
    payload = _fetch_translate_save(url, api_key, background, refetch)

    # E-2: yan etkiler çağıranın KENDİ bayrağıyla — prefetch uçuşuna katılan
    # okuyucunun "kaldığın yer"i ilerler, salt-prefetch ilerletmez.
    library.upsert_book(
        payload["book_slug"], payload["book_title"], url,
        payload["title"], payload["chapter_no"],
        update_position=adv,
    )
    payload["kosullu_denetlenmeyen"] = kosullu_denetlenmeyen(
        payload["book_slug"], payload.get("source")
    )
    payload["yeni_kayitlar"] = bolumde_bulunan_kayitlar(
        payload["book_slug"], payload.get("chapter_no")
    )
    return payload


def bolumde_bulunan_kayitlar(book_slug: str | None, chapter_no) -> list[dict]:
    """Bu bölümde İLK KEZ bulunan otomatik sözlük kayıtları, güncel durumlarıyla.

    Önce-bekleme kuralından beri otomatik kayıt çeviri anında "eklendi" sayılmaz
    (`added_terms` boş kalır); arka plandaki doğrulamadan geçip kurala dönen ad
    hiçbir yerde görünmüyordu (shadow-slave 965, Carin). Durum saklanmaz, okuma
    anında sözlükten hesaplanır: doğrulama bitince künye kendiliğinden güncellenir.
    Elle yazılan kayıt ve başka bölümde bulunan kayıt girmez.
    """
    if not book_slug or type(chapter_no) is not int:
        return []
    return [
        {"kaynak": r["source"], "karsilik": r["target"], "tur": r.get("tur"),
         "durum": _yeni_kayit_durumu(r)}
        for r in glossary.get_glossary_rows(book_slug)
        if r.get("origin") == "auto" and r.get("first_chapter") == chapter_no
    ]


def _yeni_kayit_durumu(r: dict) -> str:
    # "dogrulaniyor": doğrulama henüz koşmadı; geçerse kendiliğinden kural olur, kullanıcıdan
    # karar beklenmez. Tek "bekliyor" etiketi künyede "incele" dedirtiyordu (2026-11-24, Sagramore).
    if r.get("durum") == glossary.TUTULDU and not r.get("dogrulama"):
        return "dogrulaniyor"
    if r.get("inceleme") == "bekliyor" or r.get("durum") == glossary.TUTULDU:
        return "bekliyor"
    return "kural"


def kosullu_denetlenmeyen(book_slug: str | None, kaynak: str | None) -> list[str]:
    """Bu bölümde geçen KOŞULLU sözlük kayıtları (otomatik denetim dışı kalanlar).

    Koşullu kayıt uyum denetiminden ve otomatik onarımdan BİLİNÇLİ olarak çıkarılır
    (`translate._denetlenebilir_terimler`): koşulun sağlanıp sağlanmadığı
    deterministik olarak ölçülemez. Okuyucu künyesi bu yüzden "sözlüğe uyuldu"
    DİYEMEZ; "bağlam nedeniyle otomatik denetlenmedi" der. Bilgi okuma anında
    hesaplanır, saklanmaz: künyeye yeni bir sütun eklemek dört üretim noktasına
    yayılırdı, oysa bu bir ölçüm değil bugünkü sözlüğün bir özelliği.
    """
    if not book_slug or not (kaynak or "").strip():
        return []
    kosullar = glossary.ceviri_kosullari(book_slug)
    if not kosullar:
        return []
    sozluk = glossary.ceviri_sozlugu(book_slug)
    tekili = _translate_mod._tekili_kayitli_cogullar(sozluk)
    return sorted(
        s for s, k in kosullar.items()
        # Yalnız YASAK taşıyan kayıt koşullu değildir, denetlenir (`_gercek_kosul`).
        if _translate_mod._gercek_kosul(k)
        and _translate_mod._terim_metinde(s, sozluk.get(s, s), kaynak, tekili)
    )



def _anlam_tanimlari(book_slug: str) -> list[dict] | None:
    """Çeviri SONRASI çift anlamlı ad denetiminin tanımları (Faz 1H). Grafik/sözlük
    okuma hatası ÇEVİRİYİ düşürmez: denetim atlanır (künyede NULL = denetlenmedi)."""
    try:
        return varlik_grafigi.ceviri_anlamlari(book_slug) or None
    except sqlite3.Error:
        return None


def _yan_is(varsayilan, fn, *args, **kwargs):
    """Çeviri kaydından ÖNCE koşan künye işi (sözlük, uyum, süre) best-effort'tur.

    Bunlardan biri patlarsa (kilitli DB, beklenmedik veri) parası ödenmiş çeviri
    kaydedilmeden düşüyordu ve her yeniden deneme çeviriyi baştan ödüyordu.
    Hata günlüğe yazılır, künye alanı boş kalır, çeviri kaydedilir."""
    try:
        return fn(*args, **kwargs)
    except Exception:
        logging.getLogger(__name__).exception(
            "%s başarısız; çeviri yine kaydediliyor", getattr(fn, "__name__", fn))
        return varsayilan


def _sozluge_isle(
    slug: str, veri: dict, chapter_no: int | None = None, kaynak_metin: str | None = None
) -> dict[str, str]:
    """Bölümden algılanan özel adları kitabın sözlüğüne işle.

    Sözlüğe giren şey TÜM özel adlardır, iki davranışla:
      * karakter (`detected_names`) → İngilizce KALIR (`X -> X`); İngilizce kalan
        TEK sınıf budur
      * karakter dışı her özel ad (`detected_terms`: yer, lonca, EŞYA, BECERİ,
        unvan, ırk, adlandırılmış canavar, sistem terimi…) → modelin çeviride
        kullandığı TÜRKÇE karşılıkla sabitlenir

    Amaç tutarlılık: bu adlar sözlükte olmadığı sürece model her bölümde yeniden
    karar veriyordu ve aynı şehir bölümden bölüme başka türlü çıkabiliyordu
    (gerçek bulgu: "Lightshadow City" için uydurma "Işıkölge"). Kullanıcının elle
    yazdığı kayıt her hâlükârda üstündür (`INSERT OR IGNORE`).

    `chapter_no` köken sütununa (`glossary.first_chapter`) yazılır: yanlış bir
    otomatik karşılık görüldüğünde hangi bölümden geldiği izlenebilsin.

    Döner: FİİLEN eklenen terimler (kaynak -> karşılık) — bölüm künyesine yazılır,
    okuyucu rozetinde gösterilir. Otomatik ekleme hatalı bir karşılığı kalıcı
    kılabildiği için görünür olması şart (gerçek bulgu: kaynak sitenin yazım hatası
    "Ore Empire" sözlüğe "Maden İmparatorluğu" diye girmişti; doğrusu "Ork İmparatorluğu").
    """
    # SIRA LOAD-BEARING: önce Türkçe karşılıklar, sonra İngilizce-koru adları. İki
    # kutu aynı adı taşıyabiliyor (model sızdırıyor) ve `merge_*` INSERT OR IGNORE
    # olduğundan İLK yazan kazanır — names önce koşarken "Blackwater Guild -> Blackwater
    # Guild" kaydı, aynı yanıttaki "Blackwater Guild -> Karasu Loncası"nı bastırıyordu.
    # KÖKEN CÜMLESİ: kaydın çıktığı cümle, TÜRKÇE çeviriden aranır — kullanıcı
    # sözlüğü Türkçe okurken denetliyor ve karşılığın cümle içinde nasıl durduğunu
    # görmek istiyor. Karakter adları İngilizce kaldığı için onlar da bu metinde
    # aynen geçer. Arama `_term_regex` ölçütüyle yapılır (yazım varyantına
    # toleranslı), yani sözlüğün her yerinde kullanılan AYNI kural.
    metin = veri.get("translation") or ""
    terimler = veri.get("detected_terms") or {}
    adlar = veri.get("detected_names") or []
    cumleler: dict[str, str] = {}
    for kaynak, karsilik in terimler.items():
        c = _translate_mod.cumle_bul(metin, karsilik or kaynak)
        if not c:
            # Karşılık metinde başka ekle ya da başka biçimde geçebilir: kök toleranslı arama, o da
            # olmazsa terimin İngilizce paragrafının hizalı Türkçesi. Alıntı boş kalmaz, hep Türkçe
            # ve bu bölümden (kullanıcı kararı, 2026-12-14).
            bulunan = glossary.ornek_cumlesi(metin, veri.get("source"), kaynak, karsilik or kaynak)
            c = bulunan[0] if bulunan else None
        if c:
            cumleler[kaynak] = c
    for ad in adlar:
        c = _translate_mod.cumle_bul(metin, ad)
        if c:
            cumleler.setdefault(ad, c)

    # KAYIT PARAGRAFTAN ÇIKAR (kullanıcı kararı, 2026-12-14): bölümün İngilizce metninde hiç geçmeyen
    # aday sözlüğe yazılmaz. Model adı bağlamdan (önceki bölümün özeti, sözlük) da sızdırabiliyor;
    # gerçek bulgu: "Tessai" 142. bölüme yazılmıştı, ad yalnız 141 ve 143'te geçiyor.
    kaynak_en = veri.get("source") or ""
    if kaynak_en.strip():
        disari = [k for k in [*terimler, *adlar] if k not in cumleler and not glossary.kaynakta_gecer(kaynak_en, k)]
        if disari:
            logging.getLogger(__name__).info("bölümde geçmeyen sözlük adayları atlandı (%s): %s", chapter_no, disari)
            veri = {**veri,
                    "detected_terms": {k: v for k, v in terimler.items() if k not in disari},
                    "detected_names": [a for a in adlar if a not in disari]}

    eklenen: dict[str, str] = {}
    eklenen.update(
        glossary.merge_terms(
            slug, veri.get("detected_terms"), "auto", chapter_no, cumleler
        )
    )
    eklenen.update(
        glossary.merge_names(
            slug, veri.get("detected_names"), "auto", chapter_no, cumleler
        )
    )
    # Yeni adaylar (kapıdan geçen ya da tutulan) arka planda MODEL doğrulamasına
    # girer (`sozluk_dogrulama`): kapı biçimi yakalar, anlamı yakalayamaz. İş
    # biriktirerek koşar (toplu çeviride bölüm başına istek atmaz), ücretsiz
    # zinciri kullanır ve çeviriyi beklemez.
    if terimler or adlar:
        sozluk_dogrulama.arka_planda_dogrula(slug)
    # VARLIK GRAFİĞİ: bölümün rün mesajlarından deterministik bağlar (API'siz,
    # milisaniyeler). Yeni eklenen sözlük kaydı aynı bölümde düğüm olabilsin diye
    # sözlük işlendikten SONRA koşar. Grafik bir yan üründür: hatası çeviriyi
    # düşürmemeli.
    if kaynak_metin:
        try:
            varlik_grafigi.bolumden_sistem_baglari(slug, chapter_no, kaynak_metin)
        except sqlite3.Error:
            pass
        # KİTAP PROFİLİ (Faz 3, soğuk başlangıç): yeni kitabın ilk bölümleri önbelleğe girince
        # bir kez arka planda profil ADAYLARI çıkarılır. Onaysız aday hiçbir şeyi değiştirmez.
        try:
            profil_cikarim.gerekirse_baslat(slug)
        except sqlite3.Error:
            pass
        # ANLAM NÖBETİ: kayıtlı sözcüğün sonradan çıkan yeni anlamı. Bölüm henüz önbellekte değil,
        # metin elden gider; iş arka planda koşar, hatası çeviriyi düşürmez.
        if chapter_no is not None:
            try:
                anlam_nobeti.bolum_geldi(slug, chapter_no, kaynak_metin)
            except Exception:  # noqa: BLE001
                logging.getLogger(__name__).exception("anlam nöbeti kuyruğa alınamadı")
    return eklenen


def _uyum_denetimi(veri: dict) -> dict[str, str]:
    """Çeviri, prompt'ta KURAL olarak verilen sözlüğe fiilen uydu mu?

    Ölçülen sebep (2026-08-30, Shadow Slave'in önbellekteki 110 bölümü): zincirin
    halkaları sözlük kuralına eşit uymuyor — 3.6-flash 60 bölümde 5 ihlal,
    flash-lite 4 bölümde 36. Zincir yalnız ERİŞİLEBİLİRLİĞE bakarak iniyor
    (kota dolunca bir alt halka) ve kaliteyi hiçbir yerde ölçmüyordu; lite'ın
    çevirisi sessizce kalıcı önbelleğe yazılıp bir daha kontrol edilmiyordu.

    Denetim `_sozluge_isle`'den SONRA çağrılsa da ölçüt bilerek `book_glossary`,
    yani bölüm çevrilirken prompt'ta DURAN sözlüktür — bu bölümde yeni algılanan
    terimlerin karşılığını model kendi seçti, ona uymadı diye suçlamak dairesel
    olurdu. Model yalnız kendisine KURAL olarak verilen karşılıktan sorumludur.

    Ölçüm BURADA YAPILMAZ, `translate_chapter`'dan alınır. İkinci bir kopya
    yazmak bu projede defalarca ayrışma üretti (künye alanları, motor adı) ve
    burada somut bir arızası var: pipeline `kosullar`ı görmüyor, yani KOŞULLU
    bir kayıt (`Saint -> Aziz [KOŞUL: rütbe anlamında]`) burada sahte ihlal
    sayılır — üstelik çeviri yolu onu onarımdan geçirip temiz ilan etmişken.

    Bayrak artık çeviri yolunda OTOMATİK onarımdan (tek tur, yalnız bozuk
    paragraflar) SONRA ölçülür; buraya ulaşan değer "onarıma rağmen kalan"dır.
    """
    return veri.get("glossary_leaks") or {}


def _fetch_translate_save(
    url: str, api_key: str, background: bool, refetch: bool = False
) -> dict:
    """Tek-uçuş korumalı paylaşılan iş: çek + çevir + önbelleğe yaz.

    `refetch` uçuşa KATILANLARA değil, uçuşu AÇANA göre uygulanır — `background`
    ile aynı kural. İki çağıran aynı URL için farklı bayrakla gelirse ilkinin
    davranışı geçerlidir; ikinci bir uçuş açmak aynı bölümü iki kez çevirirdi.
    """
    secim = None if background else _translate_mod.secili_zincir()[0]
    with _FLIGHTS_LOCK:
        flight = _FLIGHTS.get(url)
        joined = flight is not None
        if joined and secim and flight.model != secim:
            # Okur modeli değiştirdi (2026-12-11): eski seçimle süren çeviri iptal edilir,
            # sonucu kaydedilmez; bu istek yeni seçimle kendi uçuşunu açar.
            api_durum.iptal_et(url)
            joined = False
        if not joined:
            flight = _Flight(background)
            _FLIGHTS[url] = flight
    if joined:
        if not background:
            flight.ticket.boost()  # E-1: okuyucu katıldı → kapı önceliği yükselir
        flight.event.wait()
        if flight.exc is not None:
            raise flight.exc
        return dict(flight.result)
    try:
        # URL bağlama burada girer: çeviriyi FİİLEN yapan uçuşu açandır, katılanlar
        # istek atmaz. Amaç (okuma/prefetch/toplu) giriş noktasından gelir.
        with api_durum.baglam(url=url):
            # Canlı kayıt hemen açılır: indirme sürerken de iptal edilebilsin.
            api_durum.canli_guncelle(asama="hazirlik")
            flight.result = _do_fetch_translate_save(
                url, api_key, background, flight.ticket, refetch
            )
        return dict(flight.result)
    except BaseException as exc:
        # E-14: uçuş ölürse girdi silinir + hata bekleyenlere yayılır; sonraki
        # çağrı yeniden dener (aksi halde URL restart'a kadar kilitli kalırdı).
        flight.exc = exc
        raise
    finally:
        with _FLIGHTS_LOCK:
            if _FLIGHTS.get(url) is flight:  # iptalle yerine yenisi açılmış olabilir
                del _FLIGHTS[url]
        flight.event.set()


# url -> önden çevirinin yeniden başlayabileceği an (monotonic). Telefon bölüm hazır olana dek yoklar:
# dolu limite vurmasın, iptal edilen bölümü yeniden başlatmasın.
_ISITMA_BEKLEME: dict[str, float] = {}
# Silinen kitapların bölümleri. Uyuyan telefon saatler sonra yoklamayı sürdürebilir; kitap yeniden
# eklenmedikçe önden çevrilmez, yoksa o bölümle rafa geri gelirdi.
SILINEN_ADRESLER: set[str] = set()


def isitma_beklet(url: str, saniye: float) -> None:
    with _FLIGHTS_LOCK:
        _ISITMA_BEKLEME[url] = max(_ISITMA_BEKLEME.get(url, 0), time.monotonic() + saniye)


def isitma_bekliyor(url: str) -> bool:
    return (time.monotonic() < _ISITMA_BEKLEME.get(url, 0)
            or (url in SILINEN_ADRESLER and not cache.siradaki_mi(url)))


def ucusu_birak(url: str) -> None:
    """İptal edilen bölümün uçuşunu bırak: sonraki istek beklemeden yenisini açar."""
    with _FLIGHTS_LOCK:
        _FLIGHTS.pop(url, None)


def _roman_baglami(slug, url, prev_url, no):
    import os

    from . import ceviri_asamalari
    analiz = ceviri_asamalari.acik("analiz")
    bellek = os.getenv("CEVIRI_BELLEK", "0") == "1"
    ozet = ceviri_asamalari.acik("ozet")  # özet zinciri: önceki bölümün kaydı
    if not analiz and not bellek and not ozet and not ceviri_asamalari.acik("kalite"):
        return {}
    ek = {"book_slug": slug, "bolum_url": url,
          "onceki_bolum": cache.onceki_kaynak(slug, prev_url, no) if analiz or bellek or ozet else None}
    if bellek:
        ek["bellek_havuzu"] = cache.bellek_havuzu(slug, no)
    return ek


def _onceki_ceviri_baglami(slug, prev_url, no):
    from . import ceviri_asamalari
    if not ceviri_asamalari.acik("analiz"):
        return cache.prev_translation(slug, prev_url, no)
    onceki = cache.onceki_kaynak(slug, prev_url, no)
    return onceki["translation"] if onceki else ""


def _onbellek_kaynagi(url: str) -> dict | None:
    """Önbellekte hizalı İngilizce kaynak varsa ondan çevrilebilir bir bölüm kur.

    "Yeniden çevir" (`refresh=True`) eskiden önbelleği atlayınca doğrudan siteye
    iniyordu: Playwright + Cloudflare, deneme başına 60 sn zaman aşımı, üstüne
    kendi geri-çekilmeli tekrarı ve tek kalıcı profil yüzünden serileşme. Oysa
    kullanıcı "yeniden çevir" derken genellikle SÖZLÜĞÜ
    değiştirmiş oluyor — İNGİLİZCE KAYNAK aynı. Aynı metni yeniden indirmek
    tamamen boşa harcanan süreydi (ölçülen vaka: Shadow Slave 1. bölüm 1-2 dakika).

    Kod bu deseni zaten biliyordu: içe aktarılmış bölümler `raw_source` üzerinden
    web'e hiç gitmiyor. Bu, aynı yönlendirmenin web-yerli bölümler için karşılığı.

    None döner (→ siteye inilir) şu durumlarda: bölüm önbellekte yok; hizalama
    tutmadığı için `source` NULL; kullanıcı `refetch` ile indirmeyi zorlamış.

    NOT: bu yol `next_url`/`prev_url`'ü önbellekten TAŞIR, tazelemez. Zaten
    tazeleme işi ayrı: `refresh_metadata` (check-updates) onu yapıyor.
    """
    satir = cache.get_chapter(url)
    if satir is None or not (satir.get("source") or "").strip():
        return None
    return {
        "book_slug": satir["book_slug"],
        "book_title": satir["book_title"],
        "title": satir["title"],
        "chapter_no": satir["chapter_no"],
        "text": satir["source"],
        "next_url": satir["next_url"],
        "prev_url": satir["prev_url"],
    }


def _terim_ornekleri(book_slug: str, chapter_no, kaynak: str | None, glossary, kosullar) -> list[dict] | None:
    """`CEVIRI_TERIM_ORNEK=1` ise sorunlu terimler için önceki bölümlerden kullanım örneği (Faz 4).
    Varsayılan kapalı: kapalıyken istem bayt bayt aynıdır. Hata çeviriyi düşürmez."""
    try:
        return terim_ornek.hazirla(book_slug, chapter_no, kaynak or "", glossary, kosullar)
    except Exception:  # noqa: BLE001
        return None


def _do_fetch_translate_save(
    url: str, api_key: str, background: bool, ticket, refetch: bool = False
) -> dict:
    staged = cache.get_staged(url)
    # GÖRSEL İÇERİK (PDF çevrilmiş sayfa / EPUB yerinde-çevrili HTML): raw_source
    # metin yolundan ÖNCE — bu bölümler paragraf-çeviri değil, sayfa render / HTML üretir.
    if staged is not None and staged.get("content_type") == "html":
        return _render_import_page(url, staged, api_key)
    # KÜNYE SÜRESİ: bölüm altında "nereye ne kadar süre gitti" dökümü için.
    baslangic = time.time()
    indirme_sn = bekleme_sn = 0.0
    if staged is not None and staged.get("raw_source"):
        # İçe aktarılmış ham kaynak var → web'e GİTME, raw_source'tan çevir.
        # Şemadan bağımsız (raw_source-öncelikli routing): hem saf `paste://`
        # zinciri hem de bir web (http) URL'sine elle yapıştırılan "takılan bölüm"
        # (site engelli/çevrimdışıyken doldurulan) buradan okunur. Kitap web-yerli
        # kalır; refresh de raw_source'tan yeniden çevirir, fetch'e inmez.
        chapter = {
            "book_slug": staged["book_slug"],
            "book_title": staged["book_title"],
            "title": staged["title"],
            "chapter_no": staged["chapter_no"],
            "text": staged["raw_source"],
            "next_url": staged["next_url"],
            "prev_url": staged["prev_url"],
        }
    elif synthetic.is_synthetic_url(url):
        # E-7/E-11: sentetik URL ama satır/kaynak yok → web'den çekilemez;
        # fetch'e/kapıya İNMEDEN 404.
        raise synthetic.ImportedChapterMissing(
            "İçe aktarılan bölümün kaynağı bulunamadı; yeniden içe aktarın."
        )
    elif not refetch and (onbellek := _onbellek_kaynagi(url)) is not None:
        # "Yeniden çevir": İngilizce kaynak zaten önbellekte → siteye HİÇ inme.
        # Kendini seçen bir daldır: bölüm önbellekte yoksa ya da kaynağı yoksa
        # `_onbellek_kaynagi` None döner ve akış aşağıdaki fetch'e düşer.
        chapter = onbellek
    else:
        # FetchError sızabilir. Toplu iş düşük öncelikli: okuyucu kapıda öne geçer.
        chapter = fetch_chapter(
            url, priority="bulk" if background else "interactive", ticket=ticket
        )
        indirme_sn = time.time() - baslangic

    # Birleştirilmiş kitap: slug'ı kanonikleştir, böylece bölüm/sözlük tek kitapta toplanır.
    book_slug = library.resolve_slug(chapter["book_slug"])
    # Kapak bu çekimden BEDAVAYA gelir (bölüm sayfasının og:image'ı) ve yalnız
    # boşsa yazılır. `.get`: önbellek kaynağından gelen `chapter` bu alanı
    # taşımaz — kapak yokluğu akışı bozmamalı, kapak süslemedir.
    library.set_cover(book_slug, chapter.get("cover"))
    book_title = chapter["book_title"]
    if book_slug != chapter["book_slug"]:
        merged = library.get_book(book_slug)
        if merged and merged.get("title"):
            book_title = merged["title"]

    # ÖNCE BEKLEME: önceki bölümlerde bulunup bekleyen terimler bu bölümün sözlüğü OKUNMADAN
    # seçili modelle doğrulanır; onaylanan bu bölümün prompt'una girer.
    sozluk_dogrulama.bekleyenleri_dogrula(book_slug, api_key)
    book_glossary = glossary.ceviri_sozlugu(book_slug)
    # KOŞULLU karşılıklar: aynı İngilizce sözcüğün bağlama göre farklı çevrildiği
    # kayıtlar. Ayrı çekilir çünkü `get_glossary` sade eşlemeyi döndürmeye devam
    # ediyor — sözleşmesini değiştirmek `translate_chapter`'a kadar sızardı.
    book_kosullar = glossary.ceviri_kosullari(book_slug)
    # Çeviriden ÖNCE okunur: bu bölümün prompt'una giren sözlüğün sürümü. Çeviriden
    # sonra eklenen otomatik terimler bu prompt'ta YOKTU.
    sozluk_surumu = glossary.kitap_surumu(book_slug)
    # Bölüm damgası: prompt'a giren ve bu bölümde geçen kayıtlar (Ö3). Aynı an okunur.
    sozluk_damgasi = glossary.sozluk_damgasi(book_glossary, chapter.get("text") or "")
    book = library.get_book(book_slug)
    # Bölüm sınırında bağlam sıfırlanmasın: önceki bölümün son Türkçe satırları
    # ilk parçaya bağlam olur (sahne ortasında biten bölümün devamı için).
    prev_context = _onceki_ceviri_baglami(
        book_slug, chapter.get("prev_url"), chapter.get("chapter_no")
    )
    # Model zinciri TEK ve kalite öncelikli (`translate.DEFAULT_MODELS`): okuma,
    # prefetch, toplu çeviri ve "yeniden çevir" aynı sırayı kullanır. Yola göre ayrı
    # zincir DENENDİ ve kaldırıldı (2026-08-17, kullanıcı kararı) — okumanın gövdesi
    # prefetch'ten geldiği için ucuz zincir pratikte çevirinin ÇOĞUNU belirliyordu.
    terim_ornekleri = _terim_ornekleri(book_slug, chapter.get("chapter_no"), chapter.get("text"),
                                       book_glossary, book_kosullar)
    if background:
        # Karar #13 / E-12: aynı anda en fazla 1 arka plan çevirisi — kapı yalnız
        # çekimi serileştiriyordu; çeviri aşaması da Gemini kotasını korur.
        sira_basi = time.time()
        with budget.BG_TRANSLATE_SEM:
            bekleme_sn = time.time() - sira_basi
            result = translate_chapter(
                chapter["text"], api_key=api_key, glossary=book_glossary,
                prev_context=prev_context, kosullar=book_kosullar,
                anlam_denetimi=_anlam_tanimlari(book_slug), bolum_no=chapter.get("chapter_no"),
                terim_ornekleri=terim_ornekleri,
                **_roman_baglami(book_slug, url, chapter.get("prev_url"), chapter.get("chapter_no")),
            )
    else:
        result = translate_chapter(
            chapter["text"], api_key=api_key, glossary=book_glossary,
            prev_context=prev_context, kosullar=book_kosullar,
            anlam_denetimi=_anlam_tanimlari(book_slug), bolum_no=chapter.get("chapter_no"),
            terim_ornekleri=terim_ornekleri,
            **_roman_baglami(book_slug, url, chapter.get("prev_url"), chapter.get("chapter_no")),
        )

    # Çeviri dakikalar sürer; bu arada kitap silinmiş ya da başka kitapla birleşmiş olabilir. Eski
    # adrese yazılan bölüm kitabı rafta yeniden oluştururdu.
    api_durum.iptal_kontrol()
    if (kanonik := library.resolve_slug(book_slug)) != book_slug:
        book_slug = kanonik
        book_title = (library.get_book(kanonik) or {}).get("title") or book_title

    # Sözlüğe işleme uçuşun İÇİNDE: eklenen terimler künyenin parçası ve bölümle
    # birlikte cache'e yazılıyor, böylece bölüm ikinci açılışta (önbellek isabeti)
    # künyesini kaybetmiyor.
    eklenen = _yan_is({}, _sozluge_isle, book_slug, result, chapter.get("chapter_no"),
                      chapter.get("text"))
    ihlaller = _yan_is({}, _uyum_denetimi, result)
    sure = _yan_is(
        None, ceviri_asamalari.sure_dokumu,
        api_durum.mevcut_baglam().get("islem"), url, baslangic, time.time(),
        indirme_sn, bekleme_sn,
    )

    payload = {
        "title": chapter["title"],
        "translation": result["translation"],
        "source": result.get("source"),
        "detected_names": result["detected_names"],
        "chunk_count": result["chunk_count"],
        "next_url": chapter["next_url"],
        "prev_url": chapter.get("prev_url"),
        "book_slug": book_slug,
        "book_title": book_title,
        "chapter_no": chapter["chapter_no"],
        # KÜNYE: hangi motor çevirdi (düşüş olduysa fiilen kullanılan) + bu bölümde
        # sözlüğe eklenenler. Okuyucu bölüm sonundaki rozette gösterir.
        "engine": result.get("engine"),
        # Zincirin FİİLEN çeviren halkası (3.6 mı flash-lite mı). `engine` yalnız
        # "gemini" der; kalite sorularının cevabı bu alanda.
        "model": result.get("model"),
        "added_terms": eklenen,
        # Modelin bu bölümde önerdiği BÜTÜN terimler (kapıdan önce); çıkarılma oranı
        # için saklanır. İki metin yolunda da AYNI alan (künye kuralı).
        "onerilen_terimler": result.get("detected_terms"),
        # Sözlük uyum bayrağı: karşılığı KAYITLI olduğu hâlde İngilizce kalan terimler.
        "glossary_leaks": ihlaller,
        # İngilizce kalıntı bayrağı: onarım turundan SONRA hâlâ çevrilmemiş
        # paragraflar. Boş = temiz.
        "ingilizce_kalinti": result.get("ingilizce_kalinti") or {},
        # Alfabe bayrağı: onarım turundan SONRA hâlâ yabancı yazı sisteminde
        # kalan sözcükler. Boş = temiz.
        "alfabe_kalintisi": result.get("alfabe_kalintisi") or {},
        # Karşılık sapması: terim kayıttan FARKLI Türkçeyle çevrilmiş. None = ölçülmedi.
        "karsilik_sapmasi": result.get("karsilik_sapmasi"),
        "sayi_uyumsuzlugu": result.get("sayi_uyumsuzlugu"),
        "anlam_denetimi": result.get("anlam_denetimi"),
        "ceviri_kalitesi": result.get("ceviri_kalitesi"),
        # KISALMA ölçümü: Türkçe/İngilizce karakter oranı. Modelin çevirmek yerine
        # ÖZETLEDİĞİNİ gören TEK ölçüt (gerçek vaka: shadow-slave #787) ve
        # ötekilerden farklı olarak hizalamaya İHTİYAÇ DUYMAZ — özetleme
        # hizalamayı öldürdüğü için hizalama isteyen bir bayrak tam da gerektiği
        # anda susardı. None = ölçülemedi; `or {}` gibi bir varsayılan VERİLMEZ,
        # çünkü 0.0 ile "ölçülmedi" ayrı şeyler.
        "uzunluk_orani": result.get("uzunluk_orani"),
        # Karar eşikten TÜRETİLİR (bkz. `_finalize_cached`): okuyucuya eşiği
        # kopyalamak, model listesi/sözlük ölçütü gibi ikinci bir kural kümesi
        # doğururdu ve eşik değiştiği gün ikisi sessizce ayrışırdı.
        "kisalmis": _translate_mod.kisalmis_mi(result.get("uzunluk_orani")),
        # Bu çeviride kullanılan sözlüğün sürümü (künye).
        "sozluk_surumu": sozluk_surumu,
        "sozluk_damgasi": sozluk_damgasi,
        "sozluk_degisen": [],  # taze çeviri bugünkü sözlükle yapıldı
        # Kullanım örneği verilen terimler (CEVIRI_TERIM_ORNEK=1); künye/ölçüm için, saklanmaz.
        "terim_ornekleri": [o["source"] for o in terim_ornekleri or ()],
        "sure_dokumu": sure,
        "cached": False,
    }
    api_durum.iptal_kontrol()  # iptal edilen çevirinin sonucu kaydedilmez
    cache.save_chapter(url, payload)
    # BİLGİ GRAFİĞİ (Faz 2A, canlı mod): çeviri KAYDEDİLDİKTEN SONRA bölüm delta
    # kuyruğuna girer. Çıkarım okumayı ASLA beklemez ve hatası çeviriyi geri almaz.
    bilgi_delta.canli_kuyruga_ekle(book_slug, chapter.get("chapter_no"))
    return payload


def _render_import_page(url: str, staged: dict, api_key: str) -> dict:
    """Görsel içerik bölümü (content_type="html"): PDF sayfasını çevir+render / EPUB
    HTML'ini yerinde çevir. Sonuç HTML olarak cache'lenir (tekrar açılışta yeniden
    render/çeviri yok). Medya, sahnelenen (pdf-/epub-) slug altında saklanır."""
    from . import import_translate

    if not _translate_mod.ceviri_anahtari_var_mi(api_key):
        raise TranslateError(_translate_mod.ANAHTAR_YOK_MESAJI)
    media_slug = staged["book_slug"]  # source.pdf / resimler bu slug altında
    book_slug = library.resolve_slug(media_slug)
    book = library.get_book(book_slug)
    book_title = (book and book.get("title")) or staged["book_title"]
    if url.startswith("pdf://"):
        html, model = import_translate.translate_pdf_page(
            media_slug, staged["chapter_no"], api_key
        )
    elif url.startswith("epub://"):
        html, model = import_translate.translate_epub_html(
            staged["raw_source"], media_slug, api_key
        )
    elif url.startswith("manga://"):
        from . import manga_engine

        if manga_engine.available():
            # Yerel motor: TÜM bölümü tek çağrıda arka planda çevir (model bir kez →
            # ~8s/sayfa). Sayfa hazır değilse "çevriliyor" → okuyucu poll eder.
            from . import manga_batch

            st = manga_batch.ensure_started(media_slug, api_key)
            raise synthetic.MangaTranslating(st.get("done", 0), st.get("total", 0))
        html, model = import_translate.translate_manga_page(
            media_slug, staged["chapter_no"], api_key
        )
    else:
        raise TranslateError("Bilinmeyen görsel içerik türü.")
    payload = {
        "title": staged["title"],
        "translation": html,
        "source": None,
        "detected_names": [],
        "chunk_count": 1,
        "next_url": staged["next_url"],
        "prev_url": staged["prev_url"],
        "book_slug": book_slug,
        "book_title": book_title,
        "chapter_no": staged["chapter_no"],
        "content_type": "html",
        # KÜNYE: görsel içerik de Gemini ile çevrilir (PDF/EPUB metin blokları,
        # manga balonları) → rozet metin bölümlerindekiyle aynı bilgiyi verir.
        # Sayfada çevrilecek metin yoksa model None → o sayfaya künye yazılmaz
        # ("çevrildi" demek yanlış olurdu).
        "engine": _translate_mod.motor_adi(model),
        "model": model,
        "cached": False,
    }
    api_durum.iptal_kontrol()  # iptal edilen (kitabı silinen) sayfa kaydedilmez
    cache.save_chapter(url, payload)
    return payload


def fetch_into_book(
    url: str, target_slug: str, api_key: str | None, chapter_no: int | None = None
) -> dict:
    """Bir web URL'sini BELİRLİ kitaba 'sonraki bölüm' olarak çek+çevir+bağla.

    "Web'den devam" (B): paste ya da web kitabının kuyruğuna, verilen web adresinden
    çekilen bölümü ekler. Sayfanın GERÇEK next_url'ü KORUNUR → sonraki bölümler
    kendiliğinden siteden gelmeye devam eder (asıl amaç). book_slug hedefe ZORLANIR
    (host-türevli slug'a düşmez) — bölüm doğru kitapta toplanır, sentetik zincire de
    bağlanabilir. Konum İLERLETİLMEZ. FetchError / TranslateError sızabilir.
    """
    if not _translate_mod.ceviri_anahtari_var_mi(api_key):
        raise TranslateError(_translate_mod.ANAHTAR_YOK_MESAJI)
    baslangic = time.time()  # künye süresi (`_do_fetch_translate_save` ile AYNI)
    chapter = fetch_chapter(url, priority="interactive")
    indirme_sn = time.time() - baslangic
    # Bölünme fix: bu web serisinin host-türevli slug'ını (örn. renegade-immortal)
    # hedef kitaba alias'la → kullanıcı SONRAKI BÖLÜM ile normal okuyucudan devam
    # ettiğinde de bölümler AYRI kitap açmaz, resolve_slug hedefe çözer.
    host_slug = chapter.get("book_slug")
    if host_slug and host_slug != target_slug:
        library.set_alias(host_slug, target_slug)
    # ÖNCE BEKLEME: önceki bölümlerde bulunup bekleyen terimler bu bölümün sözlüğü OKUNMADAN
    # seçili modelle doğrulanır; onaylanan bu bölümün prompt'una girer.
    sozluk_dogrulama.bekleyenleri_dogrula(target_slug, api_key)
    book_glossary = glossary.ceviri_sozlugu(target_slug)
    # Koşullar `_fetch_translate_save` ile AYNI: sözlüğü okuyan her yol koşulları
    # da okumalı, yoksa "web'den devam" ile eklenen bölüm kuralın dışında kalır —
    # `model` künyesinde tam bu hata yaşandı.
    book_kosullar = glossary.ceviri_kosullari(target_slug)
    sozluk_surumu = glossary.kitap_surumu(target_slug)  # `_fetch_translate_save` ile AYNI künye
    sozluk_damgasi = glossary.sozluk_damgasi(book_glossary, chapter.get("text") or "")
    tail = cache.tail_chapter(target_slug)
    # NUMARA ÖNCELİĞİ (2026-09-02'de düzeltildi). Eskiden yalnız `tail+1` vardı ve
    # `fetch_chapter`'ın başlıktan/URL'den zaten çıkardığı numara yok sayılıyordu;
    # ARADAN bir bölüm eklendiğinde numara uydurulmuş oluyordu. Ölçülen gerçek vaka
    # (Shadow Slave): kuyruk 140'tayken eklenen `chapter-137` 141 numarasını, sonra
    # eklenen `chapter-141` 142'yi aldı — okuyucuda bölüm sırası ve adı kaydı.
    #
    # Ama "sayfanın numarası HER ZAMAN kazanır" da YANLIŞ olurdu: bu fonksiyonun
    # asıl işi PASTE-tabanlı bir kitabı web'e köprülemek ve orada web sayfasının
    # numarası BAŞKA bir numaralandırma evreninden gelir (paste kitabın 2. bölümü,
    # sitenin 1704. bölümü olabilir). Ölçüt bu yüzden kitabın KENDİ numaralandırması:
    # kuyruğun URL'sindeki numara kuyruğun `chapter_no`'suna eşitse kitap zaten
    # kaynağın numaralandırmasını izliyor demektir, sayfaya güvenilir. Paste
    # kitabında kuyruk `paste://…` olduğu için bu koşul tutmaz ve eski davranış
    # (tail+1) aynen korunur.
    sayfa_no = chapter.get("chapter_no")
    kuyruk_url_no = _url_bolum_no(tail["url"]) if tail else None
    kitap_kaynak_numarali = (
        tail is not None
        and kuyruk_url_no is not None
        and kuyruk_url_no == tail["chapter_no"]
    )
    if chapter_no is not None:
        no = chapter_no  # kullanıcı açıkça verdi: en üstün kaynak
    elif sayfa_no is not None and kitap_kaynak_numarali:
        no = sayfa_no  # kitap zaten kaynağın numaralandırmasını izliyor
    else:
        no = (tail["chapter_no"] or 0) + 1 if tail else 1  # köprüleme: sıraya ekle

    # ZİNCİR: yalnız gerçekten KUYRUĞA eklerken kuyruğa bağla. Köprülemede `prev`
    # kuyruk OLMALI (sayfanın kendi prev'i bu kitapta bulunmayan bir web adresidir).
    # ARAYA eklerken tersi geçerli: kuyruğun next'ini yeni bölüme çevirmek zinciri
    # koparır — 140'ın next'i 137'ye dönmüştü.
    kuyruga_ekleniyor = tail is None or no > (tail["chapter_no"] or 0)
    prev_url = (tail["url"] if tail else None) if kuyruga_ekleniyor else chapter.get("prev_url")
    book = library.get_book(target_slug)
    with api_durum.baglam(url=url):
        result = translate_chapter(
            chapter["text"], api_key=api_key, glossary=book_glossary,
            prev_context=_onceki_ceviri_baglami(target_slug, prev_url, no),
            kosullar=book_kosullar,
            anlam_denetimi=_anlam_tanimlari(target_slug), bolum_no=no,
            **_roman_baglami(target_slug, url, prev_url, no),
        )
        sure = _yan_is(
            None, ceviri_asamalari.sure_dokumu,
            api_durum.mevcut_baglam().get("islem"), url, baslangic, time.time(), indirme_sn)
    book_title = (book and book.get("title")) or chapter["book_title"]
    # Çeviri sürerken kitap silinmiş ya da birleşmiş olabilir (`_do_fetch_translate_save` ile aynı gerekçe).
    api_durum.iptal_kontrol()
    target_slug = library.resolve_slug(target_slug)
    if book and library.get_book(target_slug) is None:
        raise TranslateError("Kitap bu sırada silindi; bölüm kaydedilmedi.")
    # Künyeye girecek, kayıttan ÖNCE; hata çeviriyi düşürmez.
    eklenen = _yan_is({}, _sozluge_isle, target_slug, result, no, chapter["text"])
    payload = {
        "title": chapter["title"],
        "translation": result["translation"],
        "source": result.get("source"),
        "detected_names": result["detected_names"],
        "chunk_count": result["chunk_count"],
        "next_url": chapter["next_url"],  # sayfanın gerçek next'i → web'den devam eder
        "prev_url": prev_url,
        "book_slug": target_slug,
        "book_title": book_title,
        "chapter_no": no,
        "engine": result.get("engine"),
        # Zincirin FİİLEN çeviren halkası — `_fetch_translate_save` ile AYNI künye.
        # Eksikti: "web'den devam" ile eklenen bölüm modelini kaybediyordu (rozet
        # "GEMINI ile çevrildi" der, hangi halka olduğunu söylemezdi).
        "model": result.get("model"),
        "added_terms": eklenen,
        # Modelin bu bölümde önerdiği BÜTÜN terimler (kapıdan önce); çıkarılma oranı
        # için saklanır. İki metin yolunda da AYNI alan (künye kuralı).
        "onerilen_terimler": result.get("detected_terms"),
        # Uyum bayrağı da `_fetch_translate_save` ile AYNI: künyeyi üreten dört
        # noktadan biri eksik kalırsa o yoldan gelen bölüm sessizce denetimsiz olur
        # — `model` alanında tam bu hata yaşandı.
        "glossary_leaks": _yan_is({}, _uyum_denetimi, result),
        # Kalıntı bayrağı da `_fetch_translate_save` ile AYNI: bayrağı üreten
        # noktalardan biri eksik kalırsa o yoldan gelen bölüm sessizce
        # denetimsiz olur — `model` alanında tam bu hata yaşandı.
        "ingilizce_kalinti": result.get("ingilizce_kalinti") or {},
        # Alfabe bayrağı da `_fetch_translate_save` ile AYNI (künye kuralı).
        "alfabe_kalintisi": result.get("alfabe_kalintisi") or {},
        # Karşılık sapması da `_fetch_translate_save` ile AYNI (künye kuralı).
        "karsilik_sapmasi": result.get("karsilik_sapmasi"),
        "sayi_uyumsuzlugu": result.get("sayi_uyumsuzlugu"),
        "anlam_denetimi": result.get("anlam_denetimi"),
        "ceviri_kalitesi": result.get("ceviri_kalitesi"),
        # Kısalma ölçümü de `_fetch_translate_save` ile AYNI: bayrağı üreten
        # noktalardan biri eksik kalırsa o yoldan gelen bölüm sessizce
        # ölçümsüz olur — `model` alanında tam bu hata yaşandı.
        "uzunluk_orani": result.get("uzunluk_orani"),
        "kisalmis": _translate_mod.kisalmis_mi(result.get("uzunluk_orani")),
        "sozluk_surumu": sozluk_surumu,
        "sozluk_damgasi": sozluk_damgasi,
        "sozluk_degisen": [],  # taze çeviri bugünkü sözlükle yapıldı
        "sure_dokumu": sure,
        "cached": False,
    }
    cache.save_chapter(url, payload)
    bilgi_delta.canli_kuyruga_ekle(target_slug, no)  # Faz 2A canlı mod (bkz. yukarı)
    if prev_url and kuyruga_ekleniyor:
        # YALNIZ kuyruğa eklerken: aradan bir bölüm eklenirken kuyruğun next'ini
        # yeni bölüme çevirmek zinciri koparıyordu (140 -> 137 -> 141 gibi).
        cache.set_next(prev_url, url)
    library.upsert_book(
        target_slug, book_title, url, chapter["title"], no, update_position=False
    )
    # Kapağı yazan İKİNCİ nokta (bkz. tests/test_kapak.py tel tuzağı): "web'den
    # devam" ile eklenen kitap da kapaksız kalmamalı.
    library.set_cover(target_slug, chapter.get("cover"))
    return payload


def refresh_metadata(url: str) -> dict:
    """Yalnız gezinme bilgisini tazele (E-3) — check-updates bunu kullanır.

    Bölümü bulk öncelikle yeniden çeker ve cache satırının YALNIZ
    next_url/prev_url alanlarını günceller; translation/source'a DOKUNMAZ,
    Gemini'ye gitmez (refresh=True tam çeviri yakar + ¶-yamalarını ezerdi).
    Döner: {"next_url": ..., "prev_url": ...}.
    """
    if synthetic.is_synthetic_url(url):
        # Sentetik zincirde "kaynakta yeni bölüm var mı" diye bir şey yoktur.
        staged = cache.get_staged(url) or {}
        return {"next_url": staged.get("next_url"), "prev_url": staged.get("prev_url")}
    chapter = fetch_chapter(url, priority="bulk")
    nav = {"next_url": chapter.get("next_url"), "prev_url": chapter.get("prev_url")}
    cache.update_nav(url, nav["next_url"], nav["prev_url"])
    return nav


def terim_etkisi(book_slug: str, source: str) -> dict:
    """Bir sözlük terimini düzeltmek ÇEVRİLMİŞ hangi bölümleri etkiler?

    Sözlük ekranındaki ipucu "değişiklik yeni bölümlerde geçerli; eski bölüm için
    Yeniden çevir" diyordu ama HANGİ eski bölümler olduğunu söylemiyordu —
    kullanıcı elle aramak zorundaydı.

    Eşleştirme `translate._term_regex` ile (yazım varyantı + çekim eki toleranslı),
    kaynak metin üzerinde. Kaynak metni olmayan bölümler sayılamaz; `kapsama`
    alanı bunu açıkça söyler ki "0 bölüm" yanıltıcı okunmasın.
    """
    bolumler = cache.kaynak_bolumleri(book_slug)
    toplam, kapsanan, _metin = cache.kaynak_kapsamasi(book_slug)
    terim = (source or "").strip()
    if not terim:
        return {"count": 0, "chapters": [], "kapsama": [kapsanan, toplam]}
    desen = _translate_mod._term_regex(terim)
    guncel, eskiler = _karsilik_gecmisi(book_slug, terim)
    sayac = {"guncel": 0, "eski": 0, "ingilizce": 0, "farkli": 0}
    eslesen = []
    for b in bolumler:
        if not desen.search(b["source"]):
            continue
        # ÖRNEK: terimin geçtiği İngilizce cümle + HİZALI Türkçe paragraf. Kullanıcı
        # yeniden çevirmeden önce bugünkü çeviride terimin nasıl durduğunu görmeli.
        # Paragraf sayıları tutmuyorsa hangi Türkçe paragrafın karşılık olduğu
        # BİLİNMEZ; uydurmak yerine boş bırakılır.
        en_paras = b["source"].split("\n\n")
        tr_paras = (b.get("translation") or "").split("\n\n")
        idx = next((i for i, p in enumerate(en_paras) if desen.search(p)), None)
        ornek_tr = None
        if idx is not None and len(tr_paras) == len(en_paras):
            ornek_tr = tr_paras[idx].strip()[:ETKI_ORNEK_MAX] or None
        durum = _karsilik_durumu(terim, guncel, eskiler, desen, en_paras, tr_paras)
        if durum:
            sayac[durum] += 1
        eslesen.append({
            "karsilik_durumu": durum,
            "url": b["url"],
            "chapter_no": b["chapter_no"],
            "title": b["title"],
            "ornek_en": _translate_mod.cumle_bul(
                en_paras[idx] if idx is not None else b["source"], terim
            ),
            "ornek_tr": ornek_tr,
            "ceviri_zamani": b.get("ceviri_zamani"),
        })
    return {"count": len(eslesen), "chapters": eslesen, "kapsama": [kapsanan, toplam],
            "karsilik": guncel, "eski_karsiliklar": eskiler, "durum_sayilari": sayac}


def _cumle_kes(paragraf: str, aranan: str) -> str:
    """Paragraftan ``aranan``ı içeren cümle (önizlemede değişikliği göstermek için)."""
    i = paragraf.find(aranan)
    if i < 0:
        return paragraf[:ETKI_ORNEK_MAX]
    bas = max(paragraf.rfind(c, 0, i) for c in ".!?\n") + 1
    sonlar = [j for j in (paragraf.find(c, i + len(aranan)) for c in ".!?\n") if j >= 0]
    return paragraf[bas:(min(sonlar) + 1 if sonlar else len(paragraf))].strip()


def yerinde_guncelle(book_slug: str, source: str, urls: list[str] | None = None,
                     uygula: bool = False) -> dict:
    """Sözlük karşılığı değişince ESKİ karşılığı taşıyan bölümleri yeniden çevirmeden güncelle.

    Ö1 (2026-10-18): `sozluk_yerinde.yeniden_yaz` hizalı paragrafta eski karşılığın çekimli
    geçişini yeni karşılığa göre yeniden kurar; emin olmadığı geçişe DOKUNMAZ (belirsiz).
    Canlı kopyada (SS, 43 değişiklik) geçişlerin %60'ı değişti, hakem doğruluğu %95.
    ``uygula`` False ise yalnız sayar (önizleme). ``urls`` verilirse yalnız o bölümler.
    Eski metin arşive düşer; her bölüm tek tek geri alınabilir. Ücretsiz, API çağırmaz."""
    from . import sozluk_yerinde
    from .turkce_eslesme import tr_kucuk
    guncel, eskiler = _karsilik_gecmisi(book_slug, source)
    sonuc: dict = {"karsilik": guncel, "eski_karsiliklar": eskiler, "bolumler": [],
                   "degisen": 0, "belirsiz": 0}
    # Eski karşılık yenisinin parçasıysa ("Kule" -> "Ak Kule") güncellenmiş metindeki
    # parça yeniden değiştirilirdi ("Ak Ak Kule"); o eski karşılık atlanır.
    eskiler = [e for e in eskiler if guncel and tr_kucuk(e) not in tr_kucuk(guncel)]
    if not guncel or not eskiler:
        return sonuc
    secim = set(urls) if urls is not None else None
    desen = _translate_mod._term_regex(source)
    koru = _bilesik_koruma(book_slug, source, eskiler, guncel)
    bolumler = cache.kaynak_bolumleri(book_slug)
    # Söyleniş uyumu kitabın kendi çevirilerinden (Knight'ın / Reaper'a) öğrenilir.
    uyum = sozluk_yerinde.Uyum(b.get("translation") or "" for b in bolumler)
    for b in bolumler:
        tr = b.get("translation") or ""
        if (secim is not None and b["url"] not in secim) or not tr or not desen.search(b["source"]):
            continue
        tr_p, en_p = tr.split("\n\n"), b["source"].split("\n\n")
        yeni_p, degisen, belirsiz, ornek = tr_p, 0, 0, None
        for eski in eskiler:
            onceki = yeni_p
            yeni_p, oz = sozluk_yerinde.yeniden_yaz(onceki, en_p, desen, eski, guncel,
                                                    kaynak=source, uyum=uyum, koru=koru)
            degisen += oz.degisen
            # İngilizce paragrafta terim yoksa Türkçe sözcük bu terimin karşılığı değildir
            # ("Şeytan" = devil, daemon değil): doğru bırakılmıştır, belirsiz sayılmaz.
            belirsiz += sum(1 for n in oz.belirsiz if n != "kaynakta_yok")
            if ornek is None and oz.ornekler:
                es_y, ye_y = oz.ornekler[0]
                i = next(i for i, (a, c) in enumerate(zip(onceki, yeni_p)) if a != c)
                ornek = (_cumle_kes(onceki[i], es_y), _cumle_kes(yeni_p[i], ye_y))
        if not degisen and not belirsiz:
            continue
        satir = {"url": b["url"], "chapter_no": b["chapter_no"], "title": b["title"],
                 "degisen": degisen, "belirsiz": belirsiz,
                 "ornek_once": ornek[0] if ornek else None,
                 "ornek_sonra": ornek[1] if ornek else None}
        if uygula and degisen:
            yazim = cache.yerinde_yaz(b["url"], tr, "\n\n".join(yeni_p),
                                      damga_terim=None if belirsiz else (source, guncel))
            satir["yazildi"] = yazim is not None
            satir["ceviri_zamani"], satir["arsiv_id"] = yazim or (None, None)
        sonuc["degisen"] += degisen
        sonuc["belirsiz"] += belirsiz
        sonuc["bolumler"].append(satir)
    return sonuc


# Aynı anda tek otomatik güncelleme: art arda değiştirilen terimler aynı bölümlere
# yazdığı için sırayla koşar (her yazım kendi işleminde, okurken değişen bölüm ezilmez).
_YERINDE_KILIDI = threading.Lock()


def yerinde_otomatik(book_slug: str, source: str) -> threading.Thread:
    """Karşılık ELLE değişince eski bölümleri arka planda yerinde güncelle (kullanıcı
    kararı 2026-11-07: "Yerinde güncelle" ayrı bir adım olmasın). `yerinde_guncelle`in
    güvenli kuralları aynen geçerli: kaynakta terim olmayan ve emin olunmayan geçişe
    dokunulmaz, eski metin arşive düşer. Ücretsiz, model çağırmaz."""
    def calis():
        with _YERINDE_KILIDI:
            try:
                o = yerinde_guncelle(book_slug, source, None, uygula=True)
                logging.getLogger(__name__).info(
                    "yerinde otomatik %s / %s: %s yer değişti, %s belirsiz",
                    book_slug, source, o["degisen"], o["belirsiz"])
            except Exception:
                logging.getLogger(__name__).exception(
                    "yerinde otomatik başarısız: %s / %s", book_slug, source)

    is_ = threading.Thread(target=calis, name="sozluk-yerinde", daemon=True)
    is_.start()
    return is_


def _bilesik_koruma(book_slug: str, source: str, eskiler: list[str], guncel: str) -> list:
    """Eski karşılığı İÇEREN başka kayıtların karşılık desenleri (şimdiki ve eski).

    Canlı vaka (2026-11-07): `Dread` Dehşet -> Korku olunca İngilizcesinde "Dread Wolves"
    geçen paragrafta `Dehşet Kurtlarına` da değişiyordu; oysa `Dread Wolf -> Dehşet Kurdu`
    ayrı kayıt. Bu desenlerle çakışan geçiş o kaydındır, dokunulmaz."""
    from . import glossary as _sozluk
    from .turkce_eslesme import karsilik_deseni, tr_kucuk

    parcalar = [re.compile(rf"(?<!\w){re.escape(tr_kucuk(e))}(?!\w)") for e in eskiler]
    haric = {tr_kucuk(e) for e in eskiler} | {tr_kucuk(guncel)}
    anahtar = _sozluk.fold_term(source)
    hedefler: set[str] = set()
    for s, t in _sozluk.get_glossary(book_slug).items():
        if _sozluk.fold_term(s) == anahtar:
            continue
        adaylar = {t, *_karsilik_gecmisi(book_slug, s)[1]} if any(
            p.search(tr_kucuk(t or "")) for p in parcalar) else set()
        hedefler |= {a for a in adaylar
                     if a and tr_kucuk(a) not in haric and any(p.search(tr_kucuk(a)) for p in parcalar)}
    return [karsilik_deseni(h) for h in sorted(hedefler)]


def _karsilik_gecmisi(book_slug: str, source: str) -> tuple[str | None, list[str]]:
    """(bugünkü karşılık, sözlük geçmişindeki ESKİ karşılıklar — yeniden eskiye, tekrarsız).

    Faz A4 (kör nokta K6): karşılık değişince eski bölümler eski adla kalıyordu ve etki
    listesi bunu göremiyordu — yalnız terimin GEÇTİĞİ bölümleri sayıyordu. Geçmiş kimlikle
    okunur (`glossary.gecmis`), yeniden adlandırma zinciri kopmaz."""
    from . import glossary as _sozluk
    guncel = None
    for s, t in _sozluk.get_glossary(book_slug).items():
        if s == source or _sozluk.fold_term(s) == _sozluk.fold_term(source):
            guncel = t
            break
    eskiler: list[str] = []
    for kayit in _sozluk.gecmis(book_slug, source):
        for taraf in (kayit.get("onceki"), kayit.get("sonraki")):
            t = (taraf or {}).get("target")
            if t and t != guncel and t not in eskiler:
                eskiler.append(t)
    return guncel, eskiler


def _karsilik_durumu(source, guncel, eskiler, desen, en_paras, tr_paras) -> str | None:
    """Bölümün bugünkü çevirisi terimi nasıl taşıyor: guncel | eski | ingilizce | farkli.

    Hizalıysa yalnız terimin geçtiği paragraflara, değilse çevirinin tamamına bakılır.
    Öncelik: eski karşılık görünüyorsa "eski" (düzeltme gerçekten gerekiyor), sonra güncel.
    Karşılık bilinmiyorsa (kayıt silinmiş) None — tahmin yürütülmez."""
    from . import turkce_eslesme
    if not guncel:
        return None
    if len(tr_paras) == len(en_paras):
        metin = "\n\n".join(t for e, t in zip(en_paras, tr_paras) if desen.search(e))
    else:
        metin = "\n\n".join(tr_paras)
    korunan = _translate_mod._ingilizce_korunan(source, guncel)
    if any(turkce_eslesme.karsilik_gecer(e, metin) for e in eskiler):
        return "eski"
    if turkce_eslesme.karsilik_gecer(guncel, metin):
        return "guncel"
    if not korunan and desen.search(metin):
        return "ingilizce"
    return "farkli"


# Etki listesindeki Türkçe örnek paragrafın üst sınırı: liste satırı bir alıntı değil,
# "bugün nasıl çevrilmiş" sorusuna göz ucuyla bakmaktır.
ETKI_ORNEK_MAX = 300

