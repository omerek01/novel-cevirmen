"""Kitap VARLIK GRAFİĞİ: sözlük kayıtları arasındaki bağlar (`PLAN-varlik-grafigi.md`).

Düğüm = sözlük kaydı (`glossary.kimlik`). Ayrı bir varlık tablosu AÇILMADI:
kimlik zaten kavramın ömür boyu adı, tür/tanım/alternatif yazım da orada; ikinci
bir kaynak sözlükle zamanla ayrışırdı (bu projede iki kaynaklı her bilgi ayrıştı).
Burada yalnız BAĞLAR durur (`varlik_bag`).

Bağ kaynakları, güven sırasıyla:
  * `sistem` — Spell'in rün mesajları (Shadow Slave), deterministik, API'siz.
    Sunucu kopyasında ölçüldü: 40 `Memory:` bloğu, 58 `You have slain`, 18 `True
    Name`, 26 `Attribute` satırı; rün blokları düzenli (`Name: … / True Name: … /
    Memories: [..] / Attributes: [..] / Aspect: [..]`).
  * `model` — ayrı bir çıkarım işi (`varlik_cikarim`), kanıt cümlesi birebir
    doğrulanır.
  * `manual` — okuyucudan.

SPOILER: her bağ `ilk_bolum` taşır. Okuyucu bağları okuma konumuna göre süzer;
varsayılan GİZLİ (kullanıcı kararı 2026-10-06). `ilk_bolum` yalnız KÜÇÜLTÜLÜR:
daha eski bir kanıt bulunursa bağ daha erken kurulmuş demektir; daha geç bir kanıt
bağı geç göstermemeli.

Bu modül sözlüğü DEĞİŞTİRMEZ.
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time

from . import cache, db, glossary, runler

# ---------- ilişki sözlüğü (denetimli) ----------
# Serbest metin ilişki grafiği çöplüğe çevirir; sabit tipler (graphify'ın kod
# tarafındaki calls/imports gibi). Yön tek: ÖZNE -> NESNE. Ters yön sorguda türer.
# `tekil`: öznenin aynı anda tek değeri olur (rütbe değişir); güncel değer, okuma
# konumundan önceki EN SON bağdır — kapanış (`son_bolum`) yazmak gerekmez.
ILISKILER: dict[str, dict] = {
    "takma_adi": {"etiket": "takma adı", "ters": "kimin takma adı", "grup": "kimlik"},
    "gercek_adi": {"etiket": "Gerçek Adı", "ters": "kimin Gerçek Adı", "grup": "kimlik", "tekil": True},
    "unvani": {"etiket": "unvanı", "ters": "kimin unvanı", "grup": "kimlik"},
    "anisi": {"etiket": "Anısı", "ters": "sahibi", "grup": "sahiplik"},
    "golgesi": {"etiket": "Gölgesi", "ters": "efendisi", "grup": "sahiplik"},
    # Sunny'nin KENDİ gölgeleri (Görünüşünün parçası; her Gölge Çekirdeği bir tane):
    # adları rünlerde geçmez, Sunny takar ("the gloomy shadow"). Gölge KÖLELERİNDEN
    # (Saint, Nightmare — `golgesi`) ayrıdır; aynı ilişkiye konsalar kartta karışırlardı.
    "kendi_golgesi": {"etiket": "kendi gölgesi", "ters": "kimin kendi gölgesi", "grup": "sahiplik"},
    "yanki": {"etiket": "Yankısı", "ters": "efendisi", "grup": "sahiplik"},
    "yetenegi": {"etiket": "yeteneği", "ters": "kimin yeteneği", "grup": "sahiplik"},
    # Anının EFSUNU ("Memory Enchantments: [Unbroken]"); efsunun ne yaptığı bağın
    # KANITINDA durur ("Enchantment Description" satırı). Ölçülen (2026-10-07): 13
    # efsun satırının hiçbiri bağa dönmüyordu ve model `Doubtless`ı nitelik sanmıştı.
    "efsunu": {"etiket": "efsunu", "ters": "hangi Anının efsunu", "grup": "sahiplik"},
    "niteligi": {"etiket": "niteliği", "ters": "kimin niteliği", "grup": "sahiplik"},
    "gorunusu": {"etiket": "Görünüşü", "ters": "kimin Görünüşü", "grup": "sahiplik"},
    "klani": {"etiket": "klanı", "ters": "üyesi", "grup": "toplum"},
    "lideri": {"etiket": "lideri", "ters": "yönettiği", "grup": "toplum"},
    # `kapatir`: bu ilişki ONAYLI olarak kurulunca aynı çiftin açık bağlarından
    # hangilerini KAPATIR (Faz 1F). Varsayılan hiçbiri — ilişkiler bir arada var
    # olabilir; kapanma yalnız burada açıkça bildirilince olur.
    "yoldasi": {"simetrik": True, "etiket": "yoldaşı", "ters": "yoldaşı", "grup": "toplum",
                "kapatir": ("dusmani",)},
    "akrabasi": {"simetrik": True, "etiket": "akrabası", "ters": "akrabası", "grup": "toplum"},
    "dusmani": {"simetrik": True, "etiket": "düşmanı", "ters": "düşmanı", "grup": "toplum",
                "kapatir": ("yoldasi",)},
    "ogretmeni": {"etiket": "öğretmeni", "ters": "öğrencisi", "grup": "toplum"},
    # Shadow Bond (Sunny'nin doğuştan yeteneği): Gerçek Adını bilen onun efendisi olur; rünlerde
    # "Master: Changing Star." (352, 524); çözücü rün satırından kurar.
    "efendisi": {"etiket": "efendisi", "ters": "hizmetkârı", "grup": "toplum"},
    # O DÖNEM yaşadığı/bulunduğu bölge (ilk_bolum dönemi gösterir); sahnelik anlık
    # konum değil. Ölçülen: `Kai -> Forgotten Shore` arc boyunca doğru bilgi.
    "bulundugu_yer": {"etiket": "bulunduğu yer (o dönem)", "ters": "orada bulunan", "grup": "mekan"},
    "parcasi": {"etiket": "parçası olduğu yer", "ters": "içerdiği", "grup": "mekan"},
    "turu": {"etiket": "türü", "ters": "örneği", "grup": "duzen"},
    "rutbesi": {"etiket": "rütbesi", "ters": "bu rütbede", "grup": "duzen", "tekil": True},
    # Gölgeler evrimleşir (Soul Serpent: Monster -> Demon -> Devil): sınıf da değişir.
    "sinifi": {"etiket": "sınıfı", "ters": "bu sınıfta", "grup": "duzen", "tekil": True},
    "ust_basamak": {"etiket": "bir üst basamak", "ters": "bir alt basamak", "grup": "duzen"},
    # Anının eşya türü ("Memory Type: Armor"). `sinifi` KULLANILMADI: sınıf nesneleri
    # kalite denetiminde sınıf SÖZCÜĞÜ sayılır ve Zırh/Kılıç orada gürültü üretirdi.
    "esya_turu": {"etiket": "eşya türü", "ters": "bu türde eşya", "grup": "duzen", "tekil": True},
    # ZAMANLA DEĞİŞEN KİMLİK (kullanıcı örneği, 2026-10-07): Sunny'nin gölgesi Saint
    # önce bir Yankıydı (Stone Saint), gölgeye çevrildi, sonra Marble Saint'e evrildi.
    # Biçimler ayrı karakter değildir; `bicimi` o dönemki adı/formu verir (tekil: konumdan
    # önceki en son biçim geçerli), `donustu` eski biçimden yenisine evrimi kaydeder.
    "bicimi": {"etiket": "o dönemki biçimi", "ters": "kimin biçimi", "grup": "kimlik", "tekil": True},
    "donustu": {"etiket": "dönüştüğü biçim", "ters": "önceki biçimi", "grup": "kimlik"},
    "oldurdu": {"etiket": "öldürdü", "ters": "öldüreni", "grup": "olay"},
    # Bir GRUBA üyelik (ekip, bölük, lonca) — klan değil. Grubun lideri `lideri` ile
    # (grup -> kişi). Kullanıcı örneği: Sunny'nin Antarktika ekibi.
    "grubu": {"etiket": "bağlı olduğu grup", "ters": "üyesi", "grup": "toplum"},
    # Durum rününün iki satırı ("Flaw: [...]", "Dream Anchor: [...]"); ikisi de
    # 2026-10-07'ye dek hiç okunmuyordu (Sunny'nin 848. bölüm bloğu).
    "kusuru": {"etiket": "Kusuru", "ters": "kimin Kusuru", "grup": "sahiplik"},
    "ruya_capasi": {"etiket": "Rüya Çapası", "ters": "kimin Rüya Çapası", "grup": "mekan", "tekil": True},
    # KİŞİ FİŞİ ad türleri (2026-12-11): yalnız ELLE kurulur (`elle`). Model istemine ve
    # model çıktısı denetimine girmez (`MODEL_ILISKILERI`): çeviri/çıkarım istemleri ölçülmeden
    # değişmesin. `adi`: kullanıcının eklediği türler, tür adı bağın `ad_turu` alanında.
    "asil_adi": {"etiket": "asıl adı", "ters": "kimin asıl adı", "grup": "kimlik", "elle": True},
    "donem_adi": {"etiket": "dönem adı", "ters": "kimin dönem adı", "grup": "kimlik", "elle": True},
    "adi": {"etiket": "adı", "ters": "kimin adı", "grup": "kimlik", "elle": True},
}
MODEL_ILISKILERI = {k: v for k, v in ILISKILER.items() if not v.get("elle")}
ORIGIN_ONCELIGI = {"model": 0, "sistem": 1, "manual": 2}
# `durum` İŞ AKIŞI durumudur (inceleme): aday / onaylandi / reddedildi. Hikâyede
# DOĞRU olup olmadığı DEĞİL — o `durum_bilgisi` (Faz 1D).
DURUMLAR = ("aday", "onaylandi", "reddedildi")

# ---------- ZAMAN ve BİLGİ DURUMU (Faz 1B–1E, 2026-10-07) ----------
# İki ayrı saat vardır ve KARIŞTIRILMAZ:
#   ilk_bolum          = learned_at: okurun / anlatının bilgiyi ÖĞRENDİĞİ bölüm.
#                        SPOILER süzgecinin TEK ölçütüdür (`ilk_bolum <= okur bölümü`).
#   gecerli_baslangic  = hikâye kronolojisinde DOĞRU olmaya başladığı bölüm.
#   gecerli_bitis      = hikâye kronolojisinde doğru olmaktan çıktığı bölüm.
#   bitis_ogrenildigi  = bitişin ÖĞRENİLDİĞİ bölüm (o da spoiler süzgecine tabi).
# Örnek: 800. bölüm "X 300'de Tarikat'a katılmıştı" der -> ilk_bolum 800,
# gecerli_baslangic 300; 500'deki okur bu bağı GÖRMEZ.
# NULL = BİLİNMİYOR. `gecerli_baslangic` NULL ise "ilk_bolum'da başladı" VARSAYILMAZ;
# `gecerli_bitis` NULL "sonsuza dek doğru" demek DEĞİLDİR, "bitiş kurulmadı" demektir.
DURUM_BILGISI = ("confirmed", "strongly_implied", "believed", "rumor", "uncertain", "disproven", "deception")
# Sonradan doğrulanan farklı bir bilgiyle ÇÜRÜTÜLEBİLEN durumlar.
CURUTULEBILIR = frozenset(("believed", "rumor", "uncertain", "strongly_implied", "deception"))


def _durum_bilgisi_denetle(deger: str | None) -> str | None:
    if deger is not None and deger not in DURUM_BILGISI:
        raise ValueError(f"Bilinmeyen durum_bilgisi: {deger!r}")
    return deger

# ---------- kitap profilleri ----------
# Rün mesajlarının biçimi kitaba özgüdür; yeni kitap = yeni kayıt (fetch.SITES gibi).
# Bilinmeyen kitapta sistem katmanı sessizce boş kalır.
KITAP_PROFILLERI: dict[str, dict] = {
    "shadow-slave": {
        "ana_karakter": "Sunny",
        # Rünlerdeki `Name: Sunless` ana karakterdir; `Sunny` onun takma adı.
        "ana_karakter_adlari": ("Sunless",),
        "run_bicimi": "shadow_slave",
        # ANLAM DÜĞÜMLERİ: TEK sözlük kaydının iki ayrı varlığı adlandırdığı yerler
        # (kullanıcı bildirimi, 2026-10-07: "Sunny'nin gölgesi Saint ile Aziz rütbesi
        # olan Saint karışıyordu"). Grafikte ikinci düğüm `<kimlik>#<anlam>` olur;
        # sözlük ve çeviri talimatı DEĞİŞMEZ. `taban_iliskileri` (yön, ilişki) tabanda
        # kalır, geri kalan her bağ anlam düğümüne gider. Ölçülen: tek düğümken Saint
        # kategori sayılıyor ve gölgenin öldürdükleri ("Saint -> öldürdü -> Black
        # Knight") "kategori özne olamaz" diye reddediliyordu.
        "anlam_dugumleri": {
            "Saint": {
                "anlam": "golge", "etiket": "gölge", "karsilik": "Saint",
                "taban_iliskileri": (("nesne", "rutbesi"), ("nesne", "unvani"),
                                     ("ozne", "ust_basamak"), ("nesne", "ust_basamak")),
                "takma_adlari": ("Shadow Saint",),
                # Metindeki geçişi sınıflayan kurallar (`anlam_ayirici`). Gölge 106'da geliyor.
                "ayirici": {
                    "baslangic_bolumu": 106,
                    "bicim_onekleri": ("Stone", "Marble", "Shadow"),
                    "taban_oncesi": ("rank", "ranks", "Master", "Masters", "Sovereign", "Sovereigns",
                                     "Transcendent", "Transcendents", "become", "became", "becoming"),
                },
            },
        },
        # SABİT bağlar: rünlerde geçmeyen ama kesin bilinen ilişkiler (kullanıcı
        # bildirimi, 2026-10-07). İlk bölüm ve kanıt, nesnenin kitapta İLK geçtiği
        # cümleden çıkarımda bulunur (`sistem_baglarini_cikar`). Ölçülen ilk geçişler
        # Gölge Çekirdeği sayacıyla örtüşüyor: creepy 527 (3/7 @526), haughty 702 (4/7 @702).
        "sabit_baglar": (
            ("Sunny", "kendi_golgesi", "happy shadow"),
            ("Sunny", "kendi_golgesi", "gloomy shadow"),
            ("Sunny", "kendi_golgesi", "creepy shadow"),
            ("Sunny", "kendi_golgesi", "Haughty Shadow"),
            # Sunny'nin Antarktika ekibi (kullanıcı bildirimi). Kitapta ekibin ADI yok
            # ("cohort"); düğüm elle eklenmiş `Sunny's cohort` kaydı. Ölçülen: altı ad
            # 822 ve 834'te birlikte sayılıyor, "cohort" ile 23 kez, bölük adıyla 3 kez
            # geçiyor — ekip bölüğün KENDİSİ değil. Dördüncü öğe SABİT ilk bölümdür:
            # nesne metinde hiç geçmeyebilir, kanıt o bölümde öznenin geçtiği cümledir.
            ("Kim", "grubu", "Sunny's cohort", 822),
            ("Belle", "grubu", "Sunny's cohort", 822),
            ("Dorn", "grubu", "Sunny's cohort", 822),
            ("Luster", "grubu", "Sunny's cohort", 822),
            ("Samara", "grubu", "Sunny's cohort", 822),
            ("Quentin", "grubu", "Sunny's cohort", 822),
            ("Sunny's cohort", "lideri", "Sunny", 822),
        ),
        # Spell'in GENEL sistem terimleri: belirli bir varlık değil, kategori.
        # Ölçülen hata (Vertex, 15 bölüm): `Sunny -> yetenegi -> Abilities`,
        # `Nephis -> yetenegi -> Aspect Ability`, `Gateway -> parcasi -> ...`,
        # `Noctis -> unvani -> Lord`. Grafikten gelen sınıf/rütbeler ve onların
        # bileşimleri (`Fallen Terror`) de kategori sayılır (`kategori_kimlikleri`).
        # `Saint` ve `Nightmare` BİLEREK yok: ikisi de Sunny'nin gölgelerinin ADI
        # (koşullu sözlük kayıtları) — kategori sayılsalar bağları engellenirdi.
        "kategori_terimleri": (
            "Ability", "Abilities", "Aspect", "Aspects", "Aspect Ability", "Aspect Abilities",
            "Attribute", "Attributes", "Memory", "Memories", "Echo", "Echoes", "Shadow", "Shadows",
            "Flaw", "Flaws", "Gate", "Gates", "Gateway", "Gateways", "Seed", "Spell", "Rank",
            "Ranks", "Class", "Classes", "Tier", "Lord", "Lords", "Master", "Masters",
            "Saints", "Sovereign", "Sovereigns", "Legacy", "Legacies", "Citadel", "Citadels",
            "Nightmare Creature", "Nightmare Creatures", "Nightmares",
            "Sleeper", "Sleepers", "Dreamer", "Dreamers", "Awakened", "Aspirant", "Aspirants",
            "Transcendents", "Supremes", "Soul Core", "Soul Shards", "Shadow Core", "Relic",
            # Toplanan KAYNAKLAR (ölçülen: `Sunny -> niteligi -> Shadow Fragments`).
            "Shadow Fragment", "Shadow Fragments", "Soul Fragment", "Soul Fragments",
            "Soul Shard", "Soul Essence", "Shard Memory", "Shard Memories",
            "Dormant Ability", "Awakened Ability", "Ascended Ability", "Transformation Ability",
        ),
        # Spell'in sıralı düzenleri (kitap metninden, `CLAUDE.md` `Great -> Ulu`
        # kaydındaki dizi). Rütbe merdiveni `ust_basamak` bağlarıyla tohumlanır.
        "diziler": {
            "canavar_rutbesi": ("Dormant", "Awakened", "Fallen", "Corrupted", "Great", "Cursed", "Unholy"),
            "insan_rutbesi": ("Dormant", "Awakened", "Ascended", "Transcendent", "Supreme", "Sacred", "Divine"),
            # Kabus Yaratığı SINIFLARI da sıralıdır (rün mesajlarındaki "dormant beast",
            # "fallen monster", "corrupted demon"...); grafikten tek tek öğrenmek eşiğe
            # takılıyordu (Terror yalnız bir bağda) — bileşik kategori (`Fallen Terror`)
            # tanınmıyordu.
            "yaratik_sinifi": ("Beast", "Monster", "Demon", "Devil", "Tyrant", "Terror", "Titan"),
        },
        # Dizi DIŞINDA kalan ama rütbe sayılan adlar (insan tarafının yaygın karşılıkları).
        # `rutbesi` ilişkisinin nesnesi bunlardan ya da dizilerden değilse UNVANDIR
        # (ölçülen, 502 bağlık inceleme: Artisan, Chain Lord, Prince of War, Dream
        # Champion, Sorcerer of the East "rütbe" diye yazılmıştı — 20 bağ).
        "ek_rutbeler": ("Aspirant", "Sleeper", "Dreamer", "Master", "Saint", "Sovereign"),
        # Rütbe sözcükleri de ad önüne gelir ("Ascended Dale") ama kategorilerle de birleşir
        # ("Ascended Demon"); YALNIZ arkasından İngilizce korunan bir KİŞİ adı gelirse unvandır
        # (`unvanli_adlari_bagla`).
        "rutbe_onekleri": ("Ascended", "Awakened", "Transcendent", "Sleeper", "Dreamer"),
        # Rütbe SAYIMINDA ("every Awakened, Master, and Saint") bağlaçtan önce gelince çift
        # anlamlı adın TABAN anlamını kesinleştiren rütbeler (`anlam_ayirici`; her ayırıcıya
        # `ceviri_anlamlari` ekler).
        "rutbe_sayimi": ("Sleeper", "Awakened", "Master", "Ascended", "Transcendent", "Sovereign",
                         "Supreme"),
        # Sistem sesi: sözlükte kayıtlı olmasa da konuşan olabilir (Spell'in rün mesajları;
        # `karakter_defteri` hitap doğrulaması ve kartı).
        "sistem_sesi": ("Spell",),
        # `gercek_adi` bağı yalnız bu sözcük kanıt penceresinde geçerse kabul edilir. Alan
        # yoksa Gerçek Ad bağı hiç kabul edilmez (kavram kitaba özgü).
        "gercek_ad_sozcugu": ("True Name",),
        # Türü belirleyen bağ -> taşıması gereken GELEN bağ (`varlik_bosluk.sema_eksikleri`):
        # "X turu Memory" olan X'in bir sahibi (anisi) olmalı.
        "kategori_iliskileri": {"Memory": "anisi", "Memories": "anisi", "Echo": "yanki",
                                "Echoes": "yanki", "Attribute": "niteligi"},
        # Model istemlerindeki ad içeren örnekler (`karakter_defteri.defter_talimati`,
        # `varlik_cikarim`). Eksik anahtar o modülün nötr örneğiyle dolar.
        "istem_ornekleri": {
            "defter_bag": "Sunny ogretmeni Julius (Julius, Sunny'nin öğretmeni);\n Nephis klani Immortal "
                          "Flame; Sunny rutbesi Master; Nephis takma_adi Changing Star; Kai lideri Nephis\n "
                          "(Nephis, Kai'nin lideri ya da amiri)",
            "defter_rutbe": "Sleeper, Awakened, Master, Saint…",
            "defter_hitap": "sir, Lady Nephis, Master, Captain",
            # Rün ekranı açılmadan olan değişimler (ölçülen: 1090 beşinci çekirdek ve Tiran sınıfı).
            "defter_durum": 'Sunny oldu cekirdek "5" ("His fifth one."); Sunny oldu sinif "Tyrant" ("he was a '
                            'Tyrant");\n Sunny kaybetti ani "Azure Blade" (kılıç kırıldı); Sunny evrimlesti golge '
                            '"Stone Saint" -> "Marble Saint"',
            "cikarim_nitelik": "Spell'in [Attribute] olarak adlandırdığı şeyler içindir (Fated, "
                               "Mark of Divinity)",
            "cikarim_gercek_ad": "Spell'in verdiği True Name içindir (rünlerde 'True Name: X' "
                                 "ya da 'You have been bestowed a True Name')",
            "cikarim_lakap": "Auro of the Nine -> takma_adi -> Hero",
            "cikarim_yon": "Sunny -> anisi -> Azure Blade; Cassie -> yoldasi -> Sunny; Crimson Spire "
                           "-> parcasi -> Forgotten Shore; Saint -> turu -> Shadow",
            "cift_gercek_ad": "Spell'in True Name'idir",
        },
    },
}


def profil(book_slug: str) -> dict | None:
    """Kitabın onaylı profili (`kitap_profili`; koddaki kayıt yalnız TOHUM). Tek okuma noktası."""
    from . import kitap_profili
    return kitap_profili.profil(book_slug, KITAP_PROFILLERI)


# ---------- şema ----------
def _connect() -> sqlite3.Connection:
    glossary.semayi_hazirla()
    conn = db.connect()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS varlik_bag (
            book_slug TEXT NOT NULL,
            kaynak_kimlik TEXT NOT NULL,
            iliski TEXT NOT NULL,
            hedef_kimlik TEXT NOT NULL,
            ilk_bolum INTEGER,
            kanit TEXT,
            kanit_bolum INTEGER,
            origin TEXT NOT NULL,
            durum TEXT NOT NULL,
            guven REAL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            PRIMARY KEY (book_slug, kaynak_kimlik, iliski, hedef_kimlik)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS varlik_bag_hedef ON varlik_bag (book_slug, hedef_kimlik)"
    )
    # Faz 1B–1E: EKLEMELİ göç (mevcut satırlar korunur, kanıt yeniden yazılmaz).
    db.ensure_column(conn, "varlik_bag", "gecerli_baslangic", "gecerli_baslangic INTEGER")
    db.ensure_column(conn, "varlik_bag", "gecerli_bitis", "gecerli_bitis INTEGER")
    db.ensure_column(conn, "varlik_bag", "bitis_ogrenildigi", "bitis_ogrenildigi INTEGER")
    db.ensure_column(conn, "varlik_bag", "durum_bilgisi", "durum_bilgisi TEXT")
    db.ensure_column(conn, "varlik_bag", "curutuldugu_bolum", "curutuldugu_bolum INTEGER")
    # Kişi fişi (2026-12-11): özel ad türünün adı (`adi` bağı) ve dönemin adı ("Geçmiş hayat").
    db.ensure_column(conn, "varlik_bag", "ad_turu", "ad_turu TEXT")
    db.ensure_column(conn, "varlik_bag", "donem", "donem TEXT")
    # Eski satırların bilgi durumu — YALNIZ güvenle türetilebilen: rün (`sistem`,
    # Spell'in kendi mesajı) ve elle (`manual`, insan kararı) -> confirmed. Model
    # bağları incelenip onaylanmış olsa bile NULL kalır (= değerlendirilmemiş):
    # "anlatıcı mı söylüyor, karakter mi inanıyor" ayrımı yapılmadı, confirmed
    # demek uydurma olurdu. Önce OKUNUR — boş UPDATE bile yazma kilidi alırdı.
    if conn.execute(
        "SELECT 1 FROM varlik_bag WHERE durum_bilgisi IS NULL AND origin IN ('sistem', 'manual') LIMIT 1"
    ).fetchone():
        conn.execute(
            "UPDATE varlik_bag SET durum_bilgisi = 'confirmed' "
            "WHERE durum_bilgisi IS NULL AND origin IN ('sistem', 'manual')"
        )
        conn.commit()
    # DURUM DEĞERLERİ: varlık olmayan, zamanla değişen sayaç/etiketler (Shadow Cores
    # 4/7, Shadow Fragments 777/4000, Memory Tier V). Bağ değildir — nesnesi bir sözlük
    # kaydı değil. Yalnız DEĞİŞİMLER saklanır; güncel değer konumdan önceki en son
    # satırdır (tekil ilişkiyle aynı mantık). `ilk_bolum` bilinmiyorsa 0.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS varlik_deger (
            book_slug TEXT NOT NULL,
            kimlik TEXT NOT NULL,
            anahtar TEXT NOT NULL,
            deger TEXT NOT NULL,
            ilk_bolum INTEGER NOT NULL,
            kanit TEXT,
            PRIMARY KEY (book_slug, kimlik, anahtar, ilk_bolum)
        )
        """
    )
    db.ensure_column(conn, "varlik_deger", "durum_bilgisi", "durum_bilgisi TEXT")
    db.ensure_column(conn, "varlik_deger", "curutuldugu_bolum", "curutuldugu_bolum INTEGER")
    # KÖKEN: sistem çıkarımı YALNIZ kendi yazdığı (rün) değerleri yeniden kurar.
    # Ölçülen hata: çıkarım kitabın BÜTÜN değerlerini siliyordu ve profil aracının
    # yazdığı "Görev" değerleri (Kim, Samara) her koşuda kayboluyordu.
    db.ensure_column(conn, "varlik_deger", "origin", "origin TEXT")
    if conn.execute("SELECT 1 FROM varlik_deger WHERE origin IS NULL LIMIT 1").fetchone():
        anahtarlar = sorted({a for kume in _DEGER_SATIRLARI.values() for a in kume})
        yer = ", ".join("?" for _ in anahtarlar)
        conn.execute(f"UPDATE varlik_deger SET origin = 'sistem' WHERE origin IS NULL AND anahtar IN ({yer})", anahtarlar)
        conn.execute("UPDATE varlik_deger SET origin = 'model' WHERE origin IS NULL")
        conn.commit()
    return conn


