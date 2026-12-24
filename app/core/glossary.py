"""Kitap başına sözlük (glossary) — terim tutarlılığı için kalıcı eşleme.

Eşleme: kaynak (İngilizce terim) -> karşılık (nasıl yazılsın). Karakter isimleri
çeviri sırasında otomatik eklenir; kullanıcı kendi terimlerini ekleyip düzenler.
chapters.db ile aynı dosyada ayrı bir tabloda tutulur.
"""
from __future__ import annotations

import functools
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from . import db


def _connect() -> sqlite3.Connection:
    conn = db.connect()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS glossary (
            book_slug TEXT,
            source TEXT,
            target TEXT,
            PRIMARY KEY (book_slug, source)
        )
        """
    )
    # Köken sütunları — kayıt hakkında "ne zaman, nereden, hangi bölümde" sorusu
    # eskiden CEVAPSIZDI (tablo 3 sütundu). Somut bedeli: yanlış bir karşılık
    # görüldüğünde ("Uyuyan Merkezi", doğrusu "Uyuyanlar Merkezi") onu kullanıcının
    # mı modelin mi yazdığı bilinemiyordu — düzeltilir mi, korunur mu belirsizdi.
    # Eski satırlarda NULL; künye alanlarındaki (chapters.engine/model) kabul
    # edilmiş desen. `hit_count` BİLEREK yok: okumanın gövdesi önbellek isabetinden
    # geldiği için sayaç sistematik olarak eksik sayardı; "hiç eşleşmeyen kayıt"
    # sorusunu `scripts/sozluk_gozden_gecir.py --olu` doğrudan kaynak metinden
    # yanıtlıyor (sayaç tutmadan, daha doğru).
    db.ensure_column(conn, "glossary", "created_at", "created_at REAL")
    db.ensure_column(conn, "glossary", "origin", "origin TEXT")
    db.ensure_column(conn, "glossary", "first_chapter", "first_chapter INTEGER")
    # ALAN KÖKENİ (Faz 1A, 2026-10-07): koşul/tanım metni HANGİ BÖLÜMÜN bilgisiyle
    # yazıldı? JSON {"bolum": N, "ozet": metnin özeti}. Özet şart: metni değiştiren
    # HER yol (bugünkü ya da ileride eklenecek) kökeni kendiliğinden geçersiz kılar —
    # her yazma fonksiyonuna "kökeni sıfırla" eklemek, unutulan tek yolda sessiz bir
    # spoiler sızıntısı demekti. Eski satırlarda NULL = BİLİNMİYOR; `sozluk_gecmis`
    # yalnız ZAMAN tuttuğu için bölüm geriye dönük kurulamaz ve UYDURULMAZ.
    db.ensure_column(conn, "glossary", "kosul_koken", "kosul_koken TEXT")
    db.ensure_column(conn, "glossary", "tanim_koken", "tanim_koken TEXT")
    # KOŞUL: karşılığın HANGİ BAĞLAMDA geçerli olduğunu anlatan serbest metin.
    # Sözlük düz bir `kaynak -> karşılık` eşlemesiydi ve aynı İngilizce sözcüğün
    # bağlama göre iki farklı Türkçe karşılığı olduğu durumu İFADE EDEMİYORDU.
    # Ölçülen vaka (2026-09-06, Shadow Slave): `Great` bir Kabus Yaratığı rütbesi
    # ("Ulu") ama önbellekteki 32 geçişin ~12'si gündelik İngilizce ("Great!",
    # "Great job"). Sözlük karşılığı prompt'ta KURAL olduğu için düz bir
    # `Great -> Ulu` kaydı o on ikisini de "Ulu!" yapardı — bir sorunu çözerken
    # on ikisini açardı.
    #
    # Koşul karşılığın YERİNE GEÇMEZ, yanına iliştirilir ve YALNIZ prompt'a çıkar:
    # `sozluk_ihlalleri`, `_terim_metinde` ve terim eşleştirme karşılığı olduğu
    # gibi görmeye devam eder. Eski satırlarda NULL.
    db.ensure_column(conn, "glossary", "kosul", "kosul TEXT")
    # Kaydin cikti CUMLE. `first_chapter` (bolum no) tek basina "bu karsilik
    # nereden geldi" sorusunu cevaplamiyordu: sozluk karsiligi prompt'ta KURAL
    # olarak uygulaniyor ve garip bir cikti gorulunce kaynagini gormek gerekiyor.
    db.ensure_column(conn, "glossary", "kaynak_cumle", "kaynak_cumle TEXT")
    # SÜRÜM VE KİMLİK (2026-09-16, belge "Sürüm ve geçmiş"). Telefon ve PC aynı
    # sözlüğü düzenliyor; eski bir görüntü üzerinden yapılan düzenleme öteki
    # cihazın yeni kaydını SESSİZCE eziyordu. `surum` yalnız PROMPT'u etkileyen
    # alanlar (karşılık, koşul) değişince artar — köken doldurmak artırmaz.
    # `kimlik` kaydın ömür boyu adıdır: silinip geri alınan kayıt geçmişini korur.
    # Tablo YENİDEN KURULMADI (eklemeli göç): canlı veritabanında satır kopyalamak
    # gereksiz risk, sütun eklemek geri alınabilir.
    db.ensure_column(conn, "glossary", "kimlik", "kimlik TEXT")
    db.ensure_column(conn, "glossary", "surum", "surum INTEGER")
    db.ensure_column(conn, "glossary", "updated_at", "updated_at REAL")
    # Varlık grafiği bağları sözlüğe KİMLİKLE katılır (`varlik_grafigi.baglar`). İndeks
    # yokken her bağ için kitabın tüm sözlüğü taranıyordu: canlıda 1.234 bağ x 909 kayıt,
    # Defter listesi 5,4 sn sürdü ve servis çalışanının 4 sn sınırına takılıp telefonda
    # günlerce eski bir kopya gösterdi (2026-10-22, "1003'te kalmış"). İndeksle 0,3 sn.
    conn.execute("CREATE INDEX IF NOT EXISTS glossary_kimlik ON glossary (book_slug, kimlik)")
    # İNCELEME (4. aşama): otomatik eklenen yeni kayıt "bekliyor" ile girer ve
    # inceleme listesinde kaynak cümlesiyle görünür; onay "onaylandi" yazar. Eski
    # otomatik kayıtlar NULL kalır (kullanıcı kararı: yalnız çakışan/belirsiz
    # olanlar incelemeye girer — onlar nedenleriyle HESAPLANIR, bayrak tutulmaz).
    # Okumayı durduran zorunlu onay YOK; liste bir öneridir.
    db.ensure_column(conn, "glossary", "inceleme", "inceleme TEXT")
    # TÜR: kisi / yer / orgut / rutbe / yetenek / nesne / diger. YALNIZ saklama ve
    # süzme içindir, prompt'a GİRMEZ — etkisi ölçülmeden prompt değiştirilmez.
    db.ensure_column(conn, "glossary", "tur", "tur TEXT")
    # YAZMA KAPISI (2026-10-06, `sozluk_kapi`, `SOZLUK-SISTEMI-ARASTIRMA.md`).
    # `durum`: NULL = KURAL (prompt'a girer, bugünkü davranış); "tutuldu" = otomatik
    # aday kapıya takıldı — prompt'a ve uyum denetimine GİRMEZ, inceleme bekler.
    # Ölçülen gerekçe: model ne önerirse kural oluyordu (`Weaver -> Weaver’s`,
    # `Seven -> Yediler`, `daemon -> Şeytan` = `Devil -> Şeytan`).
    # `kapi`: takılma nedenleri (JSON liste). `tanim`: kavramın tek satırlık tanımı
    # (TBX'teki definition) — iki ayrı kavramın aynı karşılığı alması ancak
    # tanımla görülür. `dogrulama` / `dogrulama_notu`: model doğrulamasının
    # sonucu ("gecti" / "sorunlu") ve gerekçesi (JSON: geri çeviri, sorun, öneri).
    db.ensure_column(conn, "glossary", "durum", "durum TEXT")
    db.ensure_column(conn, "glossary", "kapi", "kapi TEXT")
    db.ensure_column(conn, "glossary", "tanim", "tanim TEXT")
    db.ensure_column(conn, "glossary", "dogrulama", "dogrulama TEXT")
    db.ensure_column(conn, "glossary", "dogrulama_notu", "dogrulama_notu TEXT")
    db.ensure_column(conn, "glossary", "oneri_bolumleri", "oneri_bolumleri TEXT")
    # YASAK KARŞILIK: bu kavram için KULLANILMAMASI gereken Türkçe karşılıklar (TBX
    # "forbidden"). Sözlük yalnız "ne yazılacak"ı söylüyordu, "ne yazılmayacak"ı
    # söyleyemiyordu: `daemon` doğru karşılığa çekilse bile model "Şeytan" demeye
    # devam edebilir. Kimliğe bağlıdır (kayıt yeniden adlandırılsa da kopmaz).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_yasak (book_slug TEXT NOT NULL, kimlik TEXT NOT NULL, "
        "yasak TEXT NOT NULL, anahtar TEXT NOT NULL, PRIMARY KEY (book_slug, kimlik, anahtar))"
    )
    # KATEGORİ POLİTİKASI: tür düzeyinde kural ("kisi -> ingilizce"). Gerçek İsimler
    # tek tek, birbirinden habersiz karar verilmişti (yarısı Türkçe, yarısı İngilizce).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_politika (book_slug TEXT NOT NULL, tur TEXT NOT NULL, "
        "kural TEXT NOT NULL, PRIMARY KEY (book_slug, tur))"
    )
    # KİTABA ÖZEL tür listesi (2026-10-09, kullanıcı kararı: yalnız o kitapta geçerli; hazır
    # türler de yeniden adlandırılabilir/silinebilir). Satır yoksa hazır tür varsayılan adıyla
    # görünür. Hazır türün satırı yalnız ad değişikliğini ya da gizlenmesini (`gizli=1`) taşır;
    # KOD sabittir — politika, grafik öbekleri ve model doğrulaması koda bakar.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_tur (book_slug TEXT NOT NULL, kod TEXT NOT NULL, "
        "ad TEXT, gizli INTEGER NOT NULL DEFAULT 0, created_at REAL, PRIMARY KEY (book_slug, kod))"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sozluk_gecmis (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_slug TEXT NOT NULL,
            kimlik TEXT,
            source TEXT NOT NULL,
            islem TEXT NOT NULL,
            onceki TEXT,
            sonraki TEXT,
            yol TEXT,
            zaman REAL NOT NULL,
            kitap_surumu INTEGER
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS sozluk_gecmis_kitap ON sozluk_gecmis (book_slug, kimlik, id)"
    )
    # Kitabın SÖZLÜK SÜRÜMÜ: prompt'u etkileyen her değişiklikte bir artar. Çeviri
    # kaydı bunu künyede taşır (`chapters.sozluk_surumu`) — "bu bölüm hangi sözlükle
    # çevrildi" sorusu `first_chapter`la cevaplanamıyordu (eski bölüm sonradan
    # yeniden çevrilmiş olabilir).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_surumu "
        "(book_slug TEXT PRIMARY KEY, surum INTEGER NOT NULL)"
    )
    # Adı boşalan (silinen, yeniden adlandırılan) kayıtların en yüksek sürümü. Yeni kayıt bunun üstünden
    # başlar: aynı adla yeniden eklenen terim, eskisini görmüş cihazın tabanıyla denk düşmesin.
    db.ensure_column(conn, "sozluk_surumu", "bosalan", "bosalan INTEGER NOT NULL DEFAULT 0")
    conn.execute("CREATE TABLE IF NOT EXISTS sozluk_onceki_onay "
                 "(book_slug TEXT, kimlik TEXT, veri TEXT NOT NULL, PRIMARY KEY(book_slug,kimlik))")
    # Okurun "Doğru" dediği ad çelişkisi (`sozluk_kapi.ad_celiskileri`): bir daha gösterilmez.
    conn.execute("CREATE TABLE IF NOT EXISTS sozluk_celiski_kabul "
                 "(book_slug TEXT NOT NULL, anahtar TEXT NOT NULL, PRIMARY KEY (book_slug, anahtar))")
    # RET: kullanıcının reddettiği otomatik aday. Aynı aday her bölümde yeniden
    # önerilmesin diye `merge_terms` bu anahtarları atlar.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_red (book_slug TEXT NOT NULL, anahtar TEXT NOT NULL, "
        "source TEXT NOT NULL, target TEXT, zaman REAL NOT NULL, PRIMARY KEY (book_slug, anahtar))"
    )
    db.ensure_column(conn, "sozluk_red", "grup", "grup TEXT")
    # OKUR KARARI (2026-12-15): model doğrulamasının hükmüne okurun verdiği karar. Uyum oranı
    # (otomatik onayın koşulu) buradan ölçülür; kayıt başına son karar sayılır.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_karar (book_slug TEXT NOT NULL, kimlik TEXT NOT NULL, "
        "source TEXT NOT NULL, target TEXT, model_karari TEXT NOT NULL, karar TEXT NOT NULL, "
        "yeni_target TEXT, zaman REAL NOT NULL, PRIMARY KEY (book_slug, kimlik))"
    )
    # SİLME NUMARASI (2026-12-23): okurun her silmesi kendi numarasını taşır, silinen kayıt ekleriyle burada
    # durur. Yanıt yolda kalsa da GERİ AL kendi silmesini bulur; ikinci kez gelen ya da geri alındıktan
    # sonra ulaşan silme bir daha silmez. `kayit` NULL: geri alma silmeden önce geldi. `geri` NULL: geri
    # alınmadı; sayı: geri yazılan kaydın sürümü, hiçbir şey yazılmadıysa 0. Kaydetme isteği de buradadır
    # (2026-12-24): `surum` yazdığı sürüm. `kayit` ve `surum` birlikte NULL ise istek iptaldir, gelse de uygulanmaz.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_silme (istek TEXT PRIMARY KEY, book_slug TEXT NOT NULL, "
        "kayit TEXT, geri INTEGER)"
    )
    db.ensure_column(conn, "sozluk_silme", "surum", "surum INTEGER")
    # ALTERNATİF YAZIM: aynı varlığın kullanıcı ONAYLI ikinci yazımı (`Orc Empire`
    # kayıtlıyken kaynak sitenin `Ore Empire` yazımı). Otomatik birleştirme YOK —
    # `Orc`/`Ore` farklı anlam da taşıyabilir. Anahtar kitapta tekildir.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_yazim (book_slug TEXT NOT NULL, kimlik TEXT NOT NULL, "
        "yazim TEXT NOT NULL, anahtar TEXT NOT NULL, PRIMARY KEY (book_slug, anahtar))"
    )
    # EK ANLAMLAR: aynı kaynağın bağlama göre farklı karşılığı (`Great` rütbe ->
    # Ulu, gündelik ünlem -> Harika). Birinci anlam glossary satırıdır; burada
    # 2., 3. … anlamlar durur. PK `(kitap, kaynak)` değişmedi: ek anlam ayrı tabloda.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sozluk_anlam (book_slug TEXT NOT NULL, kimlik TEXT NOT NULL, "
        "anlam_no INTEGER NOT NULL, target TEXT NOT NULL, kosul TEXT, "
        "PRIMARY KEY (book_slug, kimlik, anlam_no))"
    )
    # Ek anlam bir VARLIĞIN ADI olabilir (Saint: rütbe / Sunny'nin gölgesi). Bu üç alan
    # prompt'a GİRMEZ; varlık grafiği ikinci düğümü ve geçiş sınıflayıcısını bunlardan
    # kurar (`varlik_grafigi.anlam_kurallari`). Kullanıcı isteği (2026-10-07): "başka
    # bir durum olursa ben nasıl kaydedeceğim ki anlasın" — kod değişikliği gerekmesin.
    db.ensure_column(conn, "sozluk_anlam", "ad_mi", "ad_mi INTEGER")
    db.ensure_column(conn, "sozluk_anlam", "etiket", "etiket TEXT")
    db.ensure_column(conn, "sozluk_anlam", "ilk_bolum", "ilk_bolum INTEGER")
    # Eski satırlar bir kez doldurulur. Önce OKUNUR: eşleşmeyen bir UPDATE bile
    # yazma kilidi alır ve her bağlantıda çeviri yoluyla yarışırdı.
    if conn.execute(
        "SELECT 1 FROM glossary WHERE kimlik IS NULL OR surum IS NULL LIMIT 1"
    ).fetchone():
        conn.execute(
            "UPDATE glossary SET kimlik = lower(hex(randomblob(8))) WHERE kimlik IS NULL"
        )
        conn.execute(
            "UPDATE glossary SET surum = 1, updated_at = COALESCE(updated_at, created_at) "
            "WHERE surum IS NULL"
        )
        conn.commit()
    return conn


# ---------- sürüm, kimlik, geçmiş ----------
_SATIR_ALANLARI = (
    "source", "target", "created_at", "origin", "first_chapter", "kosul", "kaynak_cumle",
    "kimlik", "surum", "updated_at", "inceleme", "tur",
    "durum", "kapi", "tanim", "dogrulama", "dogrulama_notu", "kosul_koken", "tanim_koken",
    "oneri_bolumleri",
)
_SATIR_SUTUNLARI = ", ".join(_SATIR_ALANLARI)

# GÖRÜLME EŞİĞİ (2026-12-15, kullanıcı kararı; Smartcat'in "N kez önerilen terim" kuralı):
# otomatik aday ancak bu kadar FARKLI bölümde önerilince incelemeye ve doğrulamaya girer.
# Ölçüm: 1330 otomatik adayın 255'i silindi; çoğu tek bölümlük tarif (`hungry forest`, `main keep`).
# `oneri_bolumleri` NULL = eşikten önceki eski kayıt, eşiğe tabi değil.
GORULME_ESIGI = 2


def esik_altinda(r: dict) -> bool:
    """Tutulan otomatik aday henüz yeterince bölümde önerilmedi mi (listede ve doğrulamada görünmez)."""
    if r.get("origin") != "auto" or r.get("durum") != TUTULDU or not r.get("oneri_bolumleri"):
        return False
    try:
        return len(set(json.loads(r["oneri_bolumleri"]))) < GORULME_ESIGI
    except (TypeError, ValueError):
        return False
# PROMPT'u etkileyen alanlar: yalnız bunlar değişince kayıt/kitap sürümü artar.
# `durum` da girer: "tutuldu"dan kurala geçen kayıt prompt'a girmeye BAŞLAR.
_PROMPT_ALANLARI = ("target", "kosul", "durum")
TUTULDU = "tutuldu"


def bekleme_acik() -> bool:
    """Doğrulama kapalı olsa da yeni aday etkinleşmez; onay şartı bayrakla kalkmaz."""
    return True
# `terimi_yaz`da "koşul verilmedi" işareti (None "temizle" ile karışmasın diye ayrı).
KORU = object()
GECMIS_MAX = 100  # geçmiş ucu kayıt başına en çok bu kadar döndürür


class SurumCakismasi(Exception):
    """İstemcinin gördüğü sürüm sunucudakiyle uyuşmuyor. `guncel`: sunucudaki
    kayıt (silinmişse None). Öteki cihazın düzeltmesi SESSİZCE ezilmesin diye
    yazma yapılmaz; karar kullanıcıya bırakılır."""

    def __init__(self, guncel: dict | None):
        super().__init__("Kayıt başka bir cihazda değişti.")
        self.guncel = guncel


# `fold_term`ün SQLite karşılığı (ASCII küçük harf + aynı ayırıcılar). Aday satırı SQLite
# içinde bulur: kitabın bütün satırlarını Python'a tek tek taşımak, her satırda GIL'i bırakıp
# yeniden beklemek demekti. Ölçüm (2026-11-10, e2-micro): arka planda yoğun bir denetim
# koşarken 1264 satırlık tarama sözlük yazımını 6-8 sn bekletiyordu (GIL konvoyu).
_FOLD_SQL = "lower(source)"
for _ayirici in (" ", "-", "_", "'", "’", ".", "·", "\t", "\n", "\r", " "):
    _FOLD_SQL = f"replace({_FOLD_SQL}, '{_ayirici.replace(chr(39), chr(39) * 2)}', '')"


def _bul(conn: sqlite3.Connection, book_slug: str, source: str) -> dict | None:
    """Kaydı yazım varyantından bağımsız bul (`fold_term`)."""
    anahtar = fold_term(source)
    sorgu = f"SELECT {_SATIR_SUTUNLARI} FROM glossary WHERE book_slug = ?"
    # ASCII anahtar SQLite'ta süzülür (lower() yalnız ASCII'yi küçültür); ASCII dışı anahtar
    # eski yoldan taranır. Aday yine Python'da `fold_term` ile doğrulanır.
    satirlar = (conn.execute(sorgu + f" AND {_FOLD_SQL} = ?", (book_slug, anahtar))
                if anahtar.isascii() else conn.execute(sorgu, (book_slug,)))
    for r in satirlar:
        if fold_term(r[0]) == anahtar:
            return dict(zip(_SATIR_ALANLARI, r))
    return None


def kayit_bul(book_slug: str, source: str) -> dict | None:
    """Tek kaydı (yazım varyantından bağımsız) bul; bütün sözlüğü okumadan."""
    conn = _connect()
    try:
        return _bul(conn, book_slug, normalize_source(source) or source)
    finally:
        conn.close()


def _tabani_denetle(mevcut: dict | None, taban_surum: int | None) -> None:
    """None = denetleme yok (eski istemci, bakım aracı). 0 = "kayıt YOK sanıyorum"."""
    if taban_surum is None:
        return
    gercek = (mevcut or {}).get("surum") or (1 if mevcut else 0)
    if gercek != taban_surum:
        raise SurumCakismasi(mevcut)


def _yerine_gec(conn, book_slug: str, yerine: list[str] | None, mevcut: dict | None,
                taban_surum: int | None) -> int | None:
    """Okurun yanıtını almadığı ve yerine bu isteği koyduğu istekler. Döner: geçerli çakışma tabanı.

    Hiç ulaşmamış istek iptal edilir: sonradan gelirse uygulanmaz. Ulaşmışsa ve terim hâlâ onun bıraktığı
    hâldeyse taban odur: okur kendi kaydıyla çakışmaz, araya giren öteki cihazla çakışır."""
    simdiki = (mevcut or {}).get("surum") or 0
    for istek in yerine or ():
        r = conn.execute("SELECT kayit, geri, surum FROM sozluk_silme WHERE istek = ?", (istek,)).fetchone()
        if r is None:
            conn.execute("INSERT INTO sozluk_silme (istek, book_slug, geri) VALUES (?, ?, 0)", (istek, book_slug))
        elif taban_surum is not None and (r[0] or r[2]) and simdiki == (r[2] or r[1] or 0):
            taban_surum = simdiki
    return taban_surum


def _zaten_yazili(mevcut, taban_surum, target, kosul, origin, tur, book_slug) -> bool:
    """Eski tabanlı yazım, sunucuda ZATEN istenen değeri buluyorsa çakışma değildir.

    Canlı vaka (2026-11-09): yazım kilit beklerken 8 sn sürdü, istemci zaman aşımıyla
    vazgeçip AYNI işlemi eski tabanla yeniden gönderdi ve kendi kaydıyla çakıştı
    (10 sahte 409). Değer aynıysa ezilecek bir şey yoktur; taban denetlenmez."""
    if taban_surum is None or mevcut is None:
        return False
    if (mevcut.get("surum") or 1) == taban_surum:
        return False  # taban tutuyor: olağan yazım yolu
    if mevcut.get("target") != target:
        return False
    if kosul is not KORU and (mevcut.get("kosul") or None) != ((kosul or "").strip() or None):
        return False
    if tur is not None and mevcut.get("tur") != _tur(tur, book_slug):
        return False
    # Elle yazım kaydı ELLE yapar (inceleme onayı): okur otomatik kaydın bugünkü hâlini görmüş olmalı.
    return not (origin == "manual" and mevcut.get("origin") != "manual")


def _kitap_surumunu_artir(conn: sqlite3.Connection, book_slug: str, bosalan: int | None = 0) -> int:
    """`bosalan`: aynı işlemde adı boşalan kaydın sürümü (`sozluk_surumu.bosalan`)."""
    conn.execute(
        "INSERT INTO sozluk_surumu (book_slug, surum, bosalan) VALUES (?, 1, ?) "
        "ON CONFLICT(book_slug) DO UPDATE SET surum = surum + 1, bosalan = MAX(bosalan, excluded.bosalan)",
        (book_slug, bosalan or 0),
    )
    return conn.execute(
        "SELECT surum FROM sozluk_surumu WHERE book_slug = ?", (book_slug,)
    ).fetchone()[0]


def kitap_surumu(book_slug: str) -> int:
    """Kitabın sözlük sürümü (hiç değişmediyse 0). Çeviri künyesine yazılır."""
    conn = _connect()
    try:
        r = conn.execute(
            "SELECT surum FROM sozluk_surumu WHERE book_slug = ?", (book_slug,)
        ).fetchone()
    finally:
        conn.close()
    return r[0] if r else 0


def sozluk_damgasi(sozluk: dict[str, str], kaynak_metin: str) -> dict[str, str]:
    """Çeviriye giren sözlükten bu bölümde GEÇEN kayıtlar: {kaynak: karşılık}.

    Bölüm künyesine yazılır (`chapters.sozluk_damgasi`). Kitap sürümünün tersine yalnız
    bu bölümü ilgilendiren kayıtları taşır; hangisinin sonradan değiştiğini `damga_farki`
    söyler. Ölçüt prompt'a giren terimlerle aynıdır (`metinde_gecen_terimler`)."""
    from . import translate  # döngüsel içe aktarma: translate glossary'yi okur
    return {s: sozluk[s] for s in translate.metinde_gecen_terimler(sozluk, kaynak_metin or "")}


