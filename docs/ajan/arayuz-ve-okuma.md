# Arayüz, PWA, çevrimdışı kayıt ve okuma

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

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

- **mimetypes düzeltmesi** (`server.py` başı): Windows kayıt defteri `.webmanifest`/`.svg`
  için yanlış Content-Type verir → Chrome PWA ikonu/manifesti reddeder; elle kayıt şart.
- **Tipli hata → `error_class`**: `server.py` hata yanıtlarında `error_class` döndürür
  (`CloudflareChallenge`/`OriginError`/`FetchError`/`TranslateError`); frontend kırılgan
  string-eşleştirmesi yerine sınıfa göre dallanır.
- **Seslendirme (TTS) bilinçle KALDIRILDI**: çevrimdışı indirmeyi bölüm başına dakikalara
  çıkarıyordu (her bölüm için ses üretimi). Geri eklenecekse indirme akışından TAMAMEN ayrı
  tutulmalı — "çevrimdışı indir" hiçbir koşulda ses üretimini beklememeli.

- **Künye rozeti `renderParagraphs`/`renderHtmlContent` SONUNDA çizilir**, `buildChapterEntry`
  içinde değil: iki render fonksiyonu da article'ı `.chapter-sep` dışında temizleyip yeniden
  kuruyor ve bölüm içi arama `renderParagraphs`'ı tekrar çağırıyor — yukarıda eklenseydi ilk
  aramada sessizce kaybolurdu.

- **Okunan bölümü çeviren şey prefetch'tir, okuma isteği değil**: bölüm açılınca
  `app.js:prefetchNext` → `POST /api/prefetch` → `get_or_translate(background=True)`
  bir SONRAKİ bölümü ısıtır. Kaydırıp oraya geçtiğinde artık önbellek isabetidir.
  Motor/politika değiştirirken bunu unutma: "okuma yoluna" uygulanan bir kural pratikte
  yalnız SOĞUK açılışa uygular, akışın gövdesi prefetch'ten gelir (Claude denemesinin
  ilk günü tam olarak buna takıldı — künyede beklenen motor bir türlü görünmedi).
  Telefon bölüm hazır olana dek ~10 dakika yoklar (2026-12-23; 60 sn'de bırakınca uzun süren çeviri telefona
  inmiyordu). Düşen ısıtma hemen yeniden başlamaz (`pipeline.isitma_beklet`): limitte ve iptalde 10 dk, öteki
  hatada 2 dk. Silinen kitabın bölümü, kitap yeniden eklenmedikçe ısıtılmaz (`SILINEN_ADRESLER`).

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