# ---------- düğüm çözümleme ----------
class DugumCozucu:
    """Ad -> sözlük kaydı (kimlik, kaynak). Kayıt adı, alternatif yazım ve iç
    iyelik/belirteç farkı (`sozluk_kapi.varyant_anahtari`) üzerinden çözer.
    Kitabın sözlüğü bir kez okunur."""

    def __init__(self, book_slug: str):
        from . import sozluk_kapi

        self._varyant = sozluk_kapi.varyant_anahtari
        self.satirlar = {r["kimlik"]: r for r in glossary.get_glossary_rows(book_slug)}
        self._fold: dict[str, str] = {}
        self._var: dict[str, str] = {}
        for kimlik, r in self.satirlar.items():
            self._fold.setdefault(glossary.fold_term(r["source"]), kimlik)
            self._var.setdefault(self._varyant(r["source"]), kimlik)
        for kaynak, ek in glossary.ekler(book_slug).items():
            kimlik = next((k for k, r in self.satirlar.items() if r["source"] == kaynak), None)
            for yazim in ek["yazimlar"] if kimlik else ():
                self._fold.setdefault(glossary.fold_term(yazim), kimlik)

    def coz(self, ad: str) -> str | None:
        ad = (ad or "").strip().strip(".,;:!?\"“”'’[]")
        if not ad or ad in ("—", "-"):
            return None
        return self._fold.get(glossary.fold_term(ad)) or self._var.get(self._varyant(ad))

    def kaynak(self, kimlik: str) -> str:
        return self.satirlar[taban_kimlik(kimlik)]["source"]