def damga_farki(book_slug: str, damga: dict[str, str] | None) -> list[dict] | None:
    """Damgadaki karşılıklardan BUGÜNKÜ çeviri sözlüğünde değişenler.

    Dönüş: [{"source", "eski", "yeni"}] (yeni None = kayıt silindi ya da tutuldu).
    Damgasız bölüm (eski kayıt) için None: "değişen yok" ile "bilinmiyor" ayrışır."""
    if damga is None:
        return None
    bugun = ceviri_sozlugu(book_slug)
    return [
        {"source": s, "eski": t, "yeni": bugun.get(s)}
        for s, t in sorted(damga.items()) if bugun.get(s) != t
    ]


def _ozet(satir: dict | None) -> str | None:
    if satir is None:
        return None
    return json.dumps(
        {"target": satir.get("target"), "kosul": satir.get("kosul"), "surum": satir.get("surum"),
         "origin": satir.get("origin"), "durum": satir.get("durum")},
        ensure_ascii=False,
    )


MODEL_HUKUMLERI = ("gecti", "sorunlu", "inceleme")


def _okur_kararini_yaz(conn, book_slug, islem, onceki, sonraki, yol) -> None:
    """Okur, modelin doğruladığı OTOMATİK bir kayıt hakkında karar verdiyse kaydet.

    red = sildi/reddetti · duzeltme = karşılığı değiştirdi · onay = olduğu gibi kabul etti."""
    if yol not in ("manual", "inceleme") or not onceki or onceki.get("origin") != "auto":
        return
    hukum = onceki.get("dogrulama")
    if hukum not in MODEL_HUKUMLERI or not onceki.get("kimlik"):
        return
    if islem == "sil":
        karar = "red"
    elif sonraki and (sonraki.get("target") or "") != (onceki.get("target") or ""):
        karar = "duzeltme"
    elif sonraki and (sonraki.get("inceleme") == "onaylandi"
                      or (onceki.get("durum") == TUTULDU and sonraki.get("durum") is None)):
        karar = "onay"
    else:
        return
    conn.execute(
        "INSERT OR REPLACE INTO sozluk_karar (book_slug, kimlik, source, target, model_karari, karar,"
        " yeni_target, zaman) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (book_slug, onceki["kimlik"], onceki["source"], onceki.get("target"), hukum, karar,
         (sonraki or {}).get("target") if karar == "duzeltme" else None, time.time()))


# OTOMATİK ONAY EŞİĞİ (2026-12-15, kullanıcı kararı): model "uygun" dediğinde aday ancak okurla uyumu
# yüksekse kendiliğinden kural olur. Az karar varken (ilk 20) eski davranış sürer: ölçülen geçmişte
# modelin kural yaptığı 620 kaydın 45'i sonradan silindi/değişti (~%93 kaldı).
UYUM_ESIGI = 0.85
UYUM_EN_AZ_KARAR = 20


def otomatik_onay_uygun(book_slug: str) -> bool:
    u = uyum_orani(book_slug)
    return u["n"] < UYUM_EN_AZ_KARAR or u["uyum"] >= UYUM_ESIGI


def uyum_orani(book_slug: str, son: int = 50) -> dict:
    """Son `son` okur kararında modelin hükmü okura uydu mu: {"uyum": 0..1 | None, "n": int}.

    Uyumlu: model geçirdi + okur onayladı; model sorunlu/inceleme dedi + okur sildi ya da düzeltti."""
    conn = _connect()
    try:
        satirlar = conn.execute(
            "SELECT model_karari, karar FROM sozluk_karar WHERE book_slug = ? ORDER BY zaman DESC LIMIT ?",
            (book_slug, son)).fetchall()
    finally:
        conn.close()
    if not satirlar:
        return {"uyum": None, "n": 0}
    uyan = sum(1 for hukum, karar in satirlar if (hukum == "gecti") == (karar == "onay"))
    return {"uyum": round(uyan / len(satirlar), 3), "n": len(satirlar)}


def okur_kararlari(book_slug: str, sinir: int = 300) -> dict:
    """Okurun bu kitaptaki sözlük kararları (doğrulamaya örnek): reddedilen, onaylanan, düzeltilen."""
    conn = _connect()
    try:
        red = conn.execute("SELECT source, target FROM sozluk_red WHERE book_slug = ? ORDER BY zaman DESC LIMIT ?",
                           (book_slug, sinir)).fetchall()
        onay = conn.execute(
            "SELECT source, target FROM glossary WHERE book_slug = ? AND origin = 'auto' AND inceleme = 'onaylandi'"
            " ORDER BY updated_at DESC LIMIT ?", (book_slug, sinir)).fetchall()
        duz = conn.execute(
            "SELECT source, onceki, sonraki FROM sozluk_gecmis WHERE book_slug = ? AND islem = 'guncelle'"
            " AND yol IN ('manual', 'inceleme') ORDER BY id DESC LIMIT ?", (book_slug, sinir * 3)).fetchall()
    finally:
        conn.close()
    duzeltilen, gorulen = [], set()
    for source, onceki, sonraki in duz:
        try:
            a, b = json.loads(onceki or "{}"), json.loads(sonraki or "{}")
        except ValueError:
            continue
        if a.get("origin") == "auto" and a.get("target") and b.get("target") and a["target"] != b["target"] \
                and source not in gorulen:
            gorulen.add(source)
            duzeltilen.append({"source": source, "eski": a["target"], "yeni": b["target"]})
    return {"reddedilen": [{"source": s_, "target": t} for s_, t in red],
            "onaylanan": [{"source": s_, "target": t} for s_, t in onay],
            "duzeltilen": duzeltilen[:sinir]}


CIKARMA_RED_SINIRI = 15
CIKARMA_DUZELTME_SINIRI = 6


def cikarma_notu(book_slug: str | None, kaynak: str) -> str:
    """Terim ÇIKARAN modele okurun kararları (2026-12-15, kullanıcı isteği): reddettiği adaylar ve
    düzelttiği karşılıklar. Bu bölümün kaynağıyla sözcük paylaşanlar önde, eşitte yeni olan. Karar
    yoksa boş: istem bayt bayt aynı kalır."""
    if not book_slug:
        return ""
    try:
        kararlar = okur_kararlari(book_slug)
    except sqlite3.Error:
        return ""
    bolum = set(re.findall(r"[a-z0-9]+", (kaynak or "").casefold()))

    def sec(liste, sinir):
        # sorted kararlı: eşit puanda yeni karar (liste yeniden eskiye) önde kalır.
        return sorted(liste, key=lambda x: -len(set(re.findall(r"[a-z0-9]+", x["source"].casefold())) & bolum)
                      )[:sinir]

    red = sec(kararlar["reddedilen"], CIKARMA_RED_SINIRI)
    duz = sec(kararlar["duzeltilen"], CIKARMA_DUZELTME_SINIRI)
    if not red and not duz:
        return ""
    satirlar = ["OKURUN BU KİTAPTAKİ SÖZLÜK KARARLARI (yeni ad/terim listesini buna göre seç):"]
    if red:
        satirlar.append("- Terim saymadığı adaylar: " + "; ".join(x["source"] for x in red)
                        + ". Bunlara benzeyen sıradan sözcük, tarif ya da birleşik ifadeleri listeye yazma.")
    if duz:
        satirlar.append("- Karşılığını düzelttiği kayıtlar (doğrusu okun sağındaki): "
                        + "; ".join(f"{x['source']}: {x['eski']} → {x['yeni']}" for x in duz)
                        + ". Yeni karşılıklarda bu tercihe uy.")
    return "\n".join(satirlar)


def _gecmise_yaz(conn, book_slug, islem, onceki, sonraki, yol, kitap_surumu, ek=None) -> None:
    """Değişikliği geçmişe yaz. Sözlüğe YAZAN her yol bunu çağırır
    (`tests/test_sozluk_surum.py` statik tel tuzağıyla tutar). `ek`: satır dışı
    değişiklik ayrıntısı (eklenen yazım, ek anlamlar) — sonraki özetine katılır."""
    satir = sonraki or onceki
    _okur_kararini_yaz(conn, book_slug, islem, onceki, sonraki, yol)
    sonraki_ozet = _ozet(sonraki)
    if ek:
        sonraki_ozet = json.dumps({**json.loads(sonraki_ozet or "{}"), **ek}, ensure_ascii=False)
    conn.execute(
        "INSERT INTO sozluk_gecmis (book_slug, kimlik, source, islem, onceki, sonraki, yol, "
        "zaman, kitap_surumu) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (book_slug, satir.get("kimlik"), satir["source"], islem, _ozet(onceki), sonraki_ozet,
         yol, time.time(), kitap_surumu),
    )


def _satir_ekle(conn: sqlite3.Connection, book_slug: str, satir: dict) -> dict:
    """Yeni satır: kimlik/sürüm/zaman eksikse doldurulur. Yazılan satırı döndürür."""
    bosalan = conn.execute("SELECT bosalan FROM sozluk_surumu WHERE book_slug = ?", (book_slug,)).fetchone()
    yeni = {a: satir.get(a) for a in _SATIR_ALANLARI}
    yeni["kimlik"] = yeni["kimlik"] or uuid.uuid4().hex[:16]
    yeni["surum"] = max(yeni["surum"] or 1, (bosalan[0] if bosalan else 0) + 1)
    yeni["created_at"] = yeni["created_at"] or time.time()
    yeni["updated_at"] = time.time()
    conn.execute(
        f"INSERT INTO glossary (book_slug, {_SATIR_SUTUNLARI}) "
        f"VALUES (?, {', '.join('?' for _ in _SATIR_ALANLARI)})",
        (book_slug, *(yeni[a] for a in _SATIR_ALANLARI)),
    )
    return yeni


def _satiri_guncelle(conn, book_slug, mevcut, degisen, yol, kitap_surumu_al) -> dict:
    """Var olan satırı güncelle. Prompt alanı değiştiyse sürüm artar ve geçmişe
    yazılır; yalnız köken/origin değiştiyse sürüm artmaz, geçmiş yazılmaz."""
    # ELLE düzeltme ve içe aktarma kullanıcının iradesidir: BEKLEMEZ (kullanıcı kararı 2026-10-09).
    # Önce-bekleme yalnız OTOMATİK adaylar içindir (`merge_terms`, origin='auto').
    if degisen.get("target", mevcut["target"]) != mevcut["target"]:
        # Modelin notu eski karşılık içindi.
        degisen = {"dogrulama": None, "dogrulama_notu": None, **degisen}
    yeni = {**mevcut, **degisen}
    prompt_degisti = any(yeni.get(a) != mevcut.get(a) for a in _PROMPT_ALANLARI)
    if prompt_degisti:
        yeni["surum"] = (mevcut.get("surum") or 1) + 1
        yeni["updated_at"] = time.time()
    alanlar = [a for a in _SATIR_ALANLARI if a != "source" and yeni.get(a) != mevcut.get(a)]
    if alanlar:
        conn.execute(
            f"UPDATE glossary SET {', '.join(a + ' = ?' for a in alanlar)} "
            "WHERE book_slug = ? AND source = ?",
            (*(yeni[a] for a in alanlar), book_slug, mevcut["source"]),
        )
    if prompt_degisti:
        _gecmise_yaz(conn, book_slug, "guncelle", mevcut, yeni, yol, kitap_surumu_al())
    return yeni


def _onceki_onayi_sakla(conn, book_slug, satir):
    """Düzenlenen aday onaylanana kadar önceki etkin kuralı koru."""
    if satir.get("durum") == TUTULDU:
        return
    veri = {**satir, "yazimlar": _yazimlar(conn, book_slug, satir["kimlik"]),
            "anlamlar": _anlamlar(conn, book_slug, satir["kimlik"])}
    conn.execute("INSERT OR REPLACE INTO sozluk_onceki_onay VALUES(?,?,?)",
                 (book_slug, satir["kimlik"], json.dumps(veri, ensure_ascii=False)))


def onceki_onaylar(book_slug):
    conn = _connect()
    try:
        return {r[0]: json.loads(r[1]) for r in conn.execute(
            "SELECT kimlik,veri FROM sozluk_onceki_onay WHERE book_slug=?", (book_slug,))}
    finally:
        conn.close()


def terimi_yaz(
    book_slug: str,
    source: str,
    target: str | None,
    kosul=KORU,
    origin: str | None = "manual",
    taban_surum: int | None = None,
    tur: str | None = None,
    anlamlar: list[dict] | None = None,
    onceki_anlamlar: list[dict] | None = None,
    konum: int | None = None,
    istek: str | None = None,
    yerine: list[str] | None = None,
) -> dict | None:
    """Terimi TEK işlemde ekle/güncelle; yazılan satırı döndürür.

    * `kosul`: KORU = dokunma, "" / None = temizle, metin = yaz.
    * `origin`: None = mevcut kökeni koru (koşul düzenlemesi kaydın sahibini değiştirmez).
    * `taban_surum`: istemcinin gördüğü sürüm; uyuşmazsa `SurumCakismasi`.
    * `anlamlar`: None = ek anlamlara dokunma. Koşulla AYNI işlemde yazılır: koşul kısalıp
      ek anlam yazılmazsa öteki anlam kaybolur (`_anlam_listesi`).
    * `konum`: yazanın okuma konumu; koşulun ve yeni ek anlamın bölüm kökeni olur.
    * `istek`: isteğin numarası (`sozluk_silme`); ikinci kez gelen ya da iptal edilen istek yazmaz, dönen
      satırın `surum`u ilk gelişinde yazdığıdır. `yerine`: bkz. `_yerine_gec`.

    Koşul ve köken TAŞINIR: okuyucunun kuyruğu çoğu zaman yalnız {source, target}
    gönderir ve sıradan bir karşılık düzeltmesinin bağlam kuralını ya da "ilk
    nerede geçti" bilgisini silmesi, sebebi hiçbir yerde görünmeyen bir arızaydı.
    """
    source = normalize_source(source)
    if not source:
        return None
    target = (target or "").strip() or source  # boş karşılık = aynen koru
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        mevcut = _bul(conn, book_slug, source)
        gelmis = conn.execute("SELECT surum FROM sozluk_silme WHERE istek = ?", (istek,)).fetchone()
        if gelmis:
            conn.rollback()
            return {**(mevcut or {}), "surum": gelmis[0] or 0}
        eski_ek = _anlamlar(conn, book_slug, mevcut["kimlik"]) if mevcut else []
        taban = _yerine_gec(conn, book_slug, yerine, mevcut, taban_surum)
        if taban != taban_surum and onceki_anlamlar is not None:
            onceki_anlamlar = gorunur_anlamlar(eski_ek, konum)  # terim okurun kendi yazdığı hâlde
        ek = eski_ek if anlamlar is None else _anlam_listesi(
            mevcut, eski_ek, anlamlar, onceki_anlamlar if mevcut else None, konum)
        if ek != eski_ek or not _zaten_yazili(mevcut, taban, target, kosul, origin, tur, book_slug):
            _tabani_denetle(mevcut, taban)
        kosul_koken = _koken(kosul.strip(), konum) if isinstance(kosul, str) else None
        kitap_surumu = None

        def surum_al() -> int:
            nonlocal kitap_surumu
            if kitap_surumu is None:
                kitap_surumu = _kitap_surumunu_artir(conn, book_slug)
            return kitap_surumu

        if mevcut is None:
            satir = _satir_ekle(conn, book_slug, {
                "source": source, "target": target, "origin": origin or "manual",
                "kosul": None if kosul is KORU else ((kosul or "").strip() or None),
                "kosul_koken": kosul_koken,
                "tur": _tur(tur, book_slug),
                "durum": None, "inceleme": None,  # elle eklenen kayıt beklemez
            })
            _gecmise_yaz(conn, book_slug, "ekle", None, satir, origin or "manual", surum_al())
        else:
            degisen: dict = {"target": target}
            if origin is not None:
                degisen["origin"] = origin
            if kosul is not KORU:
                degisen["kosul"] = (kosul or "").strip() or None
                if kosul_koken:
                    degisen["kosul_koken"] = kosul_koken
            if tur is not None:
                degisen["tur"] = _tur(tur, book_slug)
            # Kullanıcı kaydı düzenledi: incelemeden geçmiş sayılır. Kapıda TUTULAN
            # aday da serbest kalır — karşılığı artık kullanıcının kararıdır. YALNIZ
            # "bekliyor" kayıtlar onaylanıyordu: çakışma/yakın yazım/model uyarısıyla
            # listeye düşen kayıt panelden kaydedildikten sonra da listede kalıyordu
            # (kullanıcı bildirimi, 2026-10-09).
            if origin == "manual":
                degisen["inceleme"] = "onaylandi"
            if origin == "manual":
                degisen["durum"] = None
                degisen["kapi"] = None
            satir = _satiri_guncelle(conn, book_slug, mevcut, degisen, origin or "manual", surum_al)
        if ek != eski_ek:
            satir = _anlamlari_degistir(conn, book_slug, satir, ek)
        if istek:
            conn.execute("INSERT INTO sozluk_silme (istek, book_slug, surum) VALUES (?, ?, ?)",
                         (istek, book_slug, satir["surum"]))
        conn.commit()
        return satir
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def gecmis(book_slug: str, source: str) -> list[dict]:
    """Bir kaydın değişiklik geçmişi, yeniden eskiye.

    Kayıt duruyorsa KİMLİĞİYLE aranır (yeniden adlandırma/yazım varyantı kopmaz);
    silinmişse yazımdan (fold) bulunur."""
    conn = _connect()
    try:
        mevcut = _bul(conn, book_slug, normalize_source(source) or source)
        if mevcut and mevcut.get("kimlik"):
            rows = conn.execute(
                "SELECT id, source, islem, onceki, sonraki, yol, zaman, kitap_surumu "
                "FROM sozluk_gecmis WHERE book_slug = ? AND kimlik = ? ORDER BY id DESC LIMIT ?",
                (book_slug, mevcut["kimlik"], GECMIS_MAX),
            ).fetchall()
        else:
            anahtar = fold_term(source)
            rows = [
                r for r in conn.execute(
                    "SELECT id, source, islem, onceki, sonraki, yol, zaman, kitap_surumu "
                    "FROM sozluk_gecmis WHERE book_slug = ? ORDER BY id DESC",
                    (book_slug,),
                )
                if fold_term(r[1]) == anahtar
            ][:GECMIS_MAX]
    finally:
        conn.close()
    return [
        {
            "id": r[0], "source": r[1], "islem": r[2],
            "onceki": json.loads(r[3]) if r[3] else None,
            "sonraki": json.loads(r[4]) if r[4] else None,
            "yol": r[5], "zaman": r[6], "kitap_surumu": r[7],
        }
        for r in rows
    ]


def get_kosullar(book_slug: str) -> dict[str, str]:
    """Koşulu OLAN kayıtlar: {kaynak: koşul}. Koşulsuzlar listeye girmez.

    Ayrı fonksiyon: `get_glossary` sade eşlemeyi döndürmeye devam etmeli — çeviri
    yolu yalnız onu istiyor ve sözleşmesini değiştirmek `translate_chapter`'a
    kadar sızardı (`get_glossary_rows` aynı gerekçeyle ayrı durur).
    """
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT source, kosul FROM glossary "
            "WHERE book_slug = ? AND kosul IS NOT NULL AND TRIM(kosul) <> '' "
            "ORDER BY source COLLATE NOCASE",
            (book_slug,),
        ).fetchall()
    finally:
        conn.close()
    return {r[0]: r[1] for r in rows}


