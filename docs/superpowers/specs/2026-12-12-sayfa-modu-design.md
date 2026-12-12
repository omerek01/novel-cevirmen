# Sayfa modu: kitap gibi sayfa sayfa okuma

**Tarih:** 2026-12-12
**Durum:** Taslak, kullanıcı incelemesi bekliyor

## Amaç

Okuyucuya bugünkü dikey kaydırmanın yanında ikinci bir düzen eklemek. Bu düzende metin ekrana tam sığan sayfalara bölünür ve sayfalar yana kayarak geçer (Kindle gibi). Kaydırma modu olduğu gibi kalır; hangisinin kullanılacağı ayardan seçilir.

## Denemeden çıkanlar

Kararlar, canlı sunucuda atılacak bir deneme sayfasıyla (bölüm 2162) kullanıcının telefonunda denendi.

- **StPageFlip (kâğıt kıvrılması) bırakıldı:**
  - Telefonda kasıyor, kıvrılırken yazılar titriyor.
  - Tek sayfa görünümünde geri çevirmede kıvrılma görünmüyor; kütüphane kıvrılmayı ekranın dışında çiziyor.
  - Kısa dokunuşu saymıyor; ancak çeyrek saniyeden uzun basışı tıklama sayıyor.
  - Bırakınca sayfayı ancak köşe sırta kadar sürüklendiyse çeviriyor.
  - Bunlar kütüphanenin içinde. Son sürümü 2021'den, bakımı durmuş.
- **Kayarak geçiş seçildi:** Sayfalar yan yana dizildi, telefonun kendi yatay kaydırması ve sayfa durakları (`scroll-snap-stop: always`) kullanıldı. Akıcı çalıştı, her kaydırmada tam bir sayfa geçti.
- **Kenar dokunuşları tıklamayla değil işaretçi olaylarıyla:** Kısa ve kıpırtısız dokunuş `pointerdown`/`pointerup` ile ayırt edildi. Kaydırma başlarsa tarayıcı `pointercancel` gönderdiği için dokunuş ile kaydırma çakışmadı.
- **Satır yarım kalmadan sayfalamak mümkün,** ama sayfalar okuma yazı tipi (Literata) inmeden sayılırsa sayı eksik çıkıyor. Ölçüm ve konumlama yazı tipi indikten sonra yapılmalı.

## Kullanıcı kararları

- **Geçiş:** Yana kayarak (kıvrılma yok).
- **Bölüm sonu:** Son sayfadan sonra sonraki bölümün ilk sayfası gelir. Sonsuz okuma ayarına uyar.
- **İngilizce ve paragrafı yeniden çevirme:** Altta açılan bir kartta. Sayfa yerinde kalır, sayfa sayısı değişmez.
- **Sayfa modunda da çalışacaklar:** Sözcük seçip sözlük ya da kişi kartı açma, öbek modu, bölümde arama.

## Yaklaşım