# ---------- anlam düğümleri ----------
ANLAM_AYRACI = "#"


def taban_kimlik(kimlik: str) -> str:
    """Anlam düğümünün sözlük kaydı (`abc#golge` -> `abc`); düz kimlik aynen döner."""
    return kimlik.split(ANLAM_AYRACI, 1)[0]


def anlam_adi(kimlik: str) -> str | None:
    return kimlik.split(ANLAM_AYRACI, 1)[1] if ANLAM_AYRACI in kimlik else None


# Sözlükten (ek anlam, `ad_mi`) gelen anlam düğümlerinin VARSAYILAN kuralları.
# Profilde elle yazılmış kural (Saint) bunları ezer.
VARSAYILAN_TABAN_ILISKILERI = (
    ("nesne", "rutbesi"), ("nesne", "unvani"), ("ozne", "ust_basamak"), ("nesne", "ust_basamak"),
    ("nesne", "turu"), ("nesne", "sinifi"), ("nesne", "esya_turu"),
)
VARSAYILAN_TABAN_ONCESI = ("rank", "ranks", "become", "became", "becoming")


def _sozluk_anlam_kurallari(book_slug: str) -> dict[str, dict]:
    """Sözlükte "bu bir ad" diye işaretlenmiş ek anlamlardan kurallar.

    Bileşik kayıtlar (`Stone Saint`) sözlükten KENDİLİĞİNDEN bulunur: kaynağı
    "<sözcük> <kayıt>" olan her kaydın ilk sözcüğü biçim önekidir."""
    anlamlar = glossary.ad_anlamlari(book_slug)
    if not anlamlar:
        return {}
    kaynaklar = [r["source"] for r in glossary.get_glossary_rows(book_slug)]
    out: dict[str, dict] = {}
    for a in anlamlar:
        desen = re.compile(rf"^(\S+)\s+{re.escape(a['kaynak'])}$", re.IGNORECASE)
        onekler = tuple(sorted({m.group(1) for k in kaynaklar if (m := desen.match(k))}))
        out.setdefault(a["kimlik"], {
            "anlam": f"a{a['anlam_no']}", "etiket": a["etiket"] or a["target"], "karsilik": a["target"],
            "taban_iliskileri": VARSAYILAN_TABAN_ILISKILERI, "takma_adlari": (),
            "ayirici": {"baslangic_bolumu": a["ilk_bolum"] or 0, "bicim_onekleri": onekler,
                        "taban_oncesi": VARSAYILAN_TABAN_ONCESI},
        })
    return out


def anlam_kurallari(book_slug: str) -> dict[str, dict]:
    """{taban kimlik: kural} — profildeki anlam düğümleri + sözlükte "ad" diye
    işaretlenmiş ek anlamlar (profil önceliklidir)."""
    p = profil(book_slug) or {}
    tanim = p.get("anlam_dugumleri") or {}
    sozlukten = _sozluk_anlam_kurallari(book_slug)
    if not tanim:
        return sozlukten
    conn = db.connect()
    try:
        out = {}
        for kaynak, kural in tanim.items():
            r = conn.execute(
                "SELECT kimlik FROM glossary WHERE book_slug = ? AND source = ?", (book_slug, kaynak)
            ).fetchone()
            if r and r[0]:
                out[r[0]] = {**kural, "kaynak": kaynak}
        return {**sozlukten, **out}
    finally:
        conn.close()


def rutbe_sozcukleri(book_slug: str) -> tuple[str, ...]:
    """Kitabın RÜTBE adları, grafikten (kitaba özel liste yok): `rutbesi` bağının
    nesneleri + profil dizileri. Geçiş sınıflayıcısı "Master, and Saint" gibi
    sayımları bunlarla tanır."""
    p = profil(book_slug) or {}
    adlar = {x for dizi in p.get("diziler", {}).values() for x in dizi} | set(p.get("ek_rutbeler", ()))
    adlar |= {b["hedef"] for b in baglar(book_slug) if b["iliski"] == "rutbesi" and not b["hedef_anlam"]}
    return tuple(sorted(a for a in adlar if a and a[:1].isupper()))


def ceviri_anlamlari(book_slug: str) -> list[dict]:
    """Çeviri talimatı için çift anlamlı ADLAR (`translate.anlam_ipucu` girdisi).

    Her kitapta aynı yoldan gelir: sözlükte "bu bir ad" diye işaretlenmiş ek anlamlar
    ve (varsa) profil kuralları. Rütbe sözcükleri o kitabın grafiğinden eklenir."""
    kurallar = anlam_kurallari(book_slug)
    if not kurallar:
        return []
    satirlar = {r["kimlik"]: r for r in glossary.get_glossary_rows(book_slug)}
    rutbeler = rutbe_sozcukleri(book_slug)
    sayim = tuple((profil(book_slug) or {}).get("rutbe_sayimi", ()))
    out = []
    for kimlik, kural in kurallar.items():
        r = satirlar.get(kimlik)
        if not r:
            continue
        ayirici = dict(kural.get("ayirici") or {})
        ayirici["taban_oncesi"] = tuple(dict.fromkeys(
            (*ayirici.get("taban_oncesi", ()), *rutbeler, *(f"{x}s" for x in rutbeler))
        ))
        ayirici.setdefault("sayim_rutbeleri", sayim)
        out.append({
            "kayit": r["source"], "taban_karsilik": r["target"], "anlam_karsilik": kural["karsilik"],
            "anlam_aciklama": kural.get("etiket", kural["anlam"]), "ayirici": ayirici,
        })
    return out


_SON_KURALLAR = threading.local()


def _baglanti_kurallari(conn: sqlite3.Connection, book_slug: str) -> dict:
    """Aynı bağlantıyla (tek yazma işlemi) yapılan `bag_ekle` çağrıları için kurallar BİR KEZ.

    Her çağrı sözlüğü baştan okuyordu; takma ad kararı 82 bağı taşırken işlemci payı biten
    sunucuda bağ başına ~2 sn sürdü, yazma kilidi ~100 sn açık kaldı ve eşzamanlı yazmalar
    "database is locked" ile düştü (2026-11-08). İş parçacığı başına tek yuva: bağlantı
    değişince yeniden hesaplanır."""
    son = getattr(_SON_KURALLAR, "deger", None)
    if son is None or son[0] is not conn or son[1] != book_slug:
        son = _SON_KURALLAR.deger = (conn, book_slug, anlam_kurallari(book_slug))
    return son[2]


def anlam_sec(book_slug: str, kaynak_kimlik: str | None, iliski: str, hedef_kimlik: str | None,
              kurallar: dict | None = None) -> tuple[str | None, str | None]:
    """Bağın uçlarını doğru ANLAM düğümüne yönelt (bkz. `anlam_dugumleri`)."""
    if kurallar is None:
        kurallar = anlam_kurallari(book_slug)

    def sec(kimlik, yon):
        kural = kurallar.get(kimlik) if kimlik else None
        if kural is None or (yon, iliski) in kural["taban_iliskileri"]:
            return kimlik
        return f"{kimlik}{ANLAM_AYRACI}{kural['anlam']}"

    return sec(kaynak_kimlik, "ozne"), sec(hedef_kimlik, "nesne")


def anlamlari_ayir(book_slug: str) -> int:
    """Kural gelmeden ÖNCE tabana yazılmış bağları anlam düğümüne taşı (idempotent).
    Takma adları (`Shadow Saint`) anlam düğümüne bağlar. Döner: taşınan bağ sayısı."""
    kurallar = anlam_kurallari(book_slug)
    if not kurallar:
        return 0
    conn = _connect()
    try:
        tasinan = 0
        yer = ", ".join("?" for _ in kurallar)
        satirlar = conn.execute(
            f"SELECT * FROM varlik_bag WHERE book_slug = ? AND (kaynak_kimlik IN ({yer}) "
            f"OR hedef_kimlik IN ({yer}))", (book_slug, *kurallar, *kurallar),
        ).fetchall()
        for s in satirlar:
            a, n = anlam_sec(book_slug, s[1], s[2], s[3], kurallar)
            if (a, n) == (s[1], s[3]):
                continue
            yeni = list(s)
            yeni[1], yeni[3] = a, n
            conn.execute(f"INSERT OR IGNORE INTO varlik_bag VALUES ({', '.join('?' for _ in yeni)})", yeni)
            conn.execute(
                "DELETE FROM varlik_bag WHERE book_slug = ? AND kaynak_kimlik = ? AND iliski = ? AND hedef_kimlik = ?",
                (book_slug, s[1], s[2], s[3]),
            )
            tasinan += 1
        cozucu = DugumCozucu(book_slug)
        for taban, kural in kurallar.items():
            for ad in kural.get("takma_adlari", ()):
                k = cozucu.coz(ad)
                if k:
                    bag_ekle(book_slug, taban, "takma_adi", k, cozucu.satirlar[k].get("first_chapter"),
                             None, "manual", 1.0, conn=conn)
        conn.commit()
        return tasinan
    finally:
        conn.close()


# ---------- yazma ----------
def bag_ekle(
    book_slug: str,
    kaynak_kimlik: str,
    iliski: str,
    hedef_kimlik: str,
    ilk_bolum: int | None,
    kanit: str | None,
    origin: str,
    guven: float | None = None,
    durum: str | None = None,
    conn: sqlite3.Connection | None = None,
    durum_bilgisi: str | None = None,
    gecerli_baslangic: int | None = None,
    gecerli_bitis: int | None = None,
    kurallar: dict | None = None,
) -> bool:
    """Bağı ekle ya da birleştir. Yeni eklendiyse True.

    `ilk_bolum` learned_at'tir (spoiler ölçütü). `gecerli_*` hikâye zamanıdır ve
    BİLİNMİYORSA NULL bırakılır (bkz. modül başı ZAMAN notu). `durum_bilgisi`
    verilmezse: rün/elle -> confirmed, model -> NULL (değerlendirilmemiş).

    `kurallar` (`anlam_kurallari`) toplu yazımda bir kez hesaplanıp verilir: her çağrı
    sözlüğün tamamını okuyor; `conn`'un açık yazma işlemi içinde yüzlerce kez okunması
    kilidi saniyelerce tutup okuma konumu kaydını düşürdü (2026-10-22).

    Birleştirme kuralları: `ilk_bolum` yalnız KÜÇÜLÜR (spoiler); kanıt en eski
    bölümünkidir; köken önceliği manual > sistem > model (güçlü kaynak zayıfı ezer,
    tersi olmaz); reddedilmiş bağ otomatik yolla dirilmez.
    """
    if iliski not in ILISKILER:
        raise ValueError(f"Bilinmeyen ilişki: {iliski!r}")
    # TEK yazma noktası: rün, model, elle ve sabit bağ hep buradan geçer; anlam
    # seçimi burada olunca hiçbir yol onu atlayamaz.
    if kurallar is None and conn is not None:
        kurallar = _baglanti_kurallari(conn, book_slug)
    kaynak_kimlik, hedef_kimlik = anlam_sec(book_slug, kaynak_kimlik, iliski, hedef_kimlik, kurallar)
    if kaynak_kimlik == hedef_kimlik:
        return False
    # SİMETRİK ilişki (yoldaş, akraba, düşman) tek bağdır: uçlar kimliğe göre
    # sıralanır. Ölçülen: model `Sunny -> Kai` ve `Kai -> Sunny`yi ayrı döndürdü.
    if ILISKILER[iliski].get("simetrik") and kaynak_kimlik > hedef_kimlik:
        kaynak_kimlik, hedef_kimlik = hedef_kimlik, kaynak_kimlik
    if durum is None:
        durum = "onaylandi" if origin in ("manual", "sistem") else "aday"
    durum_bilgisi = _durum_bilgisi_denetle(durum_bilgisi)
    if durum_bilgisi is None and origin in ("manual", "sistem"):
        durum_bilgisi = "confirmed"
    kendi = conn is None
    conn = conn or _connect()
    try:
        simdi = time.time()
        mevcut = conn.execute(
            "SELECT ilk_bolum, kanit, kanit_bolum, origin, durum, guven FROM varlik_bag "
            "WHERE book_slug = ? AND kaynak_kimlik = ? AND iliski = ? AND hedef_kimlik = ?",
            (book_slug, kaynak_kimlik, iliski, hedef_kimlik),
        ).fetchone()
        if mevcut is None:
            conn.execute(
                "INSERT INTO varlik_bag (book_slug, kaynak_kimlik, iliski, hedef_kimlik, ilk_bolum, "
                "kanit, kanit_bolum, origin, durum, guven, created_at, updated_at, durum_bilgisi, "
                "gecerli_baslangic, gecerli_bitis) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (book_slug, kaynak_kimlik, iliski, hedef_kimlik, ilk_bolum, (kanit or "")[:600] or None,
                 ilk_bolum, origin, durum, guven, simdi, simdi, durum_bilgisi,
                 gecerli_baslangic, gecerli_bitis),
            )
            yeni = True
        else:
            m_ilk, m_kanit, m_kbolum, m_origin, m_durum, m_guven = mevcut
            daha_erken = ilk_bolum is not None and (m_ilk is None or ilk_bolum < m_ilk)
            guclu = ORIGIN_ONCELIGI.get(origin, 0) > ORIGIN_ONCELIGI.get(m_origin, 0)
            if m_durum == "reddedildi" and origin != "manual":
                return False
            conn.execute(
                "UPDATE varlik_bag SET ilk_bolum = ?, kanit = ?, kanit_bolum = ?, origin = ?, "
                "durum = ?, guven = ?, updated_at = ? WHERE book_slug = ? AND kaynak_kimlik = ? "
                "AND iliski = ? AND hedef_kimlik = ?",
                (ilk_bolum if daha_erken else m_ilk,
                 ((kanit or "")[:600] or m_kanit) if daha_erken else m_kanit,
                 ilk_bolum if daha_erken else m_kbolum,
                 origin if guclu else m_origin,
                 durum if guclu or m_durum == "aday" and durum == "onaylandi" else m_durum,
                 max(x for x in (guven, m_guven, 0.0) if x is not None),
                 simdi, book_slug, kaynak_kimlik, iliski, hedef_kimlik),
            )
            # Zaman / bilgi durumu yalnız VERİLDİYSE yazılır; bilinen değer bilinmeyenle ezilmez.
            for alan, deger in (("durum_bilgisi", durum_bilgisi if guclu or durum_bilgisi else None),
                                ("gecerli_baslangic", gecerli_baslangic), ("gecerli_bitis", gecerli_bitis)):
                if deger is not None:
                    conn.execute(
                        f"UPDATE varlik_bag SET {alan} = ? WHERE book_slug = ? AND kaynak_kimlik = ? "
                        "AND iliski = ? AND hedef_kimlik = ?",
                        (deger, book_slug, kaynak_kimlik, iliski, hedef_kimlik),
                    )
            yeni = False
        _kapanislari_uygula(conn, book_slug, kaynak_kimlik, iliski, hedef_kimlik)
        if kendi:
            conn.commit()
        return yeni
    finally:
        if kendi:
            conn.close()