def set_kosul(book_slug: str, source: str, kosul: str | None) -> bool:
    """Bir kaydın koşulunu yaz ya da (boş verilirse) temizle. Kayıt yoksa False.

    `set_term`'den AYRI tutulur, çünkü ikisinin "verilmedi" anlamı zıttır:
    `set_term` koşulu almadığında onu KORUMALI (okuyucunun kuyruğu yalnız
    {source,target} gönderir ve koşulu sessizce silmesi, alanı görünmez bir
    tuzağa çevirirdi); bu fonksiyon ise boş değeri "temizle" diye okur.
    """
    source = normalize_source(source)
    if not source:
        return False
    conn = _connect()
    try:
        mevcut = _bul(conn, book_slug, source)
        if mevcut is None:
            return False
    finally:
        conn.close()
    terimi_yaz(book_slug, mevcut["source"], mevcut["target"], kosul=kosul or "", origin=None)
    return True


_KOKENLI_ALANLAR = ("kosul", "tanim")


def _metin_ozeti(metin: str | None) -> str | None:
    import hashlib

    return hashlib.sha1(metin.encode("utf-8")).hexdigest()[:16] if metin else None


def _koken(metin: str | None, bolum: int | None) -> str | None:
    return json.dumps({"bolum": int(bolum), "ozet": _metin_ozeti(metin)}) if metin and bolum is not None else None


def alan_kokeni_yaz(book_slug: str, source: str, alan: str, bolum: int | None) -> bool:
    """Koşul/tanım metninin hangi bölümün bilgisiyle yazıldığını kaydet (prompt DIŞI).

    Elle yazımda bölüm = yazanın o anki OKUMA KONUMU (sunucu verir). Köken metnin
    özetine bağlıdır; metin sonra değişirse köken geçersiz sayılır (`_alan_bolumu`)."""
    if alan not in _KOKENLI_ALANLAR:
        raise ValueError(f"Kökenli alan değil: {alan!r}")
    conn = _connect()
    try:
        satir = _bul(conn, book_slug, normalize_source(source) or source)
        if satir is None or not satir.get(alan):
            return False
        conn.execute(
            f"UPDATE glossary SET {alan}_koken = ? WHERE book_slug = ? AND source = ?",
            (_koken(satir[alan], bolum), book_slug, satir["source"]),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def _alan_bolumu(metin: str | None, koken: str | None) -> int | None:
    """Kökenin bölümü — yalnız köken BUGÜNKÜ metne aitse; değilse None (bilinmiyor)."""
    if not metin or not koken:
        return None
    try:
        veri = json.loads(koken)
    except (ValueError, TypeError):
        return None
    return veri.get("bolum") if veri.get("ozet") == _metin_ozeti(metin) else None


def gelecekte_mi(satir: dict, en_cok_bolum: int | None) -> bool:
    """Kayıt okurun henüz gelmediği bölümde mi öğrenildi (spoiler süzgecinin satır kuralı).
    `first_chapter` bilinmeyen kayıt görünür kalır; `en_cok_bolum` None = süzgeç yok."""
    ilk = satir.get("first_chapter")
    return en_cok_bolum is not None and ilk is not None and ilk > en_cok_bolum


def gorunur_satir(satir: dict, en_cok_bolum: int | None) -> dict:
    """Kaydın spoiler süzülmüş hâli: gizlenen alan boşalır, adı `gizli_alanlar`a girer."""
    if en_cok_bolum is None:
        return satir
    r = dict(satir)
    gizli = []
    for alan in _KOKENLI_ALANLAR:
        if r.get(alan):
            bolum = _alan_bolumu(r[alan], r.get(f"{alan}_koken"))
            if bolum is None or bolum > en_cok_bolum:
                r[alan] = None
                gizli.append(alan)
    if r.get("dogrulama_notu"):
        r["dogrulama_notu"] = None
        gizli.append("dogrulama_notu")
    r["gizli_alanlar"] = gizli
    return r


def gorunur_anlamlar(anlamlar: list[dict], en_cok_bolum: int | None) -> list[dict]:
    """Okurun görebildiği ek anlamlar: `ilk_bolum`ü bilinen ve <= N olanlar."""
    return [a for a in anlamlar if en_cok_bolum is None
            or (a.get("ilk_bolum") is not None and a["ilk_bolum"] <= en_cok_bolum)]


def gorunur_sozluk(book_slug: str, en_cok_bolum: int | None) -> dict:
    """Sözlük ucunun SPOILER süzülmüş görünümü (Faz 1A).

    `en_cok_bolum` None = süzgeç yok (bilinçli `spoiler=1`). Aksi hâlde:
    * satır: `first_chapter` <= N ya da BİLİNMİYOR (eski kayıtların çoğu; bölüm
      uydurulmaz — `scripts/sozluk_ilk_bolum.py` kaynak metinden doldurur);
    * koşul / tanım: kökeni (`*_koken`) bugünkü metne ait ve <= N ise görünür;
      kökeni bilinmeyen alan GİZLENİR, satır `gizli_alanlar` ile bunu söyler;
    * doğrulama notu: süzülmüş görünümde gizli (modelin notu sonraki bilgi taşıyabilir);
    * ek anlam: yalnız `ilk_bolum` bilinen ve <= N olanlar;
    * uyarı çiftleri, yazımlar, yasaklar: yalnız GÖRÜNÜR kayıtlar için.
    Döner: {terms, kosullar, rows, warnings, ekler, yasaklar, gizlenen_kayit}."""
    satirlar = get_glossary_rows(book_slug)
    ekler_ = ekler(book_slug)
    yasaklar_ = yasaklar(book_slug)
    uyarilar = yakin_terimler(book_slug)
    if en_cok_bolum is None:
        return {
            "terms": get_glossary(book_slug), "kosullar": get_kosullar(book_slug), "rows": satirlar,
            "warnings": uyarilar, "ekler": ekler_, "yasaklar": yasaklar_, "gizlenen_kayit": 0,
        }
    gorunur, gizlenen = [], 0
    for r in satirlar:
        if gelecekte_mi(r, en_cok_bolum):
            gizlenen += 1
            continue
        gorunur.append(gorunur_satir(r, en_cok_bolum))
    kaynaklar = {r["source"] for r in gorunur}
    ekler_suz = {}
    for kaynak, ek in ekler_.items():
        if kaynak not in kaynaklar:
            continue
        ekler_suz[kaynak] = {"yazimlar": ek["yazimlar"], "anlamlar": gorunur_anlamlar(ek["anlamlar"], en_cok_bolum)}
    return {
        "terms": {r["source"]: r["target"] for r in gorunur},
        "kosullar": {r["source"]: r["kosul"] for r in gorunur if r.get("kosul")},
        "rows": gorunur,
        "warnings": [(a, b) for a, b in uyarilar if a in kaynaklar and b in kaynaklar],
        "ekler": ekler_suz,
        "yasaklar": {k: v for k, v in yasaklar_.items() if k in kaynaklar},
        "gizlenen_kayit": gizlenen,
    }


def get_glossary(book_slug: str) -> dict[str, str]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT source, target FROM glossary WHERE book_slug = ? "
            "ORDER BY source COLLATE NOCASE",
            (book_slug,),
        ).fetchall()
    finally:
        conn.close()
    return {row[0]: row[1] for row in rows}


def bolumdeki_sozluk(book_slug: str, chapter_no: int | None, satirlar: list[dict] | None = None) -> dict[str, str]:
    """Bu bölüm çevrilirken sözlükte DURAN kayıtlar (köken sütununa göre).

    Geriye dönük uyum denetimi (`scripts/uyum_denetle.py`) için. Denetim BUGÜNKÜ
    sözlüğe göre ölçerse yalan söyler: 200. bölümde kaydedilmiş bir terim, 50.
    bölüm çevrilirken prompt'ta YOKTU — model onu ihlal edemezdi. Ölçülen etki
    gerçek DB'de büyük: en eski bölümler (henüz `model` sütunu yokken çevrilenler)
    kitabın bugün 200+ kayıtlık sözlüğüne göre denetlenince ihlal sayısı şişiyor.

    `first_chapter` None olan kayıtlar KAPSANIR: elle eklenenler ve köken
    sütunlarından önceki satırlar öyledir, dışlamak kullanıcının kendi yazdığı
    kayıtları denetim dışı bırakırdı — oysa asıl önemsenen kayıtlar onlar.
    Eşitlik de kapsanır: terim o bölümde algılandıysa karşılığı modelin KENDİ
    seçimidir, metin içinde tutarlı kullanmış olması beklenir.

    `chapter_no` bilinmiyorsa süzme yapılmaz (sözlüğün tamamı döner).
    """
    if chapter_no is None:
        return get_glossary(book_slug)
    # `satirlar`: bölüm döngüsünde sözlük BİR kez okunur (2026-11-24, py-spy: inceleme ısıtması
    # her bölüm için 1440 kaydı baştan okuyup e2-micro'da sürekli %90 işlemci yakıyordu).
    return {
        r["source"]: r["target"]
        for r in (satirlar if satirlar is not None else get_glossary_rows(book_slug))
        if r["first_chapter"] is None or r["first_chapter"] <= chapter_no
    }


def get_glossary_rows(book_slug: str) -> list[dict]:
    """Sözlük satırları KÖKEN bilgisiyle (sözlük ekranı + künye rozeti için).

    `get_glossary` sade eşlemeyi döndürmeye devam eder — çeviri yolu yalnız onu
    ister ve sözleşmesini değiştirmek `translate_chapter`'a kadar sızardı.
    Eski satırlarda köken alanları None'dır. `surum` istemcinin çakışma tabanıdır.
    """
    conn = _connect()
    try:
        rows = conn.execute(
            f"SELECT {_SATIR_SUTUNLARI} FROM glossary WHERE book_slug = ? "
            "ORDER BY source COLLATE NOCASE",
            (book_slug,),
        ).fetchall()
    finally:
        conn.close()
    # Koşul ve köken cümlesi ekranda GÖRÜNMELİ: görünmeyen bir kural, terim yanlış
    # çevrildiğinde hata ayıklanamaz hâle gelir.
    return [dict(zip(_SATIR_ALANLARI, r)) for r in rows]


def all_terms(book_slug: str | None = None) -> list[tuple[str, str, str]]:
    """Tüm kitapların (ya da tek kitabın) kayıtları: (slug, kaynak, karşılık).

    Bakım aracı için (`scripts/sozluk_gozden_gecir.py`): kitap-başına `get_glossary`
    slug listesini bilmeyi gerektirirdi, sözlükte ise kütüphanede artık olmayan
    slug'lar da bulunabiliyor.
    """
    conn = _connect()
    try:
        sorgu = "SELECT book_slug, source, target FROM glossary"
        parametre: tuple = ()
        if book_slug:
            sorgu += " WHERE book_slug = ?"
            parametre = (book_slug,)
        rows = conn.execute(sorgu + " ORDER BY book_slug, source", parametre).fetchall()
    finally:
        conn.close()
    return [(r[0], r[1], r[2]) for r in rows]


def set_term(
    book_slug: str, source: str, target: str | None, origin: str = "manual"
) -> None:
    """Terimi elle ekle/güncelle (sözlük ekranı, okurken hızlı ekleme, bakım aracı).

    Otomatik yolla (`merge_terms`) AYNI iki sertleştirmeyi uygular; eskiden yalnız
    `.strip()` vardı ve iki yol ayrışıyordu:

    * **`normalize_source`** — çekim eki/noktalama atılır. Kullanıcı "Sunny's"
      seçip eklediğinde anahtar "Sunny" olur.
    * **`fold_term` ile mevcut satırı bul** — yazım varyantı İKİNCİ SATIR AÇMAZ.
      Sözlükte "Ore Empire" varken "OreEmpire" eklenirse yeni kayıt açılmaz,
      mevcut kaydın karşılığı güncellenir.

    Kayıtlı YAZIM korunur; değişen yalnız karşılıktır. Kullanıcı iradesi üstündür:
    otomatik algılamanın aksine mevcut karşılığı bilerek ezer. Koşul ve köken
    TAŞINIR (bkz. `terimi_yaz`).
    """
    terimi_yaz(book_slug, source, target, origin=origin)


# ---------- yedek: tam kayıt dışa/içe aktarma ----------
# Dışa aktarma eskiden yalnız `kaynak -> karşılık` taşıyordu: boş bir veritabanına
# geri yüklenen "yedek" KOŞULLARI (prompt'ta kural olan bağlam bilgisi) ve kökeni
# sessizce kaybediyordu. Biçim artık sürümlüdür; eski biçim (`terms` eşlemesi)
# okunmaya devam eder ve yeni yedek de onu taşır — önbellekteki eski bir okuyucu
# yeni dosyayı tümden reddetmesin.
YEDEK_BICIMI = "novellink-sozluk"
YEDEK_SURUMU = 2
# Kayıt başına taşınan alanlar (kaynak hariç). Sıra dosyada okunaklılık içindir.
YEDEK_ALANLARI = (
    "target", "kosul", "origin", "created_at", "first_chapter", "kaynak_cumle", "inceleme", "tur",
    # Koşul/tanımın bölüm KÖKENİ de taşınır: köken düşerse spoiler süzgeci koşulu/tanımı gizler
    # (geri alınan silme koşulunu "kaybetmiş" görünüyordu — tarayıcı testi yakaladı).
    "tanim", "kosul_koken", "tanim_koken",
    # Görülme eşiğinin sayımı: geri alınan silme adayı eşiğin altına düşürmesin.
    "oneri_bolumleri",
)
# Silme GERİ ALINIRKEN kaydın onay hâli de döner. İçe aktarmada yok sayılır: okurun dosyası beklemez.
ONAY_ALANLARI = ("durum", "kapi", "dogrulama", "dogrulama_notu")
IMPORT_STRATEJILERI = ("mevcut", "dosya")
_METIN_SINIRI = {
    "source": 200, "target": 500, "kosul": 2000, "origin": 40, "kaynak_cumle": 2000,
    "inceleme": 20, "tur": 40, "tanim": 2000, "kosul_koken": 2000, "tanim_koken": 2000,
    "oneri_bolumleri": 20000, "durum": 20, "kapi": 200_000, "dogrulama": 20, "dogrulama_notu": 200_000,
}


def disa_aktar(book_slug: str) -> dict:
    """Kitabın sözlüğünü TAM kayıtlarıyla yedek sözlüğüne çevir (JSON'a hazır)."""
    satirlar = get_glossary_rows(book_slug)
    ekler_, yasaklar_ = ekler(book_slug), yasaklar(book_slug)
    return {
        "bicim": YEDEK_BICIMI,
        "surum": YEDEK_SURUMU,
        "book_slug": book_slug,
        "disa_aktarim_zamani": time.time(),
        "kayit_sayisi": len(satirlar),
        "kayitlar": [
            {**r, **ekler_.get(r["source"], {"yazimlar": [], "anlamlar": []}),
             "yasaklar": yasaklar_.get(r["source"], [])}
            for r in satirlar
        ],
        # GERİYE UYUM: eski okuyucu yalnız bu eşlemeyi okur.
        "terms": {r["source"]: r["target"] for r in satirlar},
    }


def _yedek_kaydi(ham) -> dict | None:
    """Dosyadan gelen tek kaydı doğrula; yalnız DOSYADA OLAN alanları döndür.

    "Alan yok" ile "alan null" AYRIDIR: `dosya` stratejisinde yok olan alan mevcut
    değeri korur, null olan temizler. Tip hatalı kayıt bütünüyle geçersizdir —
    yarım doğru bir kaydı yazmak, dosyanın geri kalanının da doğru olduğu
    izlenimini verirdi.
    """
    if not isinstance(ham, dict):
        return None
    kaynak = ham.get("source")
    if not isinstance(kaynak, str) or len(kaynak) > _METIN_SINIRI["source"]:
        return None
    kaynak = normalize_source(kaynak)
    if not kaynak:
        return None
    kayit: dict = {"source": kaynak}
    for alan in ("target", "kosul", "origin", "kaynak_cumle", "inceleme", "tur", "tanim", "kosul_koken",
                 "tanim_koken", "oneri_bolumleri", *ONAY_ALANLARI):
        if alan in ham:
            deger = ham[alan]
            if deger is not None and (not isinstance(deger, str) or len(deger) > _METIN_SINIRI[alan]):
                return None
            kayit[alan] = deger.strip() if isinstance(deger, str) else None
    if "created_at" in ham:
        deger = ham["created_at"]
        if deger is not None and (isinstance(deger, bool) or not isinstance(deger, (int, float))):
            return None
        kayit["created_at"] = float(deger) if deger is not None else None
    for alan in ("first_chapter", "surum"):
        if alan in ham:
            deger = ham[alan]
            if deger is not None and (isinstance(deger, bool) or not isinstance(deger, int)):
                return None
            kayit[alan] = deger
    # Kimlik yalnız BİÇİMİ doğruysa taşınır; bozuk bir kimlik yenisiyle değişir.
    kimlik = ham.get("kimlik")
    if isinstance(kimlik, str) and re.fullmatch(r"[0-9a-f]{8,32}", kimlik):
        kayit["kimlik"] = kimlik
    try:
        if "anlamlar" in ham:
            kayit["anlamlar"] = _anlam_listesi(None, [], ham["anlamlar"], None, None)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    if any(abs(a["ilk_bolum"] or 0) >= 2**63 for a in kayit.get("anlamlar", ())):  # SQLite tamsayı sınırı
        return None
    for alan in ("yazimlar", "yasaklar"):
        if alan in ham:
            deger = ham[alan] or []
            if not isinstance(deger, list) or not all(isinstance(y, str) for y in deger):
                return None
            kayit[alan] = [y.strip() for y in deger if fold_term(y)]
    return kayit


def ice_aktar(book_slug: str, kayitlar: list, strateji: str = "mevcut") -> dict:
    """Yedek kayıtlarını kitabın sözlüğüne yaz; sayımları döndür.

    `mevcut`: kayıtlı terim (yazım varyantı dahil) HİÇ değişmez, yalnız eksikler
    eklenir — sözlük kullanıcınındır. `dosya`: dosyadaki alanlar (ek anlam, öteki
    yazım ve yasak listeleri dahil) kayıtlı terimin üzerine yazılır (masaüstünde
    toplu düzeltip geri yüklemenin yolu); dosyada OLMAYAN alan korunur. Kayıtlı
    ad korunur, değişen yalnız alanlardır.

    Kayıttaki `kimlik` kitapta boştaysa korunur: silinip GERİ ALINAN terim aynı
    kimlikle döner ve geçmişi kopmaz.

    Tek bağlantı ve tek işlem: yüzlerce kayıtlık bir yedek yarım yazılmasın.
    """
    if strateji not in IMPORT_STRATEJILERI:
        raise ValueError(f"Bilinmeyen strateji: {strateji!r}")
    gecerli = [k for k in map(_yedek_kaydi, kayitlar) if k]
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        sonuc = _kayitlari_yaz(conn, book_slug, gecerli, strateji)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"gelen": len(kayitlar), **sonuc, "gecersiz": len(kayitlar) - len(gecerli)}


def _kayitlari_yaz(conn, book_slug: str, kayitlar: list[dict], strateji: str, *, geri_al: bool = False) -> dict:
    """`ice_aktar`ın yazan yarısı: doğrulanmış kayıtları çağıranın işlemine yazar. `geri_al`: kaydın onay
    hâli de yazılır; aday aday olarak, kural kural olarak döner."""
    sonuc = {"eklenen": 0, "guncellenen": 0, "atlanan": 0}
    mevcut = {
        fold_term(r["source"]): r
        for r in (
            dict(zip(_SATIR_ALANLARI, s))
            for s in conn.execute(
                f"SELECT {_SATIR_SUTUNLARI} FROM glossary WHERE book_slug = ?", (book_slug,)
            )
        )
    }
    kimlikler = {r["kimlik"] for r in mevcut.values()}
    kitap_surumu = None

    def surum_al() -> int:
        nonlocal kitap_surumu
        if kitap_surumu is None:
            kitap_surumu = _kitap_surumunu_artir(conn, book_slug)
        return kitap_surumu

    tur_al = functools.cache(lambda tur: _tur(tur, book_slug))  # her çağrı yeni bağlantı açar
    dosyada: set[str] = set()
    yazimlar: list[tuple[dict, list[str]]] = []
    for kayit in kayitlar:
        anahtar = fold_term(kayit["source"])
        if anahtar in dosyada:
            sonuc["atlanan"] += 1  # dosyada aynı terimin ikinci yazımı: ilki kazanır
            continue
        dosyada.add(anahtar)
        kayitli = mevcut.get(anahtar)
        if kayitli is None:
            yeni = {
                "source": kayit["source"],
                "target": kayit.get("target") or kayit["source"],  # boş = aynen koru
                "created_at": kayit.get("created_at") or time.time(),
                "origin": kayit.get("origin") or "import",
                "first_chapter": kayit.get("first_chapter"),
                "kosul": kayit.get("kosul") or None,
                "kaynak_cumle": kayit.get("kaynak_cumle") or None,
                "inceleme": kayit.get("inceleme") or None,
                "tur": tur_al(kayit.get("tur")),
                "tanim": kayit.get("tanim") or None,
                "kosul_koken": kayit.get("kosul_koken") or None,
                "tanim_koken": kayit.get("tanim_koken") or None,
                "oneri_bolumleri": kayit.get("oneri_bolumleri") or None,
                "kimlik": kayit.get("kimlik") if kayit.get("kimlik") not in kimlikler else None,
                "surum": (kayit.get("surum") or 0) + 1,
                "inceleme": kayit.get("inceleme") or None,  # içe aktarılan kayıt beklemez
                **({a: kayit.get(a) or None for a in ONAY_ALANLARI} if geri_al else {}),
            }
            satir = _satir_ekle(conn, book_slug, yeni)
            kimlikler.add(satir["kimlik"])
            _gecmise_yaz(conn, book_slug, "ekle", None, satir, "import", surum_al())
            mevcut[anahtar] = satir
            sonuc["eklenen"] += 1
        elif strateji == "dosya":
            degisen = {a: kayit.get(a) or None for a in ONAY_ALANLARI} if geri_al else {}
            for a in YEDEK_ALANLARI:
                if a not in kayit:
                    continue
                deger = kayit[a]
                if a == "target":
                    deger = deger or kayitli["source"]
                elif a in ("kosul", "kaynak_cumle", "origin", "inceleme", "tanim", "kosul_koken", "tanim_koken",
                           "oneri_bolumleri"):
                    deger = deger or None
                elif a == "tur":
                    deger = tur_al(deger)
                degisen[a] = deger
            satir = _satiri_guncelle(conn, book_slug, kayitli, degisen, "import", surum_al)
            sonuc["guncellenen"] += 1
        else:
            sonuc["atlanan"] += 1
            continue
        # Geri almada o türden eki olan kayda yazılmaz: geç ya da ikinci kez gelebilir, arada eklenen silinmesin.
        anlamlar, eski = kayit.get("anlamlar"), _anlamlar(conn, book_slug, satir["kimlik"])
        if anlamlar is not None and anlamlar != eski and not (geri_al and eski):
            satir = _anlamlari_degistir(conn, book_slug, satir, anlamlar)
        if "yasaklar" in kayit and not (geri_al and satir["source"] in _yasaklar(conn, book_slug)):
            _yasaklari_degistir(conn, book_slug, satir, kayit["yasaklar"])
        if "yazimlar" in kayit:
            yazimlar.append((satir, kayit["yazimlar"]))
    # Yazımlar en sonda, önce ayrılıp sonra bağlanır: dosyada başka kayda geçen yazım eskisinde kalmasın.
    if not geri_al:
        for satir, istenen in yazimlar:
            kalan = set(map(fold_term, istenen))
            for yazim in _yazimlar(conn, book_slug, satir["kimlik"]):
                if fold_term(yazim) not in kalan:
                    _yazim_ayir(conn, book_slug, _bul(conn, book_slug, satir["source"]), yazim, "import")
    for satir, istenen in yazimlar:
        for yazim in istenen:
            if fold_term(yazim) not in mevcut:  # bu arada ayrı kayıt olduysa ona dokunulmaz
                _yazim_bagla(conn, book_slug, satir["source"], yazim, "import")
    return sonuc