| Seçenek | Ne | Sonuç |
|---|---|---|
| **A. Aynı metni CSS sütunlarıyla sayfalamak** | Okuyucunun bugünkü akışı (bölüm `article`'ları, `p[data-idx]` paragrafları) aynen kalır. Yalnız `#readerBody` sayfa genişliğinde sütunlara bölünüp yana kaydırılır. | **Seçildi.** Seçim, arama vurgusu, öbek, İngilizce, "Cümleye git" aynı paragraflar üzerinde çalışmaya devam eder. Sayfalamayı tarayıcı yapar; ayar ya da metin değişince kendiliğinden yeniden sayfalar. |
| B. Her sayfayı ayrı öğe olarak kurmak | Denemedeki gibi satırları ölçüp her sayfaya kendi paragraflarını kopyalamak. | Sayfaya bölünen paragraf DOM'da iki kez bulunur; seçim, arama, öbek ve vurgu her biri ayrıca uyarlanmalı. Ayar değişince her şey yeniden kurulmalı. |
| C. Ayrı, sade bir sayfa ekranı | Yalnız okuma; seçim, öbek, arama yok. | Kullanıcının istediği özellikler kaybolur. |

## Kullanıcının gördüğü

### Ayar

Ayarlar → okuma bölümünde **Düzen: Kaydırma | Sayfa**. Öteki okuma ayarları gibi cihaza kaydedilir (`settings.duzen`).

### Sayfa

- Ekran yüksekliğinde tek sütun. Genişlik bugünkü okuma genişliği (`--max`), kenar boşluğu ve punto ayarları aynen geçerli.
- Üst çubuk ve alt çubuk okurken gizli, sayfanın üstünde durur. Açılıp kapanmaları sayfa yüksekliğini değiştirmez, yani yeniden sayfalama olmaz.
- Altta küçük bir sayfa göstergesi var: "4 / 16" (bölüm içi).
- Geniş ekranda da tek sayfa, ortalı. İki sayfa yan yana yok.

### Gezinme

| Hareket | Sonuç |
|---|---|
| Yana kaydırma | Tek sayfa ileri ya da geri |
| Sağ %35'e dokunuş | İleri |
| Sol %35'e dokunuş | Geri |
| Ortaya tek dokunuş | Üst ve alt çubuğu açar ya da kapatır |
| Ortada paragrafa çift dokunuş | İngilizce kartını açar (kaydırma modundaki çift dokunuşla aynı hareket) |
| Uzun basış | Metin seçer; bugünkü sözlük ve kişi kartı akışı |
| → / boşluk / PageDown | İleri |
| ← / PageUp | Geri |

Seçili metin varken dokunuş sayfa çevirmez. `prefers-reduced-motion` açıksa sayfa kaymadan, anında geçer.

### Bölümler

- Her bölüm yeni bir sayfada başlar. Bölüm sonu künyesi bölümün son sayfalarında durur.
- **Sonsuz okuma açıkken:** Son 3 sayfaya gelince sonraki bölüm akışa eklenir ve kesintisiz devam edilir.
- **Sonsuz okuma kapalıyken:** Son sayfada bugünkü "Sonraki bölüm" düğmesi çıkar.
- İlk sayfadan geri gidince bugünkü "Önceki bölüm" kartı kendi sayfasında görünür. Önceki bölüm eklenince okunan sayfa yerinden kaymaz.
- Çeviri bekleme, canlı durum ("Gemma 4 31B · çeviri · 45 sn"), hata ve "Tekrar dene" kartları bölümün sayfasında aynen görünür.

### İngilizce kartı

- Paragrafa çift dokununca altta bir kart açılır. Kartta paragrafın İngilizcesi ve bugünkü "Yeniden çevir" önerisi var; öneri kabul ya da ret edilir. Bölümün İngilizcesi elde değilse bugünkü gibi bir kez yüklenir.
- Kart kapanınca okumaya devam edilir.
- Kabul edilen öneri paragrafı yerinde günceller. Paragraf uzayıp kısalırsa sayfalar yeniden dizilir, ama okunan paragraf ekranda kalır.
- Kaydırma modunda İngilizce bugünkü gibi paragrafın altına açılır; bu değişmez.

### Öteki özellikler

- **Öbek modu:** Kılavuz sayfanın sonuna gelince sayfa kendiliğinden geçer.
- **Bölümde ara:** Bulunan sonucun sayfasına geçer.
- **"Cümleye git" (kişi fişi):** Cümlenin sayfasına geçer ve vurgular.
- **Otomatik kaydırma (tempo):** Sayfa modunda kapalı, düğmesi gizli.

## Teknik tasarım

### Yerleşim

- Sayfa modunda `body`'ye `sayfa-modu` sınıfı eklenir. `#readerBody` yatay bir kaydırma kutusu olur:
  - sabit yükseklik (görünür ekran eksi güvenli alan),
  - `column-width` sayfa genişliği, `column-gap`, `column-fill: auto`,
  - `overflow-x: auto`, `scroll-snap-type: x mandatory`,
  - `touch-action: pan-x` (dikey kaydırma ve çift dokunuşta yakınlaştırma kapanır, dokunuş gecikmesi olmaz).
- **Sayfa durakları:** Sütunlar öğe olmadığı için kendileri kaydırma durağı olamaz. Her sayfanın başına görünmez, dokunulmaz bir durak öğesi (`.sayfa-duragi`, mutlak konumlu, `scroll-snap-align: start; scroll-snap-stop: always`) konur. Akış değişince durakların sayısı güncellenir: bölüm eklenince, yeniden çizimde, ayar değişince, ekran döndürülünce.
  - Bu, tasarımın en riskli varsayımı. Uygulamanın ilk adımı bunu gerçek okuyucuda denemek.
  - Tutmazsa yedek yol: kaydırma bitince (`scrollend`) en yakın sayfaya oturtmak. Bu yolda hızlı bir kaydırma birden fazla sayfa geçebilir.
- `article.chapter { break-before: column }`: her bölüm yeni sayfada başlar. Künye ve küçük kartlarda `break-inside: avoid`.
- İlk konumlama `document.fonts.ready` sonrasında yapılır.

### Tek kaydırma katmanı: `js/okuma-duzeni.js` (yeni)

Okuyucuda kaydırmaya dokunan her yer bu küçük modülden geçer. Kaydırma modunda bugünkü pencere kaydırmasını yapar, sayfa modunda yatay kutuyu kullanır:

| İşlev | Ne yapar |
|---|---|
| `konum()` | Aktif bölüm ve bölüm içi oran |
| `oranaGit(entry, oran)` | Bölümde bir orana gider |
| `ogeyeGit(el)` | Kaydırmada öğeyi ortalar (bugünkü davranış), sayfada öğenin sayfasına geçer |
| `sayfaGec(yon)` | Bir sayfa ileri ya da geri |
| `akisBoyu()`, `kaydir(delta)` | Önceki bölüm eklenince sıçramayı önler |
| `capaAl()`, `capayaDon(capa)` | Yeniden çizimde, ayar değişince ve döndürmede okunan paragrafı yerinde tutar |

Bu katmana taşınacak yerler (`okuyucu.js` aksi belirtilmedikçe):

- `scrollToChapterRatio`, `currentRatio`, `updateActiveChapter`
- `kokeneOdaklan` ("Cümleye git")
- `prependPrev` (önceki bölüm eklenince kaydırma sabitleme)
- `konumKoruyarak` (yeniden çizimde çapa)
- `kilavuzAdim` (öbek kılavuzu)
- `focusMatch` (bölümde ara)
- `ensureBottomSentinel`: gözlemcinin kökü ve payı sayfa modunda yatay
- `onReaderScroll`: kaydırma dinleyicisi sayfa modunda `#readerBody`'ye bağlanır
- `oto-kaydir.js`: sayfa modunda başlamaz
- `terim-paneli.js`: panel kapanınca konumu geri yükleyen satır

### Konum

- Kayıt biçimi değişmez: bölüm içi oran. Sayfa modunda oran = (geçerli sayfa − bölümün ilk sayfası) / bölümün sayfa sayısı. Sunucudaki ve yereldeki "kaldığın yer" aynen kullanılır; düzen değişince kitap aynı oranla, yani yaklaşık aynı yerde açılır.
- Bölümün sayfa aralığı `article.getClientRects()` ile bulunur: sütunlara bölünmüş bir öğe her sütun için ayrı bir dikdörtgen verir; ilk ve sonuncusu aralığı verir.
- Aktif bölüm, geçerli sayfanın içinde bulunduğu bölümdür.
- Okuma hızı ölçümü ve alt çubuktaki ilerleme halkası bu oranı kullanmaya devam eder.

### Dokunma

- `pointerdown`/`pointerup` ile çalışır; tıklama olayına güvenilmez. Kısa (400 ms altı) ve kıpırtısız (10 px altı) dokunuş bölgesine göre ileri, geri ya da orta sayılır.
- Ortadaki tek dokunuş, bugünkü çift dokunuş süresi kadar (350 ms) bekletilir. İkinci dokunuş gelirse çift dokunuştur ve paragraf kartı açılır; gelmezse çubuklar açılıp kapanır.
- Android'in kenardan geri hareketi ekranın en kenarındaki birkaç pikselde sistemindir. Sayfa kaydırması oradan başlamaz; dokunma bölgeleri bundan etkilenmez.

### İngilizce kartı: `js/paragraf-karti.js` (yeni)

- Uygulamadaki `dialog.modal` kalıbıyla (`diyalogAc`/`diyalogKapat`) açılan bir alt kart.
- İngilizce metin `entry.source`'tan gelir, yoksa bugünkü `loadSourceForChapter` mantığıyla bir kez yüklenir; sonuç paragrafa değil karta yazılır.
- "Yeniden çevir" için bugünkü `oneriDugmesi(url, idx, "yeniden")` kartın içine konur. Öneri paneli düğmenin kabının içine çizildiği için kartın içinde çalışır.
- Düğmeler en az 44 px. Görsel ayrıntılar uygulamada Okuma Salonu diliyle belirlenir (`frontend-design` ve `ui-ux-pro-max` becerileri işin başında çağrılır).

### Değişmeyenler

- Sunucu, API ve veritabanı değişmez.
- Kaydırma modunun davranışı aynen kalır. Katmana taşıma sırasında mevcut testlerin hepsi geçmeye devam etmeli.

## Uç durumlar

- **Sayfadan uzun öğe** (çok uzun paragraf ya da künye): sütunda bölünür; sorun değil.
- **Bölüm henüz çevriliyor:** Bekleme kartı kendi sayfasında durur. Çeviri gelince bölüm yeniden çizilir, okunan yer çapayla korunur.
- **Yeniden çizimler** (yeni çeviri, sözlük işaretleri, öbek aç/kapa, arama vurgusu): çapayla.
- **Ekran döndürme ya da boyut değişimi:** çapayla.
- **Seçim tutamağı sayfa kenarına sürüklenirse** tarayıcı yana kaydırabilir; kabul edilir.

## Test

- **JS birim testleri (`tests/js`):**
  - oran ↔ sayfa dönüşümü,
  - dokunuş sınıflandırma (bölge, kısa ya da uzun, tek ya da çift),
  - bölüm sayfa aralığı hesabı.
- **Tarayıcı testi (`tests/tarayici`):**
  - sayfa moduna geçince bölüm sayfalara bölünür,
  - sağa dokununca bir sayfa ilerler,
  - konum oran olarak kaydedilir ve yeniden açılınca aynı sayfaya dönülür,
  - çift dokunuş İngilizce kartını açar,
  - punto değişince okunan paragraf ekranda kalır,
  - bölüm sonunda sonraki bölüme geçilir.
- **Telefonda:** Akıcılığı ve dokunma hissini kullanıcı dener.

## Kapsam dışı

- Kâğıt kıvrılması ya da 3B sayfa dönmesi (denendi, bırakıldı).
- İki sayfa yan yana.
- Sayfa modunda otomatik sayfa çevirme.

## Uygulama sırası

1. Yerleşim ve sayfa durakları, gerçek okuyucuda deneme (en riskli varsayım önce).
2. `okuma-duzeni.js` ve çağrıların taşınması; kaydırma modu aynı kalır, testler geçer.
3. Konum, aktif bölüm, ilerleme.
4. Dokunma ve klavye.
5. Bölüm sonu ve başı.
6. İngilizce kartı.
7. Öbek modu, arama, "Cümleye git".
8. Ayar düğmesi ve kabuk sürümü.