def _kapanislari_uygula(conn: sqlite3.Connection, book_slug: str, a: str, iliski: str, b: str) -> int:
    """ONAYLI bağ, `ILISKILER`'de bildirilen eski bağları KAPATIR (Faz 1F).

    Kapatılan: (1) tekil ilişkide aynı öznenin BAŞKA nesneli bağı; (2) `kapatir`
    listesindeki ilişkilerle aynı çift. Yalnız yeni bağdan ÖNCE öğrenilmiş ve
    henüz kapanmamış olanlar (`ilk_bolum` < yeni `ilk_bolum`). Kapanış SİLMEZ:
    `bitis_ogrenildigi` = yeni bağın `ilk_bolum`u (bitişin öğrenildiği an);
    `gecerli_bitis` YALNIZ yeni bağın hikâye başlangıcı biliniyorsa yazılır.
    Aday (incelenmemiş) bağ kapatmaz: gürültülü tek bir model önerisi bir
    dostluğu bitirmemeli."""
    yeni = conn.execute(
        "SELECT ilk_bolum, durum, gecerli_baslangic FROM varlik_bag WHERE book_slug = ? "
        "AND kaynak_kimlik = ? AND iliski = ? AND hedef_kimlik = ?",
        (book_slug, a, iliski, b),
    ).fetchone()
    if yeni is None or yeni[1] != "onaylandi" or yeni[0] is None:
        return 0
    ilk, _d, baslangic = yeni
    bitis = baslangic - 1 if baslangic is not None else None
    kural = ILISKILER[iliski]
    kosullar, arg = [], []
    if kural.get("tekil"):
        kosullar.append("(kaynak_kimlik = ? AND iliski = ? AND hedef_kimlik != ?)")
        arg += [a, iliski, b]
    for diger in kural.get("kapatir", ()):
        kosullar.append("(iliski = ? AND ((kaynak_kimlik = ? AND hedef_kimlik = ?) OR (kaynak_kimlik = ? AND hedef_kimlik = ?)))")
        arg += [diger, a, b, b, a]
    if not kosullar:
        return 0
    return conn.execute(
        "UPDATE varlik_bag SET bitis_ogrenildigi = ?, gecerli_bitis = COALESCE(gecerli_bitis, ?) "
        f"WHERE book_slug = ? AND ({' OR '.join(kosullar)}) AND durum = 'onaylandi' "
        "AND bitis_ogrenildigi IS NULL AND ilk_bolum IS NOT NULL AND ilk_bolum < ?",
        (ilk, bitis, book_slug, *arg, ilk),
    ).rowcount


def iddiayi_curut(book_slug: str, kaynak_kimlik: str, iliski: str, hedef_kimlik: str, bolum: int) -> bool:
    """Bir bağın (iddianın) `bolum`da ÇÜRÜTÜLDÜĞÜNÜ kaydet — SİLMEDEN (Faz 1E).
    Eski `durum_bilgisi` korunur; o bölümden önceki okur iddiayı olduğu gibi görür."""
    conn = _connect()
    try:
        n = conn.execute(
            "UPDATE varlik_bag SET curutuldugu_bolum = ? WHERE book_slug = ? AND kaynak_kimlik = ? "
            "AND iliski = ? AND hedef_kimlik = ? AND (curutuldugu_bolum IS NULL OR curutuldugu_bolum > ?)",
            (bolum, book_slug, kaynak_kimlik, iliski, hedef_kimlik, bolum),
        ).rowcount
        conn.commit()
        return n > 0
    finally:
        conn.close()


def bag_durumu(book_slug: str, kaynak_kimlik: str, iliski: str, hedef_kimlik: str, durum: str) -> bool:
    if durum not in DURUMLAR:
        raise ValueError(f"Bilinmeyen durum: {durum!r}")
    conn = _connect()
    try:
        n = conn.execute(
            "UPDATE varlik_bag SET durum = ?, updated_at = ? WHERE book_slug = ? AND kaynak_kimlik = ? "
            "AND iliski = ? AND hedef_kimlik = ?",
            (durum, time.time(), book_slug, kaynak_kimlik, iliski, hedef_kimlik),
        ).rowcount
        if n and durum == "onaylandi":
            _kapanislari_uygula(conn, book_slug, kaynak_kimlik, iliski, hedef_kimlik)
        conn.commit()
        return n > 0
    finally:
        conn.close()


def deger_yaz(
    book_slug: str, kimlik: str, anahtar: str, deger: str, bolum: int | None,
    kanit: str | None = None, conn: sqlite3.Connection | None = None,
    origin: str = "sistem", durum_bilgisi: str | None = None,
) -> bool:
    """Durum değerini yaz; önceki en son değer ve durumu AYNIYSA yazmaz. Yazdıysa True.

    İDDİA GEÇMİŞİ (Faz 1E): `confirmed` bir değer, daha önce öğrenilmiş FARKLI ve
    çürütülebilir (`believed`, `rumor`…) değerleri SİLMEZ; onlara `curutuldugu_bolum`
    yazar. Böylece 220'deki okur "ölü sanılıyordu"yu, 300'deki "çürütüldü"yü görür."""
    durum_bilgisi = _durum_bilgisi_denetle(durum_bilgisi)
    if durum_bilgisi is None and origin in ("sistem", "manual"):
        durum_bilgisi = "confirmed"
    kendi = conn is None
    conn = conn or _connect()
    try:
        no = bolum or 0
        onceki = conn.execute(
            "SELECT deger, durum_bilgisi FROM varlik_deger WHERE book_slug = ? AND kimlik = ? AND anahtar = ? "
            "AND ilk_bolum <= ? ORDER BY ilk_bolum DESC LIMIT 1",
            (book_slug, kimlik, anahtar, no),
        ).fetchone()
        if onceki is not None and onceki[0] == deger and onceki[1] == durum_bilgisi:
            return False
        n = conn.execute(
            "INSERT OR IGNORE INTO varlik_deger (book_slug, kimlik, anahtar, deger, ilk_bolum, kanit, origin, "
            "durum_bilgisi) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (book_slug, kimlik, anahtar, deger, no, kanit, origin, durum_bilgisi),
        ).rowcount
        if n and durum_bilgisi == "confirmed":
            yer = ", ".join("?" for _ in CURUTULEBILIR)
            conn.execute(
                "UPDATE varlik_deger SET curutuldugu_bolum = ? WHERE book_slug = ? AND kimlik = ? AND anahtar = ? "
                f"AND ilk_bolum < ? AND deger != ? AND durum_bilgisi IN ({yer}) AND curutuldugu_bolum IS NULL",
                (no, book_slug, kimlik, anahtar, no, deger, *CURUTULEBILIR),
            )
        if kendi:
            conn.commit()
        return n > 0
    finally:
        if kendi:
            conn.close()


def _etkin_durum(durum_bilgisi: str | None, curutuldugu: int | None, en_cok_bolum: int | None) -> str | None:
    """Okur bölümüne göre görünen bilgi durumu: çürütülme o bölümde BİLİNİYORSA disproven."""
    if curutuldugu is not None and (en_cok_bolum is None or curutuldugu <= en_cok_bolum):
        return "disproven"
    return durum_bilgisi


def degerler(book_slug: str, en_cok_bolum: int | None = None, kimlik: str | None = None) -> dict:
    """{kimlik: {anahtar: {"deger", "ilk_bolum", "durum_bilgisi"}}} — konumdan önceki EN SON
    değer ("şu an ne biliniyor"). Geçmiş için `deger_gecmisi`."""
    conn = _connect()
    try:
        sorgu = "SELECT kimlik, anahtar, deger, ilk_bolum, durum_bilgisi, curutuldugu_bolum FROM varlik_deger WHERE book_slug = ?"
        arg: list = [book_slug]
        if en_cok_bolum is not None:
            sorgu += " AND ilk_bolum <= ?"
            arg.append(en_cok_bolum)
        if kimlik is not None:
            sorgu += " AND kimlik = ?"
            arg.append(kimlik)
        out: dict = {}
        for k, a, d, b, db_, c in conn.execute(sorgu + " ORDER BY ilk_bolum", arg):
            out.setdefault(k, {})[a] = {"deger": d, "ilk_bolum": b or None,
                                        "durum_bilgisi": _etkin_durum(db_, c, en_cok_bolum)}
        return out
    finally:
        conn.close()


def deger_gecmisi(book_slug: str, kimlik: str, anahtar: str, en_cok_bolum: int | None = None) -> list[dict]:
    """Bir değerin İDDİA geçmişi, okur bölümüne kadar ("okur 220'de neye inanıyordu?").
    Her satırın durumu o bölümdeki bilgiyle hesaplanır (`_etkin_durum`)."""
    conn = _connect()
    try:
        sorgu = ("SELECT deger, ilk_bolum, durum_bilgisi, curutuldugu_bolum FROM varlik_deger "
                 "WHERE book_slug = ? AND kimlik = ? AND anahtar = ?")
        arg: list = [book_slug, kimlik, anahtar]
        if en_cok_bolum is not None:
            sorgu += " AND ilk_bolum <= ?"
            arg.append(en_cok_bolum)
        return [
            {"deger": d, "ilk_bolum": b, "durum_bilgisi": _etkin_durum(s, c, en_cok_bolum)}
            for d, b, s, c in conn.execute(sorgu + " ORDER BY ilk_bolum", arg)
        ]
    finally:
        conn.close()


def baglari_sil(book_slug: str, kimlik: str) -> int:
    """Düğüm (sözlük kaydı) silinince bağları da gider (`glossary.delete_term`)."""
    conn = _connect()
    try:
        n = conn.execute(
            "DELETE FROM varlik_bag WHERE book_slug = ? AND (kaynak_kimlik = ? OR hedef_kimlik = ?)",
            (book_slug, kimlik, kimlik),
        ).rowcount
        conn.commit()
        return n
    finally:
        conn.close()