def semayi_hazirla() -> None:
    """Sözlük tablosunu ve sütunlarını oluştur/göç et (başka modülün işleminden önce)."""
    _connect().close()


def kitaba_tasi(conn: sqlite3.Connection, kaynak_slug: str, hedef_slug: str) -> dict[str, str]:
    """Bir kitabın sözlüğünü başka kitaba TAŞI (birleştirme), çağıranın bağlantısında.

    Eskiden `INSERT OR IGNORE ... SELECT source, target` idi: koşul ve köken
    sütunları kopyalanmıyordu, ve `(kitap, kaynak)` anahtarı birebir aynı olmayan
    bir YAZIM VARYANTI hedefte ikinci satır açıyordu. Hedefteki kayıt her zaman
    kazanır (kullanıcının oradaki düzenlemesi bozulmaz). Kimlik ve sürüm taşınır;
    kaynağın GEÇMİŞİ de hedefe geçer. Döner: hedefte zaten kayıtlı terimlerin kimlik
    eşlemesi {düşen kayıt: kalan kayıt} (`library.merge_books` öteki tablolarda kullanır).

    Commit ETMEZ: birleştirme bölümleri, alias'ları ve kitap satırını aynı işlemde
    değiştiriyor; sözlük taşıması onun parçasıdır. ÖN KOŞUL: çağıran, işlemi
    açmadan ÖNCE `semayi_hazirla()` çağırmış olmalı — tembel göç (ALTER TABLE)
    açık bir yazma işleminin içinden ikinci bağlantıyla yapılırsa kilitlenir.
    """
    satirlar = [
        dict(zip(_SATIR_ALANLARI, r))
        for r in conn.execute(
            f"SELECT {_SATIR_SUTUNLARI} FROM glossary WHERE book_slug = ? "
            "ORDER BY created_at IS NULL, created_at",
            (kaynak_slug,),
        )
    ]
    # Hedefte yalnız ONAYSIZ aday duran terimde kaynağın geçerli kaydı kalır: aday okurun kararı değildir.
    gecerli = {fold_term(s["source"]): s["kimlik"] for s in satirlar if s["durum"] != TUTULDU}
    dusen_aday = {
        r[1]: gecerli[fold_term(r[0])]
        for r in conn.execute("SELECT source, kimlik FROM glossary WHERE book_slug = ? AND durum = ?",
                              (hedef_slug, TUTULDU)) if fold_term(r[0]) in gecerli
    }
    conn.executemany("DELETE FROM glossary WHERE book_slug = ? AND kimlik = ?",
                     [(hedef_slug, k) for k in dusen_aday])
    hedefte = {
        fold_term(r[0])
        for r in conn.execute("SELECT source FROM glossary WHERE book_slug = ?", (hedef_slug,))
    }
    conn.execute(
        "UPDATE sozluk_gecmis SET book_slug = ? WHERE book_slug = ?", (hedef_slug, kaynak_slug)
    )
    tasinan = [s for s in satirlar if fold_term(s["source"]) not in hedefte]
    kitap_surumu = _kitap_surumunu_artir(conn, hedef_slug) if tasinan else None
    for satir in tasinan:
        hedefte.add(fold_term(satir["source"]))
        _satir_ekle(conn, hedef_slug, satir)
        _gecmise_yaz(conn, hedef_slug, "tasi", None, satir, "merge", kitap_surumu)
    tasinan_kimlikler = {x["kimlik"] for x in tasinan}
    for tablo in ("sozluk_yazim", "sozluk_anlam"):
        for satir in conn.execute(f"SELECT * FROM {tablo} WHERE book_slug = ?", (kaynak_slug,)).fetchall():
            if satir[1] in tasinan_kimlikler:
                conn.execute(
                    f"INSERT OR IGNORE INTO {tablo} VALUES ({', '.join('?' for _ in satir)})",
                    (hedef_slug, *satir[1:]),
                )
        conn.execute(f"DELETE FROM {tablo} WHERE book_slug = ?", (kaynak_slug,))
    conn.execute(
        "INSERT OR IGNORE INTO sozluk_red (book_slug, anahtar, source, target, zaman, grup) "
        "SELECT ?, anahtar, source, target, zaman, grup "
        "FROM sozluk_red WHERE book_slug = ?", (hedef_slug, kaynak_slug),
    )
    conn.execute("DELETE FROM sozluk_red WHERE book_slug = ?", (kaynak_slug,))
    # Yalnız kitaba EKLENEN görünür türler taşınır. Hazır türün kaynakta gizlenmesi ya da yeniden
    # adlandırılması taşınmaz: satırın yokluğu hedefte "varsayılan" demektir ve hedef kazanır.
    conn.execute(
        "INSERT INTO sozluk_tur (book_slug, kod, ad, gizli, created_at) "
        "SELECT ?, kod, ad, 0, created_at FROM sozluk_tur "
        f"WHERE book_slug = ? AND gizli = 0 AND kod NOT IN ({', '.join('?' for _ in TURLER)}) "
        "ON CONFLICT(book_slug, kod) DO UPDATE SET gizli = 0", (hedef_slug, kaynak_slug, *TURLER),
    )
    conn.execute("DELETE FROM sozluk_tur WHERE book_slug = ?", (kaynak_slug,))
    # VARLIK BAĞLARI: taşınan kaydın kimliği aynı kalır; hedefte ZATEN olan
    # kayda (kimliği farklı) düşen uçlar o kaydın kimliğine çevrilir. Çakışan
    # bağ hedefteki sürümüyle kalır (`OR IGNORE`).
    hedef_kimligi = {
        fold_term(r[0]): r[1]
        for r in conn.execute("SELECT source, kimlik FROM glossary WHERE book_slug = ?", (hedef_slug,))
    }
    kimlik_esle = {s["kimlik"]: hedef_kimligi.get(fold_term(s["source"]), s["kimlik"]) for s in satirlar}
    # Eski adreste bekleyen düzenleme hedefteki kaydı kendi gördüğü sürüm numarasıyla ezmesin.
    conn.executemany("UPDATE glossary SET surum = ? WHERE book_slug = ? AND kimlik = ? AND surum < ?",
                     [((s["surum"] or 1) + 1, hedef_slug, kimlik_esle[s["kimlik"]], (s["surum"] or 1) + 1)
                      for s in satirlar if kimlik_esle[s["kimlik"]] != s["kimlik"]])
    if _tablo_var(conn, "varlik_bag"):
        def esle(k):
            # Anlam düğümü (`abc#golge`) tabanı eşlenip eki korunarak taşınır.
            taban, ayrac, ek = k.partition("#")
            return kimlik_esle.get(taban, taban) + ayrac + ek

        for b in conn.execute("SELECT * FROM varlik_bag WHERE book_slug = ?", (kaynak_slug,)).fetchall():
            yeni_b = list(b)
            yeni_b[0] = hedef_slug
            yeni_b[1] = esle(b[1])
            yeni_b[3] = esle(b[3])
            if yeni_b[1] != yeni_b[3]:
                conn.execute(
                    f"INSERT OR IGNORE INTO varlik_bag VALUES ({', '.join('?' for _ in yeni_b)})", yeni_b
                )
        conn.execute("DELETE FROM varlik_bag WHERE book_slug = ?", (kaynak_slug,))
    if _tablo_var(conn, "varlik_deger"):
        for d in conn.execute("SELECT * FROM varlik_deger WHERE book_slug = ?", (kaynak_slug,)).fetchall():
            yeni_d = list(d)
            yeni_d[0] = hedef_slug
            yeni_d[1] = kimlik_esle.get(d[1], d[1])
            conn.execute(f"INSERT OR IGNORE INTO varlik_deger VALUES ({', '.join('?' for _ in yeni_d)})", yeni_d)
        conn.execute("DELETE FROM varlik_deger WHERE book_slug = ?", (kaynak_slug,))
    conn.execute("DELETE FROM glossary WHERE book_slug = ?", (kaynak_slug,))
    conn.execute(
        "INSERT INTO sozluk_surumu (book_slug, surum, bosalan) SELECT ?, 0, bosalan FROM sozluk_surumu WHERE book_slug = ? "
        "ON CONFLICT(book_slug) DO UPDATE SET bosalan = MAX(bosalan, excluded.bosalan)", (hedef_slug, kaynak_slug))
    conn.execute("DELETE FROM sozluk_surumu WHERE book_slug = ?", (kaynak_slug,))
    return {**{eski: yeni for eski, yeni in kimlik_esle.items() if eski != yeni}, **dusen_aday}


def delete_term(
    book_slug: str,
    source: str,
    taban_surum: int | None = None,
    yol: str = "manual",
    *, reddi_kaydet: bool = False, istek: str | None = None, yerine: list[str] | None = None,
) -> dict | None:
    """Terimi sil; silinen satırı TAM hâliyle döndür (yoksa None).

    Dönüş değeri GERİ ALMA içindir (`silmeyi_geri_al`): koşul + köken + KİMLİK +
    EKLER (ek anlam, öteki yazım, yasak karşılık) kaybolmaz. Yalnız
    karşılık geri gelseydi geri alınan kayıt "elle, şimdi eklendi" görünür ve
    prompt'taki bağlam kuralı sessizce yok olurdu.

    Eşleştirme `fold_term` ile: "OreEmpire" silme isteği "Ore Empire" kaydını
    bulur — `set_term` de aynı kuralla yazıyor. `taban_surum` verilirse ve kayıt
    o sürümde değilse `SurumCakismasi` fırlar (öteki cihazın düzeltmesi sessizce
    silinmesin). `istek`: okurun silmesinin numarası (`sozluk_silme`); `yerine`: bkz. `_yerine_gec`.
    """
    anahtar = normalize_source(source) or source
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        onceki = conn.execute("SELECT kayit, geri FROM sozluk_silme WHERE istek = ?", (istek,)).fetchone()
        if onceki:  # aynı silme ikinci kez geldi ya da okur geri aldı
            conn.rollback()
            return json.loads(onceki[0]) if onceki[0] and onceki[1] is None else None
        bulunan = _bul(conn, book_slug, anahtar)
        taban_surum = _yerine_gec(conn, book_slug, yerine, bulunan, taban_surum)
        if bulunan is None:
            # Silinmek istenen kayıt zaten yok: zaman aşımından sonra yinelenen silme
            # (ya da öteki cihazın silmesi) istenen sonuca ulaşmıştır, çakışma değil.
            conn.commit()  # `yerine`deki iptaller kalsın
            return None
        _tabani_denetle(bulunan, taban_surum)
        silinen = {
            **bulunan,
            "anlamlar": _anlamlar(conn, book_slug, bulunan["kimlik"]),
            "yazimlar": _yazimlar(conn, book_slug, bulunan["kimlik"]),
            "yasaklar": _yasaklar(conn, book_slug).get(bulunan["source"], []),
        }
        if reddi_kaydet:
            # Silme ve kalıcı ret AYNI kilit/işlemde: aradaki boşlukta çeviri
            # adayı yeniden ekleyemez. Alternatif yazımlar da reddedilir.
            red_zamani = time.time()
            red_grubu = uuid.uuid4().hex  # aynı ret işlemi, saat çözünürlüğünden bağımsız
            for ad in [bulunan["source"], *_yazimlar(conn, book_slug, bulunan["kimlik"])]:
                conn.execute(
                    "INSERT OR REPLACE INTO sozluk_red (book_slug, anahtar, source, target, zaman, grup) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (book_slug, fold_term(ad), ad, bulunan["target"], red_zamani, red_grubu),
                )
        conn.execute(
            "DELETE FROM glossary WHERE book_slug = ? AND source = ?",
            (book_slug, bulunan["source"]),
        )
        # Alternatif yazım, ek anlam, yasak ve VARLIK BAĞLARI kimliğe bağlı: kayıtla
        # birlikte gider. `silinen` ilk üçünü taşır; varlık bağları geri gelmez.
        _varlik_baglarini_sil(conn, book_slug, bulunan["kimlik"])
        for tablo in ("sozluk_yazim", "sozluk_anlam", "sozluk_yasak"):
            conn.execute(
                f"DELETE FROM {tablo} WHERE book_slug = ? AND kimlik = ?",
                (book_slug, bulunan["kimlik"]),
            )
        _gecmise_yaz(conn, book_slug, "sil", bulunan, None, yol,
                     _kitap_surumunu_artir(conn, book_slug, bulunan["surum"]))
        if istek:
            conn.execute("INSERT INTO sozluk_silme (istek, book_slug, kayit) VALUES (?, ?, ?)",
                         (istek, book_slug, json.dumps(silinen, ensure_ascii=False)))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
    return silinen


def silmeyi_geri_al(book_slug: str, source: str, istek: str | None = None,
                    kayit: dict | None = None) -> tuple[dict | None, int | None]:
    """Okurun geri aldığı silme. Döner: (terimin son hâli ya da None, arkadan gelen düzenlemenin tabanı).

    Silinen kayıt silmenin numarasından (`istek`) bulunur, ada göre ARANMAZ: aynı adla daha önce silinmiş ya da
    reddedilmiş kayıt geri gelmesin. Silme hiç ulaşmadıysa terime dokunulmaz; numara geri alınmış sayıldığı için
    yolda kalan silme sonradan gelse de silmez. `kayit`: numarasız silmenin (inceleme reddi, eski istemcinin
    kuyruğu) istemcideki kaydı.

    Taban (`sozluk_silme.geri`): geri yazılan kaydın sürümü; yerinde okurun görmediği bir kayıt duruyorsa 0
    ("kayıt YOK sanıyorum", çakışır). Silme ulaşmadıysa None: istemcinin gördüğü sürüm geçerli."""
    source = normalize_source(source) or source
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        silinen, taban = conn.execute(
            "SELECT kayit, geri FROM sozluk_silme WHERE istek = ?", (istek,)).fetchone() or (None, None)
        if silinen:
            kayit = json.loads(silinen)
        elif kayit is not None:
            kayit = _yedek_kaydi(kayit)
            if kayit is None:
                raise ValueError("Silinen kayıt geri yazılamadı: alanlarından biri geçersiz.")
        mevcut = _bul(conn, book_slug, source)
        # Yerinde yalnız onaysız aday varsa üstüne yazılır. Okurun bu arada yazdığı kayda ve silinenin
        # kendisine (istek ikinci kez geldi) dokunulmaz.
        if kayit and taban is None and (mevcut is None or (
                mevcut["origin"] == "auto" and mevcut["inceleme"] != "onaylandi"
                and mevcut["kimlik"] != kayit.get("kimlik"))):
            _kayitlari_yaz(conn, book_slug, [kayit], "dosya", geri_al=True)
            mevcut = _bul(conn, book_slug, source)
            taban = mevcut["surum"]
        taban = taban or 0
        if istek:
            conn.execute("INSERT INTO sozluk_silme (istek, book_slug, geri) VALUES (?, ?, ?) "
                         "ON CONFLICT (istek) DO UPDATE SET geri = excluded.geri", (istek, book_slug, taban))
        conn.commit()
        return mevcut, taban if kayit else None
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _tablo_var(conn, ad: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (ad,)
    ).fetchone() is not None


def _varlik_baglarini_sil(conn, book_slug: str, kimlik: str) -> None:
    """Düğümü silinen bağlar (`varlik_grafigi`). Tablo henüz yoksa iş yok —
    sözlük modülü grafik şemasını kurmaz (sahibi `varlik_grafigi`)."""
    if _tablo_var(conn, "varlik_bag"):
        conn.execute(
            "DELETE FROM varlik_bag WHERE book_slug = ? AND (kaynak_kimlik = ? OR hedef_kimlik = ? "
            "OR kaynak_kimlik LIKE ? OR hedef_kimlik LIKE ?)",
            (book_slug, kimlik, kimlik, kimlik + "#%", kimlik + "#%"),
        )
    if _tablo_var(conn, "varlik_deger"):
        conn.execute("DELETE FROM varlik_deger WHERE book_slug = ? AND kimlik = ?", (book_slug, kimlik))


# Yazım varyantı ayırıcıları. Aynı özel ad metinde "Ore Empire", "OreEmpire",
# "Ore-Empire" diye geçebiliyor; bunlar TEK terimdir.
_FOLD_SEP_RE = re.compile(r"[\s\-_'’.·]+")


def fold_term(name: str) -> str:
    """Terimi yazım varyantından bağımsız KARŞILAŞTIRMA anahtarına indirger.

    ``Ore Empire`` · ``OreEmpire`` · ``ore-empire`` · ``ORE  EMPIRE`` → ``oreempire``.

    Yalnız karşılaştırma içindir; sözlükte SAKLANAN anahtar `normalize_source`
    çıktısıdır (kullanıcı ekranda okunaklı yazımı görmeli). Bu ayrım olmadan aynı
    ad iki satır olur ve karşılıkları ayrışır.
    """
    return _FOLD_SEP_RE.sub("", (name or "").strip()).casefold()


def normalize_source(name: str) -> str:
    """Terimi sözlük anahtarı hâline getir: çevresel noktalama + iyelik eki atılır.

    Model bazen ismi cümledeki çekimli hâliyle döndürüyor (``Sunny's``, ``"Nephis"``).
    Kök hâle indirgemezsek aynı karakter sözlükte iki satır olur ve karşılıkları
    ayrışır. Çeviri tarafı eki kendisi getirdiğinden anahtar kök olmalı.
    """
    term = (name or "").strip().strip("\"'“”‘’()[]{}.,;:!?")
    for suffix in ("'s", "’s", "s'", "s’"):
        if len(term) > len(suffix) + 1 and term.endswith(suffix):
            return term[: -len(suffix)].strip()
    return term


def _oneri_bolumu_ekle(conn, book_slug: str, anahtarlar: set[str], chapter_no: int) -> None:
    """Zaten tutulan otomatik aday başka bir bölümde yeniden önerildi: bölümü say (prompt alanı değil,
    sürüm artmaz, geçmişe yazılmaz)."""
    if not anahtarlar:
        return
    for source, liste in conn.execute(
            "SELECT source, oneri_bolumleri FROM glossary WHERE book_slug = ? AND origin = 'auto'"
            " AND durum = ? AND oneri_bolumleri IS NOT NULL", (book_slug, TUTULDU)).fetchall():
        if fold_term(source) not in anahtarlar:
            continue
        try:
            bolumler = json.loads(liste)
        except (TypeError, ValueError):
            continue
        if chapter_no not in bolumler:
            conn.execute("UPDATE glossary SET oneri_bolumleri = ? WHERE book_slug = ? AND source = ?",
                         (json.dumps(sorted([*bolumler, chapter_no])), book_slug, source))


