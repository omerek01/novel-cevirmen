# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> Bu proje ile ilgili tüm kod, yorum ve döküman **Türkçe**dir; aynı dili sürdür.
> (Not: proje tesadüfen `gstack\` klasörü altında duruyor ama gstack ile ilgisi
> yoktur — global gstack talimatları buraya uygulanmaz.)

## Proje ne

Kişisel bir **web roman çeviri okuyucusu**. İngilizce web romanlarını (novelbin,
novelfull, freewebnovel, webnovel) Cloudflare arkasından çeker, **özel isimleri
bozmadan** Gemini ile Türkçe'ye çevirir ve telefon-öncelikli bir PWA okuyucuda
sunar. Backend bir Windows PC'de çalışır; telefondan Tailscale (`100.x.x.x`) veya
aynı Wi-Fi LAN üzerinden `:8000`'e bağlanılır. **Sadece kişisel kullanım** —
satma/yayınlama yok (yasal gri alan). Tasarım gerekçesi: `TASARIM.md`.

## Çalışma düzeni (2026-12-21)

- Yeni iş yalnızca `Calismalarim\novel-cevirmen\.worktrees\roman-baglam` kopyasında (dal `roman-baglam`) yapılır.
  Kök klasör eski bir daldadır ve kaydedilmemiş değişiklik içerir; silinmez, geri alınmaz. Eski kopya
  `Desktop\PROJELER\gstack\novel-cevirmen` altında duruyor, orada çalışılmaz.
- Kullanıcı onayı olmadan push, dağıtım ya da sunucuda değişiklik yapılmaz. `.env` okunmaz.
- Sunucuya bakarken ve canlıya alırken `Desktop\Yonetici\.claude\skills\canli-dagitim\SKILL.md` izlenir.
- Bu kopyada `.venv` yok: `..\..\.venv\Scripts\python.exe`. Bütün testler uzun sürer; dosyalar altı parçaya
  bölünüp aynı anda koşulur (~45 sn). `DURUM.md` ve `progress.md` eskidir.
- Tarayıcı testleri (`NOVEL_TARAYICI_TEST=1`) altı parçada ~110 sn sürer. Sözlük inceleme listesi makine yüklüyken geç
  gelir (uygulamada "hesaplanıyor…" yazar, kaybolmaz); 5 sn'lik varsayılan sınır testleri boş yere düşürüyordu. Sınır
  45 sn, tıklama 60 sn yapıldı (`tests/tarayici/conftest.py`, 2026-12-23; dört test yük altında 24/24 geçti). Artık
  "zaten düşüyor" denmez: düşen test gerçek hata sayılır, nedeni bulunur.
- Açık işler `TODOS.md` dosyasında; sıradakini kullanıcı seçer.
- Kullanıcı 2026-12-23'te listeden kendisi çıkardı, yeniden önerilmez: sesli okuma, bölüm sonu anlama soruları, giriş
  koruması (parola), bölüm baştan çevrilince paragraf düzeltmelerinin korunması.
- Vertex modelleri ayar listelerinde gizli (Google Cloud hesabı kapandı, 2026-12-11); kayıtlıysa görünür ve çalışmayı dener.
- Shadow Slave sözlük kararı (kullanıcı, 2026-12-22): "Hollow" yer adları **Oyuk** ile çevrilir (Birinci Kaburga
  Oyuğu, Birinci Kaburga Oyukları, Oyuk Dağı, Büyük Oyuk); "Çukur" kullanılmaz. Princes of War = Savaş Prensleri,
  Blessing Dusk = Alacakaranlık Kutsaması. Canlı kayıtlar 2026-12-22'de buna göre düzeltildi.
- Çeviri skill'i `senshinji/claude-translation-skill` incelendi (2026-12-21), kurulmadı: resmî belge çevirisi
  için. Alınabilecek fikir: çeviriyi iki yönlü denetlemek (uydurulan metin / atlanan metin).

## Komutlar

Windows + `.venv` tabanlı. Kabuk PowerShell; Bash aracında yol `.venv/Scripts/...`.

```powershell
# Kurulum (bir kez)
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt   # KÖK requirements.txt kanonik
.\.venv\Scripts\python.exe -m playwright install chromium

# Çalıştırma — tam akış (CDP Chrome yardımcısı + sunucu, 3 erişim adresini basar)
start.bat
# Çalıştırma — sadece sunucu
.\.venv\Scripts\python.exe app\server.py      # uvicorn, 0.0.0.0:8000

# Test (kök dizinden; ağ/Gemini çağırmaz, çevrimdışı ~20 sn). `tests` VER: kökte
# koşunca takip dışı scratch/ klasöründeki betikler toplanıp çöküyor.
.\.venv\Scripts\python.exe -m pytest tests
.\.venv\Scripts\python.exe -m pytest tests\test_api.py::test_books_empty   # tek test
# Arayüz modüllerinin saf mantığı (Node; pytest de test_js_birim.py ile çağırır)
node --test "tests/js/*.test.mjs"        # klasör değil DESEN ver
# Gerçek tarayıcı testleri (Playwright, isteğe bağlı; kendi test sunucusunu açar)
$env:NOVEL_TARAYICI_TEST=1; .\.venv\Scripts\python.exe -m pytest tests\tarayici
```

Lint/format adımı **yok** (ruff/flake8/black yapılandırması yok). Kod kalitesi
elle sürdürülüyor. `pytest.ini`/`pyproject.toml` yok — testler `tests/conftest.py`
içindeki `sys.path` eklemesiyle çalışır.

## Mimari (büyük resim)

```
[Telefon/PWA]  ──GET /api/chapter?url=…──►  server.py (FastAPI)
                                               │
                                          pipeline.get_or_translate()   ◄── jobs.py (toplu) da AYNI yolu kullanır (DRY)
                                               │
                    cache HIT? ──evet──► anında dön (API'siz)
                                               │ hayır
                          fetch.py (Cloudflare'i aş, HTML ayıkla)
                                               │
                       translate.py (Gemini EN→TR, isim koru, parça+bağlam)
                                               │
                   cache.save + glossary.merge_names + library.upsert
```

**`app/server.py`** — FastAPI uygulaması + tüm HTTP endpoint'leri; giriş noktası
(`__main__` → uvicorn). Kök `.env`'i yükler, `app/web`'i statik PWA olarak `/`'e
mount eder (API rotalarından **sonra**). `/api/chapter` bilinçli olarak **sync
def**'tir: Playwright sync API'si FastAPI'nin thread havuzunda koşsun diye —
saf-heves ile `async`'e çevirme.

**`app/core/pipeline.py`** — Tek orkestrasyon noktası. Hem HTTP endpoint'i hem
arka plan toplu-çeviri işi bunu kullanır. Sıra: refresh değilse cache'e bak →
kaynak seç → slug'ı kanonikleştir → glossary çek → `translate_chapter` → cache'e yaz →
glossary/library güncelle. `FetchError`/`TranslateError` yukarı sızar.

**Kaynak seçimi siteye inmeden ÖNCE dört dala bakar** (`_do_fetch_translate_save`):
görsel içerik (`content_type="html"`) → sayfa render; içe aktarılmış `raw_source` →
ondan çevir; sentetik URL ama kaynak yok → 404; **önbellekte hizalı İngilizce kaynak
(`chapters.source_text`) → `_onbellek_kaynagi`, web'e HİÇ gitme**; hiçbiri değilse
`fetch_chapter`. Dördüncü dal 2026-08-23'te eklendi: **"yeniden çevir" (`refresh=True`)
eskiden önbelleği atlayınca doğrudan Playwright + Cloudflare'e iniyordu** (deneme başına
60 sn zaman aşımı + kendi geri-çekilmesi + tek kalıcı profil yüzünden serileşme), oysa
kullanıcı "yeniden çevir" derken genellikle SÖZLÜĞÜ değiştirmiş
oluyor ve İngilizce kaynak aynı — aynı metni yeniden indirmek tamamen boşa harcanan
süreydi (ölçülen vaka: Shadow Slave 1. bölüm 1-2 dakika). Dal KENDİNİ SEÇER: bölüm
önbellekte yoksa ya da hizalama tutmadığı için `source` NULL'sa akış fetch'e düşer.
İndirmeyi zorlamak için `refetch=True` (uçta `?refetch=1`) — kaynağın KENDİSİ bozuk
geldiğinde gerekir, okuyucudaki "Bölüm Boş → Siteden Yeniden Çek" düğmesi bunu kullanır.
Bu yol `next_url`/`prev_url`'ü önbellekten TAŞIR, tazelemez; tazeleme ayrı bir iştir
(`refresh_metadata`, check-updates).

**`app/core/fetch.py`** (en riskli parça) — bölüm çekme, **ÜÇ akış, otomatik
yedekleme**: (0) **düz HTTP** (`_fetch_via_http`, tarayıcısız) → (1) `FETCH_CDP_URL`
ayarlıysa kullanıcının elle başlattığı **gerçek Chrome**'a CDP ile bağlan (otomasyon
parmak izi yok → sert CF'i geçer) → (2) paket Chromium'u kalıcı profil + `STEALTH_JS`
ile başlatan akış. Her katman başarısızlıkta `None` döner ve bir alttakine düşülür;
hiçbiri istisna FIRLATMAZ — fırlatsa alttaki yol hiç denenmezdi. Yani CDP opsiyonel,
ayarlı olsa da telefon/normal kullanım bozulmaz.

**DÜZ HTTP BİRİNCİ YOL** (2026-09-11, ölçüldü). Cloudflare koruması freewebnovel'in
ANA SAYFASINDA var, BÖLÜM sayfalarında YOK. Ölçüm: 5 kitap x 12 bölüm (bölüm 4'ten
1880'e), hepsi HTTP 200 ve ayrıştırılan metin önbellektekiyle BİREBİR aynı. Süre
1-8 sn; aynı bölüm Playwright'la 68 sn sürüyor ve çoğu zaman challenge'a takılıyordu.
Kazanç yalnız hız değil: tarayıcısız yol bulut sunucuda Chromium'u tümden gereksiz
kılar. `FETCH_HTTP_FIRST=0` acil çıkıştır. Tarayıcı yolu SİLİNMEZ — site korumayı
bölümlere yayarsa akış kendiliğinden oraya düşer.

**TLS PARMAK İZİ: `curl_cffi` ŞART** (2026-09-11, ölçüldü). Düz HTTP yolunun
SUNUCUDA çalışmasının TEK koşulu. Ölçüm (GCP e2-micro / Ubuntu 24.04): düz `requests`
ile **403 + "just a moment"**, aynı anda ev makinesinden (Windows) aynı URL **200**.
Suçlu IP DEĞİLDİ — beş ayrı ülkeden beş residential proxy IP'si denendi, **beşi de
403** (0/5). Fark TLS katmanında: Linux OpenSSL'in ürettiği JA3 imzası CF tarafından
reddediliyor. `_http_get` içindeki `impersonate="chrome"` ile sunucudan da 200 geldi,
üstelik **proxy OLMADAN**. Parametre kaldırılırsa sunucuda çekim TÜMDEN durur;
`tests/test_fetch_duz_http.py` tel tuzağıyla tutar. Ders: "403 geldi → IP engellendi"
sezgisi bu projede yanlış çıktı, önce TLS katmanını ölç.

**PARAGRAF SIRASI KORUMASI: sırayı İŞARETTEN oku, HTML sırasından DEĞİL**
(2026-10-25, ölçüldü). freewebnovel `<p>` etiketlerini HTML'e **karışık sırada**
yazıyor; doğru sırayı her paragrafta `data-reader-order-index` ve
`style="order:N"` ile taşıyıp kapsayıcıyı (`#article[data-reader-order="pending"]`)
`display:flex; flex-direction:column` yaparak tarayıcıda düzeltiyor. İnsan doğru
sırayı görür; HTML sırasını okuyan kazıyıcı görmez. Ölçüm (shadow-slave 1134):
HTML sırası `1, 2, 42, 43, 26, …`, yani o sırayla kaydedilen bölüm okunurken
sahne ortasında başka yere atlıyordu. `_sirali_paragraflar` iki sinyalden dizer
(nitelik adı değişirse stil kalır, CSS bırakılırsa nitelik kalır); işaret HİÇ
yoksa davranış eskisiyle bayt bayt AYNIDIR, o yüzden işaretsiz siteler ve eski
sayfalar etkilenmez. Eksik indeks normaldir — site bazı yuvaları
`data-reader-order-optional` ile boş bırakıyor. **Koruma imzası varken sıra
çözülemezse `FetchError` fırlatılır**: sessizce HTML sırasına düşmek bozuk metni
kalıcı önbelleğe yazardı ve önbellek isabeti bir daha çeviri tetiklemediği için
kullanıcı o bölümü SONSUZA DEK karışık okurdu.

**Ders: paragraf İÇİ kalite ölçütleri sıra bozulmasını GÖREMEZ.** 1134'te
hizalama tuttu (45 TR = 45 EN), `uzunluk_orani` 1.0018, `glossary_leaks` ve
`ingilizce_kalinti` boş — bütün kapılar temiz geçti, çünkü hepsi tek paragrafın
içine bakıyor. Arızayı yalnız kullanıcı bildirdi. Bozulma tarihe göre temiz bir
sınır çizmiyor, bölüm bölüm dağınık (ölçülen bozuklar: 1092, 1099, 1104, 1122,
1128, 1131, 1133-1135; aralarındaki bölümler temiz). **Onarım `refresh=1&refetch=1`
ister** — `refresh` TEK BAŞINA yetmez, önbellekteki İngilizce kaynağın kendisi de
karışıktır (`_onbellek_kaynagi` onu yeniden kullanır).

Aynı önlem paragraf metnine Unicode **matematiksel alfanumerik** blokla
(U+1D400-U+1D7FF) sitenin alan adını filigran olarak gömüyor; `FILIGRAN_RE`
ayrıştırma anında süzer. Ölçüm (canlı DB): 257 bölümün İngilizce kaynağında
vardı ve 7 bölümde ÇEVİRİYE sızmıştı — model filigranı metin sanıp aktarıyor.
`tests/test_fetch_sira.py` iki yönü de (sıralama kurulur / işaretsizde değişmez)
tel tuzağıyla tutar.

Site-özel ayrıştırma kuralları `SITES` sözlüğünde (yeni site = yeni kayıt),
bilinmeyen host için `GENERIC_SITE`. Çözülen CF cookie'si `cache/.pw-profile`'da
kalıcı. **Tüm çekimler tek `_FETCH_GATE` (iki-öncelikli kapı) ile serileşir** — tek kalıcı profil eşzamanlı
açılamaz. Kapıda bekleyen okuyucu isteği (`priority="interactive"`, varsayılan) toplu
çeviri çekiminden (`priority="bulk"`, jobs → pipeline `background=True`) her zaman önce
geçer; geri-çekilme uykuları kapı DIŞINDA tutulur. Tipli hatalar:
`CloudflareChallenge`, origin 52x (`CF_ORIGIN_ERRORS`, beklemez), geçici → `_Transient`
(üstel geri-çekilmeyle yeniden dener).

**`app/core/translate.py`** — Gemini EN→TR, isim-koruyan. Paragrafları
`MAX_WORDS_PER_CHUNK` (2800 kelime) sınırında parçalar, parçalar arası son cümleleri
bağlam olarak taşır, glossary'i prompt'a enjekte eder. **`[[n]]` işaretçileri**
Türkçe↔İngilizce paragrafları hizalar (iki-dilli okuma; hizalama tutmazsa o parça tek
blok, `source` None). **ANA MOTOR: Gemini** (2026-09-02, kullanıcı kararı; 2026-09-26 – 2026-12-11
arası Google DIŞI bir son halka vardı, aşağıya bak) ve **TEK model
yedek zinciri, KALİTE öncelikli**: `DEFAULT_MODELS` = **`gemini-3.6-flash`** →
`gemini-3.5-flash` → `gemini-2.5-flash` (NVIDIA'daki son halka `z-ai/glm-5.3` 2026-12-11'de çıktı: NVIDIA modeli 2026-10-28'de kaldırdı, 410). Bu sıra HER YERDE geçerlidir — okuma,
prefetch, toplu çeviri, "yeniden çevir", içe aktarılan sayfa çevirisi (`import_translate`)
ve sözlük terim önerisi (`suggest_term`) aynı sabiti kullanır; `refresh` YALNIZ önbelleği
yok sayar, model sırasına karışmaz. Yola göre AYRI zincir (ucuz okuma / kaliteli refresh)
denendi ve aynı gün kaldırıldı: okumanın gövdesi prefetch'ten geldiği için ucuz zincir
pratikte çevirinin çoğunu belirliyordu. Zincirin alt halkaları süsleme değil, günün
çoğunda ASIL taşıyıcıdır — üst halkaların ücretsiz kotası dar. Fiilen hangi halkanın
çevirdiği künyeye yazılır (`chapters.model`).

**ÇEVİRİ MODELİ SEÇİLEBİLİR** (2026-09-02, kullanıcı isteği). Okuyucunun ayarlar
panelinde yedi seçenek: `gemini-3.8-flash` · `gemini-3.7-flash` · `gemini-3.6-flash`
(varsayılan) · `gemini-3.5-flash` · `gemini-2.5-flash` · **`claude-haiku-4-5`** ·
**`claude-sonnet-5`** (son ikisi ÜCRETLİ, aşağıya bak). `gemini-2.5-flash`
2026-09-06'da eklendi; ölçümü aşağıda. **Seçim zincirin YERİNİ ALMAZ, BAŞINA geçer**
(`translate.zincir_kur`): ölçüldü ki 3.7 ve 3.8 bu projenin uzunluktaki isteklerini sık
sık 503 ile reddediyor, dolayısıyla "yalnız bunu kullan" yorumu o modeli seçen
kullanıcının okumasını modelin kapasitesi daraldığı anda TÜMDEN durdururdu. Seçim bir
TERCİHTİR, kilit değil; künye rozeti FİİLEN çevirenin adını yazdığı için "3.8 seçtim
ama 3.6 çevirmiş" durumu gizlenmez. Tanınmayan seçim sessizce varsayılana düşer (ayar
tablosunda bozulmuş bir değer, her isteği 404'e çarpan bir birinci halka yaratırdı).

Ayar **sunucuda** durur (`app/core/settings.py`, `settings` kv tablosu; uçlar
`GET`/`POST /api/settings/model`), okuyucunun `localStorage`'ında DEĞİL. Üç sebep:
çeviriyi sunucu yapıyor · telefon ve PC aynı seçimi görmeli · okumanın GÖVDESİ
prefetch'ten ve toplu çeviriden geliyor, ikisi de istemci olmadan koşuyor ve
istemci-taraflı bir ayarı okuyamazlardı. Seçenek listesini de sunucu veriyor
(`SECILEBILIR_MODELLER`, etiket + ölçüm notuyla); okuyucuda ikinci bir liste tutulsaydı
model eklendiğinde ayrışır ve sunucunun tanımadığı bir ad gönderilirdi.

**Zincir TEK noktada çözülür** (`translate.secili_zincir`), çağrı yerlerine tek tek
geçirilmez: zinciri kullanan BEŞ yol var (okuma, prefetch, toplu çeviri, içe aktarılan
sayfa/manga, sözlük terim önerisi) ve bu projede aynı kuralın birden çok yerde
yazılması defalarca ayrışmayla sonuçlandı (künye alanları, motor adı). Biri
güncellenmeyi unutulsa kullanıcı "modeli değiştirdim ama bazı bölümler hâlâ eskisiyle
çevriliyor" derdi. `models=None` varsayılanı ayardan çözülür; açıkça verilen zincir
ayarı ezer (testler ve bakım araçları için). Sözlükle aynı kural: seçim
YALNIZ yeni çevrilen bölümde geçerlidir.

**CLAUDE: ÜCRETLİ, YALNIZ AÇIKÇA SEÇİLİNCE, YEDEKSİZ** (2026-09-02, kullanıcı kararı).
Zincirin diğer bütün halkaları ücretsiz; Claude değil, ve bu tek fark tasarımı belirliyor.
**Claude ASLA yedek halka olamaz** — `zincir_kur` Claude seçilince TEK HALKALI bir zincir
kurar. İki yönü de kapalı: Claude çeviremezse Gemini'ye sessizce düşülmez (künye "Claude"
derken bölümü Gemini çevirmiş olmaz), ve Gemini seçiliyken kota dolsa bile Claude'a
ASLA inilmez — yani sürpriz harcama YAPISAL olarak imkânsız. Gerekçe bu projede bir kez
ödenmiş bir ders: OpenRouter'ın `:free` soneki düştüğünde istek 200 dönüyor, çeviri
çalışıyor, hiçbir hata görünmüyor, yalnız FATURA işliyordu. Sessizce paraya dönen arıza,
gürültülü arızadan tehlikelidir. `tests/test_model_secimi.py` iki yönü de tel tuzağıyla
tutar.

Claude yolunun üç özel kuralı var, üçü de ÖLÇÜLEREK bulundu:
* **Anahtar döngüsü YOK.** `_generate_once_with_retry` Gemini anahtar havuzu üzerinde
  döner; Claude'un tek anahtarı var ve aynı istek her turda PARA harcardı.
* **`temperature` HİÇ gönderilmez** (Gemini yolunda 0.3). SDK'nın akış yardımcısı
  örnekleme parametrelerini kabul etmiyor (`stream()` imzasında yok — ilk gerçek çağrı
  `TypeError` ile patladı) ve Sonnet 5 onları zaten 400 ile reddediyor.
* **Düşünme (extended thinking) KAPALI.** Düşünme çıktısı da ÇIKIŞ tokenı olarak
  faturalanıyor ($5-10/M) ve çeviri mekanik bir iş. Sonnet 5'te `thinking` HİÇ
  verilmezse adaptif düşünme AÇIK gelir, yani kapatmak açıkça yapılmalı.

**GEMİNİ YOLUNDA DÜŞÜNME AÇIK — kapatma DENENDİ ve GERİ ALINDI** (2026-09-22 ->
09-23; `GEMINI_DUSUNME_BUTCESI = None`, yani `thinking_config` hiç gönderilmez).
2026-09-22'de bütçe 0 yapılmıştı: ölçüm (`gemini-2.5-flash`, iki bölüm) hizalama,
sözlük ihlali ve kalıntının değişmediğini, çıkışın ~%75'inin düşünme tokeni
olduğunu, sürenin 65 -> 19 sn düştüğünü bulmuştu. Bir gün sonra kullanıcı iki arıza
bildirdi ("3.6 sözlükteki kelimeleri çevirmiyor", "Saint ayrımını yapamıyor") ve
sunucu verisi ikisini de doğruladı. İkisini de o ölçüm GÖREMEZDİ:

* **KOŞULLU kayıt uygulanamıyor.** `Saint -> Aziz [KOŞUL: yalnız rütbe; gölgenin ADI
  ise İngilizce kalır]`: 2.5-flash'ta gölgenin adı düşünme açıkken 44 paragrafın
  44'ünde korunmuş, kapalıyken 21'in 5'inde "Aziz" olmuş. Kontrollü A/B (bölüm 667,
  aynı prompt, tek değişken): bütçe 0 -> beş adın BEŞİ "Aziz"; varsayılan -> beşi de
  "Saint". Kör nokta: uyum denetimi koşullu kayıtları BİLEREK ölçmüyor, yani arıza
  hiçbir sayıya yansımadı.
* **3.x ailesinde sözlük uyumu olasılıksal olarak ÇÖKÜYOR** — ölçülen model 2.5'ti,
  zincirin başı 3.6. Düşünme kapalıyken 3.6-flash bölüm 656'da 22 kayıtlı terimi
  İngilizce bıraktı ("Sanctuary'ye", "Transcendent'a", küçük harfli "sacred ağaç");
  3.5-flash bölüm 655'in iki koşusunda 5 ve 33 (rün bloğunu çevirmeden kopyaladı).
  Düşünme açıkken 3.6'nın 209 bölümünde yalnız biri ihlalliydi. Aynı bölümün
  kontrollü iki koşusu TEMİZ çıktı — arıza her seferinde olmuyor, ama tek bozuk koşu
  kalıcı önbelleğe yazılır ve bir daha çeviri tetiklemez.

Bedeli: bölüm başına ~40-60 sn (kapalıyken 12-18 sn) ve çıkış tokeninin ~%75'i
düşünme. Okumanın gövdesi prefetch'ten geldiği için süre çoğunlukla görünmez.
**Ders: bir kalite ölçümü, kaldırılan yeteneğin kullanıldığı yerleri de içermeli.**
Ara bütçe (ör. 2048) denenecekse ölçüm KOŞULLU bir kaydı ve bir 3.x modelini
içermeli — ilk kapatma tam olarak bu iki boşluktan geçti. Sayı verilirse gönderilir
(0 = kapalı); `thinking_config` desteklemeyen bir model 400 alır ve zincir 400'ü
KURTARMAZ. Manga görsel yolu bu daldan geçmez. Testler `tests/test_gemini_anahtarlari.py`.

**MALİYET ÖLÇÜLDÜ** (`scratch/claude_maliyet.py`, gerçek prompt + gerçek bölümler;
token sayımı Anthropic'in ücretsiz `count_tokens` ucuyla). Ortalama bölüm **8.284 giriş
+ 4.952 çıkış** token → Haiku 4.5 ~$0,033 · Sonnet 5 ~$0,066. **Maliyetin ~%75'i
ÇIKIŞTAN gelir** (çıkış tokenı girişin 5 katı fiyatta) ve bu, alışılmış tavsiyeyi
tersine çevirir: girişin %58'i sabit yük olmasına rağmen prompt önbelleklemesi bu iş
yükünde yalnız ~%13 kazandırır, o yüzden KURULMADI. Batch API %50 kazandırır ama
asenkron olduğu için okumaya uymaz.

**Claude kalite ölçümü — TEK bölüm, tek koşu** (shadow-slave #123, 2026-09-02): Haiku 4.5
uzunluk oranı **0,924** / 58 sn / $0,027 · Sonnet 5 **0,936** / 77 sn / $0,068. İkisinde
de hizalama tuttu ve SIFIR sözlük ihlali. Kıyas için AYNI bölümde Gemini: 3.6-flash 0,939 ·
3.5-flash 0,945 · 3.5-flash-lite 0,948. Yani her iki Claude modeli de ölçülen bütün Gemini
modellerinin ALTINDA kaldı ve Haiku, zincirden kalite gerekçesiyle çıkarılan minimax'ın
(0,922) seviyesinde. **Tek ölçüm tutarlılık göstermez** (bu projenin kendi kuralı) ve
uzunluk oranı akıcılığı ölçmez — çeviriler `scratch/kiyas_ciktilari/` altında, karar
okunarak verilmeli.

**HARCAMA GÖSTERGESİ** (`app/core/kullanim.py`, `kullanim` tablosu; kullanıcı kararı: fren
DEĞİL, gösterge). Ayarlar panelinde "bu ay N bölüm ≈ $X". **TOKEN saklanır, maliyet
DEĞİL**: fiyat sağlayıcının elinde ve değişir; doları kaydetseydik fiyat değiştiği gün
geçmiş kayıtlar sessizce yanlışa dönerdi. Fiyatı bilinmeyen (ücretsiz) modeller
göstergeye girmez — "0,00 $ harcadın" satırları asıl bilgiyi gürültüye boğardı. Sayaç
yazımı `sqlite3.Error`'ı YUTAR: gösterge, çeviri yolunun kritik parçası değil.

**`gemini-3.5-flash-lite` ZİNCİRDEN ÇIKARILDI** (2026-09-09, kullanıcı kararı).
Zincir o gün İKİ halkaya indi (2026-09-15'te 2.5-flash ile yeniden ÜÇ oldu; aşağıya
bak). Lite bir dönem son halkaydı ("en dayanıklısı, zincir tükenmesin
diye") ama sözlük uyumu ölçülenlerin en kötüsüydü — 4 bölümde 30 ihlal, 3.6-flash 60
bölümde 5. Son halka olması durumu ağırlaştırıyordu: üst halkalar elendiğinde okuma
sessizce ORAYA iniyor, çeviri kalıcı önbelleğe yazılıyor ve bir daha denetlenmiyordu.
Daralan kapasitenin karşılığı anahtar tarafında ödendi (aşağıdaki iki madde).

**Düşme kuralı İKİ BOYUTLUDUR ve sırası load-bearing** (2026-09-02; 503 dalı
2026-09-09'da ölçümle DÜZELTİLDİ):
1. **Kota (429) → aynı MODELDE sıradaki ANAHTAR**, ve o anahtar soğumaya alınır. Model
   sabit kalır: kota bir kalite kusuru değildir, kaliteden ödün vermek için de sebep
   değildir.
2. **Geçici arıza (500/503/taşıma) → sıradaki ANAHTAR, her anahtar BİR kez** (2026-12-11,
   kullanıcı kararı). Havuz uykusuz, tek tur dolaşılır; bitince sıradaki MODELE inilir.
   Başlangıç anahtarı istekten isteğe döner (`_sonraki_baslangic`). Eski DIŞ katman
   (`MAX_RETRIES` tur tekrarı) ve 60 sn deneme bütçesi kalktı: Gemma'nın 503'ü 25–38 sn
   sürdüğü için 15 anahtardan ancak 2–3'ü deneniyordu. İstisnalar: süre aşımı (504 /
   okuma zaman aşımı) öteki anahtarlarda denenmez; tek anahtarlı kurulumda geri-çekilmeli
   `MAX_RETRIES` tekrar kalır.

   **Model TÜKENİRSE soğumaya alınır** (2026-09-21, ölçümle EKLENDİ — eski kural
   "503 soğutmaz" diyordu). Gerekçe: **503 dönen istek de GÜNLÜK KOTADAN sayılıyor.**
   Ölçülen gün: `gemini-3.6-flash` beş anahtarın BEŞİNDE de tam 20 denemede 429'a
   çarptı (ücretsiz sınır 20/proje/model) ve o denemelerin neredeyse tamamı 503'tü —
   103 deneme harcandı, 2 bölüm çevrildi. Model akşam toparlasa bile kotası bittiği
   için kullanılamaz hâle geliyordu. Zarar iki katlı: boşa geçen süre + geri gelmeyen
   kota.

   Soğutma tek bir 503'e DEĞİL, modelin TÜKENMESİNE bağlıdır (`_gecici_sogut`, hem
   tur tükenişinde hem süre bütçesi dolduğunda): havuzdan biri çevirebildiyse
   doygunluk yok demektir ve 2026-09-09 ölçümü 503'ün tek anahtarda çıkarken
   diğerlerinin AYNI ANDA açık dönebildiğini göstermişti. Süre ÜSTEL artar
   (`GECICI_SOGUMA_TABAN_SN` 60 sn → `GECICI_SOGUMA_TAVAN_SN` 900 sn), çünkü
   doygunluk saatlerce sürüyor ama ara ara açılıyor (aynı gün 09:44-19:38 sürekli
   503, arada 13:31'de bir başarı): sabit kısa süre kotayı yakar, sabit uzun süre
   toparlanma anını kaçırır. **BAŞARIDA sayaç sıfırlanır** — tek bir kötü dalga
   günün kalanında modeli sebepsiz uzakta tutmamalı. Sayaç MODEL başınadır
   (doygunluk modele ait), soğuma ise kota soğumasıyla aynı (anahtar, model)
   kabında durur. Soğumanın SEBEBİ (`_SOGUMA_SEBEBI`) hata mesajında ayırt edilir:
   "kota soğumasında" diyen bir mesaj, yoğunluktan soğuyan anahtarda kullanıcıyı
   arızayı kota tarafında aramaya iterdi.

   Denge iki ayrı yanlıştan sonra bulundu, ikisi de ölçüldü:
   * **Anahtar başına 3 deneme + uyku** → zincirin tamamı 503 verdiğinde 5 anahtar x
     2 model = 30 istek ve **60 sn UYKU** (üç modelli zincirde 90 sn). Kullanıcı:
     "aşırı yavaş çeviriyor, çok uzun süre bekliyor."
   * **Uykuyu TÜMDEN kaldırmak** → 10 deneme saniyeler içinde tükeniyor ve zincir pes
     ediyor. Gerçek vaka (2026-09-10): 15 bölümlük toplu çeviri ikinci bölümde
     "Tüm modeller şu anda meşgul" ile durdu. Google'ın 503 gövdesi "Spikes in demand
     are usually temporary. Please try again later." diyor — beklemek BAZEN doğru cevap.

   Bugünkü hâl aynı senaryoda 30 istek / **12 sn uyku**: havuzu kullanır ve dalgayı
   bekler. Ölçüm `scratch/` altındaki maliyet betiğiyle API harcamadan tekrarlanabilir. Bu dal eskiden
   doğrudan sıradaki MODELe iniyordu ve gerekçesi ("arıza Google tarafında, anahtar fark
   etmez") ÖLÇÜMLE ÇÜRÜDÜ: 5 anahtar x 3 tur canlı yoklamada 503 tek bir anahtarda
   çıkarken diğerleri AYNI ANDA açık dönüyordu. Eski kural tek geçici 503'te o modeldeki
   kalan bütün sağlam anahtarları iptal ediyordu; iki model üst üste böyle atlanınca
   okuma zincirin dibine iniyordu (kullanıcı şikâyeti: "5 anahtar var ama lite'a düşüyor").
3. **Erişim (404) → aynı MODELDE sıradaki ANAHTAR** (2026-09-15, ölçümle DÜZELTİLDİ).
   Soğutma YOK (anahtar sağlam, o modeli görmüyor) ve tur tekrarı da YOK (erişim
   beklemekle açılmaz — 404 `turda_gecici` işaretlemez, yoksa her bölüm zincir
   başına boşuna 6 sn yakardı). Havuzun tamamı 404 verirse sıradaki MODELe inilir.

   Bu dal eskiden doğrudan sıradaki MODELe iniyordu ve gerekçesi ("404 model yok
   demektir, ikinci anahtar da aynı cevabı verirdi") projenin KENDİ ölçümüyle
   çürüktü — `kota_durum.py` 2026-09-06'da şunu yazmıştı: 3. anahtar
   `gemini-2.5-flash`'a 404 derken 1. ve 2. anahtar AÇIK dönüyordu. **Model erişimi
   de kota gibi PROJE başınadır, yani ANAHTAR başına değişir.** Eski kural tek bir
   404'te o modeldeki kalan bütün SAĞLAM anahtarları iptal ediyordu.

   Arıza 2026-09-15'te gerçekleşti: zincirin İKİ halkası da (3.6-flash, 3.5-flash)
   aynı anahtarda 404 alınca çeviri TÜMDEN durdu — kullanıcının BEŞ anahtarı vardı,
   dördü çalışıyordu ve hiçbiri denenmedi. Bu, 503 dalında 2026-09-09'da düzeltilen
   hatanın AYNISIDIR; o tur 404'ü atlamıştı. **Yeni bir hata sınıfı eklerken sor:
   bu arıza anahtara mı bağlı, modele mi — ölç, varsayma.**
4. **Anahtar reddi (401/403, 400 `API_KEY_INVALID`) → aynı MODELDE sıradaki
   ANAHTAR** (2026-09-18, kullanıcı kararı). 404 ile aynı muamele: soğutma yok, tur
   tekrarı yok. Eskiden bu dal `TranslateError` ile zinciri TÜMDEN öldürüyordu;
   rotasyon açıkken tek bir iptal edilmiş anahtar her beş bölümden birini
   çevrilemez kılardı. Sıradan 400 (bozuk istek) hâlâ çeviri hatasıdır — her
   anahtarda aynı cevabı verir. Havuzun tamamı yalnız erişim/red verdiyse mesaj
   "meşgul" DEMEZ, "anahtarlar kabul edilmedi" der (`_zincir_hatasi`).
5. **Kalan her arıza → sıradaki MODEL.** Boş/engellenmiş yanıt (safety)
   deterministiktir → bir alt model (başkası çevirebilir).

**API GÖZLEM KAYDI** (2026-09-18, `app/core/api_durum.py`). "3.6 seçiliyken neden
3.5?" sorusu bir dönem TAHMİNLE cevaplanıyordu: veritabanında yalnız bölümü fiilen
çeviren model vardı, zincirin NEDEN indiği hiçbir yerde yoktu, çeviri yolunda tek
satır log yoktu. Sunucu verisinde iki desen görüldü (dakikalar içinde geri dönen tek
tük düşüşler + gece yarısı 8 bölümlük düşüş) ve ikisi ayırt EDİLEMEDİ. Artık her
GERÇEK Gemini çağrısı `_tek_anahtarla_uret`te TEK kez kaydedilir (sınıf, HTTP kodu,
süre, token, kota türü/sınırı), soğuma atlamaları ayrı olay olarak yazılır (sayaca
GİRMEZ) ve ilk halka dışına her iniş nedeniyle kaydedilir (`gecis_kaydet`, anahtar
başına SON sonuç). Okuma: `scripts/api_durum_rapor.py` (Google'a istek ATMAZ;
`kota_durum.py` atar). Kurallar:
* **Anahtar değeri yazılmaz** — kimlik SHA-256 özetinin başı; sıra kimlik DEĞİLDİR.
* **Kayıt hatası çeviriyi başarısız kılmaz** (`_sessiz`); ham gövde/istem saklanmaz.
* **Yazım `BEGIN IMMEDIATE`** (`_yazim`): örtük ertelenmiş işlem WAL'da paralel
  yazarlar arasında BEKLEMEDEN "database is locked" veriyordu — ölçüldü, iki
  eşzamanlı istekten birinin kaydı kayboluyordu.
* **Bağlam `contextvars` ile** (`islem`/`baglam`): amaç giriş noktasında (server
  okuma/prefetch/web'den ekleme/sözlük önerisi, jobs toplu/yeniden çeviri), URL
  pipeline'da, onarım turları `asama` ile. `threading.Thread` bağlamı KOPYALAMAZ —
  elle açılan iş parçacığı bağlamı kendi içinde kurar. Yeni bir çeviri giriş
  noktası eklerken `api_durum.islem(...)` ile sar, yoksa kayıt "diger" der.
* **Soğuma yeniden başlatmaya dayanır**: bitiş UTC epoch olarak `api_son`'da durur,
  süreç anahtar listesini ilk gördüğünde (`_gemini_fabrikasi`) anahtar KİMLİĞİYLE
  eşlenip geri yüklenir; geçmiş bitiş engel sayılmaz, çıkarılan anahtarın soğuması
  yenisine taşınmaz.
* **Gün Pasifik günüdür** (kota orada sıfırlanır). Windows'ta `tzdata` paketi ŞART
  (requirements'ta): yoksa `ZoneInfo` patlar, sabit UTC-8'e düşülür ve yaz saatinde
  bir saat şaşar — testler bunu yakaladı.
* **Vertex de kayda girer, KENDİ kimliğiyle** (2026-09-29, kullanıcı isteği):
  `api_durum.VERTEX_KIMLIGI` ("vertex"), sıra **0**. Anahtarı olmadığı için Gemini
  anahtar özetleriyle çakışmaz; sıra 0 "Anahtar N" sıralarına (1'den başlar) ve
  geçiş özetindeki "denenen anahtarlar" listesine karışmaz. Panelde AYRI kart
  (`panel_verisi(..., vertex_modelleri=)` → `vertex`); Gemini günlük toplamına ve
  soğuma sayımına GİRMEZ (kotası havuzdan bağımsız). Kayda Google'ın FİİLEN
  döndürdüğü kod yazılır (`asil_kod`): 429 içeride 503'e çevriliyor, yalnız düşme
  kuralı için. NVIDIA ve Claude hâlâ kayda girmez.
* **RET ayrı sonuç sınıfıdır** (`api_durum.RET`): HTTP 200 + dolu metin ama çeviri
  değil. İstek önce BAŞARI diye yazılır; ret `_translate_chunk`ta anlaşılınca
  `ret_kaydet` AYNI kaydı düzeltir (başarı → hata, `api_gunluk.ret` +1, son durum
  RET, "son başarı" önceki değerine döner, olay satırı RET). Yeni satır eklemek
  istek sayısını ikiye katlardı. Hangi kaydın düzeltileceği bağlam başına
  `_SON_BASARI` contextvar'ından okunur — paralel çeviriler birbirine dokunmaz. Ret
  yüzünden tercih edilen modelden inilirse `_reti_asarak_uret` bir GEÇİŞ yazar
  ("neden bu model?" bunu ancak böyle söyler).
Manga görsel yolu (`import_translate._manga_regions`) havuzu kullanmaz ve kayda
GİRMEZ (kullanıcı kararı: kapsam dışı).

**KÜNYE SÜRE DÖKÜMÜ** (2026-11-01, kullanıcı isteği). Bölüm altındaki künye artık
"çeviri ne kadar sürdü, nereye gitti" der: toplam süre, indirme, sırada bekleme, aşama
başına süre (Çeviri, Bölüm analizi, Kalite denetimi, Türkçe cilalama, düzeltme turları),
model başına süre + istek sayısı + başarısız denemeler (zaman aşımı/kota/meşgul) ve
o an KAPALI olan aşamalar. Süre çeviri ANINDA toplanır
(`ceviri_asamalari.sure_dokumu`: bu işlemin bu URL için `api_olay` istekleri) ve
`chapters.sure_dokumu`'na yazılır; `api_olay` budandığı için sonradan hesaplanamaz,
eski bölümde yalnız "Çeviren model" yazar. Üreten iki nokta: `_do_fetch_translate_save`
ve `fetch_into_book` (künye kuralı: ikisini birden güncelle). **Kullanıcı kararı:
künyede anlaşılmayan teknik satır yok** — motor rozeti ("GEMINI ile çevrildi"), sözlük
sürümü ("sözlük s.N"), ham model kimliği, "Neden bu model?" ve "bağlam nedeniyle
denetlenmedi" notu kaldırıldı. Yeni satır eklerken okur için anlamı yoksa EKLEME.
Saf yardımcılar `js/kunye-yardimci.js` (node testli), tarayıcı testi
`tests/tarayici/test_kunye_sure.py`.

**API DURUM PANELİ** (2026-09-18, `js/api-durum.js` + saf `js/api-durum-yardimci.js`).
Ayarlar → "API durumu" ayrı bir GÖRÜNÜMDE açılır (`view: "apidurum"`, iç içe modal
yok); geri düğmesi ve telefonun geri tuşu ayarlara döner. Üç salt-okunur uç:
`GET /api/settings/api-status` (kartlar, sayaçlar, soğuma), `/api-events` (sayfalı
geçiş listesi, `cursor`), `/api-neden?url=` (eskiden künyedeki "Neden bu model?";
2026-11-01'den beri künye onu ÇAĞIRMAZ, uç yalnız panel için durur).
Kurallar:
* **Uçlar Google'a istek ATMAZ**, rotasyonu ilerletmez, anahtar değeri ya da
  KİMLİĞİ döndürmez (yalnız "Anahtar N"; `.env`'den çıkarılan anahtar "Çıkarılmış
  anahtar"). `Cache-Control: no-store` ve **SW bu yolları önbelleğe ALMAZ**
  (`sw.js`'de genel `/api/` dalından ÖNCE) — çevrimdışı bayat "başarılı" yanlış bilgidir.
* **Soğuma panelde çeviri yolunun BELLEĞİNDEN okunur** (`translate.aktif_soguma_bitisleri`,
  önce kayıttan geri yükler): ikinci bir kaynak "soğumada" derken çeviri o anahtarı
  deniyor olurdu. Kart durumu ve "neden" kararı SUNUCUDA (`kart_durumu`,
  `model_nedeni`); arayüz yalnız biçimler. Soğuma bitince durum "yeniden
  denenebilir"dir, başarılı istek olmadan "başarılı" DEĞİL.
* **"Neden" penceresi** (`NEDEN_PENCERESI_SN`): geçiş çeviri SIRASINDA, bölüm satırı
  çeviri BİTİNCE yazılır; bu pencerenin dışındaki geçiş ÖNCEKİ bir çeviriye aittir.
  Kayıt başlamadan çevrilmiş bölüm "geçmiş neden kaydedilmemiş" der — geriye dönük uydurma yok.
* **Yenileme** yalnız panel görünürken 15 sn'de bir, uçuşta olan varken yenisi
  atılmaz, bağlantı kopunca eski veri zamanıyla kalır ve "bayat" denir.
* **`popstate` SIRASI (ölçüldü):** Chromium pencere üzerindeki popstate
  dinleyicilerini capture/bubble ayrımına bakmadan KAYIT SIRASIYLA çağırıyor —
  `{capture: true}` "önce koş" demek DEĞİL. Panelin dinleyicisi görünüm değişmeden
  önce koşmalı; bu yüzden `app.js`'de `apiDurumKur()` `gezinmeKur()`'dan ÖNCE.
* Tarayıcı testleri (`tests/tarayici/test_api_durum.py`) beş anahtarlı görünümü
  `page.route` ile, 15 sn'lik aralığı `page.clock` ile sınar (test sunucusu
  anahtarsız). Sahte saati istek zaman aşımından (8 sn) uzun sarmak bekleyen
  isteği iptal eder.

**404'TE MESAJ "MEŞGUL" DEMEZ** (2026-09-15). Zincirin tamamı 404'ten düştüğünde eski
mesaj "Tüm modeller şu anda meşgul (geçici). Biraz sonra tekrar deneyin." diyordu ve bu
YANLIŞ TEŞHİSTİR: erişim beklemekle ASLA açılmaz. Kullanıcı mesaja uyup arızayı kota
tarafında aradı ("5 anahtarım var, kotanın dolması imkânsız"). Mesaj artık sebebi,
modelleri ve çıkışı (`scripts/kota_durum.py` + ayarlar panelinden model seçimi) söyler.
Aynı kural anahtarsızlık dalında ZATEN vardı; 404 dalı atlanmıştı — **hata mesajı
üreten yeni bir dal eklerken "kullanıcı bu mesaja uyarsa ne yapar" diye sor.**

**ANAHTAR ROTASYONU: her istek SONRAKİ anahtardan başlar** (2026-09-09, kullanıcı
isteği). Eskiden her istek DAİMA #1'den başlıyordu ve havuz ancak arıza hâlinde işe
yarıyordu. Ölçüm bedeli gösterdi: Gemini'nin ücretsiz günlük kotası model başına
**20 istek / PROJE** (429 gövdesinden okundu —
`GenerateRequestsPerDayPerProjectPerModel-FreeTier`, `quotaValue: 20`), yani ilk anahtar
erken tükeniyor, sonraki HER istek önce ona çarpıp 429 yiyor, soğuma yazıyor ve ancak
sonra #2'ye geçiyordu. Beş anahtarlı havuzda bile yük tek anahtara yığılıyor, kotanın
dörtte beşi boşta duruyordu. Ofset istek başına BİR kez alınır (`_sonraki_baslangic`) ve
zincirdeki BÜTÜN modellere aynısı uygulanır; rotasyon sırayı kaydırır, KAPSAMI değil —
döngü yine tüm anahtarları gezer. **Soğumadaki anahtar başlangıç olarak seçilmez ve
sırayı da tüketmez**: döngü onu zaten atlıyordu, ama sayaç bir tur harcadığı için sağlam
anahtarlara eşitsiz dağılıyordu (üç anahtarın biri kotadayken dört istek kalan ikiliye
3/1 gidiyordu). Sayaç süreç
ömürlüdür, testler `anahtar_rotasyonunu_sifirla()` ile sıfırlar.

**ANAHTAR HAVUZU: birden çok Gemini anahtarı, sırayla** (2026-09-02, kullanıcı kararı).
`.env`'deki tüm Gemini anahtarları keşfedilir ve numarasına göre sıralanır
(`gemini_anahtarlari`); kota dolunca başka bir SAĞLAYICIYA değil başka bir ANAHTARA
geçilir. **UYARI — Gemini kotası PROJE başınadır, ANAHTAR başına DEĞİL:** aynı Google
Cloud projesinden üretilmiş iki anahtar aynı RPM/RPD havuzundan içer ve ikincisi hiçbir
şey kazandırmaz (birincisi 429 alırsa ikincisi de alır). Havuzun anlamlı olması için
anahtarlar AYRI PROJELERDEN gelmelidir. Değişken adı bilerek ESNEK
(`GEMINI_API_KEY`, `GEMINI2_API_KEY`, `GEMINI_API_KEY_3`…): tek bir kanonik ad dayatmak,
`.env`'i elle düzenleyen kullanıcının anahtarı sessizce görünmez kılmasına yol açardı ve
arıza "kota dolu" kılığına girerdi.

**Kota durumu: `scripts/kota_durum.py`.** "Kotam doldu mu, ne zaman açılır" sorusu
tahminle cevaplanamaz — 429 İKİ ayrı sınırdan gelir ve açılma süreleri farklıdır.
Araç her anahtar x her model için yoklar ve 429 gövdesindeki
`QuotaFailure.violations[].quotaId`'yi okuyup DAKİKALIK mı GÜNLÜK mü olduğunu
söyler, `RetryInfo.retryDelay`'i de basar. GÜNLÜK kota Pasifik gece yarısı sıfırlanır
(yaz saatinde TSİ 10:00, kışın 11:00); araç yerel saate çevirip yazar.

UYARI: araç KÜÇÜK bir istek atar, yani RPM/RPD'yi yoklar ama TPM'i (dakikadaki
TOKEN) YOKLAMAZ. Gerçek çeviri isteği ~8.000 giriş token'ı taşır; "AÇIK" sonucu
"kota tamamen boş" demek DEĞİLDİR.

Araç ayrıca PROJE AYRILIĞI ipucu verir: iki anahtarın model erişimi FARKLIYSA
(biri bir modele 404 derken öteki demiyorsa) projeleri kesinlikle ayrıdır, yani
kotaları da ayrıdır. Erişim AYNIYSA bu bir kanıt değildir — anahtardan proje
okunamaz. Ölçülen gerçek vaka (2026-09-06): 3. anahtar `gemini-2.5-flash`'a 404
verdi, 1. ve 2. vermedi — 3. anahtarın projesi kesin ayrı, 1-2 arası belirsiz.

Kota dolan anahtar **soğumaya** alınır, çünkü bir bölüm birden çok parça = birden çok
istek ve her parça o anahtara boşuna bir tur daha atardı.

**Soğuma süresi kotanın TÜRÜNDEN gelir** (2026-09-09, kullanıcı isteği). 429 iki ayrı
sınırdan gelir ve HTTP kodu ikisinde de aynı, ama ayrım gövdededir:
`QuotaFailure.violations[].quotaId` içinde `PerDay` varsa GÜNLÜK (RPD), yoksa DAKİKALIK
(RPM/TPM). `translate.gunluk_kota_mi` bunu okur; günlükse soğuma Pasifik gece yarısına
kadar (`pasifik_gece_yarisina_kalan`), değilse `ANAHTAR_SOGUMA_SN` = 60 sn. Gövde
ayrıştırılamazsa DAKİKALIK varsayılır — bir dakika erken denemek, anahtarı gün boyu
kaybetmekten ucuzdur. Süre eskiden sabit 60 sn'ydi ve günlük kotası dolan anahtar
DAKİKADA BİR yeniden deneniyordu: her bölüm ona bir boş istek daha atıyordu.

Ayrıştırma `scripts/kota_durum.py` ile PAYLAŞILIR (araç `translate._hata_govdesi` ve
`gunluk_kota_mi`'yi çağırır); ikinci bir kopya, araç "GÜNLÜK" derken çeviri yolunun 60 sn
sonra yeniden denemesi gibi sessiz bir ayrışma üretirdi.

Soğuma **MODEL BAŞINADIR**: günlük kota model başına ayrı tutulduğu için
3.6-flash'ta tükenen anahtar 3.5-flash'ta hâlâ çalışır; tek bir "anahtar bitti" bayrağı
çalışan halkaları da kapatırdı. Testler `tests/test_gemini_anahtarlari.py`.

**NVIDIA HALKASI: `z-ai/glm-5.3`, ÜCRETSİZ, ZİNCİRİN SONU — TARİHSEL** (2026-09-26, kullanıcı
kararı; NVIDIA modeli 2026-10-28'de kaldırdı, 2026-12-11'de zincirden çıktı. NVIDIA bugün
yalnız seçilebilir modelleri taşır: Kimi K3.1 Pro, 2026-12-17'den beri Nemotron 3 Ultra, GLM-5.3 Flash,
Step 5 Preview, Qwen4 35B ve Inkling 2 Small). build.nvidia.com'un OpenAI uyumlu ucu, `NVIDIA_API_KEY`. Gerekçe dayanıklılık:
3.x ile 2.5 ayrı nesil ama AYNI sağlayıcı, Google tarafındaki bir erişim/kota arızası
hepsini birlikte düşürebilir. Aşağıdaki "Gemini dışı sağlayıcılar kaldırıldı" kararının
TERSİNE bu halka önce ÖLÇÜLDÜ (`scratch/nvidia_kiyas.py`, 3 gerçek bölüm, tek geçiş,
onarımsız): oran medyanı 3.6-flash 0,996 · **glm-5.3 0,966** · kimi-k3 0,957 ·
nemotron-3-ultra 0,933 (düşünmeyi kısmıyor, çıkışın 3 katı); glm-5.3 hizalama 3/3,
SIFIR ihlal ve kalıntı, bölüm başına **138 sn** (106-166). Aynı katalogda elenenler:
deepseek-v4.1-flash 150 sn'de içerik üretmedi, gpt-oss-20b zaman aşımı, glm-5.3-flash 3
bölümün yalnız birini 300 sn'de çevirdi, kimi-k2.6 ve mistral-large-2 404.
**Kısa yoklama hızı uzun isteği temsil ETMEZ** (kimi-k3 kısa istekte ilk token 1,7 sn,
tam bölümde 180 sn). SONA konur: 3.6 daha iyi ve glm yavaş. Sürpriz fatura riski
YAPISAL olarak yok: NVIDIA ücretsiz katmanı kartsız hesaptır, sınırda 429 döner.
Kullanım şartı "geliştirme/test/değerlendirme" — 7/24 okuma trafiği bu tanımın sınırında.
Üç kural (`translate._akisli_uret`): **akışlı** istek (akışsızda sunucu üretim boyunca
bayt yollamıyor, zaman aşımı yavaşlığı kuyruktan ayıramıyordu; parça arası 180 sn,
toplam 480 sn tavan) · **tek anahtar, TEK deneme** (başarısız deneme dakikalar
sürebiliyor; 429/5xx/taşıma geçici sayılır, 429 Google'ın kota gövdesi
ayrıştırılmasın diye 503'e çevrilir) · **`api_durum` kaydına GİRMEZ** (kayıt Gemini
anahtar x model tablosudur; `translate.gemini_modeli` ayırır, panel ve
`kota_durum.py` yalnız Gemini modellerini gösterir). Künyede motor `nvidia`.
Testler `tests/test_nvidia_halkasi.py`.

**SANDBASE: `sandbase/deepseek/deepseek-v4.1-flash:free`, ÜCRETSİZ, YALNIZ SEÇİLİNCE**
(2026-12-07, kullanıcı isteği). sandbase.ai'nin OpenAI uyumlu ucu, `SANDBASE_API_KEY`.
Varsayılan zincirde YOK; okuyucudan seçilince başa geçer, Gemini halkaları yedek kalır.
NVIDIA ile aynı üretim yolu (`translate._akisli_uret`: akışlı, tek anahtar, TEK
deneme, `api_durum` kaydına girmez); `sandbase/` öneki API'ye gitmez. Model kartında
fiyat 0/0. Düşünme KAPALI gönderilir (`thinking: {"type": "disabled"}`): açıkken gerçek
bölümün analiz adımı 480 sn tavanını aştı (aynı model NVIDIA'da da 150 sn'de içerik
üretmemişti, yukarıda); `reasoning_effort` ve `reasoning.enabled=false` etkisiz. Künyede motor `sandbase`. Testler `tests/test_sandbase.py`.

**CLOUDFLARE WORKERS AI: `cloudflare/qwen3.8-27b`, `cloudflare/gemma-4-26b-a4b-it`, ÜCRETSİZ GÜNLÜK KOTA, YALNIZ SEÇİLİNCE**
(2026-12-17, kullanıcı isteği; çeviri, kalite denetimi ve sözlük doğrulaması listelerinin üçünde).
Uç hesaba özgü (`CLOUDFLARE_URL`, hesap kimliği URL'de): `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`,
biri eksikse ikisi de yok sayılır. Kota günde 10.000 Neuron, iki modelde ORTAK, 00:00 UTC'de yenilenir;
bitince 429 + iç kod 3036 döner (ücrete dönmez) ve `api_durum`'a "günlük kota" diye, 3040 (kapasite)
"geçici hata" diye yazılır. Kendi kimliğiyle (`cloudflare`, sıra 0) ve token sayısıyla kaydedilir.
Düşünme `chat_template_kwargs.enable_thinking=false` ile KAPALI (`reasoning_effort` kapatmıyor);
`@cf/cloudflare/clef-2` sohbet modeli değil (400), ücretli plan isteyen modeller (Kimi, GLM-5.x,
DeepSeek V4) ücretsiz hesapta 403 verir: ikisi de listeye konmaz. Testler `tests/test_cloudflare.py`.

**OPENAI: `openai/gpt-5.4`, `gpt-5.2`, `gpt-5.1`, `gpt-5.4-mini`, `gpt-5.4-nano`, VERİ PAYLAŞIMI KARŞILIĞI ÜCRETSİZ GÜNLÜK KOTA, YALNIZ SEÇİLİNCE**
(2026-12-18, kullanıcı kararı; çeviri, kalite denetimi ve sözlük doğrulaması listelerinin üçünde, hangi rolde
hangisinin kullanılacağına kullanıcı karar verir). Anahtar `NOVELLINK_OPENAI_API_KEY`: bilerek `OPENAI_API_KEY`
DEĞİL, kabukta başka bir aracın ücretli anahtarı durabilir. Build seviyesi: 5.4/5.2/5.1 günde 250 bin, mini/nano
2,5 milyon token, grup içinde ortak, 00:00 UTC'de yenilenir. **Kota dolunca OpenAI hata vermez, fatura keser**
(aşan isteğin tamamı ücretli): `app/core/openai_kota.py` her istekten önce en kötü durumu (karakter/3 +
`max_completion_tokens`) `openai_kota` tablosuna ayırır; kotanın %90'ına sığmıyorsa istek ATILMAZ, "günlük kota"
diye kaydedilir ve sıradaki ücretsiz modele düşülür. Yanıt gelince sayaç gerçek `usage`a çekilir; HTTP ≠ 200
payı iade eder, kopan akış etmez, sayaç yazılamazsa istek atılmaz. Gövde: `reasoning_effort: "none"`,
`service_tier: "default"`, `max_completion_tokens` (GPT-5.x `max_tokens`ı reddeder; istenen sınır ile
2×giriş+1024'ün küçüğü: düşünme kapalı yanıt girişin iki katını geçmez, 32K tavan tek paragraflık onarımı ~35K
ayırtıp günün son kotasını kullanılmaz kılıyordu, 2026-12-18), araç yok. Liste kullanıcının
panelinden: panelde olmayan gpt-6.x/5.6/5.5 ücretli sayılır; kapanmışlar ve Ocak 2027'de kapanan gpt-4.1/4o konmadı.
Aynı kuruluştan başka bir aracın kullanımı sayaçta görünmez (%10 pay). Platform tarafı (kullanıcı): otomatik
yükleme kapalı, projede "Model usage" izin listesi, sert harcama sınırı. Kendi kimliğiyle (`openai`, sıra 0)
kaydedilir; künyede "Gpt 5.4". Testler `tests/test_openai.py`.

**VERTEX HALKASI: `vertex/gemini-3.6-flash`, ÜCRETLİ, YALNIZ SEÇİLİNCE** (2026-09-26,
kullanıcı kararı). Google Cloud deneme kredisi (~300 $ / 14.440 ₺, 90 gün, hesap
2026-09-11'de açıldı → ~2026-12-10'a kadar) AI Studio anahtarlarına HARCANAMIYOR: 2 Mart
2026'dan sonra açılan hesaplarda kredi yalnız Vertex AI'da geçer. Vertex aynı 3.6-flash'ı
günlük 20 istek sınırı olmadan sunuyor. Kurulum sunucu projesinde (`My First Project`,
`project-b09dd2ba-…`): Vertex AI API açık, VM servis hesabına `cloud-platform` kapsamı
(VM durdurulup başlatıldı — dış IP değişti) ve `roles/aiplatform.user`. **Anahtar dosyası
YOK**: kimlik metadata sunucusundan gelir, `.env`'de yalnız `VERTEX_PROJE` durur. Emniyet
Claude'la aynı yönde: ücretsiz zincir ASLA Vertex'e inmez (`DEFAULT_MODELS`'te yok), yalnız
açıkça seçilince başa geçer. Claude'dan farkı TERS yön: Vertex çeviremezse ücretsiz Gemini
halkalarına düşülür (künye fiilen çevireni yazar, para harcanmaz). Çağrı ayarları AI Studio
yoluyla TEK yardımcıdan gelir (`_gemini_yapilandirmasi`); tokenlar (düşünme dahil) harcama
göstergesine yazılır (`kullanim.FIYAT`, 0,75/3,75 $ tanıtım fiyatı — 2027'den 1,50/7,50),
API durum kaydına KENDİ kimliğiyle girer (bkz. API GÖZLEM KAYDI). **Kredi bitince ya da süresi dolunca** hesap ücretliye
yükseltilmişse gerçek fatura başlar — modeli ücretsiz bir Gemini halkasına geri almak
gerekir. **`vertex/gemini-3.8-flash` ve `vertex/gemini-3.7-flash` da seçilebilir**
(2026-09-30, kullanıcı isteği): adlar sunucudan yoklandı (kısa istek, ikisi de 200),
fiyat 3.6 ile aynı; kalite ÖLÇÜLMEDİ, yalnız listede. Yeni Vertex modeli eklerken
`kullanim.FIYAT`'a da ekle — fiyatsız model göstergeden sessizce düşer
(`tests/test_vertex_halkasi.py` tutar). **AI Studio'daki ücretsiz projelerde "Set up billing"e BASILMAZ**: o projenin
ücretsiz kotası biter ve anahtarı sessizce ücretli olur. Testler `tests/test_vertex_halkasi.py`.

**GEMINI 4 ARGON: `vertex/gemini-4-argon`, ÜCRETLİ, YALNIZ SEÇİLİNCE** (2026-10-21,
kullanıcı isteği). Gemini 4 sınıfı; ücretsiz katmanda YOK, bu projede yalnız Vertex'ten
(kredi) erişilir. Kimlik resmî Google belgesinden (`publishers/google/models/gemini-4-argon`,
`global` destekli); Google'ın kendi modeli olduğu için mevcut `generate_content` yolu
aynen çalışır. Ad artık YOKLANDI (canlı: 15/16 çağrı `STOP`, biri 429) ama zincire
yine GİRMEZ — 3.8/3.7 Vertex gibi yalnız listeye girer, listede Gemini 4'ün en
eskisi olarak Neon/Hydrogen/Carbon'un ALTINDA (sürüm sırası).

**GEMINI 4 NEON / HYDROGEN / CARBON** (`vertex/gemini-4-neon`, `-hydrogen`, `-carbon`;
2026-11-27, kullanıcı isteği, kendisi deneyecek): Argon'la aynı kural — ücretli, yalnız
listede, zincire girmez. Kimlik/konum/düşünme resmî model sayfalarından: üçü de GA,
`global`; bütçe ve `minimal` 400 (`_DUSUNME_BUTCESI_REDDEDENLER`'e eklendi). Varsayılan
düşünme Neon/Hydrogen HIGH, Carbon MEDIUM — üretim yolu alan göndermediği için çeviri
bu varsayılanla koşar, çıkış (düşünme) maliyeti Argon'dan yüksek olabilir. Standart
fiyat (1M, global): Carbon 2/10 $ (**2026-12-01'den 4/20**, Argon gibi), Neon 3/15,
Hydrogen 1,50/7,50. Adlar doğru (404 değil), ama 2026-11-27 sunucu yoklamasında
dördü de, Argon dahil, en kısa istekte `429 RESOURCE_EXHAUSTED` ("try again later")
verdi; aynı anda `gemini-3.1-pro-preview` 200. Hesap kapasitesi sorunu, koddan
değil. **Gemini 4 seçiliyken zincir:** seçilen → `vertex/gemini-3.1-pro-preview`
(`GEMINI4_YEDEK_MODELI`, ÜCRETLİ) → ücretsiz zincir (kullanıcı kararı 2026-11-27).
Öteki Vertex seçimleri Pro'ya inmez, doğrudan ücretsize iner.

**DÜŞÜNME ÖLÇÜLDÜ** (2026-10-23, `scripts/argon_dusunme_kiyas.py`, SS #1095-1098 x
4 kol): Argon ÜRETİMDE DÜŞÜNMÜYOR. `thoughts_token_count` `varsayilan` (alan hiç
gönderilmez), `low` ve `medium` kollarının HEPSİNDE **0**; yalnız `high` düşünüyor
(bölüm başına 5.691-7.223 token, çıkışın %73'ü). Üretim yolu `thinking_config=None`
gönderdiği için (`GEMINI_DUSUNME_BUTCESI` None, `_DUSUNME_AYARI` yalnız defterde
kurulur) okuma bugün SIFIR düşünmeyle çevriliyor. Kıyas: 3.8-flash'ta düşünme
çıkışın %64'ü, 3.6'da %78 (`ceviri_izleri`, 455 ve 72 çağrı).

**`high` KALİTEYİ ÖLÇÜLEBİLİR BİÇİMDE ARTIRMADI, maliyeti 2,77 KATINA çıkardı**
(bölüm başına 0,0370 -> 0,1024 $; Aralık fiyatıyla ~0,205 $). Dört kolun hepsinde
hizalama 4/4, İngilizce kalıntı 0, yabancı alfabe 0, sözlük ihlali 0. Uzunluk oranı
`varsayilan` 0,976 -> `high` 0,985 (4 bölümün 3'ünde yüksek, +0,009): KISALMA eşiği
0,70'in çok üstünde, yani fark gürültü mertebesinde ve uzunluk oranı zaten "özetledi
mi" sorusunu ölçer, "daha iyi Türkçe mi" sorusunu ÖLÇMEZ. Anlam/akıcılık farkı için
HAKEM modeli gerekir; deterministik ölçütler bunu göremez. **Süre karşılaştırması
GEÇERSİZ**: ölçüm canlı sunucuda, okuma trafiğiyle aynı anda koştu (aynı kolda 32 sn
ile 284 sn arası salınım). **Sonuç: `thinking_level` açmak bu kanıtla önerilmez.**

**Fiyat** tanıtım 2,00/10,00 $ (1M,
global) 2026-11-30'a kadar, **2026-12-01'den 4,00/20,00** — o gün `kullanim.FIYAT`
güncellenmeli, yoksa gösterge harcamayı YARI fiyattan gösterir.
**Düşünme bütçesini REDDEDER** (`thinking_budget` ve `thinking_level=minimal` → 400;
yalnız LOW/MEDIUM/HIGH, varsayılan MEDIUM). Bütçe iki yoldan gidebiliyor —
`GEMINI_DUSUNME_BUTCESI` ve karakter defterinin `_DUSUNME_AYARI`'sı (`DEFTER_DUSUNME`
sayı ya da `minimal` ise) — ve 400'ü `_vertex_uret` "sıradaki model"e çevirdiği için
okuma SESSİZCE ücretsiz 3.6'ya inerdi. `translate._dusunme_alanlari` reddedilen alanı
modele göre ATAR (`_DUSUNME_BUTCESI_REDDEDENLER`); bu yüzden `_gemini_yapilandirmasi`
artık API model kimliğini de alır ve İKİ çağrı yeri (AI Studio + Vertex) onu geçirir.
Yeni bir modelin düşünme sözleşmesi farklıysa buraya ekle.

**GEMİNİ DIŞI SAĞLAYICILAR KALDIRILDI** (2026-09-02, kullanıcı kararı; 2026-09-26'da
yukarıdaki NVIDIA halkası ÖLÇÜLEREK istisna oldu). Bir dönem zincirde
OpenAI-uyumlu üç sağlayıcı vardı (`openrouter:minimax/minimax-m3:free`,
`mistral:mistral-medium-latest`, ayrıca Groq/Cerebras kod desteği). Hepsi zincire KOTA
gerekçesiyle girmişti, kaliteyle değil, ve ölçüm tersini söyledi — bkz. aşağıdaki uzunluk
oranı bulgusu. Taşıdıkları yük de bedavaya gelmiyordu: ikinci bir düşme kuralı, sağlayıcıya
özel token tavanları ve OpenRouter'ın `:free` sonekinin sessizce PARAYA dönme riski (sonek
düşerse istek yine 200 döner, hiçbir hata görünmez, yalnız fatura işler — gerçek vaka: bu
projenin ilk kıyas turları hesapta 0,05 $ yaktı). Kotanın yerini anahtar havuzu aldı.
Geri eklenmesi düşünülürse ölçüm kayıtları: minimax uzunluk oranı medyanı 22 bölümde
**0,949** (22'sinin 22'si de 0,98'in ALTINDA) · mistral-medium **0,914** · Groq ücretsiz
TPM 8.000'e karşı bu projenin girdisi tek başına 5.061 token (tüm sohbet modelleri 413) ·
Cerebras ücretsiz bağlamı 8.192 token, aynı duvar. `translate.OPENAI_UYUMLU`,
`_akisli_uret`, `_onek_ayir` ve `<sağlayıcı>:<model>` yönlendirmesi tümüyle kalktı;
`tests/test_gemini_anahtarlari.py` geri gelmelerini tutan bir tel tuzağı taşıyor.

**UZUNLUK ORANI birincil kalite ölçütüdür** (2026-09-02, kullanıcı şikâyeti + ölçüm).
Türkçe çıktı / İngilizce kaynak karakter. Sebebi somut: hizalama ve `sozluk_ihlalleri`
"terimi doğru yazdın mı" diye sorar, "cümleyi eksiksiz kurdun mu" diye SORMAZ — minimax
ikisinden de SIFIR hatayla geçtiği hâlde metni sistematik olarak kısaltıyordu ve şikâyet
("çeviriyi düzgün yapmıyor") ancak bu ölçütle doğrulanabildi. Önbellekteki gerçek üretim
verisi: `gemini-3.6-flash` 76 bölümde medyan **0,972** · minimax 22 bölümde **0,949** ·
mistral-medium **0,914**. Aynı bölümde kontrollü koşu (shadow-slave 123): 3.6-flash 0,939 ·
minimax 0,922. **Yeni bir model önerirken uzunluk oranını da ölç** — hizalama+sözlük
ikilisi bu kusuru göstermiyor.

**Model kıyası: `scratch/gemini_kiyas.py`** (2026-09-02). Gemini modellerini kendi
aralarında ölçer: gerçek prompt (`_build_user_prompt`), gerçek sözlük, İKİ ayrı kitaptan
gerçek bölümler. Kısa uydurma metinle yapılan doğrulama "çalışıyor mu" sorusunu cevaplar,
"iyi mi" sorusunu CEVAPLAMAZ (Mistral dersi). Ölçütler projenin KENDİ deterministik
fonksiyonlarındandır (`_split_by_markers`, `sozluk_ihlalleri`); kopyalanırsa ikinci bir
kural kümesi doğardı. Akıcılık ölçülmez, okunur — çeviriler `scratch/kiyas_ciktilari/`
altına yazılır. **Takma adlar (`gemini-flash-latest`) zincire konmaz**: hareketli hedeftir,
ölçtüğümüz model bir gün sessizce başkası olur.

**`gemini-2.5-flash` EKLENDİ, `gemini-3-flash-preview` ÖLÇÜLEREK ELENDİ**
(2026-09-06, kullanıcı isteği + ölçüm). 2.5 O GÜN yalnız seçilebilir listeye girdi,
`DEFAULT_MODELS` zincirine DEĞİL. Ayrım load-bearing: seçilebilir liste bir
TEKLİFTİR, zincir ise hiç kimse seçim yapmadığında herkesin düştüğü yoldur —
ölçülmemiş bir modeli zincire koymak, ayarı hiç açmamış kullanıcının çevirisini
sessizce değiştirirdi. **Listeye eklemek zincire eklemek değildir; zincire giriş
ayrı bir karar ister.** (Bugün listede olup zincirde OLMAYANLAR bunun kanıtı: 3.8
ve 3.7 uzun bölümleri 503 ile reddediyor, Claude ise ücretli.)

**2.5-flash ZİNCİRE TERFİ ETTİ — ÜÇÜNCÜ ve SON halka** (2026-09-15, kullanıcı
kararı; yukarıdaki kaydı GÜNCELLER). Gerekçe bir arıza: zincirin iki halkası da
3.x AİLESİNDENDİ (`3.6-flash`, `3.5-flash`) ve o aile kullanıcının anahtarlarına
404 dönmeye başlayınca ayakta kalan hiçbir halka kalmadı — çeviri TÜMDEN durdu.
2.5 o gün çalışan tek modeldi ama yalnız listede olduğu için, ancak ayarı açıp
elle seçen kullanıcı çeviri yapabildi.

**Ders: zincirin dayanıklılığı halka SAYISINDAN değil, halkaların BİRLİKTE
ölmemesinden gelir.** Aynı ailenin iki sürümü ortak bir kaderi paylaşır — aynı
erişim politikası, yakın kota havuzları. Farklı nesilden bir halka bunu kırar;
2.5'in kotası 3.x'ten ayrıdır. `tests/test_ceviri_yolu.py` zincirin kazara
yeniden TEK AİLEYE daralmasını bir tel tuzağıyla tutar.

2.5 **SONA** konur, başa değil: ölçümde 3.6-flash hâlâ daha iyi (uzunluk oranı
0,972 / 0,932), yani 3.x çalışırken davranış birebir eskisi gibi kalır ve 2.5'e
ancak üst halkalar elendiğinde inilir. Başa alınsaydı 3.x geri geldiğinde herkesin
çevirisi sessizce daha kötü bir modele kayardı. Künye rozeti fiilen çevirenin adını
yazdığı için inildiği gizlenmez. Bu, "zincire ÖLÇÜLMEMİŞ model koyma" kuralının
istisnası DEĞİL — 2.5 ölçülmüştü (oran 0,932, hizalama 3/3, 3 bölümde 1 sözlük
ihlali, ölçülenlerin en hızlısı); ölçülmemiş olsaydı yine listede kalırdı.

**`gemini-3-flash` diye bir ad YOK.** Yoklandı: `gemini-3-flash` ve
`gemini-3.0-flash` 404 dönüyor; çalışan ad `gemini-3-flash-preview`. Bu, projenin
"model adını LİSTEYE bakarak seçme, YOKLA" kuralının bir kez daha işe yaradığı yer.

Ölçüm (`scratch/gemini_kiyas.py`, 3 gerçek bölüm, iki kitap):

| model | uzunluk oranı | hizalama | sözlük ihlali | süre |
|---|---|---|---|---|
| `gemini-3.6-flash` (taban) | 0,952 | 3/3 | 0 | 49 sn |
| `gemini-2.5-flash` | 0,932 | 3/3 | 1 | **45 sn** |
| `gemini-3-flash-preview` | **0,436** | **0/3** | 0 | 109 sn |

`gemini-3-flash-preview` bu iş yükünde ÇEVİRMİYOR, ÖZETLİYOR: 53-62 paragraflık
bölümlere 19-25 paragraf döndü, yani paragrafları birleştirip metnin yarısını attı.
Hizalama üçünde de kayboldu. **Zincir bunu KURTARAMAZ** — düşme yalnız HATADA olur
(429/503/404), başarılı ama kötü bir yanıtta olmaz; seçilseydi her bölüm böyle
çevrilir, iki dilli okuma ölür ve İngilizce-kalıntı denetimi de çalışamazdı
(hizalama ister). Bu yüzden LİSTEDEN ÇIKARILDI (kullanıcı kararı): sert bir uyarı
notu yetmez, çünkü seçenek listesi bir TEKLİFTİR ve teklif edilmemesi gereken tek
şey sessizce bozan bir yoldur. `tests/test_model_secimi.py` geri gelmesini bir tel
tuzağıyla tutar.

`gemini-2.5-flash` ise gerçek bir alternatif: oran 3.6-flash'a yakın, hizalama tam,
ve ölçülenlerin EN HIZLIsı. Kotası 3.x'ten ayrı olduğu için 3.x halkaları
tükendiğinde işe yarar.

Bu ölçüm aynı zamanda "yeni sürüm daha iyidir" sezgisinin bu projede kaç kez
yanlış çıktığının dördüncü kaydı (3.7, 3.8, 3.1-pro-preview, şimdi 3-preview).
Yeni bir model eklerken ÖNCE uzunluk oranını ve hizalamayı ölç.

**`gemini-3.7-flash` ve `gemini-3.8-flash` zincirde YOK** (3.7: 2026-08-23; 3.8:
2026-09-02, ikisi de ölçülerek). İkisi de bu projenin uzunluktaki isteklerini ısrarla
**503** ile reddediyor ve reddin bedeli sabit değil: ölçülen vakada 3.7 bir bölüm için
74 sn, bir başkası için **220 sn** yakıp yine reddetti (3.8 daha hızlı reddediyor, 5-15
sn). Üstüne üretim yolunda 503 aynı modelde 3 deneme + 6 sn uyku demek. Somut eski vaka:
Shadow Slave 1. bölüm "yeniden çevir" 1-2 dk sürdü ve künyeye `gemini-3.6-flash` yazıldı —
yani 3.7 reddetmiş, o süre tamamen boşa gitmişti. Ara sıra çalışması onları daha da kötü
bir İLK halka yapıyor: kazanç belirsiz, maliyet düzenli. Geri eklenecekse ÖNCE kalitesi
ölçülmeli; `tests/test_ceviri_yolu.py` ve `tests/test_gemini_anahtarlari.py` kazara geri
gelmelerini tutan tel tuzakları taşıyor.

**PARÇA BOYUTUNU DÜŞÜRMEK 503'Ü ÇÖZMEZ** (2026-09-21, ölçüldü). 3.x ailesi
doygunken "istek küçülürse model kabul eder mi" diye soruldu. `gemini-3.7-flash`
ile gerçek prompt kullanılarak altı boyut ölçüldü: 152 · 442 · 808 · 1210 · 1631 ·
2263 kelime (prompt 9.788 → 152.383 karakter). **ALTISI DA 503**, üstelik red
süreleri 0-10 sn — model isteği içeriğine bakmadan reddediyor, kuyruğa bile
almıyor. Ölçümden önceki hipotez tersiydi ve dayanağı yanıltıcı bir kıyastı:
çıplak `contents="hi"` isteği (~5 token, sözlüksüz) geçiyordu, ondan "küçük istek
geçiyor" sonucu çıkarılmıştı. Oysa GERÇEK prompt taşıyan en küçük istek bile
eşiğin üstünde: sabit yük (sistem talimatı 8.098 karakter + sözlük) tek başına
~8.800 giriş token'ı demek. **`MAX_WORDS_PER_CHUNK` düşürmek bu arızayı çözmez**,
yalnız kaliteyi düşürür (aşağıdaki parçalama ölçümü) — bir daha önerilirse bu
kayda bak.

**YENİ ANAHTAR ALMAK DAYANIKLILIK KAZANDIRMAZ** (2026-09-21, ölçüldü). Havuzdaki
beş anahtarın ikisi (1-2) hem 3.x hem 2.5 ailesini görüyor; **üçü (3-4-5) YALNIZ
3.x görüyor** — `gemini-2.5-flash`, `gemini-2.5-pro` ve `gemini-2.5-flash-lite`
üçünde de 404 ve sebep kalıcı: *"This model ... is no longer available"*, yani
2.x artık YENİ projelere sunulmuyor. Model `/v1/models` LİSTESİNDE beş anahtarda
da görünüyor, o liste genel katalogdur ve erişimi göstermez — "adı listeye bakarak
seçme, YOKLA" kuralının bir kez daha doğrulandığı yer. Sonuç: bugün açılan bir
Google Cloud projesinden alınan anahtar, 3.x doygunken HİÇBİR ŞEY çeviremez.
Havuzu büyütmek kota genişletir ama aynı kaderi paylaşan halkalar eklediği için
dayanıklılık eklemez; 2.5 erişimi olan ESKİ projeler bu yüzden değerlidir.

**PARÇALAMA KALİTEYİ İYİLEŞTİRMİYOR** (ölçüldü 2026-09-02). "Bölümü 3'e bölsek model daha
az atlar mı" hipotezi sınandı: aynı model, aynı bölüm, üç parça → oran 0,922'den 0,912'ye
DÜŞTÜ, süre 51'den 76 sn'ye çıktı, token ~1,8 kat arttı. Sebep prompt anatomisinde:
**%41-48'i SABİT yük** (sistem talimatı + 250-267 kayıtlık sözlük = 7.323
karakter) ve o kısım her parçada YENİDEN gider. Parçalama yalnız bağlam penceresi dar
katmanlara sığmak için bir araçtır, kalite aracı DEĞİL.

**Model adını LİSTEYE bakarak seçme, YOKLA**: `/v1/models` çıktısında görünen bir ad
ücretsiz katmanda çalışmayabilir (ölçülen vakalar: `mistral-large-latest` 403
`tier_not_allowed`, `gemini-3.1-pro-preview` / `gemini-pro-latest` 429). Aynı disiplin
`gemini-3.7-flash`ta bir kez çiğnendi ve düzenli gecikme + ölçülmemiş kalite ile geri
alındı. Ölçüm önce gelir.

**SÖZLÜK UYUM DENETİMİ ve bayrağı** (2026-08-30). Zincir yalnız ERİŞİLEBİLİRLİĞE bakarak
iniyordu ve kaliteyi hiçbir yerde ölçmüyordu; alt halkanın çevirisi sessizce kalıcı
önbelleğe yazılıp bir daha kontrol edilmiyordu. Ölçüm (Shadow Slave'in önbellekteki 110
bölümü): Türkçe karşılığı KAYITLI olduğu hâlde İngilizce kalan terim, 3.6-flash'ta 60
bölümde 5, 3.5-flash'ta 45 bölümde 1, **flash-lite'ta 4 bölümde 30**. Somut vaka: 109.
bölümü flash-lite çevirdi, `Saint -> Aziz` kaynakta 12 kez geçti ve 12'si de İngilizce
kaldı. `translate.sozluk_ihlalleri` çeviriden sonra bunu deterministik olarak ölçer
(API çağırmaz, bedava koşar); sonuç `chapters.glossary_leaks`'e yazılır ve okuyucuda
künye rozetinde ⚠ ile çıkar. Ölçüt prompt'a hangi terimlerin gireceğini belirleyen
ölçütle AYNI sabittendir (`_terim_metinde`); ayrışırlarsa prompt'a giren bir terim
denetimden kaçardı.

**OTOMATİK ONARIM VAR, TEK TUR** (2026-09-11, kullanıcı kararı — eski "otomatik
deneme yok" kaydının yerini aldı). Eski karar flash-lite gerekçesiyle alınmıştı
("lite'a zaten kota tükendiği için düşülmüştü") ve lite 2026-09-09'da zincirden
çıkınca gerekçe düştü. Tespit tek başına yetmiyordu: bayrak künyeye yazılıp ⚠
çıkıyor ama çeviri kalıcı önbelleğe BOZUK giriyor ve önbellek isabeti bir daha
çeviri tetiklemediği için kullanıcı o terimi SONSUZA DEK İngilizce görüyordu.
Onarım `_kalintiyi_onar` ile AYNI deseni izler: `sozluk_ihlali_paragraflari`
bozuk paragrafları bulur, `_paragraflari_yeniden_cevir` (iki onarım yolunun ORTAK
gövdesi) yalnız onları tek turda yeniden gönderir. Bayrak onarımdan SONRA ölçülür;
künyeye "onarıma rağmen kalan" yazılır.

**Ölçüm artık `translate_chapter`'da, pipeline TAŞIYICI.** `_uyum_denetimi`
eskiden ölçümü KENDİ yapıyordu ve `kosullar`ı hiç görmüyordu — koşullu kayıtlara
sahte ihlal yazardı. Denetim hizalamaya İHTİYAÇ DUYMAZ (düz metin karşılaştırması);
hizalama yalnız ONARIM için şarttır (hangi paragrafın bozuk olduğu ancak öyle
bilinir). Bayrağı üreten iki nokta var (`_fetch_translate_save` ve
`fetch_into_book`); künyeye yeni alan eklerken olduğu gibi İKİSİNİ de güncelle.
Geriye dönük araç (`scripts/uyum_denetle.py`) AYNI ölçütü kullanmalı ve koşulları
geçirmelidir — `tests/test_sozluk_ihlal_onarim.py` bunu tel tuzağıyla tutar.

DÖRT sınıf denetim DIŞIDIR: `X -> X` (İngilizce korunan kişi adları), bölümün
kaynağında geçmeyen kayıtlar, karşılığının İÇİNDE kaynağı geçen kayıtlar
(`Ore Empire -> Ore Empire Krallığı` — doğru çeviri bile deseni tetikler) ve
KOŞULLU kayıtlar: koşulun sağlanıp sağlanmadığı deterministik olarak ölçülemez,
koşulu yok saymak önce sahte bir ⚠ üretir sonra otomatik onarımın DOĞRU bırakılmış
özel adı zorla Türkçeleştirmesine yol açardı.

**SÖZLÜK, KİŞİ ADI İSTİSNASINI EZER** (2026-09-11, ölçüldü). Arıza: `Saint -> Aziz`
kayıtlı ve prompt'a giriyordu (`_terim_metinde` üç bölümde de True), buna rağmen
model terimi bölümden bölüme farklı çeviriyordu — shadow-slave #379/#380'de "Aziz",
#376/#378/#381'de "Saint". Kök neden MODELDE değil KURALDAYDI: `SYSTEM_INSTRUCTION`
"İngilizce korunacak TEK sınıf: bir KİŞİYİ ADLANDIRAN ifadeler" diyor ve
İngilizce-bırakma yasağına "Tek istisna yukarıdaki KİŞİ ADLARI kuralıdır" diye açık
bir KAÇIŞ KAPISI koyuyordu; sözlüğün o istisnayı ezip ezmediği hiçbir yerde
yazmıyordu. `Saint` kitapta hem bir rütbe hem bir gölge kölesinin adı olduğu için
model onu ad gördüğü an kapıdan çıkıyordu. Aynı prompt sistem terimleri için
önceliği ZATEN açıkça söylüyordu ("SÖZLÜK'te farklı bir karşılık verilmişse SÖZLÜK
geçerlidir") — çalışan örnekle bozuk örnek arasındaki fark tam buydu. Kural
kendinden FARKLI karşılığı olan kayıtlara özgüdür; kişi adları sözlükte kendi
yazımıyla durduğu için (`Sunny -> Sunny`, `merge_names`) onları etkilemez.

Eski bölümler için `scripts/uyum_denetle.py` (varsayılan KURU çalıştırma, `--uygula` ile
yazar, `--ayrinti` ile ihlalli bölümleri listeler). Ölçütü BUGÜNKÜ sözlük DEĞİL, o bölüm
çevrilirken sözlükte duran kayıtlardır (`glossary.bolumdeki_sozluk`, `first_chapter`
sütununu okur): 200. bölümde kaydedilmiş terim 50. bölümün prompt'unda yoktu, model onu
ihlal edemezdi. Köken taşımayan kayıt "her zaman vardı" sayıldığı için, sözlüğünün
`MIN_KOKEN_KAPSAMA`'dan azı kökenli olan kitapların sayıları GÜVENİLMEZDİR ve rapor bunu
açıkça söyler (gerçek veri: `reincarnation-of-the-strongest-sword-god`, 267 kaydın 267'si
kökensiz). Araç ayrıca hatalı SÖZLÜK kayıtlarını da yakalar: iyi bir modelin ısrarla
"ihlal ettiği" bir terim genellikle modelin haklı olduğunu gösterir (gerçek bulgu: elle
eklenmiş `Rock -> Taş`, oysa Rock bir karakter adı — kural gereği İngilizce kalmalıydı).

**İNGİLİZCE KALINTI: denetim + OTOMATİK ONARIM** (2026-09-05). Kullanıcı şikâyeti:
"bazı kelimeler veya cümleler İngilizce kalıyor". Ölçüm (önbellekteki 392 hizalı
bölüm, 21.411 paragraf) altı vaka buldu, ALTISI da `gemini-3.5-flash` — 3.6-flash
93 bölümde sıfır verdi. Arıza iki biçimde geliyor: paragrafın TAMAMI kaynakla
birebir aynı dönüyor (replik hiç çevrilmemiş), ya da paragraf çevrilmiş olduğu
hâlde cümle BAŞINDAKİ bağlaç/yardımcı fiil düşmüyor (`...But sadece birkaç
dakika`, `Was Neph... çalışıyor muydu?`) — Türkçede eke dönüşen `was` gibi
sözcükler modelin en sık atladığı yer.

**Kök neden denetimsizlikti, model değil.** Hizalama TUTUYORDU: `_split_by_markers`
yalnız YAPIYI doğrular (işaretler tam ve sıralı mı), `sozluk_ihlalleri` yalnız
KAYITLI terimlere bakar. İkisi de "bu paragraf Türkçe mi" sorusunu SORMUYORDU ve
prompt'un hiçbir maddesi paragrafın çevrilmiş olmasını istemiyordu — model
işaretçiyi doğru koyup metni olduğu gibi kopyalayınca hiçbir kural çiğnenmiyordu.
Sonuç kalıcı önbelleğe yazılıyor, önbellek isabeti bir daha çeviri tetiklemediği
için kullanıcı o paragrafı SONSUZA DEK İngilizce görüyordu.

Üç katman eklendi:
* **Önleme** — `SYSTEM_INSTRUCTION`'a açık madde: hiçbir paragraf İngilizce
  kalamaz, kaynak metin KOPYALANMAZ; `But/Then/And` ve `was/were/did` örnekli.
* **Denetim** — `translate.ingilizce_kalinti(tr_paras, en_paras, glossary)`.
  Deterministik ve API'siz (`sozluk_ihlalleri` gibi bedavaya koşar). İKİ ölçüt:
  BLOK (kaynakla ortaklık oranı >= `KALINTI_ORAN`, en az `KALINTI_MIN_TOKEN` aday
  token) ve SÖZCÜK (`ISLEV_SOZCUKLERI`'nden biri hem çeviride hem kaynakta).
* **Onarım** — `translate._kalintiyi_onar`, TEK tur. YALNIZ sızan paragrafları
  yeniden gönderir (tipik vaka 60 paragrafta 1), bölümün tamamını değil.

**Eşikler ölçülerek kondu, tahminle değil.** Ortaklık oranı dağılımında 0,7 ile
1,0 arasında HİÇ paragraf yok; eşik o boşluğa oturur. `KALINTI_MIN_TOKEN` şart:
kısa replikte (`"Sunny! Sunny! Uyan!"` ~ `"Sunny! Sunny! Wake up!"`) oran DOĞRU
çeviride bile 0,5-0,67'ye çıkıyor, çünkü özel ad + ünlem paragrafın tamamı oluyor.
Kalibrasyon sonucu: 6 gerçek vaka, **0 yanlış pozitif**.

**SAYI sözcükleri AYRI bir sınıftır** (2026-09-05, kullanıcı bildirimi). `ten times`
-> `ten kat`: model ölçü sözcüğünü çevirdi, sayıyı bıraktı (shadow-slave #201,
`gemini-3.6-flash`). Sayılar `ISLEV_SOZCUKLERI`'ne GİREMEZ çünkü o listenin kuralı
"Türkçe yazımı olan sözcük girmez" ve `ten` Türkçede cilt demek. Ama sızıntı gerçek
ve ötekilerden PAHALI: yanlış kalan bir sayı cümlenin anlamını değiştirir ve okurken
göze çarpmaz. Ölçüm sınıfın güvenle ayrılabileceğini gösterdi: sayı sözcüklerinin
korpustaki 112 geçişinin TAMAMI özel ad parçasıydı (`Solitary Nine`, `Ninth Heaven`,
`Thousand Transformations`, `Hundred Flowers Pavilion`) ve hepsi BÜYÜK harfliydi;
tek gerçek sızıntı küçük harfliydi.

`SAYI_SOZCUKLERI` bu yüzden İŞLEV sözcüklerinden FARKLI bir guard taşır: sonraki
sözcük büyük harfliyse ad başlangıcıdır ve elenir. **Bu guard işlev sözcüklerine
UYGULANAMAZ** — gerçek vaka `Was Neph...` tam olarak o desendedir (sonraki sözcük
büyük harfli bir kişi adı) ve aynı guard onu sessizce elerdi. İki sınıfın guard'ları
bilerek ayrıdır; birleştirme.

Korpus temelli genel tarama da yapıldı (bir token Türkçeyse, kaynağında o token
GEÇMEYEN paragraflarda da görünür; sızıntıysa görünmez). 69 küçük harfli adayın
tamamı meşru çıktı: Türkçe alıntı sözcükler (`metal`, `platform`, `form`, `risk`),
bilerek korunan yabancı terimler (`kunai`, `tachi`, `dantian`) ve tireli özel ad
parçaları (`All-rounded Device`, `Lightning-horned Earth Dragon`). Yani `ten`
dışında kapatılacak sınıf KALMADI — ve yöntem `ten`'i yapısal olarak bulamaz,
çünkü eş sesli bir Türkçe sözcüğü vardır. Yeni bir sızıntı sınıfı aranacaksa bu
taramayı tekrarla (`n_siz == 0` ölçütü), eş sesli sınıfları elle ekle.

`ISLEV_SOZCUKLERI` bilerek DAR: Türkçe'de de var olan yazımlar ELENMİŞTİR. `not`
("not etmişti") ve `has` ("kendine has") tek başına 126 sahte vaka üretmişti; `of`
Türkçe ünlem "Of!" ile çakıştığı için yok. **Listeyi genişletirken ölçüt: sözcüğün
Türkçe bir yazımı VAR MI — varsa girmez.** Üç eleme daha var, üçü de ölçülmüş
yanlış pozitiften geliyor: sözcük kaynakta geçmiyorsa Türkçedir · çeviride BÜYÜK
harfli ve cümle başında değilse özel adın parçasıdır (`Glorious Will` -> `Will`) ·
çok kelimeli bir sözlük kaydının İÇİNDEyse sızıntı değildir (`Auro of the Nine`
-> `the`). Cümle başı / özel ad ayrımı load-bearing: onsuz `Was Neph...`
vakasındaki `Was` "özel ad" sayılıp elenirdi.

**Onarım TEK turdur ve sözlüğe YAZMAZ.** Sızıntı modelin dikkat kaymasıdır; kısa,
odaklı bir istek onu çoğunlukla düzeltir (ölçüm: 6/6). Düzeltmiyorsa döngü kurmak
yalnız maliyeti — ücretli model seçiliyken PARAYI — katlar; onarılamayan sızıntı
`chapters.ingilizce_kalinti`'ye yazılır ve okuyucuda ⚠ rozetiyle görünür. Onarımın
sözlüğe kayıt eklememesi de bilinçli: tek bir paragraftan çıkan öneri, bölümün
tamamını görerek verilmiş özgün kararla çelişebilir ve sözlük kaydı sonraki BÜTÜN
bölümlerde KURAL olarak uygulanır.

Eski bölümler için `scripts/kalinti_onar.py` (varsayılan KURU çalıştırma;
`--isaretle` yalnız bayrak yazar ve API'siz koşar, `--uygula` yeniden çevirir).
Kaynak önbellekten okunur — siteye YENİDEN İNİLMEZ. Onarım aracı çeviri yolundaki
`_kalintiyi_onar`'ı AYNEN çağırır; ikinci bir onarım kuralı yazmak iki yolun
zamanla ayrışması demekti (bu projede künye alanları tam olarak böyle ayrışmıştı).
Araç künyeyi de tazeler (`cache.set_translation(model=…, engine=…)`), yoksa rozet
paragrafı fiilen onaran halkayı gizlerdi.

**Bayrağı üreten noktalar** `glossary_leaks` ile AYNI ikilidir:
`_fetch_translate_save` ve `fetch_into_book`. Yeni bir çeviri yolu eklenirse
İKİSİNİ de güncelle — `model` alanında tam bu hata yaşandı. NULL (hiç
denetlenmedi) ile `{}` (denetlendi, temiz) AYRIDIR.

**KISALMA (ÖZETLEME): denetim + TEK TURLUK onarım** (2026-09-28, kullanıcı
bildirimi + kullanıcı kararı). Şikâyet: "bölüm 787 çevirmek yerine özet atıyor".
Model paragrafları birleştirip ayrıntıyı atıyordu ve **mevcut denetimlerin
HİÇBİRİ bunu göremiyordu** — `_split_by_markers` yalnız YAPIYI, `sozluk_ihlalleri`
yalnız KAYITLI terimleri, `ingilizce_kalinti` yalnız İngilizce kalıntıyı
denetliyor. Üçü de "metnin yarısı gitti mi" diye SORMUYOR. Uzunluk oranı bu
belgede 2026-09-02'den beri "birincil kalite ölçütü" ilan edilmişti ama ölçüm
yalnız çevrimdışı kıyas betiklerindeydi; ÜRETİM yolunda hiç hesaplanmıyordu.

**Arıza KENDİ denetimini kapatıyordu.** Model özetleyince işaretçiler tutmaz →
`aligned = False` → `translate_chapter` içindeki İKİ onarım dalı da (`if aligned:`)
tümden atlanır. Yani en bozuk bölüm, hiç denetlenmeyen bölümdü. Üstüne `source`
NULL yazılıyor ve İngilizce kaynak saklanmadığı için hasar SONRADAN ölçülemez
hâle geliyordu. Bu yüzden ölçüt **hizalamadan BAĞIMSIZ** seçildi: düz karakter
sayısı (`translate.uzunluk_orani`). Tam da hizalamanın öldüğü yerde çalışması
gereken tek denetim bu — `tests/test_kisalma_denetimi.py` bunu tel tuzağıyla tutar.

**Karakter, kelime DEĞİL**: Türkçe sondan eklemeli, aynı içeriği daha AZ kelimeyle
ama benzer karakterle yazar; kelime oranı meşru çevirilerde de düşük çıkar.

**ORAN saklanır, KARAR saklanmaz** (`chapters.uzunluk_orani REAL`, NULL = hiç
ölçülmedi). Eşik (`KISALMA_ORANI` = 0,70) okuma anında uygulanır
(`translate.kisalmis_mi`, pipeline'ın üç payload noktasında türetilir). Eşik
kalibre edilirse ESKİ satırlar da kendiliğinden doğru değerlendirilir; kaydedilmiş
bir karar o gün sessizce yanlışa dönerdi. Aynı ayrım `kullanim.py`de token/maliyet
olarak zaten var. Okuyucuya eşik KOPYALANMAZ (sunucu `kisalmis` bayrağını verir) —
model listesinde kaçınılan ayrışmanın aynısı.

**Eşik ölçülmüş bir boşluğa oturur ama KALİBRE EDİLMEDİ.** Özetleyen
`gemini-3-flash-preview` 0,436; ölçülen en kötü MEŞRU model (mistral-medium) 0,914;
üretim medyanları 0,932-0,985. 0,70 bu boşluğun ortasıdır. DÜRÜSTLÜK NOTU: sayı
model MEDYANLARINDAN türetildi, bölüm bazlı bir DAĞILIMDAN değil — tek tek bölümler
medyandan oynaktır. Eşik bilerek DÜŞÜK: yanlış pozitif bir onarım turu PARA harcar
(ücretli model), yanlış negatif yalnız fırsat kaçırır. `KALINTI_ORAN` gerçek bir
dağılım boşluğuna oturtulmuştu; bunu da önbellek dolunca aynı yöntemle kalibre et.

**Onarım PARÇA düzeyinde ve TEK TUR.** Kaynak tam orada elimizde, onarım yalnız
bozuk parçayı hedefler ve hizalama henüz denenmediği için ölçüt her hâlükârda
uygulanabilir; bölüm düzeyinde ölçmek tek bozuk parça için bölümün TAMAMINI
yeniden çevirtirdi. **İki turun DAHA UZUN olanı tutulur** — ikinci tur da kısa
gelebilir (aynı model, aynı dikkat kayması) ve onu körlemesine kabul etmek daha
çok içerik kaybettirirdi. Tur sayısı bir: `_kalintiyi_onar` ile aynı gerekçe.

**Zincir bunu KURTARAMAZ** ve bu kural genel: düşme yalnız HATADA olur
(429/503/404), başarılı ama kötü bir yanıtta olmaz. Model 200 dönüp metni yarıya
indirdiğinde hiçbir kural çiğnenmiş olmaz — **kaliteyi zincire havale etme, ölç.**

**Prompt'ta AYRI ve ÖLÇÜTLÜ madde** (`SYSTEM_INSTRUCTION`): "BU BİR ÇEVİRİDİR,
ÖZET DEĞİL". İşaretçi maddesi paragraf DÜZENİNİ şart koşuyordu ama içeriğin
KORUNMASINI istemiyordu — model her `[[n]]`'i doğru yerine koyup her paragrafı tek
cümleye indirdiğinde hiçbir kural çiğnenmiyordu. Bu, 2026-09-05 İngilizce-kalıntı
boşluğunun BİREBİR aynısı: iki kez de prompt düzeni istiyor, içeriği istemiyordu.
**Yeni bir prompt maddesi yazarken sor: bu kural düzeni mi yoksa İÇERİĞİ mi
koruyor?**

**#787 aslında ÖZETLEME DEĞİL, RETTİ** (2026-09-29, sunucu verisi + kullanıcı
kararı). Arşivdeki ilk hâller (#782 654 karakter, #787 560; kaynak ~6.000) çeviri
değil, modelin serbest metinle verdiği cevaptı: "birebir çevirmek yerine kısa bir
özetini sunabilirim … bir sonraki bölümün özetini ister misiniz?". Ne JSON ne
`[[n]]` vardı. İkisi de `vertex/gemini-3.6-flash`; aynı dönemde AI Studio yolundan
çevrilen ~700 bölümde SIFIR ret, Vertex'te 77'de 2 (aynı akşam, bir saat arayla).
Sebep Google tarafında, koddan ayırt edilemez. Açık AYRIŞTIRICIDAYDI:
`_extract_translation` "translation" alanını bulamayınca HAM metni döndürüyordu.
Artık ne JSON ne `"translation"` ne işaretçi taşıyan yanıt `gecersiz` işaretlenir
(`_parse_response`) ve `_reti_asarak_uret` onu **önce AYNI modelde** yeniden dener
(kullanıcı kararı: Vertex ATLANMAZ; ret rastgeleydi, iki vakada da ikinci deneme
tuttu), yine reddederse YALNIZ o parça zincirin sıradaki halkasına iner. Hiçbiri
çeviremezse ret KAYDEDİLMEZ, `TranslateError` verilir. Tek halkalı zincir (Claude)
başka modele geçmez. Kısalma denetimi ikinci hattır: JSON içine gömülü bir ret onu
yine tetikler. İşaretçili düz metin meşru sayılır (hizalanabilir). Prompt'u
modeli retten vazgeçirecek şekilde değiştirmek bilerek YAPILMADI. Testler
`tests/test_ret_yaniti.py`.

`SAFETY_SETTINGS` = `BLOCK_NONE`, `max_output_tokens` açıkça verilir
(sessiz kesilme → bozuk JSON → hizalama kaybı). Çıktı JSON
`{translation, detected_names}`; bozuk/yarım JSON için kurtarma ayrıştırıcısı.
Prompt'a giren bağlam: `prev_context` — önceki BÖLÜMÜN son ~160 kelimelik Türkçesi
(`cache.prev_translation`), sahne sürekliliği bölüm sınırında kopmasın diye.

**ÜSLUP NOTU KALDIRILDI** (2026-09-02, kullanıcı kararı: "boşuna token harcamasın").
Kitap başına serbest bir üslup notu (`books.style_note`) her çeviri prompt'una
giriyordu. Ölçüm kararı verdi: HİÇBİR kitapta yazılı değildi, yani satır her istekte
`(yok)` diye gidiyordu — 36 token, girişin %0,4'ü. Token kazancı ihmal edilebilir
(maliyetin %75'i ÇIKIŞTAN geliyor, bkz. aşağıdaki Claude ölçümü); asıl gerekçe ölü
özellik: okuyucudaki kutu, uç (`/api/book/{slug}/style`), `library.set_style_note` ve
prompt maddesi hep birlikte kaldırıldı. YARIM kaldırma bilinçle reddedildi — kutuyu
bırakıp prompt'tan çıkarmak, kullanıcının not yazıp hiçbir şey olmadığını fark
etmediği SESSİZ bir arıza üretirdi. `books.style_note` SÜTUNU duruyor (SQLite'ta
sütun düşürmek zahmetli, veri zaten boş) ama hiçbir kod okumuyor.

**`app/core/cache.py`** — `chapters` tablosu: çevrilmiş bölümlerin URL-anahtarlı
kalıcı önbelleği. Cache isabeti = API çağrısı yok, anahtar gerekmez.

**`app/core/library.py`** — Sunucu-taraflı **paylaşılan kütüphane** (`books` +
`aliases`): PC ve telefon aynı kitap listesini ve okuma konumunu (`current_ratio`)
görür. `merge_books`/`resolve_slug`: aynı kitabın farklı sitelerdeki slug'larını tek
**kanonik slug**'a bağlar (bölüm + glossary tek kitapta toplanır).
Birleştirme ve silme kitaba bağlı tabloları ŞEMADAN bulur (`_kitap_tablolari`): `book_slug` sütunlu yeni
tablo kendiliğinden taşınır ve silinir. Birleştirmede iki kitapta da olan ayarda HEDEF kitap kazanır
(kullanıcı kararı, 2026-12-23); birincil anahtarın göremediği çakışmalar `_CAKISANI_SIL`de. Eskiden elle
tutulan liste 21 tabloyu geride bırakıyordu (kurallar, profil, türler, yasaklar, okur kararları, defter).
Silme, kitabın işlerini durdurur ve uçuştaki çevirisini iptal eder (`jobs.kitap_silindi`); yoksa o bölüm
kaydedilince silinen kitap rafa geri geliyordu.

**`app/core/glossary.py`** — Kitap-başına terim eşlemesi (kaynak→karşılık). Özel adlar
çeviri sırasında OTOMATİK eklenir (`pipeline._sozluge_isle`), **iki sınıf iki davranış**:
**bir KİŞİYİ ADLANDIRAN ifade** (`detected_names`) → İngilizce kalır (`merge_names`,
`X -> X`) ve İngilizce kalan TEK sınıf budur; **kişi adlandırmayan HER özel ad**
(`detected_terms`: yer, lonca, eşya, beceri/büyü, kategori unvanı, ırk, adlandırılmış
canavar, sistem terimi…) → modelin çeviride kullandığı Türkçe karşılıkla sabitlenir
(`merge_terms`). **Kişi sınıfına gerçek adın yanında LAKAP da girer** (2026-08-23):
gerçek adı bilinmeyen birini ad yerine geçerek adlandıran sözcük (`Scholar`, `Shifty`,
`Hero`). Sınıf eskiden "gerçek kişi/karakter adları" idi ve unvanı açıkça çevrilecekler
arasında sayıyordu; model bu lakapları harfiyen unvan sayıp Türkçeleştirdi (Shadow Slave
6. bölüm: `Kurnaz`, `Bilgin`, `Kahraman`), karşılık sözlüğe KURAL olarak yazıldı ve
7. bölüm de ona uydu — model bunları `detected_names`'e hiç önermediği için süzgeçlerin
eleyeceği bir şey yoktu, boşluk KURALDAYDI. Ölçüt (`translate.LAKAP_KURALI`) bilerek DAR:
büyük harfli + TEK belirli kişiyi gösteren + önünde `a/an/the` OLMAYAN sözcük lakaptır;
belirteç alan ya da sınıf anlatan (`an Aspirant`, `the Awakened`) çevrilir — gevşek bir
kural sistem terimlerini İngilizce'ye kaçırırdı, bu daha büyük bir zarar. **Ölçüt üç
talimatta da AYNI sabitten gelir** (çeviri, okurken terim önerisi, bakım aracının
sınıflandırması); ayrışırlarsa aynı kitapta iki politika oluşur. Kutu eskiden yalnız lonca+yer
idi; eşya/beceri adları hiçbir sınıfa girmediği için sessizce kaydedilmiyordu (gerçek
bulgu: Shadow Slave 30. bölüm, `Puppeteer's Shroud`) — 2026-08-17'de tek genel kutuya
çevrildi, **sınıf listesini yeniden daraltma**. Lonca eskiden İngilizce korunuyordu,
2026-08-16'da kullanıcı kararıyla Türkçe'ye alındı — geri döndürmeden önce sor.
`_parse_response` eski `detected_guilds`/`detected_places` alanlarını da okur (model
arada eski şemayı üretiyor; düşürmek terimi kaybettirirdi). **`detected_names` kutusu
SÜZGEÇTEN geçer** (`translate.ayikla_karakter_adlari`, 2026-08-18): model karakter
olmayan adları bu kutuya sızdırıyordu ve oraya düşen her ad sözlüğe İngilizce çakılıp
(prompt'ta KURAL) bir daha Türkçeleşmiyordu — ölçüm: bir kitapta 201 kaydın 173'ü
`X -> X`, içlerinde `Blackwater Guild`, `Star-Moon Kingdom`. Üç eleme: ad
`detected_terms`'te de varsa Türkçe kazanır · Türkçe harf içeren ad İngilizce sayılmaz ·
ad ÇEVİRİ metninde aynen geçmiyorsa (model onu Türkçeleştirmiş) kaydedilmez. Süzgeç
`_finalize_cached`'de de koşar (eski cache satırları her açılışta yeniden kirletiyordu).
Sözlüğe yazma SIRASI da load-bearing: `_sozluge_isle` önce `merge_terms`, sonra
`merge_names` — INSERT OR IGNORE'da ilk yazan kazanır. Kitaplara ÇAKILMIŞ eski kayıtlar
ileriye dönük süzgeçle temizlenmez; `scripts/sozluk_gozden_gecir.py` onları
`translate.classify_terms` ile toplu gözden geçirir (varsayılan KURU çalıştırma,
`--uygula` ile yazar). Amaç tutarlılık: bu adlar
sözlükte olmadıkça model her bölümde yeniden karar veriyor ve aynı şehir bölümden bölüme
başka çıkabiliyordu. İkisi de `INSERT OR IGNORE` — kullanıcının elle yazdığı karşılık ASLA
ezilmez, otomatik algılama yalnız boşluğu doldurur. Terim **okurken de eklenebilir**: okuyucuda
metin seçilince kayan "+ SÖZLÜĞE EKLE" düğmesi çıkar (Android'in kendi seçim menüsüne eylem
eklenemez — o tarayıcının menüsü, sayfaya kapalı), modal açılır ve karşılığı
`POST /api/book/{slug}/glossary/suggest` → `translate.suggest_term` ÖNERİR: aynı kural
(karakter → İngilizce kalır, başka her özel ad → Türkçe). Öneri onaya sunulur, doğrudan
yazılmaz; sözlük prompt'ta KURALdır, yanlış karşılık kitap boyunca birebir uygulanırdı.
Sözlük YALNIZ yeni çevrilen bölümde etkilidir.

**GERÇEK AD TÜRKÇE, KİŞİNİN KENDİ ADI İNGİLİZCE** (2026-10-15, kullanıcı kararı).
Yukarıdaki kişi adı istisnası Büyü'nün verdiği anlamlı `True Name`i kapsamaz:
`Lost from Light -> Işıktan Mahrum`, `Changing Star -> Değişen Yıldız`,
`Nightingale -> Bülbül`, `Sky Tide -> Gök Gelgiti`. Sunny, Sunless, Nephis ve Kai
gibi kişinin kendi adları İngilizce kalır. Ortak `translate.GERCEK_AD_KURALI`
çeviri, terim önerisi, sözlük sınıflama ve otomatik doğrulama istemine girer.
Gerçek Ad `detected_names` değil, Türkçe karşılığıyla `detected_terms` olur.
Shadow Slave'de sözlük türü `Gerçek adı`, kategori politikası `turkce`dir;
`ad_tutarsizliklari` açık Türkçe politikası olan kaydı karma ad uyarısından çıkarır.
Bu muafiyet kişinin kendi adını veya başka türdeki lakabı denetimden çıkarmaz;
kategori politikasına aykırı karşılık ayrıca `politika_ihlali` ile denetlenir.
Sözlük değişikliği eski bölüm çevirilerini kendiliğinden değiştirmez.

**KOŞULLU SÖZLÜK KARŞILIĞI** (2026-09-06, kullanıcı isteği + ölçüm). Sözlük düz bir
`kaynak -> karşılık` eşlemesiydi ve aynı İngilizce sözcüğün BAĞLAMA göre iki farklı
Türkçe karşılığı olduğu durumu İFADE EDEMİYORDU. Ölçülen vaka: Shadow Slave'de
`Great` bir Kabus Yaratığı RÜTBESİ ("Dormant, Awakened, Fallen, Corrupted, Great,
Cursed, Unholy") ve `Ulu` olmalı; insan tarafındaki eşdeğer rütbe `Supreme` ise
`Yüce`. İkisi de "Yüce"ye eşlenmişti, ayrım kaybolmuştu.

**Düz bir `Great -> Ulu` kaydı çözüm DEĞİLDİ ve ölçüm bunu gösterdi.** Önbellekteki
32 geçişin ~17'si rütbe, **~12'si gündelik İngilizce** (`Great!`, `Great job`,
`Great people`). Sözlük karşılığı prompt'ta KURAL olduğu için düz kayıt o on ikisini
de "Ulu!" yapardı — bir sorunu çözerken on ikisini açardı. Çok kelimeli kayıtlar
(`Great Devil` gibi) da yetmiyordu: rütbe dizisinde `Great` YALIN geçiyor.

Çözüm `glossary.kosul` sütunu: karşılığın hangi bağlamda geçerli olduğunu anlatan
serbest metin. Prompt'a `Great -> Ulu  [KOŞUL: ...]` diye çıkar ve
`SYSTEM_INSTRUCTION` modele koşul sağlanmıyorsa karşılığı ZORLAMAMASINI söyler.
Doğrulandı (aynı istekte beş cümle): `Great!` -> Harika · `Great rank` -> Ulu ·
`Great job` -> Harika · `Great Devil` -> Ulu Şeytan · `Supreme rank` -> Yüce.

Üç kural load-bearing:

* **Koşul karşılığın YERİNE GEÇMEZ**, yanına iliştirilir ve YALNIZ prompt'a çıkar.
  `sozluk_ihlalleri`, `_terim_metinde` ve terim eşleştirme karşılığı olduğu gibi
  görmeye devam eder — koşulu karşılığın içine gömmek bu üçünü birden bozardı.
  AMA koşullu KAYIT uyum denetiminin DIŞINDADIR (2026-09-11): karşılık yalnız o
  bağlamda geçerli olduğu için "uyulmadı" ölçülemez. Ölçüt tek yerde durur
  (`translate._denetlenebilir_terimler`) ve hem bayrağı hem otomatik onarımın
  hedefini o belirler; ayrışırlarsa onarım denetimin görmediği sahte bir ihlali
  "düzeltmeye" kalkar ve doğru bırakılmış özel adı bozar.
* **`set_term` koşulu KORUR, `set_kosul` yazar/temizler.** İkisinin "verilmedi"
  anlamı zıttır: okuyucunun çevrimdışı kuyruğu yalnız `{source, target}` gönderir
  ve `set_term`'ün koşulu silmesi, kullanıcının sıradan bir karşılık düzeltmesinin
  kuralı sessizce yok etmesi demekti. `INSERT OR REPLACE` satırı silip yeniden
  yazdığı için koşul `created_at`/`first_chapter` gibi TAŞINIR.
* **Koşul yalnız SÜZGEÇTEN geçen terimler için yazılır.** Metinde geçmeyen bir
  terimin koşulu her istekte boşa token yakardı.

Koşul okuyucunun sözlük ekranında satırın altında GÖRÜNÜR (`.gloss-kosul`) — kural
prompt'a çıkıyor, ekranda saklanırsa terim beklenmedik çevrildiğinde sebebi hiçbir
yerde okunamaz. Düzenleme uçtan yapılır (`POST /api/book/{slug}/glossary`, `kosul`
alanı); `None` = alan gönderilmedi (KORU), `""` = temizle.

**Koşulları okuyan yol SÖZLÜĞÜ okuyan yolla aynı olmalı.** `pipeline`'da
`get_glossary` çağrılan her yerde `get_kosullar` da çağrılır ve `translate_chapter`'ı
çağıran her nokta `kosullar=` geçirir; `tests/test_sozluk_kosul.py` ikisini de
statik tel tuzağıyla tutar. Bu projede `model` künyesi tam olarak böyle ayrışmıştı.


**`app/core/jobs.py`** — Arka plan toplu çeviri (sekme kapansa da sürer). İlerleme her bölümde SQLite'a
yazılır; sunucu yeniden başlarsa süren iş kaldığı bölümden sürer (`resume_running`), yalnız o an çevrilen
bölüm baştan alınır.
**GEÇİCİ çeviri hatası işi ÖLDÜRMEZ** (2026-09-10): `TranslateError` alınınca aynı
bölüm `BULK_GECICI_DENEME` (3) kez, aralarında `BULK_GECICI_BEKLEME` (30 sn, sonra
90 sn) beklenerek yeniden denenir. Eskiden tek bir hata `state="error"` yazıp işi
bırakıyordu — 15 bölümlük iş ikinci bölümde ölüyor, kullanıcı kalan 13'ünü hiç almıyor
ve rafta yalnız "! HATA" rozeti kalıyordu. **ÇEKİM hatası bilerek AYRI tutulur**:
`fetch` kendi üstel geri-çekilmesini zaten yapıyor, buradan ikinci bir tekrar katmanı
Cloudflare'e üst üste inmek olurdu. Bekleme `_bekle()` ile PARÇALIDIR (1 sn'lik
adımlar, her adımda durdurma sorgulanır) — tek uzun uyku olsaydı "DURDUR" düğmesi
dakikalarca cevapsız kalırdı.
**Abonelik limiti işi `paused` yapar** (2026-12-23, `translate.LimitDoldu`): limit saatler sonra açılır,
beklemek ve yeniden denemek boşunadır. İş hemen durur, ilerlemesi kalır; kitap sayfasındaki kart sebebi ve
"Kalanı sürdür"ü gösterir (`jobs.resume`). Hata veren iş de aynı karttan sürer. Kendiliğinden sürmez.
**Okur da duraklatabilir** (2026-12-23, ilerleme penceresinde "Duraklat", `jobs.pause`): süren bölüm bitince iş
`paused` olur, aynı karttan sürer. O bölüm bitene dek durum `running` kalır; hemen `paused` yazılsaydı çabuk
sürdürülen işte iki işçi yarışırdı. Rafta "BEKLİYOR" yazar, limitteki işte "LİMİT". `Durdur` hâlâ kalıcı bitirir.
Pencere kapalıyken işi `kitap.js` `kartiBekle` izler.
Davranış sözleşmesi: `docs/superpowers/specs/2026-12-23-limit-bekleme-ve-model-listesi-design.md`.

**Raf rozetini seçen kural İKİ AŞAMALIDIR** (`get_book_job`, 2026-09-10): önce her TİP
kendi EN SON kaydıyla temsil edilir, sonra tipler arasında dikkat önceliği uygulanır
(çalışan iş > hata > gerisi). İkinci aşama tek başınayken aynı tip içinde TARİH yok
sayılıyordu: bulk 09-09'da hataya düştü, kullanıcı 09-10'da yeniden çalıştırıp 10/10
bitirdi, ama raf hâlâ "! HATA" gösteriyordu. Rozet "ilgilenmen gereken bir şey var"
demektir; sorun çözülmüşken orada durması yanlış bilgidir. İlk aşama E-5'i BOZMAZ —
gece check-updates işinin done kaydı yarım bulk hatasının rozetini yine sökmez, çünkü
iki tip ayrı temsil edilir (`tests/test_jobs_types.py` ikisini de tutar).

**`app/core/db.py`** — Paylaşılan SQLite yardımcıları: `db_path()` (`NOVEL_DB_PATH` ile
override), `connect()` (WAL + `busy_timeout`), `ensure_column()` (idempotent migration).

**`app/core/epub_export.py`** — EbookLib ile cache'teki çevrilmiş bölümlerden ePub üretir.

**`app/core/import_book.py`** — EPUB/PDF dosyalarından **GÖRSEL** kitap içe aktarır (web-
romanı gibi düz metin DEĞİL; sayfa/bölümün kendisi çevrilir, resim+düzen korunur). PDF:
her SAYFA = 1 bölüm, kaynak PDF `media`'ya saklanır (`pdf://slug/N`). EPUB: her doküman =
1 bölüm, gömülü resimler `media`'ya çıkarılır + `<img src>` `/media`'ya yeniden yazılır,
gövde HTML'i raw_source'ta (`epub://slug/N`). İkisi de `content_type="html"` sahneli satır;
İÇE AKTARIM ÇEVİRMEZ, yalnız sahneler. Uçlar `POST /api/import/epub` · `/pdf` (ham gövde,
50MB, parse threadpool).

**`app/core/import_translate.py`** — içe aktarılan sayfayı OKUDUKÇA (on-demand) çevir+üret:
PDF → sayfa metin bloklarını bbox'la çıkar, hizalı Türkçe çeviri, orijinali redaction ile
sil + Türkçe'yi aynı yere DİKEY AKIŞLA yaz (üst üste binmesin; Türkçe TTF, font küçülür),
sayfayı PNG render → `<img>` HTML. EPUB → HTML'i temizle (script/on*/href elenir), blok
metinleri yerinde çevir, resim/yapı korunur. MANGA → sayfa görselini **Gemini-vision**'a
gönder (balon metni + bbox + Türkçe), PIL ile orijinali kapat + Türkçe'yi kutuya yaz.
`pipeline._render_import_page` üçünü de çağırır (pdf://·epub://·manga://); sonuç HTML cache'lenir.

**`app/core/media.py`** — içe aktarılan kitapların medyası (`cache/media/<slug>/`: kaynak
PDF, render'lı sayfa PNG'leri, EPUB resimleri). `GET /media/<yol>` ile YALNIZ çevrimiçi
servis (SW DATA_CACHE'ine girmez); path-traversal korumalı.

**`app/web/`** — Çerçevesiz (vanilla JS) PWA, **build adımı yok**: `index.html`,
`style.css`, `sw.js` ve **ES modülleri** (2026-09-16'da tek 170 KB'lık `app.js`
bölündü). `app.js` yalnız giriş noktasıdır: modülleri içe aktarır ve sırayla
`kur()` çağırır — olay kayıtları modül YÜKLENİRKEN değil `kur()`da kurulur
(döngüsel içe aktarmada yarım değerlendirilmiş modüle erken dokunulmasın).
`js/`: `temel` · `durum` (modüller arası PAYLAŞILAN değişken durum tek nesnede —
içe aktarılan bağlamaya atama yapılamaz) · `konum` · `ayarlar` · `gezinme` ·
`kutuphane` · `kitap` · `cevrimdisi` · `okuyucu` · `sozluk` (kuyruk bağdaştırıcısı +
sözlük ekranı) · `sozluk-kuyruk` (SAF, Node testli) · `sozluk-secim` (okurken seçim) ·
`sozluk-inceleme` · `terim-paneli` · `terim-yardimci` (SAF) · `bildirim` · `diyalog`
(ortak `<dialog>`) · `api-durum` (API durum paneli + künye "neden bu model?") ·
`api-durum-yardimci` (SAF) · `alt-cubuk` (SAF, okuyucu alt çubuğunun hap/çubuk durumu) · `oto-kaydir` + `oto-kaydir-yardimci` (SAF): otomatik kaydırma (2026-11-01, kullanıcı isteği). Yalnız alt çubuktaki "Kaydır" ile başlar, kumanda çubuğun yerini alır; 12 hız seviyesi (6-90 px/sn, `settings.kaydirmaSeviyesi`), parmak ekrandayken durur, açık diyalogda bekler, okuyucudan çıkınca kapanır, akarken Wake Lock ile ekran açık tutulur. Görünüm: Okuma Salonu tasarımı (`docs/superpowers/specs/2026-10-13-okuma-salonu-design.md`); yazı tipleri `fonts/` altında yerel (Libre Caslon Display/Text, Alegreya Sans + SC, Literata). **Yeni modül = `sw.js` SHELL listesine ekle** (`tests/test_modul_kabugu.py`
tutar): listede olmayan modül çevrimdışı açılışta indirilemez ve uygulama HİÇ başlamaz.
**`scripts/start_chrome_cdp.py`** — gerçek Chrome'u `:9222` debug
portu + ayrı profil (`cache/.chrome-cdp`) ile açar. **`faz0/`** — eski kavram-kanıtı
(bağımsız; `app/` bunun yerini aldı, dokunma).

## Tek veritabanı

Her şey **tek SQLite dosyasında**: `cache/chapters.db` (WAL modu). Mantıksal depolar:
`chapters` (cache) + `ceviri_arsivi`, `books`+`aliases` (kütüphane), `glossary` +
`sozluk_gecmis` / `sozluk_surumu` / `sozluk_red` / `sozluk_yazim` / `sozluk_anlam`,
`settings` (sunucu-taraflı genel ayarlar — bugün yalnız çeviri modeli seçimi) ve
`kullanim` (ücretli model token sayacı). **Merkezi şema/migration
dosyası yoktur** — her modülün `_connect()`'i kendi tablosunu `CREATE TABLE IF NOT EXISTS`
ile tembel oluşturur. Bağlantı yalnız `db.connect()`ten alınır (WAL + 10 sn kilit bekleme; 2026-12-24'ten beri
sözlük ve kütüphane de; salt okunur açan `kitap_profili` hariç). **Yeni sütun eklerken `db.ensure_column()` kullan** (idempotent;
SQLite'ta `ADD COLUMN IF NOT EXISTS` yok). `NOVEL_DB_PATH` env'i yolu değiştirir;
`tests/conftest.py` her testi geçici DB'ye yönlendiren autouse fixture ile izole eder.

## Kritik kararlar & tuzaklar

- **PWA service worker sürümü**: kabuk varlıkları (`app.js`/`js/*.js`/`index.html`/`style.css`)
  değişince `app/web/sw.js` içindeki `SHELL_CACHE = "novellink-shell-vNN"` **artırılmalı**,
  yoksa telefonlar bayat kabuğu servis eder. `DATA_CACHE` **sabit** isimlidir (bölüm
  `/api` yanıtlarını tutar; sürümle silinmez). Bu tekrarlayan, elle yapılan bir adımdır.
- **ÇEVRİMDIŞI KAYIT GÜVENLİ BAĞLAM İSTER — düz IP adresinde ÇALIŞMAZ** (2026-09-10,
  ölçüldü). Service Worker ve Cache API yalnız `https://` ya da `http://localhost`
  üzerinde vardır. Telefon `http://100.x.x.x:8000` (Tailscale IP) ya da
  `http://10.x.x.x:8000` (LAN) ile bağlandığında `window.isSecureContext` **false**,
  `caches` API **yok**, SW **hiç kaydolmaz**. Ölçüm (aynı sunucu, üç adres):

  | adres | secureContext | caches | SW |
  |---|---|---|---|
  | `http://localhost:8000` | True | var | AKTİF |
  | `http://100.103.112.103:8000` | False | YOK | YOK |
  | `https://<makine>.<tailnet>.ts.net` | True | var | AKTİF |

  Arıza AYLARCA "toplu çeviri çevrimdışı kaydetmiyor" kılığında göründü, çünkü
  `otoIndirmeTur` `caches` bulamayınca SESSİZCE çıkıyordu — çalışmayan bir özellik
  çalışıyor gibi duruyordu. Artık güvensiz adreste KALICI bir uyarı basılır (4 sn'lik
  temizleyici bilerek çalıştırılmaz). Çözüm Tailscale Serve'dir
  (`tailscale serve --bg 8000`) ve `start.bat` HTTPS adresini MagicDNS'ten
  (`tailscale status --json` → `Self.DNSName`) bulup ÖNERİLEN olarak basar; düz IP
  satırlarının yanında "CEVRIMDISI KAYIT YAPMAZ" yazar. **Batch tuzağı:** `for /f`
  backtick'i içinde çift tırnaklı PowerShell komutuna `^|` geçirilemez — pipe
  `tailscale`e argüman olarak gider (`unexpected non-flag arguments`). Pipe yerine
  `ConvertFrom-Json ($t -join '')` kullanılır.
- **Toplu çeviri telefona KENDİLİĞİNDEN inmez; taramayı tetikleyen kütüphanedir.**
  SW yalnız telefondan GEÇEN `GET /api/chapter` yanıtlarını `DATA_CACHE`'e yazar; toplu
  çeviri ise SUNUCUDA koşuyor ve telefona tek bayt inmiyor. Isıtma taraması
  (`app.js:otoIndirmeTur`) boşluğu kapatır ve **`renderLibrary`'den** çağrılır — yani
  uygulamayı açmak yeter. Eskiden tek tetikleyici `openBook` idi (o kitabın bölüm
  listesini açmak) ve `pollBulk`'ün bitiş dalı da yalnız hâlâ o sayfadaysan
  `openBook` çağırıyordu; üç boşluk açık kalıyordu — iş sen başka yerdeyken biterse,
  uygulamayı kapatırsan, ya da ertesi gün açarsan hiçbir şey inmiyordu (gerçek
  şikâyet 2026-09-03). Tarama tek-uçuşludur, zaten önbellekte olanı atlar (tekrarlanan
  turlar genelde sıfır istek), elle indirme açıkken ya da çevrimdışıyken durur.
  Bayat kopya (sunucuda yeniden çevrilmiş) `kopyayiYenile` ile yenilenir: yenisi TAM inmeden eskisi
  silinmez (2026-12-23; önce silinince bağlantı kopması bölümü telefondan kaybettiriyordu).
- **`translated` bayrağı PARA güvenliğidir** (`cache.list_chapters`). `chapters`
  tablosu SAHNELENMİŞ satır da tutar (içe aktarılan PDF/EPUB/manga sayfaları,
  `translation` NULL, okundukça çevrilir) ve bir bölümü GET'lemek çevirisi yoksa
  ÇEVİRİ TETİKLER — ücretli model seçiliyken PARA harcar. Her iki toplu indirme yolu
  da (elle "çevrimdışı indir" ve otomatik tarama) yalnız `translated` olanları ister:
  ikisi de "indir" diyor, "çevir" demiyor. Bayrak olmadan otomatik tarama, içe
  aktarılan bir kitabı sessizce baştan sona çevirtirdi. **Listeye yeni bir toplu
  indirme yolu eklerken bu süzgeci de ekle.**
- **mimetypes düzeltmesi** (`server.py` başı): Windows kayıt defteri `.webmanifest`/`.svg`
  için yanlış Content-Type verir → Chrome PWA ikonu/manifesti reddeder; elle kayıt şart.
- **Tipli hata → `error_class`**: `server.py` hata yanıtlarında `error_class` döndürür
  (`CloudflareChallenge`/`OriginError`/`FetchError`/`TranslateError`); frontend kırılgan
  string-eşleştirmesi yerine sınıfa göre dallanır.
- **Seslendirme (TTS) bilinçle KALDIRILDI**: çevrimdışı indirmeyi bölüm başına dakikalara
  çıkarıyordu (her bölüm için ses üretimi). Geri eklenecekse indirme akışından TAMAMEN ayrı
  tutulmalı — "çevrimdışı indir" hiçbir koşulda ses üretimini beklememeli.
- **Bölüm künyesi cache'te saklanır** (`chapters.engine`, `chapters.model`,
  `chapters.added_terms`): hangi motor + zincirin hangi HALKASI çevirdi ve o çeviride
  sözlüğe ne eklendi. Okuyucuda bölüm sonundaki açılır rozet bunu gösterir.
  `engine` artık FİİLEN çeviren sağlayıcıdır (`translate.motor_adi`, tek tanım):
  `gemini` · `mistral` · parçalar farklı sağlayıcıya düştüyse `mistral + gemini`.
  2026-08-30'a kadar sabit `"gemini"` yazıyordu ("tek motor kaldığından sabit") ve
  Mistral zincirin ilk halkası olunca bu doğrudan YANLIŞ bilgiye dönüştü: Mistral'in
  çevirdiği bölüm rozette "GEMINI ile çevrildi" diyordu. Motoru üreten ÜÇ nokta var
  (`translate_chapter`, `_render_import_page`, `manga_engine._save_engine_page`);
  üçü de aynı yardımcıyı çağırmalı, yoksa aynı bilgi için üç ayrı kural oluşur.
  DB'de ikinci-motor denemesinden kalma `claude` satırları da var; okuyucu rozeti
  sağlayıcı adını olduğu gibi büyüttüğü için onlar da doğru etiketlenmeye devam eder
  (yeni motor eklenince rozette ayrı bir dal açmak gerekmez).
  `model` (2026-08-17) fiilen çeviren model adıdır — `_generate_with_fallback` artık
  `(response, model)` döndürüp bunu yukarı taşır; parçalar farklı halkalara düştüyse
  `" + "` ile birleşir. Eklenme sebebi somut: bir deyim hatası tartışılırken "bunu hangi
  model çevirdi" sorusu tahminle cevaplanmak zorunda kaldı. Eski satırlarda NULL.
  DB'de saklanmasının sebebi önbellek isabeti: bölüm ikinci açılışta
  `merge_*` boş döner (her şey zaten kayıtlı), künye DB'den okunmazsa kaybolurdu.
  Künye alanları `save_chapter`'da **`COALESCE(excluded.x, x)`** ile yazılır — künye
  TAŞIMAYAN bir payload (ör. çevrilecek metni olmayan görsel sayfa) aynı satırı
  güncelleyince mevcut künye NULL'a düşmesin (E-16 sınıfı hata, farklı sütunlar).
  **Künyeyi üreten DÖRT nokta var** — `_fetch_translate_save` (okuma/prefetch/toplu),
  `fetch_into_book` ("web'den devam": kitaba URL ile bölüm ekleme), `_render_import_page`
  (PDF/EPUB/manga sayfası) ve `manga_engine._save_engine_page` (yerel motor batch'i
  cache'e KENDİ yazar). Künyeye yeni alan eklerken DÖRDÜNE de ekle: `model` bir süre
  yalnız ilkindeydi, URL ile eklenen bölüm "GEMINI ile çevrildi" deyip hangi halkanın
  çevirdiğini söylemiyordu, görsel bölümde ise rozet hiç çizilmiyordu. Görsel yolda
  künye taşımak için üç çeviri fonksiyonu `(html, model)` döndürür
  (`translate_pdf_page` · `translate_epub_html` · `translate_manga_page`) — modeli
  atan tek satır rozeti sessizce söndürür. Sayfada çevrilecek metin YOKSA model None
  ve künye hiç yazılmaz: "çevrildi" demek yanlış olurdu.
- **Künye rozeti `renderParagraphs`/`renderHtmlContent` SONUNDA çizilir**, `buildChapterEntry`
  içinde değil: iki render fonksiyonu da article'ı `.chapter-sep` dışında temizleyip yeniden
  kuruyor ve bölüm içi arama `renderParagraphs`'ı tekrar çağırıyor — yukarıda eklenseydi ilk
  aramada sessizce kaybolurdu.
- **Tek çeviri motoru var: Gemini.** İkinci motor (Claude CLI köprüsü) 2026-08-16'da
  DENENDİ ve KALDIRILDI — geri eklemeden önce ölçümü oku. Aynı 4200 kelimelik metin:
  Claude sonnet 82,1 sn · Claude haiku 75,5 sn · gemini-3.6-flash 32,5 sn ·
  gemini-3.5-flash-lite 18,5 sn. Yani Claude flash'ın ~2,5 katı yavaştı ve MODEL
  DEĞİŞTİRMEK KURTARMIYORDU (haiku ile sonnet pratikte aynı). Üstüne parça başına ~3 sn
  süreç doğumu ve `Semaphore(1)` — tüm Claude çağrıları tek sıradan geçtiği için
  prefetch okuyucunun canlı isteğini bekletiyordu (Gemini yolunda böyle bir kapı yok).
  Kalite farkı bu gecikmeyi karşılamadı.
- **Okunan bölümü çeviren şey prefetch'tir, okuma isteği değil**: bölüm açılınca
  `app.js:prefetchNext` → `POST /api/prefetch` → `get_or_translate(background=True)`
  bir SONRAKİ bölümü ısıtır. Kaydırıp oraya geçtiğinde artık önbellek isabetidir.
  Motor/politika değiştirirken bunu unutma: "okuma yoluna" uygulanan bir kural pratikte
  yalnız SOĞUK açılışa uygular, akışın gövdesi prefetch'ten gelir (Claude denemesinin
  ilk günü tam olarak buna takıldı — künyede beklenen motor bir türlü görünmedi).
  Telefon bölüm hazır olana dek ~10 dakika yoklar (2026-12-23; 60 sn'de bırakınca uzun süren çeviri telefona
  inmiyordu). Düşen ısıtma hemen yeniden başlamaz (`pipeline.isitma_beklet`): limitte ve iptalde 10 dk, öteki
  hatada 2 dk. Silinen kitabın bölümü, kitap yeniden eklenmedikçe ısıtılmaz (`SILINEN_ADRESLER`).
- **`MAX_WORDS_PER_CHUNK` çalışma zamanında monkeypatch'lenemez**: `_split_paragraphs`'ın
  varsayılan argümanı modül yüklenirken bağlanır. Testte parça sayısını değiştirmek için
  `_split_paragraphs`'ı sahtele.
- **Sözlük prompt'ta İKİ kez geçer; sıra load-bearing**: liste başta, kısa bir "SON
  HATIRLATMA" çevrilecek METNİN ARDINDAN. Ölçülen sorun: 1500 kelimelik bölümde model
  baştaki sözlüğü unutup korunması gereken 26 adın 23'ünü Türkçeleştiriyordu (uydurma
  "Işıkölge" böyle çıktı); hatırlatma sona eklenince ihlal 4 turda da 0'a indi. Prompt'u
  yeniden düzenlerken hatırlatmayı metnin ÖNÜNE çekme — etki yakınlıktan geliyor.
- **Sözlük karşılığı prompt'ta KURALDIR, öneri değil**: model onu birebir uygular. Garip
  bir Türkçe çıktı gördüğünde ÖNCE `glossary` tablosuna bak — otomatik eklenen kayıtlar
  daima `X -> X` (İngilizce korunur, `merge_names`), farklı bir karşılık gören her satır
  ELLE eklenmiştir. Gerçek bulgu: "Lightshadow City"nin "ışık gölge şehri" çıkmasının
  sebebi model değil, `lightshadow city -> ışık gölge şehri` kaydıydı.
- **Deyimler prompt'ta AYRI ve ÖRNEKLİ madde ister**: "akıcı, birebir değil" genel
  maddesi kalıpları tutmuyor. Gerçek bulgu (bölüm 1862): `turn the tables on them` →
  "masaları onlara karşı çevirecekti". Kural artık örnekli ve modele bir ÖLÇÜT veriyor
  ("bağlamı bilmeyen biri 'bu ne demek şimdi' diyorsa birebir çevirmişsindir").
  Örnekleri silme — etki genel ifadeden değil, somut yanlış/doğru çiftlerinden geliyor.
- **Terim eşleştirme YAZIM VARYANTINA toleranslı olmalı** (`translate._term_regex`,
  `glossary.fold_term`): aynı özel ad metinde `Ore Empire` · `OreEmpire` · `Ore-Empire`
  diye ve — ölçülen gerçek vaka — bir bölümde düz `'`, ötekinde kıvrık `’` kesme
  işaretiyle geçiyor. Desen kelime PARÇALARINDAN kurulur, aralarına esnek ayırıcı
  (`[\s\-_'’]*`) girer; tek parçalı kayıt CamelCase'den bölünür (`OreEmpire` → `Ore`
  + `Empire`), ama bölme kayıpsız değilse ad bozulmasın diye bölünmez. Süzmenin ucuz
  ön elemesi de `fold_term` üzerinden yapılır — düz `term.lower() in text.lower()`
  kontrolü terimi regex'e VARMADAN eliyordu, yani sözlükte kayıtlı ad prompt'a hiç
  girmiyordu. `merge_terms` "zaten kayıtlı mı" kararını da `fold_term` ile verir
  (varyant ikinci satır açmaz, karşılıklar ayrışmaz). **Ayırıcı listesini daraltma.**
- **ÇOĞUL kaydedilmiş terim tekili de yakalamalı** (`_term_regex(term, cogul_esnek)`):
  kuyruk eki (`(?:'s|es|s)?`) çoğulu EKLİYOR ama ÇIKARMIYORDU, yani çoğul anahtar
  tekili ASLA yakalayamıyordu ve kayıt sözlükte durduğu hâlde prompt'a hiç girmiyordu.
  Ölçülen vaka (2026-08-23): `tyrants -> Tiranlar` kayıtlıyken metinde `tyrant` 22 kez
  tekil / 2 kez çoğul geçiyordu; `the Tyrant` prompt'a girmediği için model serbestçe
  "hükümdar" çevirdi. Düzeltme anahtarın SON `s`'ini isteğe bağlı yapar; gerçek
  sözlükte kapsanan geçiş **14 → 59**. Esneklik **yalnız TÜRKÇE KARŞILIKLI kayıtlarda**
  açılır (`_terim_metinde`): risk sınıfı İngilizce korunan KİŞİ adlarıdır (`Nephis`
  → `Nephi`) ve orada yanlış eşleşme sıradan bir sözcüğü İngilizce bıraktırır — pahalı
  yön. `MIN_COGUL_KOK` kısa kökleri korur, `es` çoğulları bilerek kapsam dışı (fazla
  soymak gerçek kökü bozar, eksik soymak yalnız fırsat kaçırır). Ölçüm: `s` ile biten
  53 kaydın 17'sinin kökü metinde geçiyor ve 17'si de meşru tekil/çoğul çifti.
  **Sözlüğe terim TEKİL yazılmalı** — karşılık da tekil olmalı, yoksa tekil cümlede
  modele çoğul karşılık dayatılır.
  **Tekili AYRICA kayıtlıysa çoğul esnekliği KAPALI** (2026-09-23,
  `_tekili_kayitli_cogullar`): tekil geçişin sahibi tekil kayıttır. Esneklik tekili
  kayıtsız çoğul içindi; tekil de kayıtlıyken çoğul kayıt tekili yakalayınca
  tekilin KOŞULUNU eziyordu. Ölçülen vaka: koşullu `Saint -> Aziz` yanında koşulsuz,
  otomatik `Saints -> Azizler` — gölgenin adı geçen bölümlerde prompt'a koşulsuz
  çoğul satırı giriyor, adı DOĞRU koruyan çeviri de sahte `Saints` ihlali alıp
  gereksiz bir onarım isteği tetikliyordu (saklı bayrakların 44'ünün 44'ü sahte).
  Koşulsuz çiftte aynı sızıntı iki kez sayılıyordu (`Nightmare` + `Nightmares`).
  Etki alanı shadow-slave'de 85 çift. `_terim_metinde`'yi çağıran HER yer kümeyi
  geçirir; `tests/test_glossary_terms.py` statik tel tuzağıyla tutar.
  **Ucuz ön eleme sonucu DEĞİŞTİRMEZ** (2026-09-23, `_on_eleme_anahtari`): prompt
  süzgeci ve "bu bölümde geçenler" listesi regex'ten önce `fold_term` ile ön eleme
  yapar. O eleme TAM anahtarı ("tyrants") arıyordu, desen ise tekili ("Tyrant") —
  yani yukarıdaki **14 → 59** kazancı yalnız DENETİMDE gerçekleşti, esneklik
  girdiğinden (09-10) beri prompt'a hiç ulaşmadı. Ölçüm (sunucu kopyası): 838
  bölümün 115'inde 124 kayıt prompt'a girmesi gerekirken girmedi (`Warriors` 39,
  `Trials` 24, `Dolls` 20, `Return Scrolls` <- "Return Scroll"). Anahtar artık
  desenle AYNI parçalardan türer; bir özellik testi iki kümenin eşitliğini tutar.
  Çoğul karşılığın tekil cümleye çoğul dayatma riski ölçüldü: kayıt zaten
  prompt'tayken yalnız-tekil 42 paragrafın 41'i tekil çevrilmiş, kalan biri de
  çoğul özneli ("their trial, Aspirants" -> "Sınavlarını") ve doğru.
- **Hiyerarşi basamakları küçük harfli de olsa terimdir** (`SYSTEM_INSTRUCTION`,
  HİYERARŞİ İSTİSNASI): `detected_terms` ÖLÇÜTÜ "metinde BÜYÜK HARFLE başlayarak
  adlandıran" diyordu; canavar rütbeleri kaynakta çoğunlukla küçük harfli geçiyor
  (Shadow Slave 4. bölüm: `monsters` 13 küçük / 1 büyük) ve model onları harfiyen
  cins isim sayıp hiçbirini sözlüğe yazmadı. İstisna DAR: ad bir DİZİ hâlinde
  sayılıyorsa ya da bir düzene bağlanıyorsa basamaktır; düzene bağlanmadan geçen
  sıradan cins isim girmez.
- **Türkçe ek kuralı prompt'ta TEK ve GENEL madde olmalı**: kural bir zamanlar yalnız
  SÖZLÜK maddesinin altındaydı, `CORE_TERM_HINTS` ile gelen sistem terimlerini
  (level→seviye) kapsamıyordu — "farklı bir seviyeindeydi" (doğrusu: seviyesindeydi)
  oradan çıktı. Yeni kural ekleyeceksen ek/kaynaştırma maddesinin kapsamını daraltma.
- **Sonsuz okuma bir AYARDIR** (`settings.infinite`, ayarlar panelinde Açık/Kapalı):
  kapalıyken alt gözlemci HİÇ kurulmaz, bölüm sonunda "SONRAKİ BÖLÜM →" düğmesi çıkar ve
  bölüm akışa eklenmek yerine temiz sayfa olarak açılır. Manga'nın site'den sonraki bölümü
  çekmesi de aynı anahtara bağlı. Anahtar okuyucu açıkken çevrilebildiği için
  `refreshStreamEnd()` gözlemciyi + bitiş kartını yerinde yeniden kurar.
- **Akış devamı zincire (next_url) MAHKÛM DEĞİL**: aynı kitap iki siteden çevrilmiş
  olabilir — bölüm 100'ün next'i A sitesinin HİÇ çevrilmemiş 101'ini gösterirken fiilen
  indirilmiş 101 B sitesinden gelmiş olur; çevrimdışıyken zincir ölür, liste yaşar (gerçek
  bulgu: telefonda akış durdu, bölüm listesinden elle geçildi). `app.js:pickNextTarget`
  zincirin next'i o kitapta çevrilmemişse ve listede sıradaki varsa LİSTEYİ seçer; liste
  `ensureChapterList` ile çekilir ve `loadChapter` sonunda ısıtılır (SW önbelleğine girsin
  diye — çevrimdışı devamın ön koşulu bu). Kuralı tersine çevirme: zincir listedeyse yine
  zincir kazanır, yoksa web'den ilerleyen okuma bozulur.
- **Bölüm NUMARASI uydurulabilir bir alandır; ARADAN ekleme onu bozar.**
  `fetch_into_book` ("web'den devam") bir dönem sayfanın KENDİ numarasını yok sayıp
  kuyruk sayacı (`tail+1`) veriyordu ve her ekleme kuyruğun `next`'ini yeni bölüme
  çeviriyordu. Sona ekleme için doğru, ARAYA ekleme için yıkıcı: ölçülen gerçek vaka
  (Shadow Slave 2026-09-02) kuyruk 140'tayken eklenen `chapter-137` 141 numarasını,
  sonra eklenen `chapter-141` 142'yi aldı; zincir de koptu (140 → 137 → 141) ve
  okuma sırası kaydı. Numara önceliği artık: açık argüman → **sayfanın kendi
  numarası** → `tail+1`. Ortadaki adım KOŞULLU — yalnız kitap zaten kaynağın
  numaralandırmasını izliyorsa (kuyruğun URL'sindeki numara `chapter_no`'ya eşitse).
  Koşul şart: `fetch_into_book`'un asıl işi PASTE kitabını web'e köprülemek ve orada
  sayfanın numarası başka bir evrenden gelir (paste kitabın 2. bölümü, sitenin
  1704'ü). Zincir de yalnız gerçekten kuyruğa eklerken kurulur.
  Onarım: **`scripts/bolum_sirasi_denetle.py`** (varsayılan KURU çalıştırma,
  `--uygula` ile yazar; slug verilmezse tüm kitaplar). Üç ayrı denetim:
  numara (URL ve BAŞLIK **birbiriyle** uyuşup `chapter_no`'dan ayrıldığında —
  tek kaynağa dayanmak manga sayfalarını ve "Chapter 0" ön sözlerini bozardı),
  zincir (yalnız AYNI kitapta önbellekli bir bölümü gösteren yanlış bağ; önbellek
  BOŞLUKLU olabildiği için boş/dışarıyı gösteren bağlantı bozukluk sayılmaz) ve
  okuma konumu (`current_url` ölçüttür, ad/numara türetilmiş alanlardır).
  Konumu düzelten yardımcı `library.konum_adini_duzelt` — `upsert_book(
  update_position=False)` bu iş için KULLANILAMAZ, o var olan satıra bilerek hiç
  dokunmuyor (`INSERT OR IGNORE`).
- **Okuma konumu bir ÜÇLÜDÜR: (url, ad, numara) — ayrı yazılamaz** (2026-09-12).
  `library.set_position` bir dönem yalnız `current_url` + `current_ratio` +
  `updated_at` yazıyordu; ad ve numara bir önceki bölümde kalıyordu. Ölçülen vaka:
  `current_url` 393'ü gösterirken `chapter_no` 391, ikinci kitapta sapma 15 bölüm.
  Zarar İKİ katmanlı ve ikincisi daha sinsi: `updated_at` de tazelendiği için
  okuyucunun DOĞRU yerel kaydı (`resolveResume`, `local.ts >= serverTs` ölçütü)
  "bayat" sayılıp ATILIYOR ve ekrana bayat SUNUCU değeri çiziliyordu — kullanıcı
  391'deyken ana sayfa "BÖL. 390" diyor, okuyucuya girip çıkınca (yerel ts
  tazelenince) düzeliyordu. Adı doğru yazan yol (`upsert_book`) devreye girmiyor:
  indirilmiş bölüm Service Worker önbelleğinden geliyor, `GET /api/chapter`
  sunucuya HİÇ ulaşmıyor. Ad/numara verilmediğinde davranış bilerek asimetriktir:
  aynı bölümde kaydırma (url değişmedi) adı KORUR — en sık çağrı budur; bölüm
  değiştiyse TEMİZLER, çünkü eski adı korumak okuyucuya güvenle YANLIŞ bir numara
  çizdirir ve NULL'da fiş "SON BÖLÜM"e düşer (eksik bilgi yanlıştan iyidir). Karar
  TEK bir UPDATE içinde SQL'le verilir (SET sağ tarafları ESKİ satır değerleriyle
  hesaplandığı için url karşılaştırması aynı deyimde güvenli; SELECT-sonra-yaz
  TOCTOU açardı). İstemci değerleri `currentChapterNo`/`currentChapterTitle`
  GLOBAL'lerinden değil konumu yazılan ENTRY'den okur. Eski satırların onarımı:
  `scripts/bolum_sirasi_denetle.py` (KONUM denetimi). `tests/test_konum_uclusu.py`.
- **slug her şeyin anahtarı**, URL'den türetilir; pipeline cache/glossary'den önce daima
  `resolve_slug` ile kanonikleştirir. Yeni endpoint yazarken bu adımı atlama.
- Durum dökümanları: `PLAN-dayaniklilik.md` (Faz 5, kısmen sevk edildi — bulk kalıcılığı
  bilinçle düşürüldü), `progress.md`, `TODOS.md`.

## Sözlük düzenleme sistemi (2026-09-16, `FRONTEND-SOZLUK-ARASTIRMA.md` uygulaması)

- **Yazma kuyruğu v2** (`js/sozluk-kuyruk.js`, saf, Node testli): her işlemin KİMLİĞİ
  var, yalnız gönderilen kimlik düşer (eskiden terim anahtarıyla siliniyor, uçuştayken
  yazılan yeni değer de kayboluyordu). Depolama yazma hatası YUTULMAZ, görünür durumdur.
  4xx işlemi SİLMEZ ("hata"), 408/425/429/5xx/ağ yeniden denenir. Kural: kaydedilmemiş
  değer asla kaydedilmiş gibi görünmez. İşlem alanı `tur` İŞLEM türüdür (yaz/sil/geri);
  terim türü `terim_turu` adıyla taşınır.
- **Sürüm ve çakışma**: `glossary.kimlik/surum/updated_at` (EKLEMELİ göç — tablo yeniden
  kurulmadı). `surum` yalnız PROMPT alanları (karşılık, koşul, yazım, ek anlam) değişince
  artar. İstemci gördüğü sürümü `taban_surum` ile gönderir; uyuşmazsa **409 + güncel kayıt**,
  arayüz iki değeri yan yana gösterir ("Benimkini yaz" / "Sunucudakini kullan").
  Uçuştaki işlem dönünce aynı terimin sonraki işlemlerinin tabanı yeni sürüme taşınır —
  yoksa kullanıcı KENDİ kaydıyla çakışır. `taban_surum` yok = denetim yok (eski istemci,
  bakım araçları). Hızlı ekleme satırı ve kişi fişinin "yeni ad"ı 0 gönderir: ad sözlükte varsa
  karşılığı sorulmadan ezilmez.
  Bölüm künyesindeki terim satırı (`okuyucu.js` `kunyeTerimSatiri`, 2026-12-24) künye açılınca sözlüğün bugünkü
  hâlini `GET glossary/kayitlar?source=…`tan alır, gelene dek kapalıdır; kendi kaydı olmayan (silinmiş ya da öteki
  yazıma dönmüş) terimin üstü çizilir. Kuyrukta düzenleme varken satır onu gösterir, taban da onunkidir.
  Ortak liste (`glossRows`) kullanılmaz: künye bölümün BAŞINDADIR, okuma konumu henüz önceki bölümdeyken spoiler
  süzgeci yeni terimleri gizler ve silinmiş görünürlerdi. Sunucuya ulaşılamazsa önbellekteki sözlüğe düşülür.
  Panelin tabanı okurun GÖRDÜĞÜ kayıttır (`terim-paneli.js` `goruldu`), kaydederken listeden okunmaz (açılışta
  liste hiç yüklenmediyse okunur): liste arkada tazelenince öteki cihazın düzeltmesi uyarısız eziliyordu
  (2026-12-23). Taban yalnız okurun kendi işlemi sunucuya ulaşınca ya da kaydın yalnız sürümü artınca (karşılık,
  koşul, ek anlam aynı) ilerler. Koşul ve ek anlam da panelin GÖSTERDİĞİNDEN farklıysa gönderilir (`eskiKosul`,
  `eskiAnlamlar`): listeyle kıyaslanınca okurun hiç görmediği koşul silinmiş sayılıyordu. Reddedilen işlemde
  `eskiAnlamlar` sunucudaki listedir. Ad değişince eski adla kuyrukta işlem kaldıysa ikisi de sunucudaki kayıttan
  alınır, formun tamamı yeni adla gider (yoksa yazılan koşul eski adla reddediliyordu). "Gönderilemedi" diyen kayıt
  yeniden açılınca taban, durum satırında gösterilen sunucu kaydıdır (`reddedileniGor`). Ad değişmeden önce bekleyen
  kayıt gönderilir; o sırada reddedilirse ad DEĞİŞMEZ, okur önce sunucudaki değeri görür. Aynı kitap tazelenirken
  `glossRows` boşaltılmaz: o sırada açılan panel gördüğü sürümü bulamıyordu. Başka kitaba geçince boşaltılır.
- **İstek numarası** (2026-12-24): kuyruktaki her kaydetme ve silme `istek` numarası taşır, `sozluk_silme`de durur;
  ikinci kez gelen istek yazmaz. Yerine yenisi konan, yanıtı gelmemiş isteklerin numaraları `yerine` ile gider
  (`glossary._yerine_gec`): ulaşmamış olan iptal edilir (geç gelen ekleme sildiğin terimi geri getirmez), ulaşmış
  olanın yazdığı sürüm taban sayılır (okur kendi kaydıyla çakışmaz). Yanıttaki `taban_surum` o isteğin yazdığı
  sürümdür; `kayit` sonradan okunur, öteki cihazın olabilir, sonraki düzenlemenin tabanı ondan ALINMAZ.
- **Boşalan sürüm** (`sozluk_surumu.bosalan`): silinen ya da adı değişen kaydın en yüksek sürümü. Aynı adla yeniden
  eklenen ya da o ada taşınan kayıt bunun üstünden başlar, eskisini görmüş cihazın tabanıyla denk düşmez. Kitap
  birleştirmede hedefe geçer. Kayda sürüm yazan yeni bir yol da buna bakmalı.
- Sözlük uçları kitabın eski (birleştirilmiş) adresini `library.resolve_slug` ile çözer; yeni uç da çözmeli.
- **Geçmiş**: sözlüğe YAZAN her fonksiyon `_gecmise_yaz` çağırır; `tests/test_sozluk_surum.py`
  statik tel tuzağı atlayanı yakalar. Yeni bir yazma yolu eklerken ya geçmişe yaz ya da
  (yalnız prompt dışı alan yazıyorsa) istisna listesine gerekçesiyle ekle.
- **Kitap sözlük sürümü** `sozluk_surumu` tablosunda; bölüm çevrilirken ÇEVİRİDEN ÖNCE
  okunup `chapters.sozluk_surumu` künyesine yazılır (iki metin yolu, tel tuzağı).
- **Çeviri arşivi**: çeviri METNİ değişen her yazımda eski hâl `ceviri_arsivi`ne (url başına
  son 3). Geri yükleme `created_at`'i tazeler — telefon kopyasının bayatladığı buradan anlaşılır.
- **Telefon kopyası tazeliği**: SW önbelleğindeki yanıtın `Date`'i `ceviri_zamani`ndan
  eskiyse kopya silinip yeniden indirilir (kitap açılışı + kütüphane taraması). Sunucuda
  yeniden çevrilen bölümü telefona indirmek için `refresh=1` KULLANMA — ikinci çeviri
  tetikler; önce SW kopyasını sil, sonra düz GET.
- **Çeviri yolu ekran sözlüğünü OKUMAZ**: `pipeline` `glossary.ceviri_sozlugu` +
  `ceviri_kosullari` okur (alternatif yazımlar + ek anlamlar dahil); ekran `get_glossary`.
  Ek anlam koşul metnine `BAŞKA ANLAM:` işaretiyle işlenir, denetimden çıkar ve açıklaması
  prompt'a YALNIZ o istekte ek anlamlı terim varsa girer (öteki prompt'lar bayt bayt aynı).
  Terim TÜRÜ prompt'a girmez (ölçülmedi).
- **İnceleme**: yeni otomatik kayıt `inceleme='bekliyor'`; eski kayıtlardan yalnız
  çakışan/belirsiz olanlar nedenleriyle hesaplanır (mevcut bakım fonksiyonları). Ret
  kaydı siler ve `sozluk_red`'e yazar; `merge_terms` reddedileni ve alternatif yazımı atlar.
- **Değerlendirme seti**: `scripts/degerlendirme.py` — kuru kip API'siz (önbellekteki
  çevirileri ölçer), `--calistir` kota harcar ve önbelleğe YAZMAZ, ücretli modeli reddeder.
  Çıktılar `cache/degerlendirme/` (depoya girmez).

### ANLAMLAR ve anlam nöbeti (2026-12-20, `docs/superpowers/specs/2026-12-20-sozluk-anlamlar-kosul-onerisi-design.md`)

- **ANLAMLAR eşlemesi** (`js/anlam-yardimci.js`, saf, Node testli): TERİM panelinde her anlam bir
  "ne zaman → karşılık" satırıdır. 1. satır kaydın kendisidir (`kosul`, `target`; "her yerde" = koşul
  yok), sonraki satırlar ek anlamlardır (`sozluk_anlam`). Kaydet hepsini tek kuyruk işleminde
  gönderir. Yeni sözcükte panel `POST glossary/anlam-onerisi` ile modelden satır önerir
  (`core.anlam_onerisi.oner`, kitaptan biçime göre seçilen örneklerle); öneri satırları okur
  dokunmadıysa doldurur, yazmak okurun Kaydet'idir.
- **Kitaba bak**: kayıtlı sözcükte aynı öneri uç; kaydın karşıladığı anlamlar (`kapsanmis_mi`) atlanır,
  yeni anlam bir karta düşer (Ekle / Gerek yok). İnceleme listesinde `grafik_kosul_onerisi` /
  `grafik_genel_sozcuk` kartında da düğme var.
- **Koşulu satırlara ayır** (2026-12-21): birden çok anlamı tek koşula yazılmış kayıtta aynı uç `kosul` ile
  çağrılır (`anlam_onerisi.kosulu_bol`); kitaba bakmaz, girdi paneldeki metindir. Koşulda yazmayan karşılık
  alınmaz ve kartta söylenir; kayıtlı karşılığın satırı yoksa hiç bölünmez. Panel ancak "Satırlara yaz", sözlük
  Kaydet ile değişir. Koşul ve ek anlamlar kuyrukta TEK işlem, sunucuda tek transaction'dır
  (`terimi_yaz(anlamlar=…)`): ayrı giderlerse kısalan koşul yazılıp ek anlam yolda kalabilir. `onceki_anlamlar`
  okurun gördüğü listedir, farklıysa 409. Okurun göremediği ek anlam kaydederken sunucuda korunur.
- **Silme + GERİ AL** (2026-12-23): `delete_term`in döndürdüğü `silinen` ek anlam, öteki yazım ve yasak
  karşılıkları da taşır, `silmeyi_geri_al` tek işlemde geri yazar (`ice_aktar` ile ortak `_kayitlari_yaz`). Geri almada
  o türden eki zaten olan kayda yazılmaz: kuyruk isteği yineleyebilir, arada eklenen silinmesin. Varlık bağları geri gelmez.
  - Okurun kuyruktan giden silmesi kendi numarasını (`istek`) taşır; silinen kayıt `sozluk_silme`de TAM hâliyle
    durur. İnceleme reddi numarasızdır, kaydı istemci geri verir (`kayit`).
    `POST glossary/geri-al` (`glossary.silmeyi_geri_al`) kaydı numarayla bulur, ada göre ARAMAZ: sözlükten çıkmış
    terim künyeden silinip geri alınınca eskiden reddedilmiş karşılık kural olurdu. Geri alınan numaranın silmesi
    sonradan ulaşsa da silmez. Yerinde okurun yazdığı kayıt varsa dokunulmaz, yalnız ONAYSIZ adayın üstüne yazılır.
  - Arkadan gelen düzenlemenin çakışma tabanını yanıttaki `taban_surum` söyler: geri yazılan sürüm; yerinde başka
    kayıt duruyorsa 0 (numarasız geri alma ikinci kez gelirse duran kendi kaydı da olsa); silme hiçbir şey silmediyse
    (ulaşmadı, 409 aldı, kayıt yoktu) null, istemcininki kalır. Yanıttaki `kayit.surum`a TAŞINMAZ: o kayıt öteki
    cihazın olabilir, okur görmediği düzeltmeyi uyarısız ezerdi. `onceki_anlamlar` da panelin
    gösterdiği listedir; kuyruk onu "geri"nin kaydından ya da yanıtından yenilemez.
  - Geri alınan kayıt onay hâliyle döner (`ONAY_ALANLARI`: aday aday, kural kural); içe aktarma bu alanları yok sayar.
  - Silmenin yuttuğu, sunucuya gitmemiş düzenleme (`yutulan`) GERİ AL ile kuyruğa döner (`kuyruk.silmeyiGeriAl`).
    Tabanı kuyruktaki işlemlerle birlikte tazelenir; silme "kayıt yoktu" dediyse 0'dır (okur kendi kaydıyla
    çakışıyordu, 2026-12-24). "Geri" hiçbir şey yazmadıysa ve yerindeki kayıt okurun düzenlediğiyse taban değişmez.
    Yan etkisi: terimi öteki cihaz silmişse de sorulmaz, okurun düzenlemesi terimi yeniden ekler.
  - GERİ AL basıldığı an kuyruğa "geri" işlemi girer (yalnız hiç gönderilmemiş silmeden vazgeçilir). Geri alınan
    silme bir daha GÖNDERİLMEZ; aynı terimin sonraki kaydı "geri"yi düşürmez, ondan sonra gider.
- **Dosyadan geri yükleme** (`ice_aktar`, `dosya` stratejisi): ek anlam, öteki yazım ve yasak listeleri de dosyadakiyle
  değişir (2026-12-24). Dosyada alan yoksa korunur, boş liste temizler; yazımlar en sonda, önce ayrılıp sonra bağlanır.
- **Çelişen ad** (`sozluk_kapi.ad_celiskileri`, 2026-12-21): aynı ad iki kayıtta başka sözcüklerle çevrilmişse
  ("First Rib Hollow" Oyuğu / "Hollows of the First Rib" Çukurları) çift başına tek kart, ONAYLI kayıtta da.
  "Doğru" yalnız kartta görünen çelişkiyi (`anahtar`) `sozluk_celiski_kabul`e yazar; karşılık değişirse yeniden sorulur. Çoğul/diziliş farkı sayılmaz.
- **Anlam nöbeti** (`core.anlam_nobeti`, bayrak `SOZLUK_ANLAM_NOBETI=1`, VARSAYILAN KAPALI): çevrilen
  her bölümde kayıtların biçim sayımı (`sozluk_kullanim`) tutulur; 15 bölümlük pencerede biçim kayması
  ya da kullanım patlaması tetiktir, tetikte model eski/yeni örneklere bakar, kayıtta olmayan SABİT
  karşılıklı anlam YENİ ANLAM kartı olur (`anlam_nobeti`). Doğrulamadan geçen yeni kayıt ekleme anı
  önerisine girer (İKİ ANLAM). Kart inceleme listesinde kaydın onayından bağımsız görünür; okuma
  konumu kartın bölümüne gelmeden görünmez (`glossary/review`, `glossary/uyari`). Karar
  `POST glossary/anlam-karari`: "ekle" koşulsuz kayda 1. satırın "ne zaman"ını koşul yazar (koşulluya
  dokunmaz), ek anlamları aynı köktekini atlayarak ekler; "gerek_yok" saklanır, aynı karşılık bir daha
  kart olmaz. Yeni anlam okur onayı olmadan YAZILMAZ.
- **Açılış kuralı**: bayrak ancak ölçüm eşikleri tutarsa açılır — öneri `scripts/anlam_onerisi_olc.py`
  en az 12/15; nöbet `scripts/anlam_nobeti_olc.py` yakalama en az %75, yersiz kart tetiklerin en çok
  %5'i. İkisi de canlı DB'nin KOPYASIYLA koşulur, kayıt yazmaz. 2026-12-20 ölçümü: öneri 11/15, nöbet
  ölçülemedi (geçmişte ayar setinin dışında yalnız 2 uygun kayıt, tetik yok). Kullanıcı kararıyla canlıda
  DENEME olarak açık (drop-in `anlam-nobeti.conf`; kapatmak için dosyayı sil + daemon-reload + restart).
  İlk açılışta taban sayımı bir kez ~86 sn sürer (arka planda); sonra bölüm başına ~0,7 sn.
- `translate._kayit_deseni` çoğulu ("Great Clans") tanımıyor; açık yalnız nöbet/öneri sayımında
  (`anlam_onerisi.kapsayan_desenler`) kapatıldı, çeviri yolunda durur.

## Sözlük kalite sistemi (2026-10-06, `SOZLUK-SISTEMI-ARASTIRMA.md` uygulaması)

Shadow Slave sözlüğünün 1100 kaydı incelendi; hataların ortak paydası: bütün
denetimler çeviriden SONRA ve RAPOR olarak çalışıyordu, sözlüğe YAZMA anında kapı
yoktu ve model ne önerirse KURAL oluyordu (`Weaver -> Weaver’s`, `Seven -> Yediler`,
`daemon -> Şeytan` = `Devil -> Şeytan`, `God of Death -> Savaş Tanrısı`). Dört katman:

* **Yazma kapısı** (`app/core/sozluk_kapi.py`, deterministik, API'siz). YALNIZ
  `origin="auto"` adaylara uygulanır (elle/içe aktarma kullanıcının iradesi).
  `merge_terms` her adayı `kapi_denetle`den geçirir: biçim (İngilizce iyelik, sonda
  kesmeli ek, Türkçe karşılıkta İngilizce işlev sözcüğü) · tekil/çoğul (baş sözcüğe
  bakar: `Chains of Longing` çoğul, `Lake of Bones` tekil) · ters benzersizlik (aynı
  karşılık başka KAVRAMDA) · yasak karşılık · kategori politikası · yazım varyantı.
  Takılan aday `durum="tutuldu"` ile yazılır: **prompt'a ve uyum denetimine GİRMEZ**
  (`ceviri_sozlugu`/`ceviri_kosullari` süzer), inceleme bekler, künye "eklendi"
  demez, bir daha eklenmez. Onay ya da elle düzeltme onu kurala çevirir (prompt
  değişikliği: sürüm artar, geçmişe yazılır). Zararsız varyant (`the`, `of the`,
  iç iyelik) ve AYNI karşılıklı sözcük sırası yazım varyantı ayrı satır
  AÇMAZ, mevcut kayda alternatif yazım olarak bağlanır.
  **2026-10-10 çoğul ve birleşik kayıt politikası:** sıradan çoğul aday KURAL olmaz;
  `cogul_bicim` nedeniyle incelemede bekler. Gerçek özel ad olarak kullanılan çoğul,
  kaynak bağlı onayda `cogul_ozel_ad=true` ile veya insan onayıyla etkinleşebilir.
  Profilde tanımlı rütbe + sınıfın düz birleşimi, bileşenleri ayrı kayıtlıysa ve
  karşılıkları da düz birleşimse yeni otomatik kayıt açmaz; gerçek ad türleri korunur.
  **Kalibrasyon ölçüldü** (sunucu kopyası): tek harf yakınlığı yalnız 7+ harfte
  (`YAKIN_MIN_UZUNLUK`) — kısa adlarda uyarıların TAMAMI meşru ayrı adlardı
  (Abel/Obel, Dale/Gale, Fool/Tool). Kalıp denetimi yalnız ortak kökü olan
  ayrışmaları işaretler (`Uykuda`/`Uykudaki`, `Mahluku`/`Mahluğu`); `Great -> Ulu`
  ile `Great Clan -> Büyük Klan` (iki anlam) ve `Gölge Rütbesi`/`Yüce Rütbe` (ad /
  sıfat tamlaması) bilerek dışarıda.
* **Kavram alanları**: `glossary.tanim`, `tur` (vardı), `sozluk_yasak` (TBX
  "forbidden", kimliğe bağlı), `sozluk_politika` (tür -> ingilizce/turkce). YASAK
  koşul metnine `YASAK KARŞILIK:` işaretiyle işlenir (ek anlamla aynı yol) ama kaydı
  KOŞULLU YAPMAZ — `translate._gercek_kosul` işaretli parçayı ayırır, kayıt uyum
  denetiminde kalır; prompt'a `[YASAK: ...]` çıkar ve açıklama YALNIZ o istekte yasak
  varsa eklenir (yasaksız prompt bayt bayt aynı). Politika prompt'a girmez.
* **Model doğrulaması** (`app/core/sozluk_dogrulama.py`). YALNIZ ücretsiz zincir
  (`ucretsiz_zincir()`): kullanıcının seçtiği Claude/Vertex ASLA kullanılmaz — tel
  tuzağı `secili_zincir(` çağrısını yasaklar. Sonuç kaydı DEĞİŞTİRMEZ; sorunlu kayıt
  incelemeye düşer (onaylanmış kayıt düşmez), tanım/tür YALNIZ boşsa yazılır.
  Çeviri akışı yeni aday gelince `arka_planda_dogrula` çağırır: 300 sn biriktirir,
  kitap başına tek uçuş, `SOZLUK_DOGRULAMA=0` kapatır (`conftest` testlerde kapatır).
  **Ölçüm** (20 bilinen hatalı + 20 doğru kayıt, 3.6-flash): model hatalıların 15'ini
  yakaladı (13 "uygun değil", 2 "sıradan sözcük"), doğruların HİÇBİRİNİ reddetmedi.
  Geri çeviri örtüşmesi (Jaccard) karar kuralı olarak DENENDİ ve KALDIRILDI: ek hata
  yakalamadı, eş anlamlılarda 4/20 sahte red verdi (chitin/shell). Geri çeviri notta
  bilgi olarak durur.
* **Geri besleme** (`sozluk_kapi.ihlal_supheleri`): iyi modellerin (lite ve önekli
  eski modeller hariç) en az 2 bölümde UYMADIĞI kayıt şüphelidir. Saklı
  `glossary_leaks` yalnız aday seçer, **bugünkü ölçütle yeniden ölçülür** — saklı
  bayrakların bir kısmı eski ölçütle yazılmış sahte (`Saints` 44 bölüm). Sözlük
  ekranı hızlı kipi (bayraklı bölümler), bakım aracı `tam=True` kullanır (eski
  bölümlerde bayrak NULL: `Fool` ancak tam taramada görünür).

**ÖNCE BEKLEME** (2026-10-09, kullanıcı kararı; yukarıdaki "kapıdan geçen aday kural olur"
kaydının yerini alır): otomatik algılanan HER yeni kayıt (`merge_terms`/`merge_names`, origin
`auto`) önce `durum='tutuldu'` + `inceleme='bekliyor'` yazılır, prompt'a GİRMEZ, künye "eklendi"
demez. Arka plandaki doğrulama BAĞLAMLA sorar (ilk/orta/son geçişten 3 İngilizce cümle, Türkçe
cümle, kapı notu, aynı karşılığı kullanan kayıtlar) ve `dogrulama_yaz` model "uygun" der VE kapı
bulgusu yoksa kaydı KURAL yapar (sürüm artar, geçmişe yazılır); aksi hâlde insan incelemesi
bekler. `glossary.bekleme_acik()`: `SOZLUK_DOGRULAMA=0` ise bekleme de kapalıdır (yoksa hiçbir
kayıt aktifleşmezdi — testler bu yüzden eski davranışta koşar); `SOZLUK_BEKLEME=0` acil çıkış.
Bedeli: bölüm N'de bulunan terim doğrulama bitene kadar (≤ ~5 dk biriktirme) sonraki bölümlerin
prompt'una girmez. Eski bekleyen kayıtlar: `scripts/sozluk_dogrula.py --kapsam bekleyen`
(`--uygula` → `glossary.bekleme_karari`: geçen işaretten kurtulur, sorunlu OTOMATİK kayıt
beklemeye alınır, elle yazılmış kayıt prompt'tan ASLA çıkarılmaz). Önerilen terimler bölüm
künyesinde saklanır (`chapters.onerilen_terimler`, çıkarılma oranı için). Temizlik
(`scripts/sozluk_temizle.py`, bulguyu bilen vaka istekleri) ve örneklemeli tarama
(`scripts/sozluk_tara.py`, TranslateBooksWithLLMs uyarlaması) yalnız ÖNERİ üretir; onaylı kayıt
yazma kapısından geçer. Ölçüm: `reports/sozluk-kalite-arastirma/`.

**2026-11-24 kapı sıkılaştırması** (canlı ölçüm + ranobe-tl/KeywordGacha istemleri). Yeni
nedenler: `genel_sozcuk` (tek sözcüklü aday kitabın kendi kaynağında çoğunlukla küçük harfle
geçiyor: `South`, `Well`, `Hand`; rütbe türü hariç; doğrulamanın `cogul_ozel_ad` onayı bunu
AŞMAZ), `kucuk_harf` (küçük harfle başlayan aday; rütbe hariç). -s ile biten ve aynen kalan ad
(`Achilles`) çoğul sayılmaz, düzensiz çoğul (`Children`) sayılır. `parcali_ad`: sayı + kayıtlı
RÜTBE ya da aynen kalan kayıtlı ad + kayıtlı unvanın TAM düz birleşimi (`Third Tier`, `Night
Saint`) otomatik kayıt AÇMAZ (`rutbe_sinif_birlesimi` gibi sessiz atlanır); geriye dönük denetim
mevcutları raporlar. Sıklık `sozluk_kapi.kitap_sayaci` sözcük sayacından okunur (13 MB kaynakta
~2,4 sn kurulum, sonra anlık; regex aday başına ~0,8 sn idi): `merge_terms` sayacı BEKLEMEZ
(hazır değilse arka planda kurulur), kararı veren `dogrulama_yaz` bekler. Doğrulama alıntısı
`sozluk_dogrulama.alinti_gecer` ile karşılaştırılır (tırnak/tire/boşluk/uç noktalama farkı
katlanır; uydurma alıntı yine geçmez).

**Son onarım turu modeli (2026-12-15):** kalite turları bitince onarılamayan şüpheyi ve kural önerisini
`translate.onarim_yedek_modeli()` dener: `onarim_yedek_modeli` ayarı (ayarlar ekranı "Son onarım turu",
`POST /api/settings/yedek-modeli`), boş ya da tanınmıyorsa `ONARIM_YEDEK_VARSAYILAN` = Muse Ember 1.1
(OpenRouter `:free`). Bedrock kapandığı için Kimi K2.5 (`ONARIM_YEDEK_MODELI`) yalnız seçenek olarak kaldı.

**Cilalama modeli (2026-12-22, kullanıcı isteği):** `translate.cilalama_zinciri(zincir)` seçili modeli öne alır. Ayar
`cilalama_modeli` (ayarlar ekranı "Türkçe cilalama", `POST /api/settings/cilalama-modeli`, seçenekler
`kalite_secenekleri()`); boş ya da tanınmıyorsa çeviri zinciri cilalar. Yalnız cilalama aşaması açıkken çalışır.
Abonelik modeli seçiliyse yedek yoktur: limit dolarsa cilalama atlanır, ücretli modele düşülmez.
Test `tests/test_ceviri_cilala.py`.
Kullanıcı kararı (2026-12-22): canlıda cilalama açık, model Sonnet 5.6 (abonelik); paragraf kipinde kapalı. Cilalamaya ek
doğrulama adımı konmadı: denenenlerden biri iyi düzeltmeleri de geri alıyor, öteki kötüleşmelerin azını yakalıyor.
Opus çevirisinde cilalamanın kazancı belirsiz. Ölçüm: `reports/cilalama-2026-12-22/RAPOR.md`.

**Paragraf onarım modeli (2026-12-17, kullanıcı isteği):** paragrafı yeniden yazan her yol
`translate.paragraf_onarim_zinciri(zincir)` ile seçili modeli öne alır: kalite onarımı (`kalite_onarimi`
aşaması; denetim, doğrulama ve karşılaştırma kalite zincirinde kalır), kalıntı/alfabe/sözlük/karşılık/sayı
ve anlam onarımı, okurun paragraf önerisi (`yeniden` kipi zinciri, `onar` kipinin onarım aşaması) ve kuralın
eski bölümlere uygulanması. Ayar `paragraf_onarim_modeli` (ayarlar ekranı "Paragraf onarımı",
`POST /api/settings/onarim-modeli`, seçenekler `kalite_secenekleri()`); boş ya da tanınmıyorsa zincir aynen
kalır (kalite onarımını kalite modeli, ötekileri çeviri modeli yapar). Seçili model önde, eski zincir yedekte;
seçilen ABONELİK modeliyse yedekte yalnız ücretsizler kalır (`_secimli_zincir`; kullanıcı kararı, 2026-12-23).
Son tur ayrı (`yedek_zinciri`), terim çıkarma (`_terimleri_ayri_cikar`) etkilenmez. Testler `tests/test_paragraf_onerisi.py`.
Paragraf önerisinde koşullu `X -> X` kaydı, paragrafın eldeki çevirisinde ad zaten Türkçeleşmişse istekten
çıkar (`translate.turkcelesmis_kosullular`; 2212: DeepSeek V4.1 Flash önce 0/4, sonra 3/3 "Kraliçe"). YASAK ya
da ek anlam taşıyan kayıt kalır. Bilinen sınır: ad yanlışlıkla Türkçeleşmişse öneri onu geri getirmez.

**2026-12-15 öğrenen ekleme düzeni** (canlı ölçüm: 1330 otomatik adayın 255'i silinmişti, otomatik
doğrulama 12-07'den beri kapalıydı; araştırma: KeywordGacha/LinguaGacha, Smartcat, dinamik örnekleme).
(1) **Görülme eşiği** `glossary.GORULME_ESIGI=2`: otomatik aday `oneri_bolumleri`nde önerildiği bölümleri
sayar; iki farklı bölümde önerilmeden inceleme listesinde görünmez ve modele sorulmaz (`esik_altinda`;
sayımı NULL eski kayıt muaf). Kullanıcı kararı (2026-12-23): eşik sıkı kalır. Adayın yalnız metinde geçmesi sayılmaz,
modelin kararsız kaldığı elle kayıtlar listeye eklenmez; ikisi yazılıp denendi, kullanıcı istemedi. (2) **Kararlardan öğrenme**: `glossary.okur_kararlari` (sozluk_red, onaylanan
otomatik kayıtlar, geçmişteki karşılık düzeltmeleri) → `sozluk_dogrulama.benzer_kararlar` partideki
adaylara en benzerleri `okur_kararlari` alanıyla isteme koyar (karar yoksa istem değişmez). (3) **Ayrı
model**: Ayarlar → "Sözlük doğrulaması" (`dogrulama_modeli`; çeviri modelleri + Sonnet 5; boş = çeviri
modeli). (4) **Uyum eşiği**: okurun, modelin hükmettiği otomatik kayda kararı `sozluk_karar`a yazılır
(`_gecmise_yaz` ve `onayla` içinden); son 50 kararda uyum < %85 (en az 20 karar) ise model onayı kural
olmaz, `model_uygun` nedeniyle onay bekler. (5) **Çıkarma da öğrenir**: `glossary.cikarma_notu` (bu
bölümün kaynağıyla sözcük paylaşan ≤15 red + ≤6 düzeltme) `translate._OKUR_TERIM_NOTU` ile üç çıkarma
yoluna gider: çevirmen istemi (analiz kapalıyken), `_terimleri_ayri_cikar`, `ceviri_baglam.analiz`
(`okur_sozluk_kararlari`). Karar yoksa istemler bayt bayt aynı; paragraf önerisi (`hafif`) almaz.

Bakım: `scripts/sozluk_denetle.py --kitap X` (API'siz tam denetim; `--isaretle`
bulguları yazar ama kaydı KURAL bırakır — prompt'tan sessizce terim çekmek
kullanıcının bilmediği bir davranış değişikliği olurdu) ve `scripts/sozluk_dogrula.py
--kitap X` (kuru; `--calistir --cikti r.json` sorar, `--rapordan r.json --uygula`
KOTA HARCAMADAN sunucuya işler). Uçlar: `PUT /api/book/{slug}/glossary/yasak|tanim|
politika`, `POST|GET .../glossary/verify`. İnceleme ekranı yeni nedenleri etiketler
ve tutulan kaydı `TUTULDU` diye gösterir. Testler `tests/test_sozluk_kapi.py`,
`tests/test_sozluk_dogrulama.py`.

## Varlık grafiği (2026-10-06, `PLAN-varlik-grafigi.md`; şimdilik YALNIZ Shadow Slave)

Sözlük kayıtları arasındaki bağlar: Sunny'nin anıları/gölgeleri/rütbesi, takma ve
Gerçek Adlar, klan, yoldaş, yer... **Düğüm = sözlük kaydı** (`glossary.kimlik`);
ayrı varlık tablosu AÇILMADI — ikinci bir kaynak sözlükle ayrışırdı. Yalnız bağlar
`varlik_bag` tablosunda (`app/core/varlik_grafigi.py`, şemanın sahibi). İlişki
türleri denetimli sözlükten (`ILISKILER`, yön özne -> nesne); `tekil` ilişkide
(rütbe, sınıf — gölgeler evrimleşir) güncel değer konumdan önceki EN SON bağdır.

Üç kaynak, güven sırasıyla: **sistem** (Spell rünleri, deterministik, API'siz;
kitap profili `varlik_grafigi.profil()` — kod kaydı `KITAP_PROFILLERI` + `kitap_profili`
tablosunun ONAYLI satırları (manual > model > kod; model adayı onaysız girmez). Kitaba özel
her kural profilin alanıdır: diziler, `sistem_sesi`, `gercek_ad_sozcugu`, `rutbe_sayimi`,
`rutbe_onekleri`, `kategori_iliskileri`, istemlerdeki ad örnekleri `istem_ornekleri`.
`tests/test_kitap_izi_tuzagi.py` davranış koduna sızan SS izini yakalar; SS istemlerinin
bayt eşitliği `tests/test_kitap_profili.py`de sha256 ile sabit. Profilsiz kitapta
sessiz), **model** (`app/core/varlik_cikarim.py`, `aday`), **manual**. Sistem
bağları her yeni bölümde `pipeline._sozluge_isle` sonunda eklenir (sözlük
işlendikten SONRA: yeni kayıt aynı bölümde düğüm olsun); grafik hatası çeviriyi
düşürmez. Ölçüm (sunucu kopyası): 189 tekil sistem bağı. Rün bloğu ardışık rün
satırlarıdır; DÜZ PARAGRAF bloğu kapatır (yoksa sonraki rün biçimli satır önceki
öznenin sayılırdı — testte mutasyonla tutuldu).

**Rün biçimi ve yeni kitap (2026-10-16, Faz 2–3).** Ayrıntılı rün ayrıştırıcısı kitaba
özgüdür: `app/core/runler/<bicim>.py`, profil `run_bicimi` ile seçer (`runler.bicim(p)`;
SS = `shadow_slave`). Biçimi olmayan kitapta `runler/genel.py` yalnız HAM sistem satırı +
anahtar sözlüğü üretir, bağ kurmaz.
Yeni kitapta profil boş başlar: `app/core/profil_cikarim.py` ilk 10 bölümden tek ücretsiz
istekle ADAY alanlar çıkarır (her öneri örnekte birebir alıntı + yerel sayım; tutmayan
atılır), satırlar `model/aday` — kullanıcı "Kitap profili" kartında onaylamadan hiçbir şey
değişmez.
Otomatik tetik `pipeline._sozluge_isle` sonunda: kodda profili olmayan, kaynaklı bölümü
3..30 olan ve daha önce çıkarım koşmamış kitapta bir kez (`KITAP_PROFIL_OTOMATIK=0`
kapatır; iş kaydı `kitap_profili_cikarim`). Üst sınır canlıdaki eski kitapları kendiliğinden
taramamak içindir. Sözlük ön taraması (`sozluk_tarama.on_tara`, ikinci geçişli) adayları
`auto` + önce-bekleme ile yazar; çeviriye etkisi ölçülmediği için `SOZLUK_ON_TARAMA`
varsayılan KAPALI (vekil ölçüm: RSSG ilk 10 bölümde adayların %65–77'si oturmuş sözlükle
aynı, ama "Blackwater -> Karusu" gibi yanlışlar da var).

**Model çıkarımında kanıt şarttır:** kanıt cümlesi kaynakta birebir (tırnak/boşluk
normalize) geçmeli VE iki ad da o cümlede olmalı; değilse bağ atılır. Model yalnız
bölümde geçen sözlük kayıtları arasında bağ kurar; yeni adlar sözlüğe girmez,
raporlanır. Varsayılan zincir ücretsiz; Vertex YALNIZ `scripts/varlik_cikar.py
--model vertex/...` ile (kullanıcı kararı: geriye dönük doldurma Vertex kredisiyle).

**SPOILER varsayılan GİZLİ** (kullanıcı kararı): her bağ `ilk_bolum` taşır ve
yalnız KÜÇÜLÜR (daha eski kanıt bağı erken gösterir; geç kanıt geciktirmez).
`GET /api/book/{slug}/graph` konum verilmezse kitabın kayıtlı okuma konumunu
kullanır; tümü ancak `spoiler=true` ile. Model çıkarımı bölümleri SIRAYLA işler.

**Kalite kuralları** (`kalite_nedenleri`, inceleme listesine girer):
`sozcuk_karismalari` — bir sınıfın/rütbenin Türkçe sözcüğü o sınıfı içermeyen
kaydın karşılığında (`Winter Beast -> Kış Canavarı`: Canavar = Monster;
`Transcended Echo -> Yüce Yankı`: Yüce = Supreme; `Dread -> Dehşet` = Terror).
Sınıf/rütbe listesi GRAFİKTEN gelir (en az 2 bağ ya da profil dizisi — tek rün
satırı `Unknown`ı rütbe yapıyordu). Türkçe kök uzun sözcükte son harfi düşer, kısa
sözcükte tamdır (`düşm` kökü `düşman`ı yakalıyordu). `ad_tutarsizliklari` —
aynı kişinin takma/Gerçek Adları farklı politikada (Sunny/Sunless İngilizce,
`Lost from Light -> Işıktan Mahrum`). Ölçüm: 19 bulgu, modelin kaçırdığı üç
hatayı yakalıyor. Sözlük kaydı silinince bağları da gider; kitap birleştirmede
bağlar taşınır, çakışan uç hedefin kimliğine çevrilir.

Bakım: `scripts/varlik_grafigi.py --kitap X [--uygula] [--json graph.json]`
(sistem katmanı, API'siz) ve `scripts/varlik_cikar.py --kitap X` (kuru; `--calistir
--sinir N --rapor r.json` örnek, `--uygula --model ...` tüm kitap). Testler
`tests/test_varlik_grafigi.py`, `tests/test_varlik_cikarim.py`.

**Rün okuması genişledi (2026-10-07, kullanıcının örnekleriyle ölçülerek).**
* **Anlatımla bölünen bloklar.** Sonraki bölümlerde rün satırları ARASINA anlatım
  giriyor; düz paragraf bloğu kapattığı için Anı efsunları ve Sunny'nin nitelik/
  Görünüş satırları düşüyordu. Yalnız bloğa ÖZGÜ anahtarlar (`_ANI_ANAHTARLARI`,
  `_DURUM_DEVAM_ANAHTARLARI`) kapanan bloğu `ANI_ANLATIM_PENCERESI` (12) paragraf
  içinde yeniden açar. Tek başına `Rank:` AÇMAZ — başka şeyin rünü olabilir.
* **Efsun** (`efsunu`): üç biçim ("Memory Enchantments:", tekil "Enchantment:",
  düz "Enchantments:") + satır içi "[X] Enchantment Description:"; açıklama bağın
  KANITIDIR. 0 -> 49 bağ. `esya_turu` (Memory Type) `sinifi` DEĞİL: sınıf nesneleri
  kalite denetiminde sınıf sözcüğü sayılır.
* **Durum satırları:** Class, Aspect Rank (Görünüş düğümünün rütbesi), Aspect
  Abilities/Legacy, `kusuru` (Flaw), `ruya_capasi` (Dream Anchor).
* **Durum DEĞERLERİ** (`varlik_deger`, bağ değil): Shadow Cores/Fragments, Soul,
  Memory Tier, profilden "Görev"/"Tür". Yalnız DEĞİŞİMLER saklanır; güncel değer
  konumdan önceki en sonudur. Değer köşeli parantezin İÇİNDEN alınır (site filigranı
  satıra yapışıyordu); çıkarım değerleri baştan yazar.
* **Rün/elle bağ model bağını ezer** (`sistemle_celisenleri_reddet`): aynı çift için
  sistem ya da manual başka ilişki söylüyorsa model bağı reddedilir. Anının model
  kaynaklı "niteliği" efsuna çevrilir (`ani_niteliklerini_efsune_cevir`).

**Kitap profili sabit bağları** (`sabit_baglar`): rünlerde geçmeyen kesin bilgi —
Sunny'nin dört KENDİ gölgesi (`kendi_golgesi`; gölge kölelerinden AYRI) ve
Antarktika ekibi (`grubu` -> elle eklenmiş `Sunny's cohort`, `lideri` -> Sunny).
İlk bölüm nesnenin ilk geçişinden ya da 4. öğe olarak SABİT verilir (ekibin adı
metinde yok; altı ad 822'de birlikte sayılıyor).

**ANLAM DÜĞÜMLERİ** (`anlam_dugumleri`, kullanıcı bildirimi: "Saint gölgesi ile Aziz
rütbesi karışıyordu"). Tek sözlük kaydı iki varlığı adlandırıyorsa grafikte ikinci
düğüm `<kimlik>#<anlam>` olur; sözlük ve çeviri talimatı DEĞİŞMEZ. `taban_iliskileri`
(rütbe/unvan/rütbe merdiveni) tabanda kalır, geri kalan her bağ anlam düğümüne
gider. Seçim TEK yazma noktasında (`bag_ekle` -> `anlam_sec`) ve model çıkarımında
kategori denetiminden ÖNCE yapılır — ölçülen: tek düğümken Saint kategori sayılıyor,
gölgenin öldürdükleri "kategori özne olamaz" diye reddediliyordu. `baglar()` adı
TABAN kayıttan okur, `kaynak_anlam`/`hedef_anlam` döndürür; sözlük silme ve kitap
birleştirme anlam düğümlerini kapsar. Saint'in biçim adları (Stone/Marble/Shadow
Saint) kullanıcı kararıyla İngilizce.

**ÖBEKLER** (`obek_siniflari`, saklanmaz, grafikten türer): kişi · kendi gölgesi ·
yaratık · yer · grup · Anı · efsun · Görünüş · yetenek · nitelik · kategori. Sözlük
`tur`u yalnız TABAN — yaratıklarda tutarsızdı (diger/kisi/nesne karışık). Kural
SIRASI load-bearing ve her biri ölçülmüş bir yanlıştan: bağdan gelen kesin sınıf
sözlük türünden önce (Shadow Slave sözlükte "rutbe") · gölge kölesi/Yankı kişi
kuralından önce (Saint bir Anı kullanıyor) · kişi kuralı yaratıktan önce (Sunny'nin
sınıfı Devil) · kişiden kişiye `lideri` grup yapmaz · Gerçek Ad/takma ad sahibinin
öbeğini alır.

**Boşluk bulucu ZAYIF çıktı, profil aracı yerini aldı.** Çift sorusu
(`scripts/varlik_bosluk.py`, ortak geçiş) 30 çiftte 1 bağ verdi: ilişki nadiren tek
çiftin birkaç cümlesinde açıkça söyleniyor ve çiftlerin çoğu ilişki listesine
sığmıyor. Toplu çalıştırma YAPILMADI. Ölçülen gürültü ve düzeltmeleri kalıcı: bileşik
adın parçaları (`Mantle of the Underworld`) ayrı çift sayılmaz, bileşik ad içindeki
anma üçüncü varlıkla çift kurmaz, örnek cümleler ilişki ipucu taşıyanlardan seçilir.
**Varlık profili** (`scripts/varlik_profil.py --ad X | --obek yaratik`,
`varlik_cikarim.varlik_profili_sor`): tek varlığın kitap boyunca ipuçlu cümleleri
(EŞİT ARALIKLI — en erken 40'ı almak uzun süre geçen varlığı ilk bölümlere
hapsederdi). Kanıt doğrulaması çift sorusuyla ORTAK (`_kanitli_coz`). Sözlükte
olmayan cins tür ("technician") kanıtlıysa "Görev" (kişi) / "Tür" değeri olur.
Ölçüm (Vertex, 2026-10-07): ekip 6 kişi -> 2 görev; yaratık 42 -> 11 bağ; yer 58 ->
20 bağ. Elle incelemede anlık sahne ve söylenti `bulundugu_yer` olarak geliyor,
model aynı soruya her seferinde aynı cevabı vermiyor — sonuçlar `aday` yazılır,
incelenmeden onaylanmaz.

**ÇİFT ANLAMLI AD İPUCU: kod var, okuma akışına BAĞLI DEĞİL** (2026-10-07, Vertex A/B).
Genel mekanizma: sözlükte ek anlam "bu bir ad" diye işaretlenir (`sozluk_anlam.ad_mi`,
`etiket`, `ilk_bolum` — prompt'a girmez) ya da kitap profilinde tanımlanır; grafik ikinci
düğüm açar, `anlam_ayirici` geçişleri `taban`/`anlam`/`belirsiz` diye sınıflar, rütbe
sözcükleri o kitabın grafiğinden gelir (`varlik_grafigi.ceviri_anlamlari`).
`translate_chapter(anlamlar=, bolum_no=)` verilirse talimata paragraf numaralı ipucu girer;
verilmezse talimat bayt bayt aynıdır. Ölçüm (10 bölüm, iki anlamın da en çok geçtiği,
`vertex/gemini-3.6-flash`, düşünme açık): ipuçsuz gölge 38/40 rütbe 20/21, ipuçlu
39/40 · 21/21, oran farkı yok. AMA "hata"ların ikisi SINIFLAYICI hatasıydı ("one to
Saint", "that handsome Saint") ve ipuçlu kolda model YANLIŞ İPUCUNA UYDU. Yani düşünme
açık model ayrımı zaten yapıyor; ipucu kazanç getirmiyor, sınıflayıcının hatasını
çeviriye taşıyor. **Ders: yanlış olabilecek bir deterministik karar talimata KURAL
olarak girmemeli; doğru yeri çeviriden SONRAKİ denetimdir** (işaretler, düzeltmez).
Sınıflayıcı Saint için kitap üzerinde rütbe 25/25, gölge 25/25 ölçüldü (iki hata
sonradan kapandı). Saint kuralı şimdilik profilde; sözlük ek anlamına taşımak Saint'in
talimat satırını değiştirir (koşula BAŞKA ANLAM eki) — ölçmeden yapılmadı.

## Bilgi grafiği FAZ 1 (2026-10-07; denetim + kullanıcı onaylı plan)

Mimari YENİDEN TASARLANMADI; SQLite, `glossary.kimlik`, tek yazma noktası `bag_ekle`,
kanıt doğrulaması ve sözlük kapısı aynen duruyor. Faz 2 (olay/gizem tablosu, embedding,
grafik bağlamının çeviriye girmesi) Faz 1 ÖLÇÜLMEDEN başlamaz.

* **İKİ SAAT, karıştırma.** `varlik_bag.ilk_bolum` = **learned_at** (okurun öğrendiği
  bölüm) ve SPOILER süzgecinin TEK ölçütüdür. `gecerli_baslangic`/`gecerli_bitis` =
  hikâye kronolojisi; NULL = BİLİNMİYOR ("ilk_bolum'da başladı" ya da "hâlâ doğru"
  VARSAYILMAZ). `bitis_ogrenildigi` bitişin öğrenildiği bölümdür ve o da süzülür:
  250'deki okura 301'de biten dostluk "bitti" görünmez (`_zaman_alanlari`).
* **BİLGİ DURUMU** (`durum_bilgisi`, İngilizce makine değerleri: confirmed /
  strongly_implied / believed / rumor / uncertain / disproven / deception) iş akışı
  `durum`undan (aday/onaylandi/reddedildi) AYRIDIR. Göç eşlemesi: rün (`sistem`) ve
  elle (`manual`) -> confirmed; model bağları NULL (değerlendirilmemiş — incelenip
  onaylanmış olsalar bile "anlatıcı mı karakter mi söylüyor" ayrımı yapılmadı).
* **ÇÜRÜTME SİLMEZ.** `curutuldugu_bolum` (bağ ve değer): eski iddianın durumu
  değişmez, okur bölümü >= çürütme bölümüyse `disproven` GÖRÜNÜR (`_etkin_durum`).
  `deger_yaz(..., durum_bilgisi="confirmed")` farklı değerli çürütülebilir eski
  satırları kendiliğinden işaretler. Sorgular: `degerler` ("şu an"), `deger_gecmisi`
  ("okur X'te neye inanıyordu").
* **KAPANMA yalnız bildirilince:** `ILISKILER[..]["tekil"]` (aynı öznenin eski değeri)
  ve `["kapatir"]` (bugün yoldasi <-> dusmani). Yalnız ONAYLI bağ kapatır (gürültülü
  aday bir dostluğu bitiremez); `bag_durumu(..., "onaylandi")` da tetikler.
* **Değer kökeni:** `varlik_deger.origin`; sistem çıkarımı YALNIZ `origin='sistem'`
  değerleri yeniden kurar. Ölçülen hata: eskiden kitabın bütün değerlerini siliyordu
  ve profil aracının "Görev" değerleri (Kim, Samara) kayboluyordu.
* **SÖZLÜK SPOILER SÜZGECİ** (`glossary.gorunur_sozluk`, GET ve terim döndüren yazma
  uçları): `first_chapter <= okur bölümü` (açık `konum`, yoksa okuma konumu; `spoiler=1`
  kaldırır). Koşul/tanımın bölüm kökeni `kosul_koken`/`tanim_koken` = {bolum, metin
  özeti}; metin değişince köken kendiliğinden geçersiz olur. **Kökeni bilinmeyen
  koşul/tanım süzülmüş görünümde GİZLİDİR** — `sozluk_gecmis` yalnız ZAMAN tuttuğu için
  eski metinlerin bölümü kurulamaz ve UYDURULMAZ. Elle yazılan koşul/tanım yazanın
  okuma konumunu köken alır. Sınırlamalar: karşılığın (`target`) kendisinin sonradan
  değişmesi süzülmez; `first_chapter` NULL kayıt görünür kalır
  (`scripts/sozluk_ilk_bolum.py` kaynaktan türetir — önbellek boşluğunda bölüm GEÇ
  çıkar, erken çıkamaz: güvenli yön).
* **SAINT (çift anlamlı ad) denetimi çeviri yolunda** (`translate._anlam_denetle_ve_onar`,
  terminoloji onarımından SONRA, hizalama şart). Sınıflayıcı yalnız ADAY seçer; onarım
  isteği yalnız o paragrafı + iki komşuyu + iki anlamı taşır ve kararı MODEL verir
  ("değişiklik yok" = çeviri korunur). Kabul: aynı denetimden geçer VE paragrafın geri
  kalanı korunur (`ANLAM_ONARIM_MIN_BENZERLIK`). Dize değiştirme YOK, bölüm yeniden
  gönderilmez. Sayaçlar `chapters.anlam_denetimi` (okura gösterilmez;
  `scripts/anlam_denetle.py --metrik`). Talimata ipucu olarak GİRMEZ (Vertex A/B).
* **Kimlik:** bulanık otomatik birleştirme YOK (yanlış birleştirme yinelenmeden
  tehlikeli). `scripts/kimlik_denetle.py` kanıt kalıplarını sayar (aynı cümlede geçmek
  kanıt değil) ve yinelenen ADAY raporu verir; birleştirmez.
* **Model yapılandırması:** `translate.PRIMARY_TRANSLATION_MODEL` +
  `FALLBACK_TRANSLATION_MODELS` (`DEFAULT_MODELS` bunlardan türer). Varsayılanı
  değiştirmek tek satırdır; `GET /api/settings/model` → `yapilandirma.etkin_zincir`.
  Çeviren model künyede (`chapters.model`); önbellek model değişince geçersizleşmez.

**Test tuzakları (ölçüldü):**
* **Simetrik ilişki testleri iki yönü de aramalı:** bağ kimliğe göre sıralanıp saklanır
  ve kimlikler rastgeledir — tek yön arayan test rastgele düşer (ölçüldü: 5 koşuda 4).
- **`page.wait_for_function` ASYNC yüklemi BEKLEMEZ** — dönen Promise truthy, anında geçer
  (`"async () => false"` 0,03 sn). Sunucu durumunu fetch ile bekleyen her iddia için
  `tests/tarayici/yardimci.js_bekle`. Statik tel tuzağı var. Yeni tarayıcı testini
  MUTASYONLA sına: bu projede ilk seferde geçen testlerin ikisi dişsiz çıktı.
- **Okuyucu dışındaki bölüm GET'leri `track=0` taşır** (indirme, kaynak getirme): yoksa
  sunucu okuma konumunu o bölüme taşır. `tests/test_konum_izleme_js.py` tutar.
- Commit'i pytest ÇIKIŞ KODUNA bağla; `| tail` zincirinde kod kaybolur.

## Kör nokta denetimleri (2026-10-16, plan `s-zl-k-defter-ve-eviri-snappy-wigderson.md` Faz A)

Mevcut denetimler (İngilizce kalan terim, kalıntı, kısalma, ret, kalite) kanıtlı
dokuz hata sınıfını GÖRMÜYORDU. Hepsi kitaptan bağımsız, API'siz ölçülür; kalibrasyon
sunucu DB kopyasında (SS 991 + RSSG 170 hizalı bölüm) yapıldı. Ham roman metni
raporlara girmez.

* **Ortak Türkçe eşleştirici** (`core/turkce_eslesme.py`): karşılığın çekimli hâli
  (ünsüz yumuşaması Kitap->Kitabı, Türkçe I/ı-İ/i katlama, tamlama çoğulu Oyuk Dağı ->
  Oyuk Dağları ve iyelik düşünce sertleşme Yaratığı -> Yaratıkları, "Kademe 2" ->
  "2. Kademe"). Karşılık arayan HER denetim bunu kullanır (anlam ayırıcı, defter,
  karşılık sapması, terim etkisi). Ünlü düşmesi (ağız -> ağzı) bilerek kapsam dışı.
* **Karşılık sapması** (`translate.karsilik_sapmalari`, künye `chapters.karsilik_sapmasi`):
  terim çevrilmiş ama kayıttan FARKLI Türkçeyle; İngilizce korunan çok sözcüklü adın
  Türkçeleşmesi de. İngilizce kalan terim BURADA sayılmaz (o `glossary_leaks`). Elenen
  sahte sınıflar: tek sözcüklü kaydın sıradan/cümle başı kullanımı, fiil kullanımı
  (`had Awakened`), daha uzun kayıt içinde geçiş (`Battle Master` içindeki `Master`),
  tek sözcüklü korunan kişi adı (zamirle anılabilir). Ham 2648 -> 702 paragraf (SS).
  Cilalama ve kalite onarımı YENİ sapma getiremez. Hedefli onarım VARSAYILAN KAPALI
  (`CEVIRI_KARSILIK_ONARIM=1`): sapmaların bir kısmı yanlış kayıttan geliyor, onarım
  hatalı kuralı metne basardı. **Hız:** paragraf x kayıt döngüsü desen önbelleği + ucuz
  alt dize ön süzgeci ister; onsuz SS'de dakikalar sürüyordu (şimdi bölüm başı ~0,02 sn).
* **"Farklı karşılık" şüphesi** (`sozluk_kapi.karsilik_supheleri`, inceleme nedeni
  `karsilik_suphesi`): künye aday seçer, bugünkü ölçütle yeniden ölçülür; ağır hesap
  önbelleğinde AYRI parça ve imza.
* **Sayı/ölçek** (`core/sayi_denetimi.py`, künye `chapters.sayi_uyumsuzlugu`): 10+ rakam,
  hundred/thousand/million/billion, belirsiz çokluk. Onarım VARSAYILAN AÇIK
  (`CEVIRI_SAYI_ONARIM=0` kapatır), kabul katı. Elenen sahte sınıflar: `dozen` (yaklaşık
  ifadeye döner), ekli sayı sözcükleri (yüzden, milyarımız), "bin bir" kalıbı, abartı
  (a thousand times -> binlerce kez), binlik virgül, aralık (altmış yetmiş milyon),
  rakam + ölçek. SS 147 -> 8, RSSG 79 -> 5. Ad (künye) çakışması YOK: inceleme nedeni
  `sayi_uyumsuzlugu` tekil/çoğul anlamındadır, künye sütunu sayı anlamında — ayrı ad alanı.
* **Terim etkisi bölüm durumu** (`pipeline._karsilik_durumu`): `guncel | eski | ingilizce |
  farkli`; eski karşılıklar sözlük geçmişinden. Arayüz varsayılan seçimi buna bakar.
* **Hizalama onarımı** (`CEVIRI_HIZALAMA_ONARIM=0` kapatır): hizalanmayan parça bir kez
  daha çevrilir; yeni hâl ancak hizalanır VE kısalmamışsa alınır.
* **Terim alanı onarımı** (`CEVIRI_TERIM_ALANI_ONARIM=0` kapatır, 2026-10-17): yanıtta
  `detected_names`/`detected_terms` alanları HİÇ yoksa (`_parse_response` → `alan_eksik`)
  parça bir kez daha çevrilir. Yeni hâl ancak alanları taşır, kısalmamış ve ilkinden kötü
  hizalanmamışsa alınır: terim ile metin aynı yanıttan gelmeli. "Alan var ama boş" meşrudur.
  Vaka: SS #1021'de alanlar yoktu, öldürülen Dehşet'in adı sözlüğe hiç önerilmedi. Kalan
  eksik parça sayısı sonuçta `terim_alani_eksik`, çeviri izinde ve günlükte (uyarı).
  Analiz yolu (`CEVIRI_ANALIZ`) terim listesini zaten istemez; orada işaret düşürülür.
* **Zamir belirsizliği** (`core/zamir_denetimi.py`): YALNIZ ÖLÇÜM, akışa bağlı değil.
  SS 145 paragraf (%0,26), RSSG 0; isabet örneklenmeden onarım yazılmaz.
* **Sözlük dışı kayma** (`core/sozluk_kayma.py`, `scripts/sozluk_kayma.py`): çekimler
  köke toplanır, ikinci karşılık >= %8 VE >= 3 geçiş. SS: Captain, Teacher, Knight,
  Description; RSSG: Domain, Inheritance, Hall. `--uygula` otomatik ADAY yazar (kapı +
  bekleme + doğrulama).

* **Yabancı alfabe** (`translate.alfabe_kalintisi` + `_alfabeyi_onar`, künye
  `chapters.alfabe_kalintisi`, 2026-10-23): model doğru SÖZCÜĞÜ üretiyor ama YANLIŞ
  ALFABEDE — Türkçe cümlenin ortasında tek sözcük başka yazı sistemine kayıyor
  (`Saniyeninสี่'te biri` #1110, `tespit할` #1107, `dehşet கலந்த` #1116, `едва` #957).
  Ölçüm (canlı önbellek + `ceviri_arsivi`, 1384 bölüm): 14 bölüm (%1); argon 4/38,
  2.5-flash 6/70, vertex/3.6-flash 2/125, gemini-3.6-flash 1/479. Mevcut denetimlerin
  HİÇBİRİ göremiyordu: `ingilizce_kalinti` tokeni yalnız Latin harf sınıfını tarıyor
  (yabancı sözcük token olarak bile eşleşmiyor), `sozluk_ihlalleri` yalnız kayıtlı
  terimlere bakıyor, `uzunluk_orani` düz karakter sayımı. Ölçüt: Latin blokları
  (ASCII + Latin-1 + Ext-A/B + Ext Additional) DIŞI her harf — Türkçe şapkalılar ve
  Nguyễn/Łukasz gibi özel adlar meşru kalır. **Kaynakta da geçen harf sızıntı
  SAYILMAZ:** RSSG kaynaklarının 12 bölümünde `叮`/`卜` var (İngilizce metin Çinceden
  fan çevirisi), orada onarım turu işe yaramaz ve yalnız para harcardı. Onarım
  `_kalintiyi_onar` deseniyle TEK tur; aşama düğmesi YOK, çünkü sızıntı tam da ek
  aşamalar (cilalama/kalite) kapalıyken kalıcı önbelleğe giriyor — açıkken paragraf
  başka bir gerekçeyle modele ikinci kez gidip şans eseri düzeliyordu (#1107/#1110
  arşiv taslakları bunu gösteriyor).

Onarımların ortak kabul ilkesi MQM-APE'dir (Lu ve ark. 2025): hata ancak düzeltilmiş
hâl gerçekten iyileşmişse (ölçülen kusur azalmış, yeni sözlük ihlali / kalıntı /
sapma / yabancı alfabe yok, paragraf kısalmamış) düzeltilir; aksi hâlde özgün metin
kalır.

## Okuma kaydı (2026-12-24)

- **Geçmiş** (`js/gecmis.js`, `GET /api/reading-log`): `reading_log` satırını istemci yazar. Çevrimdışı okunan bölüm
  cihazda bekler (`novellink:bekleyenOkuma`), bağlantı gelince okunduğu zamanla (`ts`) gider. Kitaptan silinen bölüm
  listede kalır ama açılmaz: açmak yeniden çevirtirdi.
- **Okundu / yeni** (`reading_log.bolumleri_isaretle`): "yeni" = kitap okunmaya başladıktan sonra, son 7 günde gelmiş ve
  okunmamış bölüm. Geliş anı `chapters.eklendi`dir; `created_at` her yazımda tazelenir. Önceden ısıtılan sıradaki bölüm
  de okunana dek "yeni" görünür.
- **Bekleme** (`okuma-hizi.js` `beklemeBaslat`, `reading_wait`): okurun ekrandayken bölümün gelmesini beklediği süre; akışa
  eklenen bölümde yalnız yükleniyor satırı görünürken işler. 2 sn altı yazılmaz. Çeviri mi, yavaş ağ mı ayrılmaz: hazır
  bölümün gelişi yavaşsa o da girer. Özet ölçümün başladığı günden sayılır, aynı günlerin okuma süresiyle yan yana verilir.
- **Ayarlardaki Durum** (`GET /api/settings/durum`, `js/durum-yardimci.js`): "Son kontrol" sunucunun bu cihaza en son yanıt
  verdiği andır; siteleri yeni bölüm için yoklayan bir iş YOK.
- **Kitap ekle** tek alandır (`js/ekle-yardimci.js` `girdiyiCoz`): boşluksuz tek adres bağlantı, gerisi metin.

## Ortam değişkenleri (`.env`, kök dizinde)

| Değişken | Zorunlu | Ne işe yarar |
|---|---|---|
| `GEMINI_API_KEY` | Evet | Zincirin BİRİNCİ anahtarı (yalnız yeni çeviri için; cache isabeti gerektirmez) |
| `GEMINI2_API_KEY` | Hayır | İKİNCİ anahtar: birincinin kotası dolunca (429) aynı MODELDE devralır. Yoksa sessizce atlanır. Ad esnek — `GEMINI_API_KEY_2` / `GEMINI3_API_KEY`… da tanınır, sıra addaki sayıdan gelir. **Kota PROJE başına olduğu için ayrı bir Google Cloud projesinden alınmadıkça hiçbir şey kazandırmaz** |
| `SANDBASE_API_KEY` | Hayır | Seçilebilir `sandbase/deepseek/deepseek-v4.1-flash:free` (sandbase.ai, ÜCRETSİZ). Varsayılan zincirde yok, YALNIZ okuyucudan seçilince. Yoksa seçenek anahtarsız sayılıp atlanır |
| `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` | Hayır | Seçilebilir Cloudflare Workers AI modelleri (Qwen 3.8 27B, Gemma 4 26B; ücretsiz günlük kota). İkisi birlikte gerekir; biri yoksa seçenekler anahtarsız sayılıp atlanır |
| `NVIDIA_API_KEY` | Hayır | Seçilebilir NVIDIA modelleri: Kimi K3.1 Pro, Nemotron 3 Ultra, GLM-5.3 Flash, Step 5, Qwen4 35B, Inkling 2 Small (build.nvidia.com, ÜCRETSİZ, kartsız). Zincirde NVIDIA halkası yok (`z-ai/glm-5.3` 2026-12-11'de çıktı). Yoksa seçenek sessizce atlanır |
| `VERTEX_PROJE` | Hayır | Vertex halkası (`vertex/gemini-3.6-flash`) için Google Cloud proje kimliği. **ÜCRETLİ** (deneme kredisinden düşer), YALNIZ okuyucudan seçilince. Sır değil — kimlik VM servis hesabı. `VERTEX_KONUM` boşsa `global`. Yoksa halka sessizce atlanır |
| `CLAUDE_API_KEY` | Hayır | Claude halkaları (`claude-haiku-4-5` · `claude-sonnet-5`). **ÜCRETLİ** ve YALNIZ okuyucudan açıkça seçilince kullanılır — ücretsiz zincir asla buraya inmez. `ANTHROPIC_API_KEY` de tanınır (SDK'nın kanonik adı). Yoksa halka sessizce atlanır |
| `FETCH_HTTP_FIRST` | Hayır | `0` → düz HTTP yolunu KAPAT, doğrudan tarayıcıya düş. **ACİL ÇIKIŞ**; varsayılan açık. Bölüm sayfalarında CF koruması yok, düz HTTP 1 sn'de çekiyor (tarayıcı yolu aynı bölümde 68 sn) |
| `FETCH_PROXY` | Hayır | Çekimi residential proxy üzerinden çıkarır (`http://kullanıcı:parola@host:port`; parolada `@` varsa `%40` diye yüzde-kodla). Bulut sunucuda **gerekmedi** — engel IP değil TLS'ti, `curl_cffi` çözdü. Sigorta olarak durur |
| `FETCH_BLOCK_ASSETS` | Hayır | `1` → TARAYICI yolunda resim/font/medya indirilmez. `script`/`stylesheet` ASLA engellenmez (CF challenge JS ile çözülür). Manga etkilenmez (`_extract_html`'den geçmez) |
| `FETCH_CDP_URL` | Hayır | Örn. `http://127.0.0.1:9222` → sert CF için gerçek Chrome'a bağlan. Bulut sunucuda BOŞ (gerçek Chrome yok) |
| `FETCH_HEADLESS` | Hayır | `0` → görünür pencere (CF'i bir kez elle çözmek için) |
| `NOVEL_DB_PATH` | Hayır | Test/CI'da DB'yi geçici dosyaya yönlendirir |
| `CEVIRI_ANALIZ` | Hayır | `0` → çeviriden önceki ayrı analiz/özet çağrısını kapatır (eski yol). Kodda varsayılan açık, **canlıda kapalı** (2026-10-11): 8 bölümlük kör kıyasta anlama/akışa ölçülebilir katkısı çıkmadı, süreyi ~%70 uzatıyor (`reports/anlam-baglam-arastirma/RAPOR.md`) |
| `CEVIRI_STIL` | Hayır | `0` → analiz bağlamındaki kısa üslup talimatını kaldırır. Analiz kapalıyken etkisiz |
| `CEVIRI_BELLEK` | Hayır | `1` → tutarlılık belleği (`core/ceviri_bellek.py`): önceki 30 bölümün hizalı paragraflarından bu bölümdeki adları/hitapları taşıyan en fazla 10 kısa çift istemin başına konur. Varsayılan kapalı; kıyasta kazanç ölçülmedi |
| `CEVIRI_KALITE` | Hayır | `0` → kalite katmanını (bölüm denetimi + kanıtlı paragraf onarımı) kapatır. Varsayılan açık. Önce onarır (en çok 3 tur), onaramadığını son çare olarak işaretler; çeviriyi asla düşürmez (`docs/CEVIRI-KALITE.md`) |
| `CEVIRI_CILALA` | Hayır | `1` → Türkçe cilalama turu (`core/ceviri_cilala.py`): çeviriden sonra, kalite katmanından önce tek çağrıyla çeviri kokusu giderilir (anlam ve sözlük korunur; yeni sözlük ihlali/İngilizce kalıntı getiren ya da boyu tutmayan paragraf özgün kalır, hata çeviriyi düşürmez). Varsayılan kapalı. Ölçüm 2026-10-13 (`scripts/cilalama_kiyas.py`, 12 SS bölümü, cilalı+kalite : canlı): akıcılık 41-13, anlam 37-26, bölüm akışı 5-0; bölüm başına ≈+1 çağrı |
| `CEVIRI_OZET` | Hayır | `1` → bölüm özeti zinciri (`core/ozet_zinciri.py`, AI Novel Translation yöntemi): çeviriden önce tek çağrıyla bu bölümün kısa Türkçe özeti çıkarılır (girdi: önceki bölümün kayıtlı özeti + ilgili sözlük + bölüm); çeviri istemine yalnız bu bölümün özeti eklenir, özet `ozet_zinciri` tablosuna yazılıp sonraki bölüme gider. Yeni adlar sözlüğe otomatik yazılmaz. Varsayılan kapalı; ölçülmeden açılmaz |
| `SOZLUK_SIRADAN` | Hayır | `1` → büyük harfli sözlük kaydı parçada cümle ortasında hiç büyük harfle geçmiyorsa satırına `translate.SIRADAN_ISARETI` konur; model sıradan kelimeye büyük harfli terim basmaz ("armor" → "Zırhları" sınıfı). Varsayılan kapalı; bayrak kapalıyken prompt bayt bayt aynıdır |
| `SOZLUK_TERIM_OLCUTU` | Hayır | `1` → çeviri isteminde detected_terms ölçütü "adlandıran ve tutarlılık gerektiren ifade" olur (sıradan sözcük, sıradan çoğul ve kayıtlı terime sayı/unvan eklenmiş birleşim girmez) ve sözlük satırı türünü taşır (`Tier -> Kademe  [rütbe]`). Varsayılan kapalı; kapalıyken istem bayt bayt aynıdır. Canlıda AÇIK (2026-11-24, drop-in `sozluk-terim-olcutu.conf`). Ölçüm: `scripts/terim_olcutu_kiyas.py --o-anki` (5 bölüm: kapıya takılan aday 8 → 2, temiz 14 → 15, ihlal 1 → 0) |
| `CEVIRI_ISTEM_KURALLARI` | Hayır | `1` → sistem talimatına diyalog/anlatım ayrımı, ünlem ve yansıma sözcük karşılıkları, büyük/küçük harfin kaynağı izlemesi ve sistem/rün bloğu biçim kuralları girer; kısalma, terim alanı ve hizalama onarımında yeniden denemeye reddin sebebi söylenir (`translate._ret_notu`). Varsayılan kapalı. ÖLÇÜLDÜ (2026-11-24, 12 SS bölümü, 3.8 Flash, kör 2.5 Pro hakem; `reports/istem-kurallari-2026-11-24/RAPOR.md`): hedef hatalar taban yolda da yok, anlam/akıcılık/tutarlılık farkı gürültü tabanı (L2:L) içinde. Kullanıcı okurken kendisi denemek için canlıda AÇIK (2026-11-24, drop-in `ceviri-istem-kurallari.conf`; geri almak: dosyayı sil, `daemon-reload` + restart). Lakap ve aile adı politikası (`translate.LAKAP_AILE_KURALI`, 2026-11-24) bayraksızdır: çeviri, terim önerisi, sınıflama ve doğrulama aynı metni kullanır |
| `oneri_modeli` (ayar tablosu, ortam değişkeni değil) | Hayır | Sözlük "Öner" düğmesinin (`translate.suggest_term`) modeli: tanınan bir ad kayıtlıysa zincir onunla kurulur (`translate.oneri_zinciri`), boşsa seçili çeviri zinciri. Canlıda BOŞ (2026-12-23 okundu; Vertex hesabı kapandı). 2026-11-24 ölçümü: seçili Argon 429 + 3.6 Flash 503 iken öneri 18-72 sn sürüyor ya da düşüyordu. Ölçüm (3 terim): 3.8 Flash 1,5-2 sn doğru; 3.1 Pro önizleme ~5 sn aynı; 2.5 Pro ~5 sn ve Türkçe karşılığı vermedi. Canlı uçta yeniden başlatma sonrası ilk çağrı ~30 sn (soğuk Vertex istemcisi), sonra 3-4 sn |
| `dogrulama_modeli`, `sozluk_otomatik_dogrulama` (ayar tablosu) | Hayır | Sözlük doğrulamasının (`sozluk_dogrulama.cevirinin_zinciri`) modeli: tanınan bir ad kayıtlıysa zincir onunla, boşsa seçili çeviri zinciri; canlıda `abonelik/claude-opus-5-6` (2026-12-23 okundu; ayrı model gerekçesi 2026-12-07: Argon'la 7 günde 89 çağrının 43'ü 429). `sozluk_otomatik_dogrulama=0` çeviri akışının kendiliğinden başlattığı doğrulamayı (bölüm sonrası arka plan + bölüm öncesi senkron) kapatır; yeni otomatik terim doğrulanmadan bekler (önce-bekleme: istemde yok), elle "İncelenecekleri doğrula" çalışır. Düğme inceleme listesinde (`POST /api/settings/sozluk-dogrulama`). **İnceleme modu:** liste açıkken istemci 30 sn'de bir `POST /glossary/inceleme` yoklar; sunucu bu sürede otomatik işi başlatmaz (senkron yol da atlar), son yoklamadan 75 sn sonra mod biter. İstemci arka plandan gelen listeyi çizmez, "Liste değişti — Yenile" çıkarır; kullanıcının kendi kararının sonucu her zaman çizilir |

Sunucuda bu bayraklar `.env` yerine systemd ek dosyasıyla verilir
(`/etc/systemd/system/novel-cevirmen.service.d/*.conf`, `Environment=AD=değer`):
uygulama `.env`'i `load_dotenv(override=False)` ile yükler, systemd'nin verdiği değer kazanır.
Bayrağı değiştirmek `.env`e dokunmayı gerektirmez; `daemon-reload` + servis yeniden başlatma yeter.
Kollar arası kör kıyas: `scripts/anlam_kiyas.py` (`hazirla` → `calistir` → `yargila` /
`yargila-bolum` → `ozet` / `ozet-bolum`); kollar `KOLLAR` sözlüğündeki bayrak kümeleridir.
**Karakter defteri** (2026-12-07 kullanıcı kararı: canlı işçi, Defter ekranı, çeviri kartı
`CEVIRI_GRAFIK`, hitap onarımı ve wiki araştırması KALDIRILDI; "kullanışlı değil, boşuna çeviri
istemi harcıyor"). Kalan: elle çalışan çıkarım betiği ve topladığı tablolar (`defter_iddia`,
`varlik_bag`…); sözlük incelemesi takma ad/tür önerisini bu tablolardan okur
(`karakter_defteri.sozluk_nedenleri`, `/defter/takma-ad`). Yeni bölüm artık defterden geçmez.
Pilot/doldurma: `scripts/karakter_defteri.py` (`--kuru`, `--taban`,
`--pilot N --calistir`, `--from/--to --es K --calistir`, `--uzlastir`, `--metrik`, `--ornek`).
Bölümler bağımsız işlenir (N−1 zinciri yok), paralel koşar. Bağlar `varlik_bag`a yalnız
`aday` yazılır; hitap tablosu geçmiş çeviriyi ölçer, elle karar (`defter_hitap_karar`) üstündür.
`hitap_uyumu` (ölçüm) gruba hitabı (`cogul`/`belirsiz`) SAYMAZ: çoğul "siz" tekil çiftin "sen"iyle
çelişki değildir (2026-10-15, eski işaretlerin ~%63'ü bu yanlış alarmdı).

**BAŞLIKSIZ RÜN SATIRLARI** (2026-10-15, kullanıcı bildirimi: "848'den sonra gölge parçası
güncellenmedi"). Sonraki bölümlerde Sunny rün listesini `Name:` başlığıyla AÇMADAN tek satıra
bakıyor ("Shadow Fragments: [870/4000]."); çözücü bunları atıyordu. 995 bölümlük tarama ~120
atlanan satır buldu. Kurallar (`varlik_grafigi.sistem_baglarini_bul`), hepsi "yanlış sahip, eksik
kayıttan kötüdür" ilkesiyle: sayacın sahibini PAYDA söyler (`_sayac_sahibi`; Sunny 1000 x çekirdek,
Saint 200, Nightmare 300) ve tablo bölümler arasında taşınır (`paydalar`; tek bölüm akışı onu
defterden/`varlik_deger`den okur); başlıksız küme ("Aspect: [Shadow Slave].") bölümün son
`Name:`/`Master:` öznesine, yoksa ana karaktere gider (`Rank`/`True Name`/`Class` hariç); Anı/
gölge/yankı blokları da o özneye aittir (353: Nephis'in Nameless Sun'ı Sunny'ye yazılıyordu);
başlıksız efsun satırı satıra EN YAKIN paragrafta adı geçen TEK bilinen Anıya gider. Gölge
yetenekleri, Death Charge / Vanquished Foes / Nightmares required sayaçları ve köşeli
"[Shadow Fragments: 14/1000]." biçimi de okunur. Tarama yeniden: `sistem_baglarini_bul`u her
bölümde çalıştırıp `_RUN_SATIRI`na uyan satırın değerinin çıktıda olup olmadığına bakmak.

`OPENROUTER_API_KEY` · `MISTRAL_API_KEY` · `GROQ_API_KEY` · `CEREBRAS_API_KEY` 2026-09-02'de
ARTIK OKUNMUYOR (Gemini dışı sağlayıcılar kaldırıldı). `.env`'de kalmaları zararsızdır ama
hiçbir işe yaramaz.

**Anahtar kapısı ANAHTAR HAVUZUNA bakar** (2026-09-02, `translate.ceviri_anahtari_var_mi`).
Eskiden `if not api_key` diye sorulup "GEMINI_API_KEY ayarlı değil" hatası veriliyordu; ikinci
anahtar yalnız `.env`'de durabildiği için bu, pekâlâ çalışabilecek bir kurulumu sebepsiz
reddederdi. Gemini istemcisi ayrıca TEMBEL kurulur (`translate._gemini_fabrikasi`):
`_generate_with_fallback` kurulmuş istemci değil FABRİKA alır, istemci ancak gerçekten
kullanılacağı anda kurulur — böylece hiç inilmeyen bir halka için anahtar zorunlu olmaz.
Zincirin TAMAMI anahtarsızlıktan düşerse hata mesajı "modeller meşgul" değil "API anahtarı
yok" der (yanlış teşhis kullanıcıyı beklemeye iterdi).

**Test tuzağı:** `server` importu `.env`i pytest sürecine yüklüyor, bu yüzden "anahtarsız
reddedilir" testleri anahtar değişkenlerini `translate.gemini_anahtar_degiskenleri()` ile
TÜRETİP döngüyle `delenv` etmeli. Adları tek tek yazmak, üçüncü bir anahtar eklendiğinde
testi sessizce geliştiricinin makinesindeki `.env`e bağımlı kılar.


`.env` git'e girmez (`.gitignore`); ikinci makineye elle kopyalanır — bkz. `KURULUM.md`
Şablon: `.env.example` (tüm değişkenler, değerler BOŞ). Ad `.env.ornek` DEĞİL —
güvenlik araçları `.env.<sonek>` desenini gerçek sır dosyası sayıyor ve yalnız
`.example/.sample/.template/.dist` soneklerini istisna tanıyor.

## Bulut sunucu (2026-09-12'den beri ASIL kurulum)

Backend **2026-12-10'dan beri AWS'de** 7/24 çalışıyor (Stockholm `eu-north-1`,
`t4g.small` Arm 2 çekirdek / 2 GB + 2 GB swap, 20 GB gp3, Ubuntu 24.04); ev bilgisayarı
devrede değil. Google Cloud deneme süresi 2026-12-11'de bitti ve hesap yükseltilmedi;
eski e2-micro tailnet'te `novel-cevirmen-eski` adıyla, servisi KAPALI durur. Erişim
`https://novel-cevirmen.<tailnet>.ts.net` (Tailscale, **tailnet-only** — `funnel`
KULLANILMAZ, proje kişisel kullanım için dışarıya kapalı kalmalı). Servis systemd
(`novel-cevirmen.service`): açılışta başlar, çökerse kalkar.

**AWS ücretsiz plan ŞARTLARI:** makine ücretsiz DEĞİL, Free Tier kredisinden düşer
(~18 $/ay: makine 0,0172 $/sa + genel IPv4 + disk). Plan 2027-06-10'da ya da kredi
bitince sona erer ve hesap KAPANIR (veri 90 gün tutulur) — o tarihten önce taşınmak
gerekir. CPU kredisi `standard` (unlimited'a çevirme, kredi yakar). Kredi/kalan süre:
`aws freetier get-account-plan-state --region us-east-1`. Güvenlik grubu
`novellink-ssh` yalnız ev IP'sinden 22'ye izin verir; 8000 dışarıya kapalıdır.

**SUNUCU TEK KAYNAKTIR.** `cache/chapters.db` sunucuda yaşar ve orada büyür: yeni
bölümler, sözlüğe OTOMATİK eklenen terimler, okuma konumu. Ev makinesindeki kopya
taşındığı gündeki hâlinde donmuştur. Yerel `start.bat`'ı BAŞLATMA — iki ayrı
kütüphane, iki ayrı okuma konumu ve iki ayrı sözlük oluşur. Gerçek vaka
(2026-09-12): `Saints -> Azizler` kaydı yalnız SUNUCUDA oluştu (orada çevrilen bir
bölümden), yerelde hiç yoktu; sözlük onarımı iki yerde ayrı ayrı koşturuldu.
Sözlük/veri düzeltmeleri SUNUCUDA yapılır; yerel kurulum yalnız geliştirme içindir.

**ESKİ Google Cloud bedava katman şartları** (tarihsel; GCP'ye dönülürse geçerli):
* Ayda **1 adet** e2-micro; ikincisi ücretli.
* Bölge **us-west1 / us-central1 / us-east1**; başka bölge ücretli.
* Boot disk **`pd-standard`**, en fazla 30 GB. Konsol varsayılanı `pd-balanced`
  getirir ve o ÜCRETLİDİR — sürpriz faturaların en yaygın sebebi. İlk kurulumda
  tam bu tuzağa düşüldü, VM silinip `--boot-disk-type=pd-standard` ile yeniden
  oluşturuldu.
* Egress ayda 1 GB bedava. Ölçülen kullanım ~50-100 MB/ay (bölüm başına ~15-20 KB),
  yani sınırın çok altında. İSTİSNA: `cache/media` (içe aktarılan kitaplar) Service
  Worker'a girmez, her erişimde egress yakar — o yüzden sunucuya hiç taşınmadı.

Fatura hesabında **10 TRY bütçe uyarısı** kurulu (%50 ve %100 eşiği). Bu projede
"sessizce paraya dönen arıza" dersi bir kez ödendi (OpenRouter `:free` soneki);
gürültüsüz fatura riskine karşı gösterge şart.

Sunucuya Chromium KURULMADI (AWS'de de): düz HTTP yolu yeterli; 2 GB RAM'de bile
Chromium sıkışık. Yani tarayıcı yedeği bu sunucuda FİİLEN yok — düz HTTP kapanırsa (site CF'i
bölümlere yayarsa) ayrı bir çözüm gerekir, `playwright install chromium` tek başına
yetmeyebilir.

**Dağıtım `git pull`'dur, `scp` DEĞİL** (2026-09-12, kullanıcı kararı). Kod
`github.com/omerek01/novel-cevirmen` (ÖZEL depo) üzerinden gider. AWS sunucusunda
TEK çalışma ağacı var: **`~/novel-cevirmen`, `roman-baglam` dalı**; `.venv`, `.env`
ve `cache/` da onun içinde. (GCP'deki ikinci ağaç `~/novel-cevirmen-sozluk` ve onu
gösteren `sozluk.conf` taşınmadı.) Kuşkuda `systemctl cat novel-cevirmen | grep -E
"WorkingDirectory|ExecStart"` son satırına bak. Sunucu depoya SALT-OKUNUR bir
**deploy key** ile bağlanır (`~/.ssh/novel-cevirmen-deploy`, `~/.ssh/config`'te
`github.com` kaydı): sunucuda yazma yetkisi olan bir token durmaz, ve anahtar
yalnız BU depoyu açar. Erişim `ssh -i ~/.ssh/novellink_aws OMEREK@novel-cevirmen`
(Tailscale MagicDNS adı; IP `100.127.103.26`). `-i` ŞART: başka anahtar kabul edilmez.
Tailscale çökerse yedek yol genel IP'dir (yalnız ev IP'sinden açık; makine durdurulup
başlatılırsa değişir: `aws ec2 describe-instances --filters Name=tag:Name,Values=novel-cevirmen`).

```bash
ssh -i ~/.ssh/novellink_aws OMEREK@novel-cevirmen 'cd ~/novel-cevirmen && git pull --ff-only && sudo systemctl restart novel-cevirmen'
```

Dört kural:
* **Şema değiştiren sürümden ÖNCE sunucu DB'sini yedekle** (`cp cache/chapters.db
  cache/chapters.db.yedek-<tarih>`; WAL açıkken `sqlite3 ... ".backup ..."` daha
  güvenli). Göçler tembel ve eklemelidir ama ilk bağlantıda canlı veriye yazar.
* **Restart'tan ÖNCE süren çeviri var mı bak** (`canli-dagitim` becerisinin betiği bakar). Restart o an
  çevrilen bölümü öldürür; toplu iş kaldığı bölümden sürer ama **uçuştaki ön ısıtma (prefetch)** iş
  değil daemon thread'dir, `/job` onu GÖSTERMEZ. API modelleri `api_olay`'dan, **abonelik modelleri
  yalnız uygulamanın alt süreçlerinden** (`pgrep -P <MainPID>`) görünür: `api_olay`'a yazılmazlar.
  Vaka 2026-10-19 (#1043): deploy restart'ı süren ısıtmayı öldürdü, okur 6 dk bekledi.
* **Yalnız `app/web/` değiştiyse restart GEREKMEZ** — statikler her istekte
  diskten okunuyor. Python değiştiyse gerekir (süreç açılışında yükleniyor).
  Açılış e2-micro'da ~8 sn sürer; hemen atılan `curl` 000 döner, panik etme.
* **`cache/`, `.env`, `.venv/` takip EDİLMEZ** (`.gitignore`), yani `git pull`
  ve hatta `git reset --hard` onlara dokunmaz — takipsiz dosyalar silinmez.
  Yine de `--hard`'a geçmeden önce `git reset` (MIXED) + `git diff
  --ignore-cr-at-eol` ile gerçek farkı gör: sunucuya elle konmuş bir düzeltme
  varsa sessizce kaybolur. (Dosyalar scp ile gittiği için sunucuda CRLF, repoda
  LF — satır sonunu yok saymazsan HER dosya "değişmiş" görünür.)
(Tailscale ile 7/24 sunucu kurulumu ve sorun giderme).

### Günlük yedek (2026-12-23)

Kullanıcı kararı: yedek ev bilgisayarında durur, yenisi alınınca eskisi silinir (tek kopya).
`Calismalarim\novel-cevirmen\yedek\chapters-<tarih>.db`; son denemenin sonucu aynı klasörde `durum.txt`.
Yalnız veritabanı alınır; `.env` anahtarları ve `cache/media` yedekte YOK.

- Windows Görev Zamanlayıcı'daki "Novel Cevirmen yedek" görevi `scripts/yedek_al.py`yi saatte bir çalıştırır; son
  yedek 20 saatten yeniyse hemen çıkar. Tailscale kapalıyken alamaz, açılınca telafi eder. 3 günden uzun süre
  alınamazsa ekranda uyarı penceresi çıkar. **Betiğin ya da `.venv`in yeri değişirse görevi de güncelle.**
- Yenisi inip `integrity_check`ten geçmeden eskisi silinmez. Bölüm ya da terim sayısı %10'dan çok azalmışsa eskisi
  `-saklandi` adıyla kalır ve silinene dek günde bir uyarı çıkar (kayıplı hâl sağlam yedeğin yerine geçmesin). Küçük
  bir kitabın silinmesi bu eşiğe takılmaz: yanlış silme ertesi yedekten önce fark edilmeli.
- Sunucudaki 5 eski elle alınmış veritabanı kopyası silindi (kullanıcı onayı, 2026-12-23). `~/novellink-yedek-20261210`
  klasörü ve arşivi DURUR: yalnız veritabanı değil, sunucu ayarları, anahtarlar ve geri yükleme rehberi de içinde.
- Geri yükleme (2026-12-23'te yedeğin kopyası uygulamayla açılarak denendi; sunucuda denenmedi): dosyayı sunucuya
  `cache/geri.db` adıyla kopyala, servisi durdur, `chapters.db`yi `-wal` ve `-shm` dosyalarıyla BİRLİKTE başka klasöre
  taşı (`-wal`de henüz işlenmemiş son bölümler olabilir), `geri.db`yi `chapters.db` yap, servisi başlat.

### Abonelik modelleri (2026-12-22)

`abonelik/…` modelleri API yerine sunucudaki iki programı çalıştırır (`_abonelik_uret`, `_agy_uret`). Yedeksizdir:
limit dolarsa çeviri durur ve sebebi yazar, toplu iş bekler (`paused`). Kalite denetimi ve paragraf onarımı
ücretsiz modele iner, cilalama atlanır. Kullanıcı, aboneliğiyle yapılabilen adımlara API ücreti ödemek istemiyor.
Abonelik çağrıları `api_olay`'a yazılmaz: "API durumu" ekranı ve aşama süreleri onları göstermez.

- **Claude** (Opus 5.6, Sonnet 5.6): `~/.local/bin/claude`. Anahtar `.env`de `CLAUDE_CODE_OAUTH_TOKEN`, bir yıl
  geçerli. Yenilemek: bilgisayarda `claude setup-token`, sonra sunucuda `~/claude-bagla.sh`.
- **Gemini** (4 Neon, Helium): `~/.local/bin/agy`, Google AI Pro. Yeniden giriş: sunucuda `agy login --no-browser`.
  Kota: `agy usage`. Araç yasağı `~/.gemini/antigravity-cli/settings.json` içindedir; eksikse Gemini çalışmaz.
  Google şartları `agy`yi "ham model vekili" yapmayı yasaklar; kullanıcı erişimin askıya alınabileceğini bilerek istedi.
- Windows'un `ssh`i anahtar dosyasını reddeder; giriş için `C:\Program Files\Git\usr\bin\ssh.exe -t` kullanılır.
- Bellek biterse site kapanmasın diye serviste `OOMPolicy=continue` var (`novel-cevirmen.service.d/oom.conf`).

## Test yazımı

Testler **çevrimdışıdır** — Playwright/Gemini çağıran endpoint'ler (`/api/chapter`,
bulk başlatma) test edilmez; saf fonksiyonlar (translate ayrıştırma, fetch nav çıkarımı),
SQLite roundtrip'leri ve ağ gerektirmeyen endpoint'ler (`TestClient`) kapsanır. `conftest.py`
`app/`'i `sys.path`'e ekler ve `NOVEL_DB_PATH`'i geçici DB'ye ayarlar (autouse), böylece
testler `from core import …` / `import server` yapabilir ve gerçek DB'ye dokunmaz.