# ---------- okuma ----------
def baglar(
    book_slug: str,
    en_cok_bolum: int | None = None,
    durumlar: tuple[str, ...] = ("aday", "onaylandi"),
    kimlik: str | None = None,
) -> list[dict]:
    """Bağlar, iki ucun kaynak adıyla. `en_cok_bolum` verilirse SPOILER süzgeci:
    ilk bölümü bilinmeyen ya da konumdan sonra kurulan bağ dönmez."""
    conn = _connect()
    try:
        sorgu = (
            "SELECT b.kaynak_kimlik, k.source, k.target, b.iliski, b.hedef_kimlik, h.source, h.target, "
            "b.ilk_bolum, b.kanit, b.kanit_bolum, b.origin, b.durum, b.guven, "
            "b.gecerli_baslangic, b.gecerli_bitis, b.bitis_ogrenildigi, b.durum_bilgisi, b.curutuldugu_bolum, "
            "b.ad_turu, b.donem "
            "FROM varlik_bag b "
            # Anlam düğümü (`abc#golge`) adını TABAN kayıttan alır.
            "JOIN glossary k ON k.book_slug = b.book_slug AND k.kimlik = CASE WHEN instr(b.kaynak_kimlik, '#') > 0 "
            "THEN substr(b.kaynak_kimlik, 1, instr(b.kaynak_kimlik, '#') - 1) ELSE b.kaynak_kimlik END "
            "JOIN glossary h ON h.book_slug = b.book_slug AND h.kimlik = CASE WHEN instr(b.hedef_kimlik, '#') > 0 "
            "THEN substr(b.hedef_kimlik, 1, instr(b.hedef_kimlik, '#') - 1) ELSE b.hedef_kimlik END "
            f"WHERE b.book_slug = ? AND b.durum IN ({', '.join('?' for _ in durumlar)})"
        )
        parametre: list = [book_slug, *durumlar]
        if en_cok_bolum is not None:
            sorgu += " AND b.ilk_bolum IS NOT NULL AND b.ilk_bolum <= ?"
            parametre.append(en_cok_bolum)
        if kimlik:
            sorgu += " AND (b.kaynak_kimlik = ? OR b.hedef_kimlik = ?)"
            parametre += [kimlik, kimlik]
        satirlar = conn.execute(sorgu + " ORDER BY b.ilk_bolum, k.source", parametre).fetchall()
    finally:
        conn.close()
    return [
        {
            "kaynak_kimlik": r[0], "kaynak": r[1], "kaynak_karsilik": r[2], "iliski": r[3],
            "hedef_kimlik": r[4], "hedef": r[5], "hedef_karsilik": r[6], "ilk_bolum": r[7],
            "kanit": r[8], "kanit_bolum": r[9], "origin": r[10], "durum": r[11], "guven": r[12],
            "kaynak_anlam": anlam_adi(r[0]), "hedef_anlam": anlam_adi(r[4]),
            "ad_turu": r[18], "donem": r[19],
            **_zaman_alanlari(r[13], r[14], r[15], r[16], r[17], en_cok_bolum),
        }
        for r in satirlar
    ]


def _zaman_alanlari(baslangic, bitis, bitis_ogr, durum_bilgisi, curutuldugu, en_cok_bolum) -> dict:
    """Bağın zaman ve bilgi durumu alanları, OKUR BÖLÜMÜNE göre (Faz 1B–1F).

    Bitiş ve çürütme de bilgidir: okur onları öğrendiği bölümden önce GÖRMEZ —
    250'deki okura 301'de biten bir dostluk "bitti" diye gösterilmez."""
    bitis_biliniyor = bitis_ogr is not None and (en_cok_bolum is None or bitis_ogr <= en_cok_bolum)
    return {
        "gecerli_baslangic": baslangic,
        "gecerli_bitis": bitis if bitis_biliniyor else None,
        "bitis_ogrenildigi": bitis_ogr if bitis_biliniyor else None,
        "aktif": not bitis_biliniyor,
        "durum_bilgisi": _etkin_durum(durum_bilgisi, curutuldugu, en_cok_bolum),
    }


def kategori_kimlikleri(
    book_slug: str, cozucu: "DugumCozucu | None" = None, korpus: str | None = None
) -> set[str]:
    """Belirli bir varlık değil GENEL kategori olan düğümler (kimlik kümesi).

    Üç kaynak: profilin `kategori_terimleri` · grafikten sınıf/rütbe adları (en az 2
    bağ) · SÖZCÜKLERİNİN HEPSİ bu ikisinden olan bileşik kayıtlar (`Fallen Terror`,
    `Corrupted Monster`, `awakened beasts`). Kategori bir ilişkinin ancak
    türü/rütbesi/sınıfı NESNESİ olabilir (`varlik_cikarim.kaniti_dogrula`)."""
    from . import sozluk_kapi

    p = profil(book_slug) or {}
    cozucu = cozucu or DugumCozucu(book_slug)
    adlar = set(p.get("kategori_terimleri", ()))
    adlar |= nesneler(book_slug, "sinifi", en_az=2) | nesneler(book_slug, "rutbesi", en_az=2)
    for dizi in p.get("diziler", {}).values():
        adlar |= set(dizi)
    sozcukler = {sozluk_kapi._tekil(w.casefold()) for ad in adlar for w in ad.split()}
    out = {k for ad in adlar if (k := cozucu.coz(ad))}
    for kimlik, r in cozucu.satirlar.items():
        parcalar = [sozluk_kapi._tekil(w.casefold()) for w in r["source"].split()]
        # YALNIZ çok sözcüklü kayıtlar: tek sözcük listede birebir olmalı. Ölçülen:
        # listedeki `Saints` tekile inince gölgenin ADI `Saint`i kategori yapıyordu.
        if len(parcalar) >= 2 and all(w in sozcukler for w in parcalar):
            out.add(kimlik)
    # SIRADAN TEK SÖZCÜK (`Armor`, `Fire`): kitapta küçük harfle en az büyük harfle
    # olduğu kadar geçen sözcük belirli bir varlık değildir. Ölçülen: `Armor ->
    # rutbesi -> Awakened Rank`. Kitabın KENDİ kaynağından ölçülür (sabit liste
    # kitabın diline uymaz). İngilizce korunan (kişi) kayıtlar dışarıda.
    if korpus:
        for kimlik, r in cozucu.satirlar.items():
            kaynak = r["source"]
            if " " in kaynak.strip() or sozluk_kapi.ingilizce_korunan(kaynak, r.get("target") or ""):
                continue
            if sozluk_kapi.genel_sozcuk_mu(kaynak, korpus):
                out.add(kimlik)
    return out


# Kategori NESNE olabilir yalnız bu ilişkilerde.
KATEGORI_NESNESI_OLABILIR = frozenset({"turu", "rutbesi", "sinifi"})


def nesneler(book_slug: str, iliski: str, en_az: int = 1) -> set[str]:
    """Bir ilişkinin NESNESİ olan düğümlerin kaynakları (ör. `sinifi` -> sınıflar).

    `en_az`: en az bu kadar bağda nesne olanlar. Tek bir rün satırı gürültü
    olabilir (ölçülen: "Memory Rank: Unknown" `Unknown`ı rütbe yapıyordu)."""
    from collections import Counter

    sayac = Counter(b["hedef"] for b in baglar(book_slug) if b["iliski"] == iliski)
    return {ad for ad, n in sayac.items() if n >= en_az}


# Kişi adının önüne gelen HİTAP unvanları ("Master Roan" = Roan).
HITAP_UNVANLARI = ("Master", "Saint", "Lord", "Lady", "Sir", "Prince", "Princess", "Queen",
                   "King", "Teacher", "Instructor", "Sovereign")


def unvanli_adlari_bagla(book_slug: str) -> int:
    """"Unvan + kayıtlı ad" düğümlerini asıl kişiye `takma_adi` ile bağla (API'siz).

    Ölçülen (altın standart, 2026-10-07): eksik bağların yarısı aynı varlığın iki
    düğüme bölünmesinden geliyordu — "Master Roan" / "Roan", "Lady Hope" / "Hope".
    Bağ `manual` kökenli ve onaylıdır (kural deterministik); ardından
    `takma_adlari_birlestir` bağları asıl kişiye taşır. Döner: eklenen bağ sayısı.

    Eşleşme kuralları (yanlış pozitife karşı, ölçüldü): hitap unvanı + kişi adı her
    zaman; rütbe öneki + kişi adı YALNIZ ad İngilizce korunuyorsa (`Ascended Demon ->
    Demon` bir kategori çiftidir, takma ad değil). Türkçeleştirilmiş kişide
    (`Lady Hope -> Leydi Umut`, `Hope -> Umut`) karşılık da karşılığı içermeli.
    """
    satirlar = glossary.get_glossary_rows(book_slug)
    katlanmis = {glossary.fold_term(r["source"]): r for r in satirlar}
    rutbe_onekleri = tuple((profil(book_slug) or {}).get("rutbe_onekleri", ()))
    eklenen = 0
    conn = _connect()
    try:
        for r in satirlar:
            parca = r["source"].split(" ", 1)
            if len(parca) != 2:
                continue
            onek, ad = parca
            asil = katlanmis.get(glossary.fold_term(ad))
            if asil is None or asil["kimlik"] == r["kimlik"]:
                continue
            korunan = glossary.fold_term(asil["source"]) == glossary.fold_term(asil.get("target") or "")
            if onek in HITAP_UNVANLARI:
                if not korunan and glossary.fold_term(asil.get("target") or "") not in glossary.fold_term(
                    r.get("target") or ""
                ):
                    continue
            elif onek in rutbe_onekleri:
                if not korunan:
                    continue
            else:
                continue
            if bag_ekle(book_slug, asil["kimlik"], "takma_adi", r["kimlik"], r.get("first_chapter"),
                        None, "manual", 1.0, conn=conn):
                eklenen += 1
        conn.commit()
    finally:
        conn.close()
    return eklenen


def takma_adlari_birlestir(book_slug: str) -> int:
    """ONAYLI takma ad / Gerçek Ad düğümlerindeki bağları asıl kişiye taşı.

    Model bağları çoğu zaman metinde geçen adla kurulur (`Neph`, `Changing Star`,
    `Sevras`); bilgi iki düğüme bölünür ve okur kişinin kartında eksik görür. Kimlik
    bağı (takma_adi / gercek_adi) kendisi taşınmaz. Taşınan bağ `bag_ekle` ile
    birleşir (ilk bölüm küçük olan kalır), eskisi silinir. Döner: taşınan bağ sayısı.
    """
    kimlik_baglari = [
        b for b in baglar(book_slug, durumlar=("onaylandi",))
        if b["iliski"] in ("takma_adi", "gercek_adi")
    ]
    asil = {b["hedef_kimlik"]: b["kaynak_kimlik"] for b in kimlik_baglari}
    # Zincir (A -> B -> C): en üstteki asıl kişiye indir.
    def kok(k: str) -> str:
        gorulen = set()
        while k in asil and k not in gorulen:
            gorulen.add(k)
            k = asil[k]
        return k
    tasinan = 0
    conn = _connect()
    try:
        for b in baglar(book_slug, durumlar=("aday", "onaylandi")):
            if b["iliski"] in ("takma_adi", "gercek_adi"):
                continue
            a, n = kok(b["kaynak_kimlik"]), kok(b["hedef_kimlik"])
            if (a, n) == (b["kaynak_kimlik"], b["hedef_kimlik"]) or a == n:
                continue
            satir = conn.execute(
                "SELECT ilk_bolum, kanit, origin, durum, guven FROM varlik_bag WHERE book_slug = ? "
                "AND kaynak_kimlik = ? AND iliski = ? AND hedef_kimlik = ?",
                (book_slug, b["kaynak_kimlik"], b["iliski"], b["hedef_kimlik"]),
            ).fetchone()
            if satir is None:
                continue
            bag_ekle(book_slug, a, b["iliski"], n, satir[0], satir[1], satir[2], satir[4],
                     durum=satir[3], conn=conn)
            conn.execute(
                "DELETE FROM varlik_bag WHERE book_slug = ? AND kaynak_kimlik = ? AND iliski = ? "
                "AND hedef_kimlik = ?",
                (book_slug, b["kaynak_kimlik"], b["iliski"], b["hedef_kimlik"]),
            )
            tasinan += 1
        conn.commit()
    finally:
        conn.close()
    return tasinan


def bolumden_sistem_baglari(book_slug: str, chapter_no: int | None, metin: str) -> int:
    """Yeni çevrilen TEK bölümün rün bağlarını ekle (çeviri akışı). Eklenen sayısı.

    Profilsiz kitapta hiçbir şey yapmaz. Tohum bağları (takma ad, rütbe dizisi)
    geriye dönük araç (`sistem_baglarini_cikar`) kurar."""
    p = profil(book_slug)
    bicim = runler.bicim(p)
    if bicim is None or not metin:
        return 0
    cozucu = DugumCozucu(book_slug)
    bulunan = bicim.sistem_baglarini_bul(metin, p["ana_karakter"], tuple(p.get("ana_karakter_adlari", ())),
                                         _paydalari_oku(book_slug, cozucu))
    bulunan = bicim.evrimleri_esle(bulunan, {}, chapter_no)
    if not bulunan:
        return 0
    eklenen = 0
    conn = _connect()
    try:
        for ozne, iliski, nesne, kanit in bulunan:
            if iliski == runler.ENVANTER:  # liste işareti, bağ değil
                continue
            if iliski == runler.DEGER:
                a = cozucu.coz(ozne)
                if a:
                    anahtar, deger = nesne.split("\t", 1)
                    deger_yaz(book_slug, a, anahtar, deger, chapter_no, kanit, conn=conn)
                continue
            a, b = cozucu.coz(ozne), cozucu.coz(nesne)
            if a and b and bag_ekle(book_slug, a, iliski, b, chapter_no, kanit, "sistem", 1.0, conn=conn):
                eklenen += 1
        conn.commit()
    finally:
        conn.close()
    return eklenen


def _paydalari_oku(book_slug: str, cozucu: "DugumCozucu") -> dict:
    """Tek bölüm akışı için (anahtar, payda) -> sahip: saklı değerlerden, bölüm sırasıyla."""
    conn = _connect()
    try:
        satirlar = conn.execute(
            "SELECT kimlik, anahtar, deger FROM varlik_deger WHERE book_slug = ? ORDER BY ilk_bolum",
            (book_slug,),
        ).fetchall()
    finally:
        conn.close()
    out: dict = {}
    for kimlik, anahtar, deger in satirlar:
        p = runler.payda(deger)
        if p is not None:
            out[(anahtar, p)] = cozucu.kaynak(kimlik)
    return out


_CUMLE_SINIRI = re.compile(r"(?<=[.!?…])\s+|\n+")