def merge_terms(
    book_slug: str,
    mapping: dict[str, str] | None,
    origin: str = "auto",
    chapter_no: int | None = None,
    cumleler: dict[str, str] | None = None,
    tur: str | None = None,
) -> dict[str, str]:
    """Otomatik algılanan terimleri (kaynak -> karşılık) ekle.

    Kayıtlı terime DOKUNULMAZ: kullanıcının elle yazdığı karşılık ASLA ezilmez —
    sözlük kullanıcınındır, otomatik algılama yalnız BOŞLUĞU doldurur. Anahtar
    `normalize_source` ile kök hâline indirilir (çekim eki/noktalama atılır) ve
    "zaten kayıtlı mı" kararı `fold_term` ile verilir (yazım varyantı sayılmaz),
    yoksa aynı terim iki satır olur ve karşılıkları ayrışır.

    Döner: FİİLEN eklenenler (zaten kayıtlı olanlar hariç) — okuyucudaki bölüm
    künyesi bunu gösterir.

    `origin`/`chapter_no` köken sütunlarına yazılır: "bu karşılığı model mi yazdı,
    hangi bölümde" sorusu eskiden cevapsızdı ve yanlış bir otomatik karşılık
    görüldüğünde kaynağı izlenemiyordu. Her ekleme geçmişe de yazılır.
    """
    if not mapping:
        return {}
    seen: dict[str, str] = {}
    gorulen: set[str] = set()
    for raw_kaynak, raw_hedef in mapping.items():
        term = normalize_source(raw_kaynak)
        hedef = (raw_hedef or "").strip() or term  # boş karşılık = aynen koru
        if not term:
            continue
        anahtar = fold_term(term)
        if anahtar not in gorulen:  # aynı yanıtta "Ore Empire" + "OreEmpire" gelebilir
            gorulen.add(anahtar)
            seen[term] = hedef
    if not seen:
        return {}
    from . import sozluk_kapi  # döngüsel içe aktarma: sozluk_kapi glossary'yi kullanır

    # Sıradan sözcük taraması kitabın bütün kaynak metnine bakar: yazma kilidinden ÖNCE.
    # Okuma yolu sayacı BEKLEMEZ (hazır değilse arka planda kurulur); karar zaten
    # `dogrulama_yaz`ta, sayacı bekleyerek verilir (önce-bekleme politikası).
    genel_adaylar = (sozluk_kapi.genel_sozcukler(book_slug, seen, bekle=False)
                     if origin == "auto" else {})
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        # Karşılaştırma `fold_term` üzerinden: kayıtlı terimin YAZIM VARYANTI yeni
        # satır açmamalı. Okuma yazma kilidi ALINDIKTAN sonra yapılır: eşzamanlı
        # iki çeviri aynı terimi iki kez eklemesin.
        mevcut = {
            fold_term(r[0])
            for r in conn.execute(
                "SELECT source FROM glossary WHERE book_slug = ?", (book_slug,)
            )
        }
        # Onaylı ALTERNATİF YAZIM zaten kayıtlı terimdir; REDDEDİLEN aday bir daha
        # önerilmez (kullanıcı bir kez "hayır" dedi).
        mevcut |= {
            r[0] for r in conn.execute(
                "SELECT anahtar FROM sozluk_yazim WHERE book_slug = ? UNION "
                "SELECT anahtar FROM sozluk_red WHERE book_slug = ?", (book_slug, book_slug),
            )
        }
        # Ret ZARARSIZ varyantları da kapsar: 'Lost' reddedilince 'The Lost',
        # 'Temple of the Chalice' reddedilince 'Temple of Chalice' geri gelmemeli.
        red_varyant = {
            sozluk_kapi.varyant_anahtari(r[0]) for r in conn.execute(
                "SELECT source FROM sozluk_red WHERE book_slug = ?", (book_slug,))
        }
        eklenecek = {k: h for k, h in seen.items()
                     if fold_term(k) not in mevcut
                     and sozluk_kapi.varyant_anahtari(k) not in red_varyant}
        if origin == "auto" and isinstance(chapter_no, int):
            _oneri_bolumu_ekle(conn, book_slug, {fold_term(k) for k in seen if k not in eklenecek}, chapter_no)
        etkili: dict[str, str] = {}
        if eklenecek:
            simdi = time.time()
            kitap_surumu = None  # elenen birleşimler sözlük sürümünü değiştirmez
            # YAZMA KAPISI yalnız OTOMATİK adaylara uygulanır: elle ve içe aktarma
            # yolu kullanıcının iradesidir (bkz. `sozluk_kapi`).
            kapi = _kapi_baglami(conn, book_slug) if origin == "auto" else None
            for k, h in eklenecek.items():
                nedenler: list[dict] = []
                if kapi is not None:
                    if (kapi["modul"].rutbe_sinif_birlesimi(k, h, kapi["satirlar"], book_slug, tur)
                            or kapi["modul"].parcali_ad(k, h, kapi["satirlar"])):
                        continue
                    sonuc = kapi["modul"].kapi_denetle(
                        k, h, kapi["satirlar"], kapi["yasaklar"], kapi["politikalar"], tur,
                        genel=genel_adaylar.get(k),
                    )
                    if sonuc["yazim_of"] and not sonuc["nedenler"]:
                        # Mevcut kaydın yazım varyantı: ayrı satır AÇILMAZ, kayda
                        # alternatif yazım olarak bağlanır ve onun karşılığını alır.
                        _yazim_bagla(conn, book_slug, sonuc["yazim_of"], k, origin)
                        continue
                    nedenler = sonuc["nedenler"]
                # Köken cümlesi ILK görülen hâlinde kalır — "ilk nerede geçti"
                # sorusunun cevabı sonraki bölümlerde değişmemeli.
                if kitap_surumu is None:
                    kitap_surumu = _kitap_surumunu_artir(conn, book_slug)
                satir = _satir_ekle(conn, book_slug, {
                    "source": k, "target": h, "created_at": simdi, "origin": origin,
                    "first_chapter": chapter_no, "kaynak_cumle": (cumleler or {}).get(k),
                    "inceleme": "bekliyor" if origin == "auto" else None, "tur": tur,
                    # ÖNCE BEKLEME yalnız OTOMATİK adaylar içindir: kullanıcının içe aktardığı ya
                    # da elle birleştirdiği kayıt onun iradesidir, bekletilmez.
                    "durum": TUTULDU if nedenler or (origin == "auto" and bekleme_acik()) else None,
                    "kapi": json.dumps(nedenler, ensure_ascii=False) if nedenler else None,
                    "oneri_bolumleri": (json.dumps([chapter_no]) if origin == "auto"
                                        and isinstance(chapter_no, int) else None),
                })
                _gecmise_yaz(conn, book_slug, "ekle", None, satir, origin, kitap_surumu)
                if kapi is not None:
                    kapi["satirlar"].append(satir)  # aynı yanıttaki ikinci aday bunu görsün
                if satir.get("durum") is None:
                    etkili[k] = h
        conn.commit()
        # Döner: FİİLEN etkili olanlar. Tutulan aday prompt'a girmediği için künyede
        # "eklendi" denmez; inceleme listesinde sebebiyle görünür.
        return etkili
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _kapi_baglami(conn: sqlite3.Connection, book_slug: str) -> dict:
    """Kapının ihtiyaç duyduğu kitap durumu, AÇIK işlemin bağlantısından okunur
    (eşzamanlı iki çeviri aynı anda eklerken ikisi de güncel sözlüğü görsün)."""
    from . import sozluk_kapi  # döngüsel içe aktarma: sozluk_kapi glossary'yi kullanır

    satirlar = [
        dict(zip(_SATIR_ALANLARI, r))
        for r in conn.execute(f"SELECT {_SATIR_SUTUNLARI} FROM glossary WHERE book_slug = ?", (book_slug,))
    ]
    return {
        "modul": sozluk_kapi,
        "satirlar": satirlar,
        "yasaklar": _yasaklar(conn, book_slug),
        "politikalar": _politikalar(conn, book_slug),
    }


def _yazim_bagla(conn, book_slug: str, kaynak: str, yazim: str, yol: str) -> bool:
    """Otomatik adayı mevcut kayda alternatif yazım olarak bağla (yazım boştaysa)."""
    anahtar = fold_term(yazim)
    satir = _bul(conn, book_slug, kaynak)
    if satir is None or conn.execute(
        "SELECT 1 FROM sozluk_yazim WHERE book_slug = ? AND anahtar = ?", (book_slug, anahtar)
    ).fetchone():
        return False
    conn.execute(
        "INSERT INTO sozluk_yazim (book_slug, kimlik, yazim, anahtar) VALUES (?, ?, ?, ?)",
        (book_slug, satir["kimlik"], yazim, anahtar),
    )
    _kayit_degisti(conn, book_slug, satir, "yazim", {"yazim_eklendi": yazim}, yol=yol)
    return True


def ornek_doldur(book_slug: str, source: str, cumle: str | None, bolum: int | None) -> bool:
    """Okurken eklenen terimin KÖKENİNİ (cümle + bölüm) YALNIZ boşsa yaz.

    Elle eklenen kayıtta köken hiç yoktu: sözlük ekranındaki "BÖLÜM N" bağlantısı
    ve köken cümlesi yalnız otomatik kayıtlarda çıkıyordu. Okuma panelinden
    eklenen terimin geldiği bölüm ve cümle bilinir; kaydedilmemesi bilgi kaybıdır.
    "İlk boş olana yaz" kuralı `merge_terms` ile aynı: köken "ilk nerede görüldü"
    sorusunun cevabıdır, sonraki düzeltmeler onu değiştirmez. Eşleştirme
    `fold_term` ile (yazım varyantı aynı kayıttır).
    """
    anahtar = fold_term(normalize_source(source) or source)
    cumle = (cumle or "").strip()[: _METIN_SINIRI["kaynak_cumle"]]
    conn = _connect()
    try:
        bulunan = next(
            (
                r[0]
                for r in conn.execute("SELECT source FROM glossary WHERE book_slug = ?", (book_slug,))
                if fold_term(r[0]) == anahtar
            ),
            None,
        )
        if bulunan is None:
            return False
        degisen = 0
        if cumle:
            degisen += conn.execute(
                "UPDATE glossary SET kaynak_cumle = ? WHERE book_slug = ? AND source = ? "
                "AND (kaynak_cumle IS NULL OR kaynak_cumle = '')",
                (cumle, book_slug, bulunan),
            ).rowcount
        if isinstance(bolum, int) and not isinstance(bolum, bool):
            degisen += conn.execute(
                "UPDATE glossary SET first_chapter = ? WHERE book_slug = ? AND source = ? "
                "AND first_chapter IS NULL",
                (bolum, book_slug, bulunan),
            ).rowcount
        conn.commit()
        return degisen > 0
    finally:
        conn.close()


def set_kaynak_cumle(book_slug: str, source: str, cumle: str | None) -> bool:
    """Kaydın köken cümlesini YALNIZ boşsa yazar; doldurulduysa döner True.

    "İlk boş olana yaz" kuralı `merge_terms`in `INSERT OR IGNORE` davranışıyla
    aynı: köken "ilk nerede gördük" sorusunun cevabıdır ve sonradan gelen bir
    geçiş onu değiştirmemeli.
    """
    cumle = (cumle or "").strip()
    if not cumle:
        return False
    conn = _connect()
    try:
        cur = conn.execute(
            "UPDATE glossary SET kaynak_cumle = ? WHERE book_slug = ? AND source = ? "
            "AND (kaynak_cumle IS NULL OR kaynak_cumle = '')",
            (cumle, book_slug, source),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def merge_names(
    book_slug: str,
    names: list[str] | None,
    origin: str = "auto",
    chapter_no: int | None = None,
    cumleler: dict[str, str] | None = None,
) -> dict[str, str]:
    """Otomatik algılanan İNGİLİZCE KALACAK adları ekle (yalnız KARAKTER adları).

    Lonca/yer gibi diğer özel adlar Türkçe'ye çevrilir ve `merge_terms` ile
    karşılığıyla yazılır — İngilizce kalan tek sınıf kişi adlarıdır.


    Karşılık = kaynağın kendisi (`X -> X`): çeviride İngilizce yazımıyla durur,
    yalnız Türkçe eki alır. Döner: fiilen eklenenler.
    """
    return merge_terms(
        book_slug, {ad: ad for ad in (names or []) if ad}, origin, chapter_no,
        cumleler, tur="kisi",
    )


# ---------- yakın terim uyarısı (yazım hatası olabilecek çiftler) ----------
# Gerçek vaka: aynı varlık kaynak sitede bazı bölümlerde `Orc Empire`, bazılarında
# `Ore Empire` yazılmıştı; yalnız yanlış yazım sözlükte kayıtlı olduğu için 157
# geçişin olduğu 29 bölümde sözlük hiç devreye girmemişti.
#
# OTOMATİK BİRLEŞTİRME YOK — aynı örnek neden birleştirilmemesi gerektiğini de
# gösteriyor: `ore` (maden damarı) romanda gerçek anlamıyla da geçiyor, tek harf
# farkı gerçek bir anlam farkı olabilir. Karar kullanıcınındır; bu yalnız uyarı.


def _fark_yeri(a: str, b: str) -> tuple[int, str] | None:
    """İki dizi arasında TEK karakterlik fark varsa (indis, tür); yoksa None."""
    if a == b or abs(len(a) - len(b)) > 1:
        return None
    if len(a) == len(b):
        farklar = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        return (farklar[0], "degisim") if len(farklar) == 1 else None
    kisa, uzun = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(kisa) and kisa[i] == uzun[i]:
        i += 1
    return (i, "ekleme") if kisa[i:] == uzun[i + 1:] else None


def _cogul_cifti(a: str, b: str) -> bool:
    """`evilbeast` / `evilbeasts` gibi tekil-çoğul çifti mi (MEŞRU, uyarı değil)?"""
    kisa, uzun = (a, b) if len(a) < len(b) else (b, a)
    return uzun in (kisa + "s", kisa + "e")


def yakin_terimler(book_slug: str) -> list[tuple[str, str]]:
    """Yazım hatası olabilecek terim çiftleri (tek karakter farklı), gürültü elenmiş.

    Ham "tek karakter farkı" ölçütü KULLANILAMAZ: gerçek sözlükte 21 çift buldu
    ve 14'ü meşrudu — tekil/çoğul (`Evil Beast` / `Evil Beasts`, ki desen zaten
    çoğulu yakalıyor) ve rakam farkı (`Tier 2` / `Tier 3`). Uyaran her şeye
    uyaran bir kapı görmezden gelinir, o yüzden ikisi de elenir. Kalanlar insan
    gözü istiyor (`Orc Empire`/`Ore Empire`, `Yi Jin-Ho`/`Yu Jin-Ho`).

    Karşılaştırma `fold_term` üzerinden — yazım varyantı zaten tek terimdir ve
    `merge_terms`/`set_term` onu ayrı satır açtırmaz; buraya düşmemeli.

    Çift ölçütü kapınınkiyle TEK (`sozluk_kapi._tek_harf_yakin`), kısa ad sınırı
    dahil. Ayrı bir kopya tutulunca kapının ölçerek susturduğu kısa çiftler
    (`Shell`/`Spell`, `Abel`/`Obel`) inceleme listesinde geri geliyordu
    (shadow-slave 975, 2026-10-12).
    """
    from . import sozluk_kapi

    satirlar = [(s, fold_term(s)) for s in get_glossary(book_slug)]
    # Her çifti denemek (n²) sunucuda (e2-micro, 855 kayıt) 7 sn sürüyor ve inceleme
    # listesini arayüzün 8 sn'lik sınırının üstüne itiyordu. Tek karakter farklı iki
    # dizi, bir karakteri silinmiş hâllerinden birini PAYLAŞIR (değişimde aynı indis
    # silinir; eklemede kısa olan, uzunun silinmiş hâlidir). Yalnız bu adaylar denenir;
    # sıra eski taramayla aynıdır.
    kovalar: dict[str, list[int]] = defaultdict(list)
    for i, (_kaynak, f) in enumerate(satirlar):
        for anahtar in {f} | {f[:k] + f[k + 1:] for k in range(len(f))}:
            kovalar[anahtar].append(i)
    adaylar = {cift for kova in kovalar.values() for cift in combinations(kova, 2)}
    ciftler: list[tuple[str, str]] = []
    for i, j in sorted(adaylar):
        (kaynak_a, fa), (kaynak_b, fb) = satirlar[i], satirlar[j]
        if sozluk_kapi._tek_harf_yakin(fa, fb):
            ciftler.append((kaynak_a, kaynak_b))
    return ciftler


# ---------- bakım raporları (scripts/sozluk_gozden_gecir.py) ----------
# Hepsi ÇEVRİMDIŞI: saf SQLite sorgusu, model çağrısı yok. Hiçbiri otomatik
# değiştirmez — sözlük kullanıcınındır, bunlar yalnız "şuraya bak" der.

# Ortak kelime gruplamasında anlam taşımayan kelimeler.
_DURAK_KELIMELER = {"of", "the", "a", "an", "and", "de", "da", "ve"}


def _kelimeler(terim: str) -> list[str]:
    """Terimi karşılaştırılabilir kelimelere ayırır (`fold_term` ile aynı ayırıcılar).

    `translate._term_parts` daha zengin (CamelCase de böler) ama translate bu
    modülden import ediyor — ters yönde bağımlılık döngü yaratırdı. Buradaki
    sezgisel için basit bölme yeterli.
    """
    return [p for p in _FOLD_SEP_RE.split((terim or "").strip()) if p]


def karsilik_cakismalari(book_slug: str) -> list[tuple[str, list[str]]]:
    """Aynı Türkçe karşılığa giden FARKLI kaynaklar.

    Kasıtlı olabilir (`Orc Empire` ve `Ore Empire` aynı varlığın iki yazımı,
    ikisi de `Ork İmparatorluğu`ya bağlandı) ya da hata olabilir — iki ayrı
    şeyin aynı karşılığı alması onları çeviride ayırt edilemez kılar. Karar
    kullanıcınındır; bu yalnız rapordur.

    İngilizce korunan kayıtlar (`X -> X`) DIŞARIDA: karşılıkları zaten kaynağın
    kendisi olduğu için çakışma kavramı onlar için anlamsız.
    """
    gruplar: dict[str, list[str]] = {}
    for kaynak, hedef in get_glossary(book_slug).items():
        if fold_term(kaynak) == fold_term(hedef or ""):
            continue
        gruplar.setdefault(fold_term(hedef or ""), []).append(kaynak)
    return [(h, sorted(k)) for h, k in gruplar.items() if len(k) > 1]


def kardes_tutarsizliklari(book_slug: str) -> list[tuple[str, list[tuple[str, str]]]]:
    """Ortak kaynak kelimesi taşıyan terimlerde büyük-harf stili AYRIŞMASI.

    Vaka: `Star-Moon Kingdom -> Yıldız-Ay Krallığı` yanında
    `Star-Moon City -> yıldız ay şehri` (küçük harf, tiresiz). Aynı ad ailesi,
    farklı yazım — cümle içinde biri özel ad gibi, öteki cins isim gibi okunur.

    Tel tuzağıdır: yazılmış hatayı bulur, ama asıl işi otomatik eklemenin
    ileride yenisini yazmasını GÖRÜNÜR kılmaktır. Ölçüm günü (2026-08-23) gerçek
    sözlükte 0 bulgu verdi — o gün vakalar zaten elle temizlenmişti.
    """
    sozluk = get_glossary(book_slug)
    gruplar: dict[str, list[tuple[str, str]]] = {}
    for kaynak, hedef in sozluk.items():
        if not hedef or fold_term(kaynak) == fold_term(hedef):
            continue  # İngilizce korunanda büyük-harf stili kaynağın kendisidir
        for kelime in _kelimeler(kaynak):
            anahtar = kelime.casefold()
            if len(anahtar) >= 3 and anahtar not in _DURAK_KELIMELER:
                gruplar.setdefault(anahtar, []).append((kaynak, hedef))
    # Aynı terim ailesi birden çok ortak kelime altında görünür ("Star-Moon
    # Kingdom" / "Star-Moon City" hem `star` hem `moon` grubunda). Aynı bulguyu
    # iki kez söyleyen rapor gürültüdür; üye kümesi başına TEK kayıt tutulur.
    out: list[tuple[str, list[tuple[str, str]]]] = []
    gorulen: set[frozenset[str]] = set()
    for kelime, uyeler in sorted(gruplar.items()):
        if len(uyeler) < 2:
            continue
        if len({u[1][:1].isupper() for u in uyeler}) < 2:
            continue
        imza = frozenset(u[0] for u in uyeler)
        if imza in gorulen:
            continue
        gorulen.add(imza)
        out.append((kelime, sorted(uyeler)))
    return out


# ---------- 4. aşama: tür, inceleme, ret, alternatif yazım, ek anlam ----------
TURLER = ("kisi", "yer", "orgut", "rutbe", "yetenek", "nesne", "diger")
# translate.EK_ANLAM_ISARETI ile AYNI olmalı (glossary translate'i içe aktarmıyor:
# döngüsel içe aktarma olurdu). `tests/test_sozluk_ekleri.py` eşitliği tutar.
EK_ANLAM_ISARETI = "BAŞKA ANLAM:"
# translate.YASAK_ISARETI ile AYNI olmalı (aynı gerekçe; `tests/test_sozluk_kapi.py`).
YASAK_ISARETI = "YASAK KARŞILIK:"


TUR_ADLARI = {"kisi": "Kişi", "yer": "Yer", "orgut": "Örgüt", "rutbe": "Rütbe",
              "yetenek": "Yetenek", "nesne": "Nesne", "diger": "Diğer"}
OZEL_TUR_MAX = 30


def _tur(tur: str | None, book_slug: str | None = None) -> str | None:
    """Tanınmayan tür sessizce None olur (serbest metin prompt'a girmese de listeyi kirletmesin).

    `book_slug` verilirse kitabın tür listesi esas alınır: özel türler tanınır, o kitapta
    SİLİNMİŞ hazır tür tanınmaz. Model doğrulaması kitabı vermez ve yalnız hazır kod önerir;
    o yolun sonucu da `tanim_yaz` içinde kitabın listesinden geçer."""
    tur = (tur or "").strip()
    if not tur:
        return None
    if book_slug is None:
        return tur if tur in TURLER else None
    return tur if tur in {t["kod"] for t in turler(book_slug)} else None


def turler(book_slug: str) -> list[dict]:
    """Kitabın tür listesi: [{kod, ad, ozel}] — gizlenen hazır türler hariç."""
    conn = _connect()
    try:
        satirlar = {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT kod, ad, gizli FROM sozluk_tur WHERE book_slug = ? ORDER BY created_at, kod", (book_slug,)
        )}
    finally:
        conn.close()
    out = []
    for kod in TURLER:
        ad, gizli = satirlar.get(kod, (None, 0))
        if not gizli:
            out.append({"kod": kod, "ad": ad or TUR_ADLARI[kod], "ozel": False})
    for kod, (ad, gizli) in satirlar.items():
        if kod not in TURLER and not gizli:
            out.append({"kod": kod, "ad": ad or kod, "ozel": True})
    return out


def _ad_temizle(ad: str) -> str:
    ad = " ".join((ad or "").split())
    if not ad:
        raise ValueError("Tür adı boş olamaz.")
    if len(ad) > OZEL_TUR_MAX:
        raise ValueError(f"Tür adı en fazla {OZEL_TUR_MAX} karakter olabilir.")
    return ad


def tur_ekle(book_slug: str, ad: str) -> str:
    """Kitaba tür ekle; kodunu döndürür. Görünen bir türle aynı adı taşıyorsa o tür döner
    (iki "Klan" oluşmaz). Silinmiş hazır türün adı yazılırsa o tür GERİ GELİR."""
    ad = _ad_temizle(ad)
    katla = ad.casefold()
    for t in turler(book_slug):
        if t["ad"].casefold() == katla:
            return t["kod"]
    conn = _connect()
    try:
        for kod, varsayilan in TUR_ADLARI.items():  # silinmiş hazır tür: geri getir
            if katla in (kod, varsayilan.casefold()):
                conn.execute(
                    "INSERT INTO sozluk_tur (book_slug, kod, ad, gizli, created_at) VALUES (?, ?, ?, 0, ?) "
                    "ON CONFLICT(book_slug, kod) DO UPDATE SET gizli = 0", (book_slug, kod, ad, time.time()))
                conn.commit()
                return kod
        kod = ad
        while conn.execute("SELECT 1 FROM sozluk_tur WHERE book_slug = ? AND kod = ?", (book_slug, kod)).fetchone():
            kod += "_"  # eski, gizlenmiş bir özel türün kodu: yeni türe çakışmasın
        conn.execute("INSERT INTO sozluk_tur (book_slug, kod, ad, gizli, created_at) VALUES (?, ?, ?, 0, ?)",
                     (book_slug, kod, ad, time.time()))
        conn.commit()
        return kod
    finally:
        conn.close()


def tur_adlandir(book_slug: str, kod: str, ad: str) -> bool:
    """Türün görünen adını değiştir (kod ve kayıtların türü aynı kalır). Tür yoksa False."""
    ad = _ad_temizle(ad)
    mevcut = {t["kod"]: t for t in turler(book_slug)}
    if kod not in mevcut:
        return False
    if any(t["ad"].casefold() == ad.casefold() and k != kod for k, t in mevcut.items()):
        raise ValueError(f"'{ad}' adında başka bir tür var.")
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO sozluk_tur (book_slug, kod, ad, gizli, created_at) VALUES (?, ?, ?, 0, ?) "
            "ON CONFLICT(book_slug, kod) DO UPDATE SET ad = excluded.ad", (book_slug, kod, ad, time.time()))
        conn.commit()
        return True
    finally:
        conn.close()


def tur_sil(book_slug: str, kod: str) -> int | None:
    """Türü bu kitapta sil; o türdeki kayıtların türü boşalır (kayıtlar SİLİNMEZ). Kaç kaydın
    türünün boşaldığını döndürür; tür yoksa None. Hazır tür gizlenir (aynı adla yeniden
    eklenebilir). Tür prompt'a girmez: sürüm artmaz, geçmişe yazılmaz."""
    if kod not in {t["kod"] for t in turler(book_slug)}:
        return None
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO sozluk_tur (book_slug, kod, ad, gizli, created_at) VALUES (?, ?, NULL, 1, ?) "
            "ON CONFLICT(book_slug, kod) DO UPDATE SET gizli = 1", (book_slug, kod, time.time()))
        n = conn.execute("UPDATE glossary SET tur = NULL WHERE book_slug = ? AND tur = ?",
                         (book_slug, kod)).rowcount
        conn.execute("DELETE FROM sozluk_politika WHERE book_slug = ? AND tur = ?", (book_slug, kod))
        conn.commit()
        return n
    finally:
        conn.close()


def _kayit_degisti(conn, book_slug: str, satir: dict, islem: str, ayrinti: dict,
                   yol: str = "manual") -> dict:
    """Birincil satır dışındaki PROMPT verisi (yazım, anlam, yasak) değişti: kayıt ve
    kitap sürümü artar, geçmişe yazılır — çakışma denetimi bu değişiklikleri de görür."""
    yeni_surum = (satir.get("surum") or 1) + 1
    conn.execute(
        "UPDATE glossary SET surum = ?, updated_at = ? WHERE book_slug = ? AND source = ?",
        (yeni_surum, time.time(), book_slug, satir["source"]),
    )
    sonraki = {**satir, "surum": yeni_surum}
    _gecmise_yaz(conn, book_slug, islem, satir, sonraki, yol,
                 _kitap_surumunu_artir(conn, book_slug), ek=ayrinti)
    return sonraki


def _islem(book_slug: str, source: str, taban_surum: int | None, is_):
    """Kaydı kilitli işlemde bul, tabanı denetle, `is_(conn, satir)` çalıştır."""
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        satir = _bul(conn, book_slug, normalize_source(source) or source)
        _tabani_denetle(satir, taban_surum)
        if satir is None:
            conn.rollback()
            return None
        sonuc = is_(conn, satir)
        conn.commit()
        return sonuc
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


class YazimCakismasi(ValueError):
    """Alternatif yazım başka bir kaydın ya da başka bir yazımın anahtarıyla aynı."""


def kaynagi_degistir(book_slug: str, source: str, yeni: str,
                     taban_surum: int | None = None) -> dict | None:
    """Kaydın KAYNAK adını değiştir; kayıt aynı kalır (kimlik, köken cümlesi, ilk bölüm,
    karşılık, yazımlar, ek anlamlar, geçmiş). Kayıt yoksa None.

    Kullanıcı vakası (2026-11-07): inceleme "Chaos Beings" için tekil öneriyordu; panelde
    "Chaos Being" yazıp kaydedince yeni, kökensiz kayıt açılıyor ve yakalandığı paragraf
    kayboluyordu. Bağlı tablolar kimlikle tutulduğu için tek UPDATE yeter."""
    yeni = normalize_source(yeni)
    if not yeni:
        raise YazimCakismasi("Boş kaynak.")
    anahtar = fold_term(yeni)

    def is_(conn, satir):
        baska = _bul(conn, book_slug, yeni)
        if baska and baska["kimlik"] != satir["kimlik"]:
            raise YazimCakismasi(f"'{baska['source']}' zaten ayrı bir kayıt; birleştirmek için yazım ekle.")
        yazim_sahibi = conn.execute(
            "SELECT kimlik FROM sozluk_yazim WHERE book_slug = ? AND anahtar = ?", (book_slug, anahtar)
        ).fetchone()
        if yazim_sahibi and yazim_sahibi[0] != satir["kimlik"]:
            raise YazimCakismasi("Bu ad başka bir kaydın alternatif yazımı.")
        # Kaydın kendi yazımı ana ad olunca yazım listesinden düşer (ikisi aynı olmaz).
        conn.execute("DELETE FROM sozluk_yazim WHERE book_slug = ? AND kimlik = ? AND anahtar = ?",
                     (book_slug, satir["kimlik"], anahtar))
        bosalan = conn.execute("SELECT bosalan FROM sozluk_surumu WHERE book_slug = ?", (book_slug,)).fetchone()
        yeni_surum = max(satir.get("surum") or 1, bosalan[0] if bosalan else 0) + 1
        conn.execute(
            "UPDATE glossary SET source = ?, surum = ?, updated_at = ? WHERE book_slug = ? AND source = ?",
            (yeni, yeni_surum, time.time(), book_slug, satir["source"]))
        _gecmise_yaz(conn, book_slug, "kaynak", satir, {**satir, "source": yeni, "surum": yeni_surum},
                     "manual", _kitap_surumunu_artir(conn, book_slug, yeni_surum),
                     ek={"eski_kaynak": satir["source"]})
        return _bul(conn, book_slug, yeni)

    return _islem(book_slug, source, taban_surum, is_)


def yazim_ekle(book_slug: str, source: str, yazim: str, taban_surum: int | None = None) -> list[str] | None:
    """Kayda onaylı alternatif yazım ekle; kaydın yazımlarını döndürür (kayıt yoksa None)."""
    yazim = normalize_source(yazim)
    if not yazim:
        raise YazimCakismasi("Boş yazım.")
    anahtar = fold_term(yazim)

    def is_(conn, satir):
        if anahtar == fold_term(satir["source"]):
            raise YazimCakismasi("Bu zaten kaydın kendi yazımı.")
        # Yazım AYRI bir kayıt olarak duruyorsa (incelemede sık: `Orc Empire` /
        # `Ore Empire`) o kayıt silinir ve yazıma dönüşür — kullanıcının kararı
        # (2026-10-09): "aynı varlığın öteki yazımı" demek, ayrı kaydın gereksiz
        # olduğunu söylemektir. Silinen kaydın kendi yazımları da bu kayda geçer.
        baska = _bul(conn, book_slug, yazim)
        if baska and baska["kimlik"] != satir["kimlik"]:
            conn.execute(
                "DELETE FROM glossary WHERE book_slug = ? AND source = ?", (book_slug, baska["source"])
            )
            _varlik_baglarini_sil(conn, book_slug, baska["kimlik"])
            conn.execute(
                "UPDATE sozluk_yazim SET kimlik = ? WHERE book_slug = ? AND kimlik = ?",
                (satir["kimlik"], book_slug, baska["kimlik"]),
            )
            for tablo in ("sozluk_anlam", "sozluk_yasak"):
                conn.execute(
                    f"DELETE FROM {tablo} WHERE book_slug = ? AND kimlik = ?", (book_slug, baska["kimlik"])
                )
            _gecmise_yaz(conn, book_slug, "sil", baska, None, "yazim_birlestir",
                         _kitap_surumunu_artir(conn, book_slug, baska["surum"]))
        mevcut = conn.execute(
            "SELECT kimlik FROM sozluk_yazim WHERE book_slug = ? AND anahtar = ?", (book_slug, anahtar)
        ).fetchone()
        if mevcut and mevcut[0] != satir["kimlik"]:
            raise YazimCakismasi("Bu yazım başka bir kayda bağlı.")
        if not mevcut:
            conn.execute(
                "INSERT INTO sozluk_yazim (book_slug, kimlik, yazim, anahtar) VALUES (?, ?, ?, ?)",
                (book_slug, satir["kimlik"], yazim, anahtar),
            )
            # Reddedilmiş aday artık onaylı bir yazım: ret kaydı düşer.
            conn.execute("DELETE FROM sozluk_red WHERE book_slug = ? AND anahtar = ?", (book_slug, anahtar))
            _kayit_degisti(conn, book_slug, satir, "yazim", {"yazim_eklendi": yazim})
        return _yazimlar(conn, book_slug, satir["kimlik"])

    return _islem(book_slug, source, taban_surum, is_)


def _yazim_ayir(conn, book_slug: str, satir: dict, yazim: str, yol: str = "manual") -> dict:
    """Alternatif yazımı kayıttan ayır; satırın son hâlini döndürür."""
    # Yedekten gelen yazım iyelikli saklanmış olabilir ("Sunny's"): önce kendisi, sonra kökü aranır.
    for ad in (yazim, normalize_source(yazim)):
        if conn.execute("DELETE FROM sozluk_yazim WHERE book_slug = ? AND kimlik = ? AND anahtar = ?",
                        (book_slug, satir["kimlik"], fold_term(ad))).rowcount:
            return _kayit_degisti(conn, book_slug, satir, "yazim", {"yazim_silindi": yazim}, yol)
    return satir


def yazim_sil(book_slug: str, source: str, yazim: str, taban_surum: int | None = None) -> list[str] | None:
    def is_(conn, satir):
        _yazim_ayir(conn, book_slug, satir, yazim)
        return _yazimlar(conn, book_slug, satir["kimlik"])

    return _islem(book_slug, source, taban_surum, is_)


def _yazimlar(conn, book_slug: str, kimlik: str) -> list[str]:
    return [
        r[0] for r in conn.execute(
            "SELECT yazim FROM sozluk_yazim WHERE book_slug = ? AND kimlik = ? ORDER BY yazim",
            (book_slug, kimlik),
        )
    ]


def anlamlari_yaz(
    book_slug: str, source: str, anlamlar: list[dict], taban_surum: int | None = None,
    onceki: list[dict] | None = None, konum: int | None = None,
) -> list[dict] | None:
    """Kaydın EK anlamlarını (2., 3. …) tümüyle değiştir. Her anlam: {target, kosul}.

    Ek anlamı olan kayıtta her anlamın KOŞULU zorunludur: koşulsuz iki karşılık
    modele "hangisini ne zaman" diye bir ölçüt vermez."""
    def is_(conn, satir):
        eski = _anlamlar(conn, book_slug, satir["kimlik"])
        yeni = _anlam_listesi(satir, eski, anlamlar, onceki, konum)
        if yeni != eski:
            _anlamlari_degistir(conn, book_slug, satir, yeni)
        return yeni

    return _islem(book_slug, source, taban_surum, is_)


def _anlam_listesi(satir: dict | None, eski: list[dict], istenen: list[dict],
                   onceki: list[dict] | None, konum: int | None) -> list[dict]:
    """Yazılacak ek anlam listesi. `onceki`: okurun düzenlemeye başlarken GÖRDÜĞÜ liste
    (None = denetleme yok); sunucudaki bundan farklıysa `SurumCakismasi`. `konum` (okuma
    konumu) bölümü verilmeyen yeni anlama yazılır; okurdan gizli kalan anlamlar korunur."""
    cift = lambda a: ((a.get("target") or "").strip(), (a.get("kosul") or "").strip())  # noqa: E731
    bolumler = {cift(a): a.get("ilk_bolum") for a in eski}
    temiz = []
    for a in istenen or []:
        hedef, kosul = cift(a)
        if not hedef:
            continue
        if not kosul:
            raise ValueError("Her ek anlamın koşulu olmalı (hangi bağlamda geçerli).")
        ilk = a.get("ilk_bolum")
        ilk = int(ilk) if isinstance(ilk, (int, float)) or (isinstance(ilk, str) and ilk.isdigit()) else None
        if ilk is None and konum is not None:
            ilk = bolumler.get((hedef, kosul))
            ilk = konum if ilk is None else ilk
        temiz.append({
            "target": hedef[:500], "kosul": kosul[:2000], "ad_mi": bool(a.get("ad_mi")),
            "etiket": ((a.get("etiket") or "").strip()[:40] or None), "ilk_bolum": ilk,
        })
    if onceki is None:
        return temiz
    gordugu = sorted(map(cift, onceki))
    if gordugu == sorted(map(cift, eski)):
        return temiz
    gorunen = gorunur_anlamlar(eski, konum)
    if gordugu == sorted(map(cift, gorunen)):
        yazilan = set(map(cift, temiz))
        return temiz + [a for a in eski if a not in gorunen and cift(a) not in yazilan]
    if temiz in (eski, gorunen):
        return eski  # yanıtı kaybolan isteğin yeniden gelişi: zaten yazılı
    raise SurumCakismasi(satir)


def _anlamlari_degistir(conn, book_slug: str, satir: dict, yeni: list[dict]) -> dict:
    """Ek anlamları yaz; sürümü artmış satırı döndürür."""
    conn.execute(
        "DELETE FROM sozluk_anlam WHERE book_slug = ? AND kimlik = ?", (book_slug, satir["kimlik"])
    )
    for no, a in enumerate(yeni, start=2):
        conn.execute(
            "INSERT INTO sozluk_anlam (book_slug, kimlik, anlam_no, target, kosul, ad_mi, etiket, ilk_bolum) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (book_slug, satir["kimlik"], no, a["target"], a["kosul"], int(a["ad_mi"]), a["etiket"],
             a["ilk_bolum"]),
        )
    return _kayit_degisti(conn, book_slug, satir, "anlam", {"anlamlar": yeni})


def _anlam_satiri(r) -> dict:
    return {"target": r[0], "kosul": r[1], "ad_mi": bool(r[2]), "etiket": r[3], "ilk_bolum": r[4]}


def _anlamlar(conn, book_slug: str, kimlik: str) -> list[dict]:
    return [
        _anlam_satiri(r)
        for r in conn.execute(
            "SELECT target, kosul, ad_mi, etiket, ilk_bolum FROM sozluk_anlam "
            "WHERE book_slug = ? AND kimlik = ? ORDER BY anlam_no",
            (book_slug, kimlik),
        )
    ]


def ek_anlamlar(book_slug: str, kimlik: str) -> list[dict]:
    """Kaydın ek anlamları (2., 3. …) kimliğiyle; okuma yolu."""
    conn = _connect()
    try:
        return _anlamlar(conn, book_slug, kimlik)
    finally:
        conn.close()


def ad_anlamlari(book_slug: str) -> list[dict]:
    """Varlık ADI olarak işaretli ek anlamlar: [{kimlik, kaynak, anlam_no, target, etiket,
    ilk_bolum}] (`varlik_grafigi.anlam_kurallari` okur)."""
    conn = _connect()
    try:
        return [
            {"kimlik": r[0], "kaynak": r[1], "anlam_no": r[2], "target": r[3], "etiket": r[4], "ilk_bolum": r[5]}
            for r in conn.execute(
                "SELECT a.kimlik, g.source, a.anlam_no, a.target, a.etiket, a.ilk_bolum FROM sozluk_anlam a "
                "JOIN glossary g ON g.book_slug = a.book_slug AND g.kimlik = a.kimlik "
                "WHERE a.book_slug = ? AND a.ad_mi = 1 ORDER BY a.anlam_no",
                (book_slug,),
            )
        ]
    finally:
        conn.close()


def ekler(book_slug: str) -> dict[str, dict]:
    """{kaynak: {"yazimlar": [...], "anlamlar": [...]}} — yalnız eki OLAN kayıtlar."""
    conn = _connect()
    try:
        kimlikten = {
            r[1]: r[0] for r in conn.execute(
                "SELECT source, kimlik FROM glossary WHERE book_slug = ?", (book_slug,)
            )
        }
        out: dict[str, dict] = {}
        for kimlik, yazim in conn.execute(
            "SELECT kimlik, yazim FROM sozluk_yazim WHERE book_slug = ? ORDER BY yazim", (book_slug,)
        ):
            if kimlik in kimlikten:
                out.setdefault(kimlikten[kimlik], {"yazimlar": [], "anlamlar": []})["yazimlar"].append(yazim)
        for kimlik, *r in conn.execute(
            "SELECT kimlik, target, kosul, ad_mi, etiket, ilk_bolum FROM sozluk_anlam "
            "WHERE book_slug = ? ORDER BY anlam_no",
            (book_slug,),
        ):
            if kimlik in kimlikten:
                out.setdefault(kimlikten[kimlik], {"yazimlar": [], "anlamlar": []})["anlamlar"].append(
                    _anlam_satiri(r)
                )
        return out
    finally:
        conn.close()


def ceviri_sozlugu(book_slug: str) -> dict[str, str]:
    """ÇEVİRİ YOLUNUN sözlüğü: kayıtlar + onaylı alternatif yazımlar (aynı karşılıkla).

    Ekran `get_glossary`'yi okumaya devam eder (yazımlar ayrı satır olarak listelenmesin);
    prompt ve uyum denetimi bunu okur. Alternatif yazım prompt'a ve denetime girmezse
    kaynak sitenin öteki yazımı sözlüksüz çevrilir — `Ore Empire` vakası tam buydu.
    """
    tutulan = tutulan_kaynaklar(book_slug)
    sozluk = {k: v for k, v in get_glossary(book_slug).items() if k not in tutulan}
    for kaynak, ek in ekler(book_slug).items():
        if kaynak not in sozluk:
            continue
        for yazim in ek["yazimlar"]:
            sozluk.setdefault(yazim, sozluk[kaynak])
    onceki = onceki_onaylar(book_slug)
    for r in get_glossary_rows(book_slug):
        eski = onceki.get(r["kimlik"]) if r.get("durum") == TUTULDU else None
        if eski:
            sozluk[eski["source"]] = eski["target"]
            for yazim in eski.get("yazimlar", []):
                sozluk.setdefault(yazim, eski["target"])
    return sozluk


def tutulan_kaynaklar(book_slug: str) -> set[str]:
    """Kapıda TUTULAN kayıtlar: çeviri yolu (prompt, uyum denetimi) bunları görmez.

    Model serbest karar verir — kayıt sözlükte HİÇ yokmuş gibi. Bu, kapıdan önceki
    durumdur; yanlış bir karşılığı kural yapmaktan ucuzdur. Kayıt tekrar otomatik
    eklenmez (satır duruyor), inceleme listesinde sebebiyle bekler."""
    conn = _connect()
    try:
        return {
            r[0] for r in conn.execute(
                "SELECT source FROM glossary WHERE book_slug = ? AND durum = ?", (book_slug, TUTULDU)
            )
        }
    finally:
        conn.close()


def ceviri_turleri(book_slug: str) -> dict[str, str]:
    """{kaynak: tür} — çeviri isteminin sözlük satırındaki tür etiketi (`SOZLUK_TERIM_OLCUTU`).

    Yalnız kurala giren (tutulmayan) ve türü olan kayıtlar. Alternatif yazımlar etiket
    taşımaz: etiket bilgi amaçlıdır, karşılığı değiştirmez.
    """
    return {r["source"]: r["tur"] for r in get_glossary_rows(book_slug)
            if r.get("tur") and r.get("durum") != TUTULDU}


def ceviri_kosullari(book_slug: str) -> dict[str, str]:
    """ÇEVİRİ YOLUNUN koşulları: kayıt koşulları + yazımlara taşınan koşul + EK ANLAMLAR.

    Ek anlam koşul metnine işlenir (`... ; BAŞKA ANLAM: "Harika" — gündelik ünlem`):
    prompt satırı `[KOŞUL: ...]` olarak çıkar ve `SYSTEM_INSTRUCTION` bunu açıklar.
    Ayrı bir parametre zinciri açılmadı — koşul zaten prompt'a, onarıma ve denetime
    aynı yoldan gidiyor. Yan etki bilinçli: ek anlamı olan kayıt koşullu sayılır ve
    deterministik uyum denetiminden ÇIKAR (hangi anlamın geçerli olduğu ölçülemez).
    """
    tutulan = tutulan_kaynaklar(book_slug)
    kosullar = {k: v for k, v in get_kosullar(book_slug).items() if k not in tutulan}
    sozluk = get_glossary(book_slug)
    for kaynak, ek in ekler(book_slug).items():
        if kaynak in tutulan:
            continue
        if ek["anlamlar"]:
            parcalar = [kosullar.get(kaynak) or "yukarıdaki diğer anlamlar dışında"]
            parcalar += [f'{EK_ANLAM_ISARETI} "{a["target"]}" — {a["kosul"]}' for a in ek["anlamlar"]]
            kosullar[kaynak] = " ; ".join(parcalar)
    # YASAK karşılıklar koşul metnine İŞARETLİ bir parça olarak eklenir (ek anlamla
    # aynı yol: prompt'a, onarıma ve denetime zaten koşul üzerinden gidiyor). YALNIZ
    # yasak taşıyan kayıt KOŞULLU SAYILMAZ — `translate._gercek_kosul` işaretli
    # parçayı ayırır, kayıt uyum denetiminde kalır.
    for kaynak, liste in yasaklar(book_slug).items():
        if kaynak in tutulan or not liste:
            continue
        parca = f"{YASAK_ISARETI} " + ", ".join(f'"{y}"' for y in liste)
        kosullar[kaynak] = " ; ".join(p for p in (kosullar.get(kaynak), parca) if p)
    for kaynak, ek in ekler(book_slug).items():
        for yazim in ek["yazimlar"]:
            if kaynak in kosullar and yazim not in sozluk:
                kosullar.setdefault(yazim, kosullar[kaynak])
    onceki = onceki_onaylar(book_slug)
    for r in get_glossary_rows(book_slug):
        eski = onceki.get(r["kimlik"]) if r.get("durum") == TUTULDU else None
        if eski:
            parcalar = [eski.get("kosul") or ""]
            parcalar += [f'{EK_ANLAM_ISARETI} "{a["target"]}" — {a["kosul"]}'
                         for a in eski.get("anlamlar", [])]
            metin = " ; ".join(p for p in parcalar if p)
            if metin:
                kosullar[eski["source"]] = metin
                for yazim in eski.get("yazimlar", []):
                    kosullar[yazim] = metin
    return kosullar


def reddet(book_slug: str, source: str, taban_surum: int | None = None) -> dict | None:
    """İnceleme kararı: kaydı sil ve adayı RET listesine yaz (bir daha otomatik eklenmez)."""
    return delete_term(book_slug, source, taban_surum=taban_surum, yol="inceleme", reddi_kaydet=True)


def _ad_celiskileri(satirlar: list[dict]) -> list[dict]:
    """Çeviride KURAL olan kayıtların ad çelişkileri (tutulan/eşik altı aday sayılmaz)."""
    from . import sozluk_kapi

    return sozluk_kapi.ad_celiskileri(
        [r for r in satirlar if r.get("durum") != TUTULDU and not esik_altinda(r)])