def ilk_gecis_cumlesi(metin: str, ad: str) -> str | None:
    """Adın metinde geçtiği İLK cümle (sözlük eşleştirmesiyle aynı desen), yoksa None."""
    desen = translate_term_regex(ad)
    for cumle in _CUMLE_SINIRI.split(metin):
        if desen.search(cumle):
            return cumle.strip()[:400]
    return None


def translate_term_regex(ad: str):
    from . import translate  # döngüsel içe aktarmayı önle: translate büyük modül
    return translate._term_regex(ad)


def sistemle_celisenleri_reddet(book_slug: str) -> int:
    """Aynı çift için SİSTEM ya da ELLE kurulmuş bağ başka bir ilişki söylüyorsa
    model bağını reddet.

    Rün ve insan kararı kesin bilgidir; model çıkarımı aynı kuralı yeni bağlarda
    zaten uygular (`varlik_cikarim.yapisal_red`), bu, kural gelmeden ÖNCE yazılmış
    bağları temizler (ölçülen: `Puppeteer's Shroud -> niteligi -> Doubtless`, rün
    `efsunu` diyor; `Sunny -> golgesi -> gloomy shadow`, sabit bağ `kendi_golgesi`).
    Elle kurulmuş bağa dokunulmaz. Döner: reddedilen sayısı."""
    hepsi = baglar(book_slug, durumlar=("aday", "onaylandi"))
    sistem: dict[frozenset, set[str]] = {}
    for b in hepsi:
        if b["origin"] in ("sistem", "manual"):
            sistem.setdefault(frozenset((b["kaynak_kimlik"], b["hedef_kimlik"])), set()).add(b["iliski"])
    n = 0
    for b in hepsi:
        if b["origin"] != "model":
            continue
        iliskiler = sistem.get(frozenset((b["kaynak_kimlik"], b["hedef_kimlik"])))
        if iliskiler and b["iliski"] not in iliskiler:
            bag_durumu(book_slug, b["kaynak_kimlik"], b["iliski"], b["hedef_kimlik"], "reddedildi")
            n += 1
    return n


def ani_niteliklerini_efsune_cevir(book_slug: str) -> int:
    """Bir ANININ "niteliği" diye bağlanmış model bağını `efsunu`na çevir.

    Nitelik ([Attribute]) kişiye aittir; eşyanın özelliği efsundur. Model bunu
    ayıramıyordu (ölçülen: `Puppeteer's Shroud -> niteligi -> Doubtless`, kanıt
    cümlesi "trait of the Puppeteer's Shroud"). Anı olduğu sistem bağıyla (`turu
    Memory`) bilinen özneye uygulanır; eski bağ reddedilir, yenisi kanıtını, ilk
    bölümünü ve durumunu korur. Döner: çevrilen sayısı."""
    hepsi = baglar(book_slug, durumlar=("aday", "onaylandi"))
    anilar = {b["kaynak_kimlik"] for b in hepsi if b["iliski"] == "turu" and b["hedef"] in ("Memory", "Memories")}
    n = 0
    for b in hepsi:
        if b["origin"] == "model" and b["iliski"] == "niteligi" and b["kaynak_kimlik"] in anilar:
            bag_durumu(book_slug, b["kaynak_kimlik"], "niteligi", b["hedef_kimlik"], "reddedildi")
            bag_ekle(book_slug, b["kaynak_kimlik"], "efsunu", b["hedef_kimlik"], b["ilk_bolum"], b["kanit"],
                     "model", b["guven"], durum=b["durum"])
            n += 1
    return n


def sistem_baglarini_cikar(book_slug: str, yaz: bool = True) -> dict:
    """Kitabın önbellekteki TÜM bölümlerinden sistem bağlarını çıkar (sırayla).

    Döner: {"eklenen", "birlesen", "cozulemeyen": {ad: adet}, "baglar": [...]}.
    Çözülemeyen ad = sözlükte olmayan varlık; sözlüğe OTOMATİK eklenmez (Türkçe
    karşılığı bilinmiyor), raporlanır. `yaz=False` kuru çalıştırma.
    """
    p = profil(book_slug)
    sonuc = {"eklenen": 0, "birlesen": 0, "cozulemeyen": {}, "baglar": []}
    bicim = runler.bicim(p)
    if bicim is None:
        return sonuc
    cozucu = DugumCozucu(book_slug)
    conn = _connect() if yaz else None
    try:
        ana = cozucu.coz(p["ana_karakter"])
        if ana and yaz:
            for ad in p.get("ana_karakter_adlari", ()):
                hedef = cozucu.coz(ad)
                if hedef:
                    bag_ekle(book_slug, ana, "takma_adi", hedef, 1, None, "manual", 1.0, conn=conn)
            for dizi in p.get("diziler", {}).values():
                kimlikler = [cozucu.coz(x) for x in dizi]
                for alt, ust in zip(kimlikler, kimlikler[1:]):
                    if alt and ust:
                        bag_ekle(book_slug, alt, "ust_basamak", ust, 1, None, "manual", 1.0, conn=conn)
        if yaz:
            conn.commit()
            sonuc["anlama_tasinan"] = anlamlari_ayir(book_slug)
            # Değerler YALNIZ rünlerden türer ve yalnız değişimler saklanır; baştan
            # yazmak, ayrıştırma düzeltildiğinde eski bozuk satırların kalmasını önler.
            conn.execute("DELETE FROM varlik_deger WHERE book_slug = ? AND origin = 'sistem'", (book_slug,))
        evrim_durumu: dict = {}  # bölümler arası: bekleyen evrim + görülen gölge adları
        paydalar: dict = {}      # bölümler arası: başlıksız sayaçların sahibi
        # (özne, ilişki, nesne, aranan adlar, sabit bölüm | None). Sabit bölüm yoksa ilk
        # bölüm NESNENİN ilk geçişidir; varsa o bölümde önce ÖZNENİN, o yoksa NESNENİN
        # geçtiği cümle kanıttır (`Sunny's cohort -> lideri -> Sunny`: ekip adı metinde yok).
        sabit = []
        for o, i, n, *bolum in p.get("sabit_baglar", ()):
            a, b = cozucu.coz(o), cozucu.coz(n)
            if not (a and b):
                for ad, kim in ((o, a), (n, b)):
                    if not kim:
                        sonuc["cozulemeyen"][ad] = sonuc["cozulemeyen"].get(ad, 0) + 1
                continue
            sabit.append((a, i, b, (o, n) if bolum else (n,), bolum[0] if bolum else None))
        sabit_bekleyen = list(sabit)
        for bolum in sorted(cache.kaynak_bolumleri(book_slug), key=lambda b: b["chapter_no"] or 0):
            bulunan = bicim.sistem_baglarini_bul(
                bolum["source"] or "", p["ana_karakter"], tuple(p.get("ana_karakter_adlari", ())), paydalar,
            )
            bulunan = bicim.evrimleri_esle(bulunan, evrim_durumu, bolum["chapter_no"])
            for s in list(sabit_bekleyen):
                if s[4] is not None and bolum["chapter_no"] != s[4]:
                    continue
                cumle = next((c for c in (ilk_gecis_cumlesi(bolum["source"] or "", ad) for ad in s[3])
                              if c is not None), None)
                if cumle is None:
                    continue
                sabit_bekleyen.remove(s)
                sonuc["baglar"].append((cozucu.kaynak(s[0]), s[1], cozucu.kaynak(s[2]), bolum["chapter_no"]))
                if yaz:
                    bag_ekle(book_slug, s[0], s[1], s[2], bolum["chapter_no"], cumle, "manual", 1.0, conn=conn)
            for ozne, iliski, nesne, kanit in bulunan:
                if iliski == runler.ENVANTER:  # liste işareti, bağ değil
                    continue
                if iliski == runler.DEGER:
                    a = cozucu.coz(ozne)
                    if a:
                        anahtar, deger = nesne.split("\t", 1)
                        sonuc.setdefault("degerler", []).append(
                            (cozucu.kaynak(a), anahtar, deger, bolum["chapter_no"]))
                        if yaz:
                            deger_yaz(book_slug, a, anahtar, deger, bolum["chapter_no"], kanit, conn=conn)
                    continue
                a, b = cozucu.coz(ozne), cozucu.coz(nesne)
                if not a or not b:
                    for ad, kim in ((ozne, a), (nesne, b)):
                        if not kim:
                            sonuc["cozulemeyen"][ad] = sonuc["cozulemeyen"].get(ad, 0) + 1
                    continue
                sonuc["baglar"].append((cozucu.kaynak(a), iliski, cozucu.kaynak(b), bolum["chapter_no"]))
                if yaz:
                    yeni = bag_ekle(book_slug, a, iliski, b, bolum["chapter_no"], kanit, "sistem", 1.0, conn=conn)
                    sonuc["eklenen" if yeni else "birlesen"] += 1
        if conn is not None:
            conn.commit()
    finally:
        if conn is not None:
            conn.close()
    if yaz:
        sonuc["reddedilen_model"] = sistemle_celisenleri_reddet(book_slug)
        sonuc["efsune_cevrilen"] = ani_niteliklerini_efsune_cevir(book_slug)
    return sonuc


# ---------- grafik tabanlı kalite kuralları ----------
SOZCUK_KARISMASI = "sozcuk_karismasi"
AD_TUTARLILIGI = "ad_tutarliligi"


def _tr_kok(sozcuk: str) -> str:
    """Türkçe karşılığın ek almış hâllerini yakalayan kök. Kısa sözcük olduğu gibi
    (`iblis` -> iblisi, iblisler); uzun sözcükte son harf düşer (`mahluk` ->
    mahluğu, `şeytan` -> şeytani). Ölçülen tuzak: `düşmüş`ün dört harflik kökü
    `düşman`ı da yakalıyordu (`Vanquished Foes -> Alt Edilen Düşmanlar`)."""
    s = sozcuk.casefold().strip("'’")
    return s if len(s) <= 5 else s[:-1]


def _en_eslesir(token: str, sozcuk: str) -> bool:
    """İngilizce sözcük bir sınıf/rütbe adının biçimi mi (`devils` ~ `devil`,
    `transcended` ~ `transcendent`, `supremacy` ~ `supreme`)."""
    t, w = token.casefold(), sozcuk.casefold()
    if t == w:
        return True
    ortak = 0
    for a, b in zip(t, w):
        if a != b:
            break
        ortak += 1
    return ortak >= max(5, len(w) - 3)


def duzen_sozcukleri(book_slug: str) -> dict[str, list[str]]:
    """Sınıf ve rütbe adları -> Türkçe karşılıklarının sözcükleri.

    Liste GRAFİKTEN gelir (`sinifi` / `rutbesi` bağlarının nesneleri + profildeki
    diziler): hangi sözcüğün bir sınıf olduğunu tahmin etmek yerine Spell'in kendi
    rünleri söyler. Tek geçiş yetmez (en az 2 bağ ya da profil dizisi). İngilizce korunan (`Titan -> titan`) ve koşullu olmayan
    karşılığı bilinmeyen sözcük listeye girmez.
    """
    adlar = nesneler(book_slug, "sinifi", en_az=2) | nesneler(book_slug, "rutbesi", en_az=2)
    for dizi in (profil(book_slug) or {}).get("diziler", {}).values():
        adlar |= set(dizi)
    sozluk = {glossary.fold_term(k): (k, v) for k, v in glossary.get_glossary(book_slug).items()}
    out: dict[str, list[str]] = {}
    for ad in adlar:
        kayit = sozluk.get(glossary.fold_term(ad))
        if not kayit or not kayit[1] or glossary.fold_term(kayit[0]) == glossary.fold_term(kayit[1]):
            continue
        out[kayit[0]] = [w for w in re.split(r"[\s\-]+", kayit[1]) if len(w) >= 3]
    return out


def sozcuk_karismalari(book_slug: str, duzen: dict[str, list[str]] | None = None) -> dict[str, dict]:
    """Bir sınıfın/rütbenin Türkçe sözcüğü, o sınıfı/rütbeyi İÇERMEYEN bir kaydın
    karşılığında geçiyor: {kaynak: neden}.

    Ölçülen vakalar (model doğrulamasının KAÇIRDIKLARI): `Winter Beast -> Kış
    Canavarı` (Canavar = Monster), `Transcended Echo -> Yüce Yankı` (Yüce =
    Supreme), `great Labyrinth -> Yüce Labirent`; ayrıca `Dread Wolf -> Dehşet
    Kurdu` (Dehşet = Terror sınıfı), `Blood Fiend -> Kan İblisi` (İblis = Demon),
    `Fallen Creatures -> Düşmüş Mahluklar` (Mahluk = Beast). Okur Türkçede sınıfı
    sözcükten tanır; başka sınıfın sözcüğü yanlış bilgi verir.

    Kaydın kaynağında geçen sınıf/rütbelerin KENDİ karşılık sözcükleri serbesttir
    (`Unholy -> Kutsal Olmayan` "Kutsal"ı Sacred'dan almış sayılmaz).
    """
    duzen = duzen_sozcukleri(book_slug) if duzen is None else duzen
    if not duzen:
        return {}
    kokler = {ad: [_tr_kok(w) for w in sozcukler] for ad, sozcukler in duzen.items()}
    out: dict[str, dict] = {}
    for kaynak, hedef in glossary.get_glossary(book_slug).items():
        if not hedef or glossary.fold_term(kaynak) == glossary.fold_term(hedef) or kaynak in duzen:
            continue
        en = re.findall(r"[A-Za-z]+", kaynak)
        icerdigi = {ad for ad in duzen if any(_en_eslesir(t, ad) for t in en)}
        serbest = {k for ad in icerdigi for k in kokler[ad]}
        tr = [w.casefold().strip("'’") for w in re.split(r"[\s\-]+", hedef) if w]
        for ad, ad_kokleri in kokler.items():
            if ad in icerdigi:
                continue
            kullanilan = [k for k in ad_kokleri if k not in serbest and any(w.startswith(k) for w in tr)]
            if kullanilan:
                out[kaynak] = {
                    "tur": SOZCUK_KARISMASI,
                    "aciklama": (f"Karşılıkta '{duzen[ad][0]}' sözcüğü var, bu '{ad}' sınıfının/rütbesinin "
                                 f"karşılığı; ama kaynakta '{ad}' geçmiyor. Okur Türkçede sınıfı "
                                 "sözcükten tanır — başka sınıfın sözcüğü yanlış bilgi verir."),
                    "ilgili": [ad],
                }
                break
    return out