def onayla(book_slug: str, source: str, celiski: str | None = None) -> bool:
    """İnceleme kararı: kayıt olduğu gibi doğru.

    Kural olan kayıtta prompt değişmez, sürüm artmaz. Kapıda TUTULAN kayıt ise
    onayla KURALA dönüşür: prompt'a girmeye başlar — bu bir prompt değişikliğidir,
    sürüm artar ve geçmişe yazılır (`_satiri_guncelle`). `celiski`: okurun kartta
    GÖRDÜĞÜ ad çelişkisinin anahtarı; yalnız o kabul edilmiş sayılır."""
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        satir = _bul(conn, book_slug, normalize_source(source) or source)
        if satir is None:
            conn.rollback()
            return False
        if celiski:
            conn.execute("INSERT OR IGNORE INTO sozluk_celiski_kabul VALUES (?, ?)", (book_slug, celiski))
        if satir.get("durum") == TUTULDU:
            _satiri_guncelle(
                conn, book_slug, satir, {"durum": None, "kapi": None, "inceleme": "onaylandi"},
                "inceleme", lambda: _kitap_surumunu_artir(conn, book_slug),
            )
        else:
            conn.execute(
                "UPDATE glossary SET inceleme = 'onaylandi' WHERE book_slug = ? AND source = ?",
                (book_slug, satir["source"]),
            )
            _okur_kararini_yaz(conn, book_slug, "guncelle", satir, {**satir, "inceleme": "onaylandi"},
                               "inceleme")
        conn.execute("DELETE FROM sozluk_onceki_onay WHERE book_slug=? AND kimlik=?",
                     (book_slug, satir["kimlik"]))
        conn.commit()
        return True
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------- yasak karşılık, kategori politikası, tanım, doğrulama ----------
def _yasaklar(conn, book_slug: str) -> dict[str, list[str]]:
    kimlikten = {
        r[1]: r[0] for r in conn.execute("SELECT source, kimlik FROM glossary WHERE book_slug = ?", (book_slug,))
    }
    out: dict[str, list[str]] = {}
    for kimlik, yasak in conn.execute(
        "SELECT kimlik, yasak FROM sozluk_yasak WHERE book_slug = ? ORDER BY yasak", (book_slug,)
    ):
        if kimlik in kimlikten:
            out.setdefault(kimlikten[kimlik], []).append(yasak)
    return out


def yasaklar(book_slug: str) -> dict[str, list[str]]:
    """{kaynak: [yasak karşılıklar]} — yalnız yasağı OLAN kayıtlar."""
    conn = _connect()
    try:
        return _yasaklar(conn, book_slug)
    finally:
        conn.close()


def _yasaklari_degistir(conn, book_slug: str, satir: dict, liste: list[str]) -> list[str]:
    """Yasak karşılıkları açık işlemde yaz (`yasaklari_yaz`); yazılan listeyi döndürür."""
    temiz: dict[str, str] = {}
    for y in liste or []:
        y = (y or "").strip()[:200]
        if y:
            temiz.setdefault(fold_term(y), y)
    temiz.pop(fold_term(satir["target"] or ""), None)
    onceki = sorted(
        r[0] for r in conn.execute(
            "SELECT yasak FROM sozluk_yasak WHERE book_slug = ? AND kimlik = ?", (book_slug, satir["kimlik"])
        )
    )
    yeni = sorted(temiz.values())
    if onceki == yeni:
        return yeni
    conn.execute("DELETE FROM sozluk_yasak WHERE book_slug = ? AND kimlik = ?", (book_slug, satir["kimlik"]))
    for anahtar, yasak in temiz.items():
        conn.execute(
            "INSERT INTO sozluk_yasak (book_slug, kimlik, yasak, anahtar) VALUES (?, ?, ?, ?)",
            (book_slug, satir["kimlik"], yasak, anahtar),
        )
    _kayit_degisti(conn, book_slug, satir, "yasak", {"yasaklar": yeni})
    return yeni


def yasaklari_yaz(
    book_slug: str, source: str, liste: list[str], taban_surum: int | None = None
) -> list[str] | None:
    """Kaydın yasak karşılıklarını tümüyle değiştir; kayıt yoksa None.

    Kaydın KENDİ karşılığı yasak olamaz (çelişki: kural "bunu yaz" ve "bunu yazma"
    derdi) — sessizce düşer. Prompt'u değiştirdiği için sürüm artar, geçmişe yazılır.
    """
    return _islem(book_slug, source, taban_surum,
                  lambda conn, satir: _yasaklari_degistir(conn, book_slug, satir, liste))


def _politikalar(conn, book_slug: str) -> dict[str, str]:
    return dict(conn.execute("SELECT tur, kural FROM sozluk_politika WHERE book_slug = ?", (book_slug,)))


def politikalar(book_slug: str) -> dict[str, str]:
    """{tür: "ingilizce" | "turkce"} — kitabın kategori politikası."""
    conn = _connect()
    try:
        return _politikalar(conn, book_slug)
    finally:
        conn.close()


def politikalari_yaz(book_slug: str, yeni: dict[str, str | None]) -> dict[str, str]:
    """Politikaları güncelle: değer None/"" ise o türün politikası kalkar.

    Tanınmayan tür ya da kural ValueError — yanlış yazılmış bir kural sessizce
    hiçbir şey denetlemeyen bir politika olurdu. Politika prompt'a GİRMEZ; yalnız
    kapı ve inceleme listesi okur, o yüzden sürüm artmaz."""
    from . import sozluk_kapi

    conn = _connect()
    try:
        for tur, kural in (yeni or {}).items():
            if _tur(tur, book_slug) is None:
                raise ValueError(f"Bilinmeyen tür: {tur!r}")
            if kural in (None, ""):
                conn.execute("DELETE FROM sozluk_politika WHERE book_slug = ? AND tur = ?", (book_slug, tur))
                continue
            if kural not in sozluk_kapi.POLITIKA_DEGERLERI:
                raise ValueError(f"Bilinmeyen kural: {kural!r}")
            conn.execute(
                "INSERT INTO sozluk_politika (book_slug, tur, kural) VALUES (?, ?, ?) "
                "ON CONFLICT(book_slug, tur) DO UPDATE SET kural = excluded.kural",
                (book_slug, tur, kural),
            )
        conn.commit()
        return _politikalar(conn, book_slug)
    finally:
        conn.close()


def tanim_yaz(book_slug: str, source: str, tanim: str | None, tur: str | None = None,
              yalniz_bossa: bool = False) -> bool:
    """Kaydın tanımını (ve verilirse türünü) yaz. Prompt'a GİRMEZ, sürüm artmaz.

    `yalniz_bossa`: model doğrulamasının yolu — kullanıcının yazdığı tanımı/türü ezmez.
    """
    conn = _connect()
    try:
        satir = _bul(conn, book_slug, normalize_source(source) or source)
        if satir is None:
            return False
        tanim = (tanim or "").strip()[:300] or None
        # Kitabın tür listesinden geçer: model, kullanıcının sildiği hazır türü geri getiremez.
        tur = _tur(tur, book_slug)
        degisen = {}
        if not (yalniz_bossa and satir.get("tanim")):
            degisen["tanim"] = tanim
        if tur and not (yalniz_bossa and satir.get("tur")):
            degisen["tur"] = tur
        if degisen:
            conn.execute(
                f"UPDATE glossary SET {', '.join(a + ' = ?' for a in degisen)} "
                "WHERE book_slug = ? AND source = ?",
                (*degisen.values(), book_slug, satir["source"]),
            )
            conn.commit()
        return True
    finally:
        conn.close()


def dogrulama_yaz(book_slug: str, source: str, sonuc: str, not_: dict,
                  *, beklenen_surum: int | None = None, kimlik: str | None = None,
                  tanim: str | None = None, tur: str | None = None) -> bool:
    """Model doğrulamasının sonucunu yaz ("gecti" / "sorunlu"). Prompt'a girmez.

    Sorunlu sonuç kaydı DEĞİŞTİRMEZ; yalnız incelemeye düşürür (`inceleme =
    bekliyor`) — öneri onaya sunulur, sözlük kullanıcınındır. Kullanıcının daha
    önce ONAYLADIĞI kayıt yeniden incelemeye düşmez."""
    from . import sozluk_kapi

    anahtar = normalize_source(source) or source
    genel = sozluk_kapi.genel_sozcukler(book_slug, [anahtar]).get(anahtar)  # kilitten önce
    oto_onay = sonuc != "gecti" or otomatik_onay_uygun(book_slug)
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        satir = _bul(conn, book_slug, normalize_source(source) or source)
        if satir is None:
            return False
        if (beklenen_surum is not None and satir.get("surum") != beklenen_surum
                or kimlik is not None and satir.get("kimlik") != kimlik):
            conn.rollback()
            return False
        inceleme = satir.get("inceleme")
        if sonuc == "sorunlu" and inceleme != "onaylandi":
            inceleme = "bekliyor"
        # ÖNCE BEKLEME: bekleyen OTOMATİK kayıt, model bağlamıyla onaylarsa ve yazma kapısının
        # bulgusu yoksa KURAL olur (prompt değişikliği: sürüm artar, geçmişe yazılır). Kapı
        # bulgusu varsa ya da model sorun gördüyse bekler; karar insanındır.
        # Model onayı yalnız kaynak bağlı yeni sözleşme ve güncel kapı geçerse etkinleşir.
        guvenilir = (not_.get("sozlesme") == "baglam-v2" and not_.get("uygun") is True
                     and bool(not_.get("kanit")) and bool(not_.get("baglam_hash")))
        cogul_ozel_ad = guvenilir and not_.get("cogul_ozel_ad") is True
        kapibaglam = _kapi_baglami(conn, book_slug)
        kapibulgu = kapibaglam["modul"].kapi_denetle(
            satir["source"], satir.get("target") or satir["source"],
            [r for r in kapibaglam["satirlar"] if r["source"] != satir["source"]],
            kapibaglam["yasaklar"], kapibaglam["politikalar"], satir.get("tur") or tur,
            cogul_ozel_ad=cogul_ozel_ad, genel=genel if satir["source"] == anahtar else None,
        )["nedenler"]
        sakli_bulgular = json.loads(satir.get("kapi") or "[]")
        if cogul_ozel_ad:
            sakli_bulgular = [n for n in sakli_bulgular if n.get("tur") != "cogul_bicim"]
        if (sonuc in ("sorunlu", "inceleme", "baglam_eksik") and satir.get("origin") == "auto"
                and satir.get("inceleme") != "onaylandi" and satir.get("durum") != TUTULDU):
            _satiri_guncelle(conn, book_slug, satir, {"durum": TUTULDU, "inceleme": "bekliyor"},
                             "dogrulama", lambda: _kitap_surumunu_artir(conn, book_slug))
            satir = _bul(conn, book_slug, satir["source"])
            inceleme = "bekliyor"
        if (sonuc == "gecti" and guvenilir and satir.get("durum") == TUTULDU
                and not kapibulgu and not sakli_bulgular and oto_onay):
            _satiri_guncelle(conn, book_slug, satir, {"durum": None, "inceleme": None, "kapi": None}, "dogrulama",
                             lambda: _kitap_surumunu_artir(conn, book_slug))
            satir = _bul(conn, book_slug, satir["source"])
            inceleme = None
            conn.execute("DELETE FROM sozluk_onceki_onay WHERE book_slug=? AND kimlik=?",
                         (book_slug, satir["kimlik"]))
        if guvenilir and tanim and not satir.get("tanim"):
            conn.execute("UPDATE glossary SET tanim=? WHERE book_slug=? AND source=?",
                         (tanim, book_slug, satir["source"]))
        if guvenilir and tur and not satir.get("tur"):
            conn.execute("UPDATE glossary SET tur=? WHERE book_slug=? AND source=?",
                         (_tur(tur, book_slug), book_slug, satir["source"]))
        conn.execute(
            "UPDATE glossary SET dogrulama = ?, dogrulama_notu = ?, inceleme = ? "
            "WHERE book_slug = ? AND source = ?",
            (sonuc, json.dumps(not_, ensure_ascii=False), inceleme, book_slug, satir["source"]),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def bekleme_karari(book_slug: str, source: str, sonuc: str) -> str | None:
    """Bekleme listesindeki ESKİ bir kaydın bağlamlı kontrol sonucunu uygula (önce-bekleme politikası).

    * gecti + kapı bulgusu yok: inceleme işareti kalkar; tutulan otomatik kayıt KURAL olur.
    * sorunlu + OTOMATİK + bugün kural: beklemeye alınır (prompt'tan çıkar; sürüm artar, geçmişe yazılır).
    * Elle yazılmış kayıt ASLA prompt'tan çıkarılmaz; yalnız incelemede kalır.
    Döner: yapılan işlem ("etkin" | "beklemeye_alindi" | "isaret_kalkti" | "dokunulmadi") ya da None."""
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        satir = _bul(conn, book_slug, normalize_source(source) or source)
        if satir is None:
            conn.rollback()
            return None
        kapi = json.loads(satir.get("kapi") or "[]")
        surum = lambda: _kitap_surumunu_artir(conn, book_slug)  # noqa: E731
        if sonuc == "gecti" and not kapi:
            if satir.get("durum") == TUTULDU and satir.get("origin") == "auto":
                _satiri_guncelle(conn, book_slug, satir, {"durum": None, "inceleme": None}, "dogrulama", surum)
                islem = "etkin"
            elif satir.get("durum") is None and satir.get("inceleme") == "bekliyor":
                conn.execute("UPDATE glossary SET inceleme = NULL WHERE book_slug = ? AND source = ?",
                             (book_slug, satir["source"]))
                islem = "isaret_kalkti"
            else:
                islem = "dokunulmadi"
        elif sonuc == "sorunlu" and satir.get("origin") == "auto" and satir.get("durum") is None \
                and satir.get("inceleme") != "onaylandi":
            _satiri_guncelle(conn, book_slug, satir, {"durum": TUTULDU, "inceleme": "bekliyor"}, "dogrulama", surum)
            islem = "beklemeye_alindi"
        else:
            islem = "dokunulmadi"
        conn.commit()
        return islem
    finally:
        conn.close()


def uyari_listesi(book_slug: str, en_cok_bolum: int | None = None) -> list[dict]:
    """ELLE karar gereken kayıtlar (okuyucu uyarısı): model doğrulaması bitmiş ama kayıt onaylanmamış.

    Doğrulanmamış bekleyen otomatik kayıt uyarı DEĞİLDİR (sırada; bir sonraki bölümden önce
    doğrulanır). Neden: modelin sorunu, yoksa kapının ilk açıklaması. `en_cok_bolum`:
    okurun gelmediği bölümün kaydı (spoiler) sayılmaz."""
    out = []
    for r in get_glossary_rows(book_slug):
        if r.get("inceleme") != "bekliyor" or not r.get("dogrulama") or gelecekte_mi(r, en_cok_bolum):
            continue
        if not (r.get("durum") == TUTULDU or r.get("dogrulama") == "sorunlu"):
            continue
        try:
            not_ = json.loads(r.get("dogrulama_notu") or "{}")
            kapi = json.loads(r.get("kapi") or "[]")
        except (TypeError, ValueError):
            not_, kapi = {}, []
        neden = (not_ or {}).get("sorun") or (kapi[0].get("aciklama") if kapi else None)
        out.append({"source": r["source"], "target": r.get("target"), "neden": neden,
                    "oneri": (not_ or {}).get("oneri"), "prompt_disi": r.get("durum") == TUTULDU})
    return out


def kapi_isaretle(book_slug: str, nedenler: dict[str, list[dict]]) -> int:
    """Geriye dönük denetimin bulgularını kayıtlara yaz (`scripts/sozluk_denetle.py`).

    Kayıt KURAL olarak kalır (durum değişmez): bugün prompt'ta olan bir terimi
    sessizce çekip almak, kullanıcının bilmediği bir davranış değişikliği olurdu.
    Yalnız `kapi` nedenleri yazılır ve onaylanmamış kayıt incelemeye düşer.
    Döner: işaretlenen kayıt sayısı."""
    conn = _connect()
    try:
        n = 0
        for kaynak, liste in nedenler.items():
            satir = _bul(conn, book_slug, kaynak)
            if satir is None or not liste:
                continue
            inceleme = satir.get("inceleme")
            conn.execute(
                "UPDATE glossary SET kapi = ?, inceleme = ? WHERE book_slug = ? AND source = ?",
                (json.dumps(liste, ensure_ascii=False),
                 inceleme if inceleme == "onaylandi" else "bekliyor", book_slug, satir["source"]),
            )
            n += 1
        conn.commit()
        return n
    finally:
        conn.close()


def red_listesi(book_slug: str) -> list[dict]:
    conn = _connect()
    try:
        return [
            {"source": r[0], "target": r[1], "zaman": r[2]}
            for r in conn.execute(
                "SELECT source, target, zaman FROM sozluk_red WHERE book_slug = ? ORDER BY zaman DESC",
                (book_slug,),
            )
        ]
    finally:
        conn.close()


def reddi_kaldir(book_slug: str, source: str) -> bool:
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        anahtar = fold_term(normalize_source(source) or source)
        kayit = conn.execute(
            "SELECT grup FROM sozluk_red WHERE book_slug=? AND anahtar=?",
            (book_slug, anahtar),
        ).fetchone()
        if kayit is None:
            n = 0
        elif kayit[0]:
            n = conn.execute("DELETE FROM sozluk_red WHERE book_slug=? AND grup=?",
                             (book_slug, kayit[0])).rowcount
        else:  # eski, grup bilgisi olmayan ret yalnız kendisini kaldırır
            n = conn.execute("DELETE FROM sozluk_red WHERE book_slug=? AND anahtar=?",
                             (book_slug, anahtar)).rowcount
        conn.commit()
        return n > 0
    finally:
        conn.close()


# İnceleme listesinin AĞIR iki parçası (ölçüldü, sunucu kopyası 2026-10-09: 1102 kayıt,
# 12.9 sn'nin 9.6'sı ihlal ölçümü, 2.1'i grafik kuralları). Arayüz isteği 8 sn'de
# vazgeçtiği için liste telefonda HİÇ açılmıyordu; her "Doğru"dan sonraki tazeleme de
# aynı hesabı baştan yapıyordu. Sonuç girdilerin imzasıyla saklanır: sözlük satırları
# (karşılık/koşul/durum/tür), bölüm çevirileri, varlık bağları ve kategori politikaları. İnceleme KARARI
# imzaya girmez — onaylanan kayıt `ekle` süzgecinde canlı olarak düşer.
# SİLME (inceleme ekranında "Reddet") kalan kayıtların sonucunu değiştirmez: saklanan
# sözlük kümesi bugünkünü KAPSIYORSA hesap tekrarlanmaz, sonuç süzülür. İki parça AYRI
# saklanır: silme varlık bağlarını da sildiği için yalnız (ucuz) grafik parçası yenilenir.
_AGIR_ONBELLEK: dict[tuple[str, str], tuple[frozenset, tuple, dict]] = {}

# Kitap başına TEK hesap (ölçüldü, sunucuda canlı DB kopyası 2026-10-13, 822 kayıt):
# kayıt ekleme/karşılık değiştirme hesabı baştan başlatıyordu (9 sn; e2-micro'nun
# işlemci payı bitince 59 sn) ve aynı anda gelen 2-3 istek her biri AYRI hesap
# yapıyordu (157-251 sn). Kilit hesabı teke indirir; bekleyen istek bittiğinde
# önbelleği yeniden yoklar. Arayüz ucu (`bayat_kabul`) hiç beklemez: saklı sonuç
# eskiyse onu süzerek döner, ağır kısım arka planda TEK iş olarak tazelenir.
_HESAP_KILITLERI: dict[str, threading.Lock] = {}
_ARKA_HESAPLAR: set[str] = set()
_KAYIT_KILIDI = threading.Lock()


def _hesap_kilidi(book_slug: str) -> threading.Lock:
    with _KAYIT_KILIDI:
        return _HESAP_KILITLERI.setdefault(book_slug, threading.Lock())


def _sozluk_ozeti(satir_listesi: list[dict]) -> frozenset:
    return frozenset(
        (r["source"], r.get("target"), r.get("kosul"), r.get("tur")) for r in satir_listesi
    )


def _imza_sorgusu(book_slug: str, sql: str) -> tuple | None:
    conn = _connect()
    try:
        return tuple(conn.execute(sql, (book_slug,)).fetchone())
    except sqlite3.OperationalError:  # tablo yok (boş DB, grafik kurulmamış)
        return None
    finally:
        conn.close()


def _taze_mi(saklanan, ozet: frozenset, imza) -> bool:
    return bool(saklanan) and saklanan[1] == imza and ozet <= saklanan[0]


def _onbellekli(
    book_slug: str, parca: str, ozet: frozenset, imza, kaynaklar: set[str], hesapla,
    bayat_kabul: bool = False,
) -> tuple[dict, bool]:
    """(sonuç, taze mi). `bayat_kabul`: saklı sonuç eskiyse hesaplamadan onu döndür."""
    anahtar = (book_slug, parca)
    saklanan = _AGIR_ONBELLEK.get(anahtar)
    taze = _taze_mi(saklanan, ozet, imza)
    if not taze and not (saklanan and bayat_kabul):
        with _hesap_kilidi(book_slug):
            saklanan = _AGIR_ONBELLEK.get(anahtar)  # beklerken başkası hesaplamış olabilir
            if not _taze_mi(saklanan, ozet, imza):
                saklanan = (ozet, imza, hesapla())
                _AGIR_ONBELLEK[anahtar] = saklanan
        taze = True
    return {k: v for k, v in saklanan[2].items() if k in kaynaklar}, taze


def _agir_hesapla(book_slug: str, parcalar: list[str], kaynaklar: set[str]) -> dict[str, dict]:
    """İnceleme listesinin ağır parçaları: {parça: sonuç} (`ihlal` · `karsilik` · `grafik`)."""
    from . import sozluk_kapi, varlik_grafigi

    def bir(parca: str) -> dict:
        if parca == "ihlal":
            return sozluk_kapi.ihlal_supheleri(book_slug, kaynaklar)
        if parca == "karsilik":
            return sozluk_kapi.karsilik_supheleri(book_slug, kaynaklar)
        try:
            # Grafik yoksa boş döner; grafik hatası inceleme listesini düşürmemeli.
            return varlik_grafigi.kalite_nedenleri(book_slug)
        except sqlite3.Error:
            return {}

    return {p: bir(p) for p in parcalar}


_AYRI_SUREC_KILIDI = threading.Lock()


def _ayri_surecte(book_slug: str, parcalar: list[str], kaynaklar: set[str]) -> dict[str, dict]:
    """`_agir_hesapla`yı AYRI, düşük öncelikli bir Python sürecinde koşturur.

    Ölçüldü (sunucu, 2026-12-07): hesap sunucu sürecinin iş parçacığındayken dakikalarca GIL'i
    tutuyor, öteki istekler her SQLite adımında GIL'i geri almak için bekliyordu: uyarı ucu
    64 sn, önbellekteki bölüm 3 dk'da dönmedi (uygulama "kasıyor"). Ayrı süreçte sunucu
    yalnız sonucu bekler. Aynı anda tek süreç: e2-micro'nun belleği iki kopyayı kaldırmaz."""
    with _AYRI_SUREC_KILIDI:
        r = subprocess.run(
            [sys.executable, "-c", "from core.glossary import _cocuk_hesap; _cocuk_hesap()",
             book_slug, *parcalar],
            input=json.dumps(sorted(kaynaklar)), capture_output=True, text=True, errors="replace",
            cwd=Path(__file__).resolve().parent.parent, timeout=1800,
        )
    if r.returncode:
        raise RuntimeError(f"ayrı süreçte {parcalar} hesaplanamadı: {r.stderr[-800:]}")
    return json.loads(r.stdout)


def _cocuk_hesap() -> None:
    """`_ayri_surecte`nin çocuk süreç tarafı: argv = kitap, parçalar · stdin = kaynaklar (JSON)."""
    if hasattr(os, "nice"):
        os.nice(19)
    kitap, *parcalar = sys.argv[1:]
    json.dump(_agir_hesapla(kitap, parcalar, set(json.load(sys.stdin))), sys.stdout, default=sorted)


def _agir_nedenler(
    book_slug: str, satir_listesi: list[dict], kaynaklar: set[str], bayat_kabul: bool = False
) -> tuple[dict, dict, bool]:
    """(ihlaller, grafik nedenleri, ikisi de taze mi). Hesap ayrı süreçte (`_ayri_surecte`)."""
    ozet = _sozluk_ozeti(satir_listesi)
    imzalar = {
        "ihlal": _imza_sorgusu(book_slug, "SELECT COUNT(*), MAX(created_at), "
                               "SUM(LENGTH(COALESCE(glossary_leaks, ''))) FROM chapters WHERE book_slug = ?"),
        # Karşılık sapması şüphesi (Faz A2/A10) AYRI parça: kendi künye sütununa bakar, imzası
        # da o sütundan; bir kayıt hem ihlal hem sapma şüphesi taşıyabilir (iki ayrı neden).
        "karsilik": _imza_sorgusu(book_slug, "SELECT COUNT(*), MAX(created_at), "
                                  "SUM(LENGTH(COALESCE(karsilik_sapmasi, ''))) FROM chapters WHERE book_slug = ?"),
        # Karakter defteri de grafik nedeni üretir: işlenen bölüm değişince liste bayat kalmasın.
        # İki imza AYRI sorgu: defter tablosu yoksa grafik imzası yine çalışmalı.
        "grafik": (_imza_sorgusu(book_slug, "SELECT COUNT(*), MAX(updated_at), MAX(created_at) "
                                 "FROM varlik_bag WHERE book_slug = ?"),
                   _imza_sorgusu(book_slug, "SELECT COUNT(*), MAX(updated_at) FROM defter_isleme WHERE book_slug = ?"),
                   # Ad tutarlılığı açık kategori politikasına bağlıdır; ekleme/silme/değiştirme
                   # sözlük sürümünü artırmaz, bu yüzden politika ayrıca imzaya girer.
                   tuple(sorted(politikalar(book_slug).items()))),
    }
    hesaplanan: dict[str, dict] = {}

    def hesapla(parca: str):
        def calis() -> dict:
            # Eskiyen bütün parçalar TEK çocuk süreçte: her açılış (içe aktarmalar) saniyeler sürer.
            if parca not in hesaplanan:
                eski = {p for p, imza in imzalar.items()
                        if not _taze_mi(_AGIR_ONBELLEK.get((book_slug, p)), ozet, imza)}
                hesaplanan.update(_ayri_surecte(book_slug, sorted(eski | {parca}), kaynaklar))
            return hesaplanan[parca]
        return calis

    ihlaller, ihlal_taze = _onbellekli(
        book_slug, "ihlal", ozet, imzalar["ihlal"], kaynaklar, hesapla("ihlal"), bayat_kabul)
    karsilik, karsilik_taze = _onbellekli(
        book_slug, "karsilik", ozet, imzalar["karsilik"], kaynaklar, hesapla("karsilik"), bayat_kabul)
    for kaynak, n in karsilik.items():
        ihlaller = {**ihlaller, f"{kaynak}\x00karsilik": {**n, "kaynak": kaynak}}
    ihlal_taze = ihlal_taze and karsilik_taze
    grafik, grafik_taze = _onbellekli(
        book_slug, "grafik", ozet, imzalar["grafik"], kaynaklar, hesapla("grafik"), bayat_kabul)
    return ihlaller, grafik, ihlal_taze and grafik_taze


def _arka_planda_tazele(book_slug: str) -> None:
    """Ağır parçaları arka planda hesapla; kitap başına aynı anda en çok bir iş."""
    with _KAYIT_KILIDI:
        if book_slug in _ARKA_HESAPLAR:
            return
        _ARKA_HESAPLAR.add(book_slug)

    def calis():
        try:
            satirlar = get_glossary_rows(book_slug)
            _agir_nedenler(book_slug, satirlar, {r["source"] for r in satirlar})
        except Exception:  # noqa: BLE001 — arka plan işi sunucuyu düşürmez; sonraki istek yeniden dener
            logging.getLogger(__name__).exception("inceleme listesi arka planda hesaplanamadı: %s", book_slug)
        finally:
            with _KAYIT_KILIDI:
                _ARKA_HESAPLAR.discard(book_slug)

    threading.Thread(target=calis, name=f"sozluk-inceleme-{book_slug}", daemon=True).start()


def sozluklu_kitaplar() -> list[str]:
    """Sözlüğünde kayıt olan kitaplar (sunucu açılışındaki ısıtma için)."""
    conn = _connect()
    try:
        return [r[0] for r in conn.execute("SELECT DISTINCT book_slug FROM glossary")]
    finally:
        conn.close()


def inceleme_listesi(book_slug: str) -> list[dict]:
    """Güncel inceleme listesi; ağır parçalar eskiyse hesaplanmasını BEKLER."""
    return inceleme_durumu(book_slug, bayat_kabul=False)[0]


ORNEK_EN_COK = 2
ORNEK_UZUNLUK = 600


def inceleme_ornekleri(satir: dict, ceviriler: dict[int, list[str]] | None = None,
                       kaynaklar: dict[int, list[str]] | None = None) -> list[dict]:
    """İnceleme kartında gösterilecek Türkçe örnek CÜMLE: [{"bolum", "metin", "vurgu", "dil"}].

    Kullanıcı kararı (2026-12-14): kayıt bir bölümde eklendiği için sözlüğe girdi; alıntı YALNIZ o
    bölümden (`first_chapter`) ve Türkçe olur, İngilizce cümle ya da başka bölüm gösterilmez. Önce
    saklanan köken cümlesi, yoksa o bölümün çevirisinde karşılığı taşıyan cümle. Bölümü bilinmeyen
    (elle eklenmiş) kayıtta doğrulama bağlamının çevirideki paragrafı aranır (2026-11-24).
    """
    hedef = satir.get("target") or satir["source"]
    ilk = satir.get("first_chapter")
    if isinstance(ilk, int):
        if satir.get("kaynak_cumle"):
            return [{"bolum": ilk, "metin": satir["kaynak_cumle"], "vurgu": hedef, "dil": "tr"}]
        bulunan = ornek_cumlesi("\n\n".join((ceviriler or {}).get(ilk) or []),
                                "\n\n".join((kaynaklar or {}).get(ilk) or []), satir["source"], hedef)
        return [{"bolum": ilk, "metin": bulunan[0], "vurgu": bulunan[1], "dil": "tr"}] if bulunan else []
    try:
        not_ = json.loads(satir.get("dogrulama_notu") or "{}")
    except (TypeError, ValueError):
        not_ = {}
    baglamlar = [b for b in ((not_.get("baglamlar") or []) if isinstance(not_, dict) else [])
                 if isinstance(b, dict) and b.get("metin")]
    tr_out = []
    for b in baglamlar:
        parca = str(b.get("id") or "").split(":")
        bolum = int(parca[0]) if parca and parca[0].isdigit() else None
        par = int(parca[1]) if len(parca) > 1 and parca[1].isdigit() else None
        paragraflar = (ceviriler or {}).get(bolum) or []
        if par is not None and par < len(paragraflar):
            bulunan = _cumle_bul(paragraflar[par], hedef)
            if bulunan:
                tr_out.append({"bolum": bolum, "metin": bulunan[0], "vurgu": bulunan[1], "dil": "tr"})
        if len(tr_out) >= ORNEK_EN_COK:
            break
    if not tr_out and satir.get("kaynak_cumle"):
        return [{"bolum": None, "metin": satir["kaynak_cumle"], "vurgu": hedef, "dil": "tr"}]
    return tr_out


_CUMLE_SINIRI = re.compile(r"(?<=[.!?…])[\"'”’»]?\s+")


def _cumle_bul(paragraf: str, terim: str) -> tuple[str, str] | None:
    """Paragraftaki, terimi (Türkçe ekli/yumuşamış biçimleri dahil) taşıyan ilk cümle ve eşleşen kısım."""
    # Kesme işaretli ek kökten ayrılır: "Klanı'nın" kayıtlıyken metinde "Klanı kompleksine" geçebilir.
    sozcukler = [w for w in (re.split(r"['’]", x)[0] for x in re.split(r"\s+", (terim or "").strip())) if w]
    if not sozcukler:
        return None
    # Kök: son harf düşer (Kurdu/Kurt yumuşaması, ünlü düşmesi), ardından ek gelebilir.
    desen = re.compile(r"\s+".join(re.escape(w[:-1] if len(w) > 4 else w) + r"[\w'’]*" for w in sozcukler),
                       re.IGNORECASE)
    for cumle in _CUMLE_SINIRI.split(" ".join((paragraf or "").split())):
        m = desen.search(cumle)
        if m:
            return cumle.strip(), m.group(0)
    return None


def kaynakta_gecer(kaynak: str, source: str) -> bool:
    """Terim (çoğul/ekli biçimleriyle) bölümün İngilizce metninde geçiyor mu."""
    return any(_cumle_bul(p, source) for p in (kaynak or "").split("\n\n") if p.strip())


def ornek_cumlesi(ceviri: str, kaynak: str | None, source: str, target: str) -> tuple[str, str] | None:
    """Kaydın çıktığı yerin TÜRKÇE alıntısı ve vurgusu: (metin, vurgu) ya da None.

    Kayıt bir paragraftan çıkar (kullanıcı, 2026-12-14: alıntı boş kalamaz). Önce çeviride karşılığı
    taşıyan cümle; karşılık başka yazılmışsa İngilizce kaynakta terimin geçtiği paragraf bulunur ve
    çevirideki AYNI sıradaki paragraf alınır (kaynak ile çeviri paragraf-hizalı)."""
    tr = [x for x in (ceviri or "").split("\n\n") if x.strip()]
    for paragraf in tr:
        bulunan = _cumle_bul(paragraf, target or source)
        if bulunan:
            return bulunan[0][:_METIN_SINIRI["kaynak_cumle"]], bulunan[1]
    en = [x for x in (kaynak or "").split("\n\n") if x.strip()]
    if len(en) != len(tr):
        return None
    for i, paragraf in enumerate(en):
        if _cumle_bul(paragraf, source):
            return " ".join(tr[i].split())[:ORNEK_UZUNLUK], ""
    return None


def _ornek_cevirileri(book_slug: str, satirlar: list[dict], ek_bolumler=(),
                     sutun: str = "translation") -> dict[int, list[str]]:
    """Örnek cümleler için gereken bölümlerin çeviri (ya da hizalı `source_text`) paragrafları, TEK sorguyla."""
    gerekli = {int(n) for n in ek_bolumler if n}
    for r in satirlar:
        for kimlik in re.findall(r'"id": "(\d+):', r.get("dogrulama_notu") or ""):
            gerekli.add(int(kimlik))
    if not gerekli:
        return {}
    conn = _connect()
    try:
        assert sutun in ("translation", "source_text")
        sorgu = (f"SELECT chapter_no, {sutun} FROM chapters WHERE book_slug = ? AND {sutun} IS NOT NULL "
                 f"AND chapter_no IN ({','.join('?' * len(gerekli))})")
        return {no: [p for p in ceviri.split("\n\n") if p.strip()]
                for no, ceviri in conn.execute(sorgu, (book_slug, *sorted(gerekli)))}
    except sqlite3.OperationalError:
        return {}
    finally:
        conn.close()


def inceleme_durumu(book_slug: str, bayat_kabul: bool = True) -> tuple[list[dict], bool]:
    """(liste, güncelleniyor). İncelenecek kayıtlar, NEDENLERİYLE. Onaylanmış kayıt listeye
    yalnız ad çelişkisi ya da anlam nöbeti kartıyla girer.

    `bayat_kabul` (arayüz ucu): ağır parçaların saklı sonucu eskiyse beklemeden onunla
    döner ve `güncelleniyor=True` der; tazesi arka planda hesaplanır. Ucuz nedenler
    (yeni ekleme, yakın yazım, çakışma, aile) her zaman günceldir.

    Nedenler: yeni otomatik ekleme · tek harf yakın yazım (`yakin_terimler`) · aynı
    karşılığa giden farklı kaynaklar (`karsilik_cakismalari`) · terim ailesinde yazım
    stili ayrışması (`kardes_tutarsizliklari`). İkinci bir denetim motoru KURULMADI:
    bakım fonksiyonları zaten vardı, burada açıklanabilir uyarıya dönüşüyorlar.
    """
    from . import sozluk_kapi

    # Görülme eşiğinin altındaki aday listede görünmez (tek bölümlük tarifler okuru yormasın).
    satir_listesi = [r for r in get_glossary_rows(book_slug) if not esik_altinda(r)]
    satirlar = {r["source"]: r for r in satir_listesi}
    nedenler: dict[str, list[dict]] = {}

    def ekle(kaynak, tur, aciklama, ilgili=(), **ek):
        if kaynak in satirlar and satirlar[kaynak].get("inceleme") != "onaylandi":
            liste = nedenler.setdefault(kaynak, [])
            if any(n["tur"] == tur and n["aciklama"] == aciklama for n in liste):
                return  # saklı kapı nedeni ile canlı hesap aynı şeyi söyleyebilir
            liste.append({"tur": tur, "aciklama": aciklama, "ilgili": list(ilgili), **ek})

    politika = politikalar(book_slug)
    for kaynak, r in satirlar.items():
        if r.get("inceleme") == "bekliyor" and r.get("origin") == "auto" and not r.get("kapi"):
            ekle(kaynak, "yeni_otomatik", "Çeviri sırasında otomatik eklendi, henüz incelenmedi.")
        if r.get("dogrulama") == "gecti" and r.get("durum") == TUTULDU:
            ekle(kaynak, "model_uygun", "Model doğrulaması uygun buldu; modelin senin kararlarınla uyumu "
                 "düşük olduğu için kendiliğinden kural yapılmadı, onayını bekliyor.")
        # Kapının (ya da geriye dönük denetimin) yazdığı nedenler.
        try:
            for n in json.loads(r.get("kapi") or "[]"):
                ekle(kaynak, n.get("tur", "kapi"), n.get("aciklama", ""), n.get("ilgili") or ())
        except (TypeError, json.JSONDecodeError):
            pass
        if r.get("dogrulama") == "sorunlu":
            try:
                not_ = json.loads(r.get("dogrulama_notu") or "{}")
            except (TypeError, json.JSONDecodeError):
                not_ = {}
            parcalar = [not_.get("sorun") or "Model doğrulaması bu karşılığı sorunlu buldu."]
            if not_.get("geri_ceviri"):
                parcalar.append(f"Geri çeviri: '{not_['geri_ceviri']}'.")
            if not_.get("oneri"):
                parcalar.append(f"Öneri: {not_['oneri']}.")
            ekle(kaynak, sozluk_kapi.DOGRULAMA, " ".join(parcalar), oneri=not_.get("oneri"))
        sorun = sozluk_kapi.politika_ihlali(r.get("tur"), kaynak, r.get("target") or "", politika)
        if sorun:
            ekle(kaynak, sozluk_kapi.POLITIKA, sorun)
    for kaynak, n in sozluk_kapi.kalip_tutarsizliklari(satir_listesi).items():
        ekle(kaynak, n["tur"], n["aciklama"], n["ilgili"])
    # AD ÇELİŞKİSİ: onaylı kayıtta da gösterilir (iki yanlış da onaylanmış olabilir). Çift başına
    # TEK kart: önce onaysız, sonra otomatik, sonra en yeni kayıtta; "Doğru" çelişkiyi kapatır.
    conn = _connect()
    try:
        kabul = {a for a, in conn.execute(
            "SELECT anahtar FROM sozluk_celiski_kabul WHERE book_slug = ?", (book_slug,))}
    finally:
        conn.close()
    for c in _ad_celiskileri(satir_listesi):
        if c["anahtar"] in kabul:
            continue
        uyeler = [satirlar[k] for k in c["kaynaklar"]]
        kart = min(uyeler, key=lambda r: (r.get("inceleme") == "onaylandi", r.get("origin") != "auto",
                                          -(r.get("created_at") or 0)))
        digerleri = [r for r in uyeler if r is not kart]
        nedenler.setdefault(kart["source"], []).append({
            "tur": sozluk_kapi.AD_CELISKISI,
            "aciklama": "Aynı ad başka kayıtta farklı çevrilmiş: "
                        + ", ".join(f"{r['source']} → {r['target']}" for r in digerleri)
                        + ". Aynı şeyse karşılıkları eşitle; farklı şeylerse Doğru de.",
            "ilgili": [r["source"] for r in digerleri], "anahtar": c["anahtar"],
            "bolum": max(r.get("first_chapter") or 0 for r in uyeler)})
    ihlaller, grafik, taze = _agir_nedenler(book_slug, satir_listesi, set(satirlar), bayat_kabul)
    if not taze:
        _arka_planda_tazele(book_slug)
    for kaynak, n in ihlaller.items():
        # Karşılık şüphesi anahtarı "kaynak\0karsilik" taşır (aynı kayıtta iki neden olabilir).
        ekle(n.get("kaynak", kaynak), n["tur"], n["aciklama"], (), bolumler=n.get("bolumler"))
    # VARLIK GRAFİĞİ kuralları (sınıf sözcüğü karışması, aynı kişinin adları).
    for kaynak, liste in grafik.items():
        for n in liste:
            # Ek alanlar (ör. takma ad kararının kimlikleri) arayüzün eylem düğmelerine gider.
            ek = {a: v for a, v in n.items() if a not in ("tur", "aciklama", "ilgili")}
            ekle(kaynak, n["tur"], n["aciklama"], n.get("ilgili") or (), **ek)
    for a, b in yakin_terimler(book_slug):
        ekle(a, "yakin_yazim", f"'{b}' ile tek harf farklı — biri yazım hatası olabilir.", [b])
        ekle(b, "yakin_yazim", f"'{a}' ile tek harf farklı — biri yazım hatası olabilir.", [a])
    for hedef, kaynaklar in karsilik_cakismalari(book_slug):
        for k in kaynaklar:
            digerleri = [x for x in kaynaklar if x != k]
            ekle(k, "karsilik_cakismasi",
                 f"Aynı karşılığa giden başka kaynaklar var: {', '.join(digerleri)}. "
                 "Aynı varlıksa alternatif yazım yap; değilse karşılıklar ayrışmalı.", digerleri)
    for _kelime, aile in kardes_tutarsizliklari(book_slug):
        uyeler = [k for k, _ in aile]
        # YALNIZ büyük/küçük harfi KAYNAĞINDAN ayrışan üye işaretlenir. Ailenin tamamı
        # işaretlenince (ölçüldü, sunucu 2026-09-16) shadow-slave'de 751 terimin 155'i
        # listeye girdi — "bone colossus -> kemik dev" gibi TUTARLI küçük harfli cins
        # isimler de. Her şeye uyaran liste görmezden gelinir; bu ölçütle 14 üye kaldı.
        for k in [k for k, h in aile if k[:1].isupper() != (h or "")[:1].isupper()]:
            ekle(k, "kardes_tutarsizligi",
                 "Aynı ad ailesinde büyük harf/tire stili ayrışıyor: "
                 + ", ".join(f"{x} → {satirlar[x]['target']}" for x in uyeler if x in satirlar), [
                     x for x in uyeler if x != k])
    # ANLAM NÖBETİ kartları: kayıt onaylı olsa da girer (nöbet çoğunlukla onaylı kayda düşer).
    from . import anlam_nobeti

    kaynak_adi = {r.get("kimlik"): k for k, r in satirlar.items()}
    for kart in anlam_nobeti.kartlar(book_slug):
        kaynak = kaynak_adi.get(kart["kimlik"])
        if not kaynak:
            continue
        ozet = "; ".join(f"{x.get('ne_zaman') or '?'} → {x.get('karsilik')}" for x in kart["satirlar"][1:])
        aciklama = (f"{kart['bolum']}. bölüm civarında kitapta yeni bir anlamda geçmeye başladı: {ozet}."
                    if kart["tur"] == "yeni_anlam" else f"Kitapta başka bir anlamda da geçiyor: {ozet}.")
        nedenler.setdefault(kaynak, []).append({
            "tur": kart["tur"], "aciklama": aciklama, "ilgili": [], "nobet_id": kart["id"],
            "bolum": kart["bolum"], "satirlar": kart["satirlar"], "gundelik": kart["gundelik"],
            "kosulsuz": kart["kosulsuz"]})
    # Önce kesin hatalar (biçim, yasak), sonra iki kavramı birleştiren çakışmalar ve
    # model doğrulamasının reddi, en son stil/yeni ekleme bilgisi.
    oncelik = {
        "yeni_anlam": 1, "iki_anlam": 2,
        "bicim": 0, "yasak_karsilik": 0, "karsilik_cakismasi": 1, "dogrulama": 1,
        "ad_celiskisi": 1,
        "sozcuk_karismasi": 1, "ad_tutarliligi": 2, "grafik_celiski": 1,
        "grafik_takma_ad": 2, "grafik_kosul_onerisi": 2, "grafik_genel_sozcuk": 2,
        "ihlal_suphesi": 2, "karsilik_suphesi": 2, "sayi_uyumsuzlugu": 2, "politika": 2, "yakin_yazim": 3,
        "kalip_tutarsizligi": 4, "kardes_tutarsizligi": 4, "yeni_otomatik": 5,
    }
    alintisiz = [satirlar[k].get("first_chapter") for k in nedenler
                 if not satirlar[k].get("kaynak_cumle") and isinstance(satirlar[k].get("first_chapter"), int)]
    ceviriler = _ornek_cevirileri(book_slug, [satirlar[k] for k in nedenler], ek_bolumler=alintisiz)
    kaynaklar = _ornek_cevirileri(book_slug, [], ek_bolumler=alintisiz, sutun="source_text")
    liste = [{**satirlar[k], "nedenler": n, "ornekler": inceleme_ornekleri(satirlar[k], ceviriler, kaynaklar)}
             for k, n in nedenler.items()]
    liste.sort(key=lambda x: (min(oncelik.get(n["tur"], 3) for n in x["nedenler"]), -(x.get("created_at") or 0)))
    return liste, not taze