def ad_tutarsizliklari(book_slug: str) -> dict[str, dict]:
    """Aynı kişinin adları farklı politikada: {kaynak: neden}.

    Grafikte `takma_adi` ve `gercek_adi` bağları kişinin bütün adlarını toplar.
    Ölçülen: Sunny / Sunless İngilizce, Gerçek Adı `Lost from Light -> Işıktan
    Mahrum` Türkçe; Nephis İngilizce, `Changing Star -> Değişen Yıldız` Türkçe.
    Türkçe politikası açıkça tanımlanan türler (ör. Gerçek adı) bu karşılaştırmaya
    girmez. Politika ihlali ayrı denetlenir; kişinin kendi adı ve takma adı için
    İngilizce koruma denetimi sürer.
    """
    politikalar = glossary.politikalar(book_slug)
    turkce_turler = {
        r["source"] for r in glossary.get_glossary_rows(book_slug)
        if politikalar.get(r.get("tur")) == "turkce"
    }
    gruplar: dict[str, dict[str, str]] = {}
    for b in baglar(book_slug):
        if b["iliski"] in ("takma_adi", "gercek_adi"):
            grup = gruplar.setdefault(b["kaynak"], {b["kaynak"]: b["kaynak_karsilik"]})
            grup[b["hedef"]] = b["hedef_karsilik"]
    out: dict[str, dict] = {}
    for kisi, adlar in gruplar.items():
        korunan = {a for a, t in adlar.items() if glossary.fold_term(a) == glossary.fold_term(t or "")}
        turkce = set(adlar) - korunan - turkce_turler
        if not korunan or not turkce:
            continue
        ozet = ", ".join(f"{a} ({'İngilizce' if a in korunan else '→ ' + adlar[a]})" for a in sorted(adlar))
        for ad in sorted(turkce):
            out[ad] = {
                "tur": AD_TUTARLILIGI,
                "aciklama": (f"{kisi} kişisinin adları farklı politikada: {ozet}. Aynı kişinin "
                             "adları tek kurala bağlı olmalı (ya da Gerçek Adlar için açık bir "
                             "politika yaz)."),
                "ilgili": sorted(korunan),
            }
    return out


def kalite_nedenleri(book_slug: str) -> dict[str, list[dict]]:
    """Grafik tabanlı bütün kalite bulguları: {kaynak: nedenler}. Grafik boşsa boş."""
    out: dict[str, list[dict]] = {}
    for kural in (sozcuk_karismalari, ad_tutarsizliklari):
        for kaynak, neden in kural(book_slug).items():
            out.setdefault(kaynak, []).append(neden)
    # KARAKTER DEFTERİ nedenleri (takma ad, sıradan sözcük, karşılık farkı, çelişki).
    from . import karakter_defteri

    for kaynak, liste in karakter_defteri.sozluk_nedenleri(book_slug).items():
        out.setdefault(kaynak, []).extend(liste)
    return out


# ---------- dışa aktarma ----------
# ---------- öbekler (düğüm sınıfları) ----------
# Harita ve kartlar düğümleri bu öbeklere göre gruplar. Sınıf SAKLANMAZ, grafikten
# türetilir (bağ değişince kendiliğinden güncellenir). Sözlükteki `tur` taban olarak
# kullanılır ama ÖNCELİK bağlardadır: ölçülen (2026-10-07), sözlük türü yaratıklarda
# tutarsızdı (`Rolling Stone` diger, `Black Knight` kisi, `Soul Serpent` nesne).
OBEKLER = {
    "kisi": "Kişiler", "golge": "Kendi gölgeleri", "yaratik": "Yaratıklar", "yer": "Yerler",
    "grup": "Gruplar", "ani": "Anılar", "efsun": "Efsunlar", "gorunus": "Görünüşler",
    "yetenek": "Yetenekler", "nitelik": "Nitelikler", "kategori": "Kategoriler ve rütbeler",
    "nesne": "Nesneler", "diger": "Diğer",
}
_TURDEN_OBEK = {"kisi": "kisi", "yer": "yer", "orgut": "grup", "rutbe": "kategori",
                "yetenek": "yetenek", "nesne": "nesne", "diger": "diger"}
# Bu ilişkilerin ÖZNESİ kişidir (yaratık kuralından ÖNCE: Sunny'nin sınıfı `Devil`).
_KISI_OZNE = frozenset(("anisi", "gorunusu", "gercek_adi", "kendi_golgesi", "niteligi",
                        "kusuru", "ruya_capasi", "grubu", "klani", "ogretmeni", "yoldasi"))


def obek_siniflari(book_slug: str, bag_listesi: list[dict] | None = None) -> dict[str, str]:
    """{kimlik: öbek} — kurallar sırayla, ilk tutan kazanır (bkz. `OBEKLER`).

    Bağdan gelen kesin sınıflar (Anı, efsun, Görünüş, gölge) sözlük türünden ÖNCE
    gelir: ölçülen, `Shadow Slave` sözlükte `rutbe` türündeydi ve kategoriye düşüyordu.
    Kimlik bağlarının nesnesi (Gerçek Ad, takma ad, biçim) kendi kuralı tutmadıysa
    SAHİBİNİN öbeğini alır (`Lost from Light` -> Sunny'nin öbeği)."""
    if bag_listesi is None:
        bag_listesi = baglar(book_slug)
    satirlar = {r["kimlik"]: r for r in glossary.get_glossary_rows(book_slug)}
    p = profil(book_slug) or {}
    yaratik_siniflari = {x.casefold() for x in p.get("diziler", {}).get("yaratik_sinifi", ())}
    ozne: dict[str, set[str]] = {}
    nesne: dict[str, set[str]] = {}
    tur_nesnesi: dict[str, set[str]] = {}   # sinifi/turu nesnelerinin adları
    sahip: dict[str, str] = {}              # kimlik bağı nesnesi -> sahibi
    for b in bag_listesi:
        ozne.setdefault(b["kaynak_kimlik"], set()).add(b["iliski"])
        nesne.setdefault(b["hedef_kimlik"], set()).add(b["iliski"])
        if b["iliski"] in ("sinifi", "turu"):
            tur_nesnesi.setdefault(b["kaynak_kimlik"], set()).add(b["hedef"].casefold())
        if b["iliski"] == "turu" and b["hedef"] in ("Memory", "Memories"):
            nesne.setdefault(b["kaynak_kimlik"], set()).add("_ani_turu")
        if b["iliski"] in ("gercek_adi", "takma_adi", "unvani", "bicimi", "asil_adi", "donem_adi", "adi"):
            sahip.setdefault(b["hedef_kimlik"], b["kaynak_kimlik"])

    def yaratik_turu(adlar: set[str]) -> bool:
        return any(set(a.split()) & yaratik_siniflari for a in adlar)

    kategoriler = kategori_kimlikleri(book_slug)
    out: dict[str, str] = {}
    tabandan: set[str] = set()  # sözlük türüne düşenler (kimlik sahibinden devralabilir)
    for kimlik in set(ozne) | set(nesne):
        oz, ne = ozne.get(kimlik, set()), nesne.get(kimlik, set())
        satir = satirlar.get(taban_kimlik(kimlik)) or {}
        # Anlam düğümü tabanın sözlük TÜRÜNÜ devralmaz (Saint kaydı rütbe olarak tiplenmiş).
        tur = None if anlam_adi(kimlik) else satir.get("tur")
        son_sozcuk = (satir.get("source") or "").split()[-1:] or [""]
        if kimlik in kategoriler:
            sinif = "kategori"
        elif "anisi" in ne or "_ani_turu" in ne:
            sinif = "ani"
        elif "efsunu" in ne:
            sinif = "efsun"
        elif "gorunusu" in ne:
            sinif = "gorunus"
        elif "kendi_golgesi" in ne:
            sinif = "golge"
        elif ne & {"golgesi", "yanki"}:
            # Birinin gölge kölesi / Yankısı olmak kişi kuralından KESİNDİR: Saint bir
            # Anı kullanıyor (`Saint -> anisi -> Broken Oath`) ama yine yaratıktır.
            sinif = "yaratik"
        elif oz & _KISI_OZNE:
            sinif = "kisi"
        elif ne & {"turu", "esya_turu", "rutbesi"} or "ust_basamak" in oz | ne or tur == "rutbe":
            # Bir şeyin TÜRÜ ya da RÜTBESİ olan, rütbe merdiveninde duran düğüm
            # (`Abomination`, `Armor`, Saint'in rütbe anlamı).
            sinif = "kategori"
        elif "yetenegi" in ne:
            sinif = "yetenek"
        elif ne & {"niteligi", "kusuru"}:
            sinif = "nitelik"
        elif ne & {"golgesi", "yanki"} or yaratik_turu(tur_nesnesi.get(kimlik, set())) \
                or ("oldurdu" in ne and tur != "kisi") \
                or (tur != "kisi" and son_sozcuk[0].casefold() in yaratik_siniflari):
            sinif = "yaratik"
        elif ne & {"bulundugu_yer", "parcasi", "ruya_capasi"} or "parcasi" in oz:
            sinif = "yer"
        elif ne & {"klani", "grubu"} or ("lideri" in oz and tur != "kisi"):
            sinif = "grup"
        else:
            sinif = _TURDEN_OBEK.get(tur or "", "diger")
            tabandan.add(kimlik)
        out[kimlik] = sinif
    for kimlik in tabandan:
        if kimlik in sahip and sahip[kimlik] in out:
            out[kimlik] = out[sahip[kimlik]]
    return out


# ---------- KİŞİ FİŞİ (2026-12-11; NovelLink kararlar.md "Sözlükte kişi fişi") ----------
# Bir kişinin bütün adları tek fişte. Her ad sözlükte KENDİ kaydıdır (kendi Türkçesi,
# koşulu, yasakları) ve kişiye ad bağıyla bağlanır (yön kişi -> ad). Özel türler ayrı
# tabloda tutulmaz: `adi` bağının `ad_turu` etiketidir (bağı kalmayan tür listeden düşer).
AD_TURLERI = {"asil_adi": "Asıl ad", "unvani": "Unvan", "takma_adi": "Takma ad", "donem_adi": "Dönem adı"}
AD_ILISKILERI = (*AD_TURLERI, "gercek_adi", "adi")
OZEL_TUR = "ozel:"


def ad_turleri(book_slug: str) -> list[dict]:
    """Seçilebilen ad türleri: hazır dört tür, profilinde Gerçek Ad kavramı olan kitapta
    Gerçek Adı, ve bu kitapta eklenmiş özel türler."""
    out = [{"kod": k, "ad": v} for k, v in AD_TURLERI.items()]
    if (profil(book_slug) or {}).get("gercek_ad_sozcugu"):
        out.append({"kod": "gercek_adi", "ad": ILISKILER["gercek_adi"]["etiket"]})
    conn = _connect()
    try:
        ozel = [r[0] for r in conn.execute(
            "SELECT DISTINCT ad_turu FROM varlik_bag WHERE book_slug = ? AND iliski = 'adi' "
            "AND ad_turu IS NOT NULL AND durum != 'reddedildi' ORDER BY ad_turu COLLATE NOCASE", (book_slug,))]
    finally:
        conn.close()
    return out + [{"kod": OZEL_TUR + a, "ad": a, "ozel": True} for a in ozel]


def _tur_kodu(iliski: str, ad_turu: str | None) -> str:
    return OZEL_TUR + ad_turu if iliski == "adi" and ad_turu else iliski


def _tur_coz(tur: str) -> tuple[str, str | None]:
    """İstemcinin tür kodu -> (ilişki, özel tür adı)."""
    if tur.startswith(OZEL_TUR):
        ad = " ".join(tur[len(OZEL_TUR):].split())[:40]
        if not ad:
            raise ValueError("Tür adı boş olamaz.")
        return "adi", ad
    if tur not in AD_ILISKILERI or tur == "adi":
        raise ValueError(f"Bilinmeyen ad türü: {tur!r}")
    return tur, None


def _ad_ciftini_esle(kisi: str, ad: str, k: str, h: str) -> tuple[str, list]:
    """Kişi ile ad arasındaki ad bağları — iki yönde, anlam düğümü dahil (karar yönsüzdür)."""
    ciftler = {(kisi, ad), (ad, kisi), (k, h), (h, k)}
    yer = ", ".join("?" for _ in AD_ILISKILERI)
    kosul = " OR ".join("(kaynak_kimlik = ? AND hedef_kimlik = ?)" for _ in ciftler)
    return f"iliski IN ({yer}) AND ({kosul})", [*AD_ILISKILERI, *(x for c in ciftler for x in c)]


def ad_bagla(
    book_slug: str,
    kisi: str,
    ad: str,
    tur: str,
    bolum: int | None,
    kanit: str | None = None,
    baslangic: int | None = None,
    bitis: int | None = None,
    donem: str | None = None,
) -> None:
    """Elle ad bağı kur ya da düzenle (kişi -> ad). `bolum` bağın öğrenildiği bölümdür
    (spoiler ölçütü). Tür, geçerlilik ve dönem adı OLDUĞU GİBİ yazılır: None alanı temizler
    (düzenleme ekranı bitişi kaldırabilmeli). Aynı çiftin başka türdeki ad bağları
    reddedilir: ad kişiye tek türle bağlıdır ve reddedilen model önerisi geri gelmez.
    Reddedilmiş elle bağı da diriltir (fişteki "geri al")."""
    iliski, ozel = _tur_coz(tur)
    if kisi == ad:
        raise ValueError("Kişi kendine ad olarak bağlanamaz.")
    for x in (bolum, baslangic, bitis):
        if x is not None and x < 0:
            raise ValueError("Bölüm numarası eksi olamaz.")
    if baslangic is not None and bitis is not None and bitis < baslangic:
        raise ValueError("Bitiş bölümü başlangıçtan önce olamaz.")
    donem = " ".join((donem or "").split())[:60] or None
    # Bitiş okurun o an bildiği bilgidir: öğrenildiği bölüm, okuduğu yer ile bitişin küçüğü.
    bitis_ogr = None if bitis is None else (bitis if bolum is None else min(bitis, bolum))
    conn = _connect()
    try:
        kurallar = _baglanti_kurallari(conn, book_slug)
        k, h = anlam_sec(book_slug, kisi, iliski, ad, kurallar)
        kosul, parametre = _ad_ciftini_esle(kisi, ad, k, h)
        simdi = time.time()
        conn.execute(
            f"UPDATE varlik_bag SET durum = 'reddedildi', updated_at = ? WHERE book_slug = ? AND {kosul} "
            "AND NOT (iliski = ? AND kaynak_kimlik = ? AND hedef_kimlik = ?)",
            (simdi, book_slug, *parametre, iliski, k, h),
        )
        bag_ekle(book_slug, kisi, iliski, ad, bolum, kanit, "manual", durum="onaylandi",
                 conn=conn, kurallar=kurallar)
        conn.execute(
            "UPDATE varlik_bag SET durum = 'onaylandi', ad_turu = ?, donem = ?, gecerli_baslangic = ?, "
            "gecerli_bitis = ?, bitis_ogrenildigi = ?, updated_at = ? WHERE book_slug = ? "
            "AND kaynak_kimlik = ? AND iliski = ? AND hedef_kimlik = ?",
            (ozel, donem, baslangic, bitis, bitis_ogr, simdi, book_slug, k, iliski, h),
        )
        conn.commit()
    finally:
        conn.close()


def ad_bagini_kaldir(book_slug: str, kisi: str, ad: str, oneriye: bool = False) -> int:
    """Kişi ile ad arasındaki ad bağlarını reddeder (silmez: model önerisi geri gelmesin).
    Geri alma `ad_bagla` ile. `oneriye`: kabul edilmiş önerinin geri alınması; çiftin ad bağları
    (kabulde reddedilen öteki türler dahil) yeniden öneri olur. Döner: etkilenen bağ sayısı."""
    durum = "aday" if oneriye else "reddedildi"
    conn = _connect()
    try:
        kosul, parametre = _ad_ciftini_esle(kisi, ad, kisi, ad)
        n = conn.execute(
            f"UPDATE varlik_bag SET durum = ?, updated_at = ? WHERE book_slug = ? AND {kosul} "
            "AND durum != ?",
            (durum, time.time(), book_slug, *parametre, durum),
        ).rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def _gorunur(satir: dict | None, en_cok_bolum: int | None) -> bool:
    """Okunan bölümden sonra İLK geçen kayıt gizli (kullanıcı kararı 8)."""
    return bool(satir) and (en_cok_bolum is None or (satir.get("first_chapter") or 0) <= en_cok_bolum)


def _ad_ozeti(b: dict, satir: dict, kisi: str) -> dict:
    ad_ucu = b["hedef_kimlik"] if taban_kimlik(b["kaynak_kimlik"]) == kisi else b["kaynak_kimlik"]
    tur = _tur_kodu(b["iliski"], b.get("ad_turu"))
    return {
        "kimlik": taban_kimlik(ad_ucu), "source": satir["source"], "target": satir["target"],
        "kosul": satir.get("kosul"), "first_chapter": satir.get("first_chapter"),
        "kaynak_cumle": satir.get("kaynak_cumle"), "tur": tur, "tur_ad": AD_TURLERI.get(tur) or b.get("ad_turu") or ILISKILER[b["iliski"]]["etiket"],
        "ters": taban_kimlik(b["kaynak_kimlik"]) != kisi, "durum": b["durum"], "origin": b["origin"],
        "ilk_bolum": b["ilk_bolum"], "kanit": b["kanit"], "kanit_bolum": b["kanit_bolum"],
        "baslangic": b["gecerli_baslangic"], "bitis": b["gecerli_bitis"], "donem": b.get("donem"),
    }


def _onayli_ciftler(ad_baglari) -> set[frozenset]:
    """Arasında onaylı ad bağı olan (kişi, ad) çiftleri, yönsüz. Karar verilmiş çiftin
    öteki tür/yön önerileri bir daha sorulmaz."""
    return {frozenset((k, a)) for b, k, a in ad_baglari if b["durum"] == "onaylandi"}


def kisiler(book_slug: str, en_cok_bolum: int | None = None) -> list[dict]:
    """Kişiler sekmesi: türü kişi olan (ya da onaylı adı bulunan) kayıtlar, ONAYLI adları ve
    bekleyen ad önerisi sayısıyla. Başka bir kişinin onaylı adı olan kayıt ayrı kişi sayılmaz;
    o kişinin fişinde durur. `en_cok_bolum`: sonra geçen kişi/ad ve sonra kurulan bağ gizli."""
    satirlar = {r["kimlik"]: r for r in glossary.get_glossary_rows(book_slug)}
    adlar: dict[str, list[dict]] = {}
    oneri_ciftleri: dict[str, set[str]] = {}
    ad_olanlar: set[str] = set()
    ad_baglari = [
        (b, taban_kimlik(b["kaynak_kimlik"]), taban_kimlik(b["hedef_kimlik"]))
        for b in baglar(book_slug, en_cok_bolum) if b["iliski"] in AD_ILISKILERI
    ]
    ad_baglari = [(b, k, a) for b, k, a in ad_baglari
                  if _gorunur(satirlar.get(k), en_cok_bolum) and _gorunur(satirlar.get(a), en_cok_bolum)]
    onayli = _onayli_ciftler(ad_baglari)
    for b, k, a in ad_baglari:
        if b["durum"] == "onaylandi":
            adlar.setdefault(k, []).append(_ad_ozeti(b, satirlar[a], k))
            ad_olanlar.add(a)
        elif frozenset((k, a)) not in onayli:
            oneri_ciftleri.setdefault(k, set()).add(a)
    out = [
        {"kimlik": kimlik, "source": r["source"], "target": r["target"], "first_chapter": r.get("first_chapter"),
         "adlar": adlar.get(kimlik, []), "oneri": len(oneri_ciftleri.get(kimlik, ()))}
        for kimlik, r in satirlar.items()
        if (r.get("tur") == "kisi" or kimlik in adlar) and kimlik not in ad_olanlar
        and _gorunur(r, en_cok_bolum)
    ]
    return sorted(out, key=lambda x: x["source"].casefold())


def kisi_fisi(book_slug: str, kimlik: str, en_cok_bolum: int | None = None) -> dict | None:
    """Tek kişinin fişi: onaylı adları, bekleyen ad önerileri (iki yönde) ve öteki bağları.
    Kayıt yoksa ya da okunan bölümden sonra ilk geçiyorsa None."""
    satirlar = {r["kimlik"]: r for r in glossary.get_glossary_rows(book_slug)}
    kisi = satirlar.get(kimlik)
    if not _gorunur(kisi, en_cok_bolum):
        return None
    adlar, sahipler, oneriler, iliskiler = [], [], [], []
    ilgili = []
    for b in baglar(book_slug, en_cok_bolum):
        k, a = taban_kimlik(b["kaynak_kimlik"]), taban_kimlik(b["hedef_kimlik"])
        if kimlik in (k, a) and _gorunur(satirlar.get(a if k == kimlik else k), en_cok_bolum):
            ilgili.append((b, k, a))
    onayli = _onayli_ciftler([x for x in ilgili if x[0]["iliski"] in AD_ILISKILERI])
    sorulan: set[str] = set()
    for b, k, a in ilgili:
        diger = a if k == kimlik else k
        if b["iliski"] in AD_ILISKILERI:
            ozet = _ad_ozeti(b, satirlar[diger], kimlik)
            if b["durum"] == "onaylandi":  # ters: bu kayıt başka bir kişinin adı
                (sahipler if ozet["ters"] else adlar).append(ozet)
            elif frozenset((k, a)) not in onayli and diger not in sorulan:
                sorulan.add(diger)  # aynı ad için tek soru (tür ya da yön farklı öneriler)
                oneriler.append(ozet)
        else:
            iliskiler.append({**b, "etiket": ILISKILER[b["iliski"]]["etiket" if k == kimlik else "ters"]})
    fis = {
        "kisi": {a: kisi.get(a) for a in ("kimlik", "source", "target", "first_chapter", "kosul",
                                          "tanim", "tur", "kaynak_cumle")},
        "adlar": adlar, "sahipler": sahipler, "oneriler": oneriler, "iliskiler": iliskiler,
        "ad_turleri": ad_turleri(book_slug),
    }
    _ornekleri_ekle(book_slug, satirlar, fis, en_cok_bolum)
    return fis


def _ornekleri_ekle(book_slug: str, satirlar: dict, fis: dict, en_cok_bolum: int | None) -> None:
    """Her ada (ve öneriye) Türkçe örnek cümle: `ornek = {bolum, metin, vurgu}` ya da None.

    Kullanıcı kararı (2026-12-11): fiş, adın nereden geldiğini ÇEVİRİDEKİ cümleyle gösterir ve
    o paragrafa götürür; İngilizce kanıt anlaşılmaz. Sıra: önerinin kanıt bölümü → inceleme
    kartının örneği (`inceleme_ornekleri`) → adın ilk geçtiği bölüm. Okunan bölümden sonrası yok."""
    kayitlar = [fis["kisi"], *fis["adlar"], *fis["sahipler"], *fis["oneriler"]]
    tam = [satirlar[x["kimlik"]] for x in kayitlar if x.get("kimlik") in satirlar]
    ek = {n for x in kayitlar for n in (x.get("kanit_bolum"), x.get("first_chapter")) if n}
    ceviriler = glossary._ornek_cevirileri(book_slug, tam, ek)

    def uygun(n):
        return bool(n) and (en_cok_bolum is None or n <= en_cok_bolum)

    def bolumde(n, hedef):
        for p in ceviriler.get(n) or [] if uygun(n) else []:
            bulunan = glossary._cumle_bul(p, hedef)
            if bulunan:
                return {"bolum": n, "metin": bulunan[0], "vurgu": bulunan[1]}
        return None

    for x in kayitlar:
        hedef = x.get("target") or x.get("source")
        satir = satirlar.get(x.get("kimlik"))
        ornek = bolumde(x.get("kanit_bolum"), hedef)
        if not ornek and satir:
            ornek = next(({"bolum": o["bolum"], "metin": o["metin"], "vurgu": o["vurgu"]}
                          for o in glossary.inceleme_ornekleri(satir, ceviriler)
                          if o["dil"] == "tr" and uygun(o.get("bolum"))), None)
        x["ornek"] = ornek or bolumde(x.get("first_chapter"), hedef)


def graph_json(book_slug: str, en_cok_bolum: int | None = None) -> dict:
    """graphify'ın `graph.json` biçimine yakın düğüm/kenar listesi.

    Yalnız bağı OLAN düğümler girer (1100 kayıtlık sözlüğün bağsız kayıtları
    çizimi yumağa çevirir). `en_cok_bolum` verilirse SPOILER süzgeci uygulanır ve
    konumdan sonra ilk görülen düğüm de çıkar.
    """
    bag_listesi = baglar(book_slug, en_cok_bolum=en_cok_bolum)
    deger_tablosu = degerler(book_slug, en_cok_bolum)
    obekler = obek_siniflari(book_slug, bag_listesi)
    satirlar = {r["kimlik"]: r for r in glossary.get_glossary_rows(book_slug)}
    kullanilan = {b["kaynak_kimlik"] for b in bag_listesi} | {b["hedef_kimlik"] for b in bag_listesi}
    dugumler = []
    kurallar = anlam_kurallari(book_slug)
    for kimlik in sorted(kullanilan):
        r = satirlar.get(taban_kimlik(kimlik))
        if r is None:
            continue
        if anlam_adi(kimlik):
            kural = kurallar.get(taban_kimlik(kimlik)) or {}
            r = {**r, "source": f"{r['source']} ({kural.get('etiket', anlam_adi(kimlik))})",
                 "target": kural.get("karsilik", r["target"]), "tur": None}
        if en_cok_bolum is not None and r.get("first_chapter") and r["first_chapter"] > en_cok_bolum:
            continue
        dugumler.append({
            "id": kimlik, "label": r["source"], "karsilik": r["target"], "tur": r.get("tur"),
            "tanim": r.get("tanim"), "ilk_bolum": r.get("first_chapter"),
            "degerler": deger_tablosu.get(kimlik, {}),
            "obek": obekler.get(kimlik, "diger"),
        })
    gorunur = {d["id"] for d in dugumler}
    kenarlar = [
        {"source": b["kaynak_kimlik"], "target": b["hedef_kimlik"], "relation": b["iliski"],
         "etiket": ILISKILER[b["iliski"]]["etiket"], "ilk_bolum": b["ilk_bolum"],
         "origin": b["origin"], "durum": b["durum"], "guven": b["guven"]}
        for b in bag_listesi if b["kaynak_kimlik"] in gorunur and b["hedef_kimlik"] in gorunur
    ]
    return {"book_slug": book_slug, "en_cok_bolum": en_cok_bolum, "nodes": dugumler, "edges": kenarlar,
            "obekler": OBEKLER}
