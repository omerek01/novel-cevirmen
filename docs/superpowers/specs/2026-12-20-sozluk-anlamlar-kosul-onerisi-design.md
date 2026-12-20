# Sözlükte anlamlar ve koşul önerisi — tasarım

**Tarih:** 2026-12-20 · **Durum:** kullanıcı onayı bekliyor

## Amaç

Kullanıcının sözü: "sözcük ekleme kısmında bir kelimenin koşulunu ekleme, anlam ekleme kısımları çok
kafa karıştırıcı. Ben kendim doğru ekleyemiyorum. Koşul olacak bir şeyi sözlüğe eklerken koşulunu da
ekleyebilir, bunu tespit edebilirse."

İkinci sözü: "Kitaba bak iyi de, bir sözcük kayıtlı olsa da ek anlamı sonradan çıkarsa onu fark edip
koşul olarak önermesi lazım."

Üç iş var:

1. Panelde "bu sözcük şu durumda X, şu durumda Y yazılır" demenin tek ve sade bir yolu olmalı.
2. Sistem iki anlamlı sözcüğü kendisi fark edip satırları önermeli. Kullanıcı yalnız bakıp onaylamalı.
3. Kayıtlı bir sözcük kitapta sonradan yeni bir anlamda geçmeye başlarsa sistem bunu kendisi fark edip
   hazır satırla önermeli.

## Bugün nasıl

- **TERİM paneli** (`app/web/index.html`, `js/terim-paneli.js`) üç ayrı yerde aynı şeyi sorar:
  - serbest metinli **KOŞUL** alanı ve üç hazır ek;
  - yalnız kayıttan sonra açılan **YAZIMLAR VE ANLAMLAR** bölümü;
  - bu bölümün içindeki **EK ANLAMLAR**. Bunun ayrı bir "Anlamları kaydet" düğmesi ve "Bu bir ad",
    "kısa ad", "ilk bölüm" alanları var.
- **Veri:**
  - `glossary.kosul` serbest metindir.
  - Ek anlamlar `sozluk_anlam` satırlarıdır: `target`, `kosul`, `ad_mi`, `etiket`, `ilk_bolum`.
  - `glossary.ceviri_kosullari` ikisini birleştirir: `kosul ; BAŞKA ANLAM: "X" — koşul`.
- **Shadow Slave'deki 16 koşullu kayıt** üç farklı biçimde yazılmış:
  - kısıtlayan ("YALNIZ rütbe anlamında");
  - istisna ("sunny gölgesi olduğunda ingilizce yazılır");
  - açıklama ("grup adı", "bu quentin in yankısi."). Bu sonuncular koşul değildir.
- **Tespit:** doğrulama notu, `grafik_kosul_onerisi` ("İKİ KARŞILIK") ve `grafik_genel_sozcuk` var.
  Hepsi "koşul ekle" diye biter, hiçbiri hazır satır vermez.
- **Öner düğmesi:** `suggest_term` yalnız okunan paragrafa (600 karakter) bakar ve yalnız karşılık önerir.

## Hedefler

1. **Tek ANLAMLAR bölümü.** Her satır "ne zaman → karşılık" biçimindedir.
   - Tek anlamlı sözcükte tek satır vardır: "her yerde → Habis".
   - Koşullu sözcükte bölümün altında sabit bir not durur: "Başka her yerde bağlama göre çevrilir."
2. **Yeni sözcükte öneri.** Öner'in otomatik çağrısından sonra model kitaptan 6 örnek cümleye bakar.
   - Örnekler kullanım biçimine göre seçilir.
   - İki anlam görürse satırları doldurur; okur düzeltip Kaydet'e basar.
3. **Kayıtlı sözcükte "Kitaba bak".** Aynı öneriyi çalıştırır. Yeni bir anlam bulursa
   "Ekle / Gerek yok" kartı çıkar.
4. **Sistemin eklediği sözcükler.** Öneri inceleme listesine hazır satırlarla gelir
   ("Uygula / Gerek yok").
5. **Tek Kaydet.** Her şey tek düğmeyle kaydedilir.
6. **Anlam nöbeti.** Kayıtlı sözcük kitapta sonradan yeni bir anlamda geçmeye başlarsa sistem bunu
   okurken kendisi fark eder. Okur o bölüme gelince inceleme listesinde hazır satırlı bir "Yeni anlam"
   kartı çıkar: "Ekle / Gerek yok".

## Hedef dışı

- **Bölüm aralığıyla koşul.** Okur ileriki bölümleri bilemez.
- **Sessiz kural.** Hiçbir öneri onaysız yazılmaz.
- **Mevcut 16 koşul kendiliğinden değişmez.** "Kitaba bak" yeni biçimi önerir, karar okurundur.
- **Yeni model rolü yok.** Öneri, Öner zincirini kullanır (`oneri_zinciri()`).
- **Mevcut tablolar değişmez.** Nöbet için yalnız iki yeni tablo eklenir.
- **Geriye dönük tarama yok.** Nöbet açıldığı andaki bölümler taban olur; kart yalnız bundan sonra
  okunan bölümler için açılır.
- **Kabul edilen satır eski bölümleri düzeltmez** ("yeni kural eski paragrafları düzeltmez" kararı).

## Kısıtlar

- **Okur konumu.** Örnekler okurun konumunu aşmaz (bölüm ≤ okuma konumu). Hem sürpriz kaçmaz hem
  "okur ileriyi bilemez" kuralı korunur.
- **İstem.** Çeviri istemi yalnız ilgili kayıt varken değişebilir. Diğer istekler bayt bayt aynı kalır.
- **Telefon.** Panel alttan açılan sayfadır. Dokunma hedefleri en az 44 px olur ve her alanın etiketi
  bulunur.

## Yaklaşımlar

- **A. Yalnız öneri kartı.** Mevcut alanlar kalır, üstüne öneri kartı eklenir. İş azdır ama karmaşa
  sürer: öneri yine üç ayrı alana dağılır.
- **B. Öneri ve ANLAMLAR bölümü (seçildi).** Panel sadeleşir. Öneri, okurun elle de doldurduğu aynı
  satırları doldurur.
- **C. Tam otomatik.** Öneri onaysız yazılır. Reddedildi: yanlış öneri sessizce kurala dönüşür
  (denemede Saint).

Sonradan çıkan anlamı fark etmek için üç yol düşünüldü:

- **Çeviri izine bakmak** (bugünkü `grafik_kosul_onerisi`). Ücretsizdir ama sözlük "Saint → Aziz"
  dedikçe model yeni anlamda da "Aziz" yazar. İz oluşmaz, yeni anlam görünmez.
- **Her sözcüğe düzenli aralıklarla modelle bakmak.** Güvenilirdir ama sık sözcükler için sürekli
  çağrı demektir.
- **Ücretsiz kaynak tetiği ve modelin bakışı (seçildi).** Kaynak metinde sözcüğün kullanım biçimi ya da
  sıklığı birden değişince model çağrılır. Denemede bölüm başına yaklaşık 0,2 çağrı.

## Deneme (2026-12-20, canlı veri, kayıt yok)

Kapsam:

- **Sözcükler:** 10 koşullu ya da işaretli sözcük ve 5 kontrol sözcüğü.
- **İki zaman:** "eklendiği an" (kaydın ilk bölümüne kadarki metin) ve "bugün" (2206'ya kadar).
- **Model:** DeepSeek V4.1 Flash. 25 çağrı yapıldı, her biri 2–4 sn sürdü.

İlk istemin üç kusuru vardı:

- kayıtlı karşılığı değiştirdi (Silence, Hollow);
- gündelik anlama sabit karşılık verdi (büyük, aptal, sessizlik);
- Echo'da olmayan bir anlam uydurdu ("kuzgun adı").

İkinci istem bu kusurları giderdi:

- kayıtlı karşılık sabit tutuldu;
- gündelik anlamın karşılığı boş bırakıldı, bu anlam "bağlama göre" diye gösterildi;
- aynı karşılıklı satırlar birleştirildi.

İkinci istemin sonucu: 12 doğru, 2 kısmen doğru, 1 yanlış.

- **Eklendiği an:** Queen, Ash, Fool, Great, Hollow ve Major'da öneri, kullanıcının sonradan elle
  yazdığı koşulla örtüştü.
- **Saint ve Nightmare:** eklendiği an tek anlamlı çıktı. Bu doğru, çünkü gölge anlamları sonradan çıktı.
- **Kısmen:** Hollow (bugün) ve Silence.
- **Yanlış:** Saint (bugün). Gölge adını kaçırdı; ilk denemede bulmuştu. Bu sözcükte öneri kararsız.

Denemeden sonra iki deterministik kural eklendi:

1. Olası Türkçesi kayıtlı karşılıkla aynı olan gündelik satır, aynı anlam sayılır.
2. İngilizce kalan kayıtta yalnız küçük harfli gündelik kullanım yok sayılır. Çeviri yolu küçük harfli
   geçişi zaten ayırır (`_terim_metinde`).

Ayrıntılı sonuç sayfası, panel taslağı ve deneme betikleri oturum dosyalarındadır. Ölçümü tekrarlamak
için betik `scripts/` altına taşınacak (aşağıya bakın).

## Deneme 2: sonradan çıkan anlam (2026-12-20, canlı veri, kayıt yok)

Kitabın 2206 bölümü baştan sona yeniden oynatıldı. 22 sözcük kullanıldı: kullanıcının sonradan elle
koşul ya da ek anlam yazdığı sözcükler ve sık geçen koşulsuz kayıtlar. Koşullu sözcükler iki biçimde
denendi:

- **Koşulsuz kayıt:** kullanıcı koşulu yazmadan önceki hâl. Nöbet yeni anlamı yakalamalı.
- **Bugünkü kayıt:** kullanıcının koşulları ve ek anlamlarıyla. Nöbet sessiz kalmalı.

Model DeepSeek V4.1 Flash idi (Öner zinciri). İki sürümde toplam 123 çağrı yapıldı. Çağrı başına
yaklaşık 1,8 bin giriş ve 0,2 bin çıkış token'ı harcandı, her biri 2–7 sn sürdü.

İkinci istem ve iki kuralla sonuç:

| Kayıt | Eklendi | Nöbet yakalardı | Kullanıcı elle düzeltti | Önerilen satır |
|---|---|---|---|---|
| Saint → Aziz | 9 | 403 | 956 | Sunny'nin gölgesinin adı → Saint |
| Queen → Queen | 545 | 1782 | 2196 | hükümdar ya da unvan → Kraliçe |
| Nightmare → Kabus | 3 | 655 | 668 | Sunny'nin gölgesinin adı → Nightmare |
| Hollow → Kovan | 29 | 247 | 955 | Hollow Mountains → İçi Boş (kullanıcı "oyuk" seçmişti) |

- **Sessizlik:** bugünkü kayıtlarla 39 tetikte hiç yersiz kart çıkmadı.
- **Hacim:** bütün sözlükte, en az 20 kez geçen 689 kayıt için 2206 bölümde 437 tetik çıktı. Bu,
  bölüm başına yaklaşık 0,2 model çağrısı demek.
- **İstem:** ilk istem Saint ile Queen'i kaçırdı; model kayıtlı karşılığın yeni kullanımı da
  karşıladığını sandı. İkinci istem iki şey ekledi: her örnekte "sözcük kimi anlatıyor, kayıt doğru
  Türkçeyi yazdırır mı?" sorusu ve lakap ölçütünün iki yönü. Türkçe karşılıklı kayıtta artikelsiz ad
  İngilizce kalır; İngilizce adlı kayıtta "the" ile gelen unvan Türkçe yazılır. Bu istemle ikisi de
  yakalandı.
- **Kurallar:** iki yersiz öneriyi modelden bağımsız iki kural eledi.
  1. Önerilen karşılık kaydın serbest metinli koşulunda geçiyorsa öneri kapsanmış sayılır (Queen 2198:
     koşulda "Kraliçe" yazıyor).
  2. Artikelli bir örneğe "İngilizce kalsın" önerilmez, çünkü lakap ölçütü artikelli geçişi ad saymaz
     (Shell 1147).

  Bu iki kural bu denemedeki sözcüklere bakılarak eklendi. Uygulamadan sonra başka sözcüklerle
  ölçülecek.
- **Sayım kusuru:** bir kart (Great 755) denemenin sayımından çıktı. Uzun kaydı dışlayan desen
  (`_kayit_deseni`) çoğul biçimi ("Great Clans") tanımıyor. Nöbet sayımı çoğulu da dışlamalı.
- **Bozuk yanıt:** 59 çağrının 1'i bozuk JSON döndü. Nöbet böyle bir yanıtı atlar, sonraki tetikte
  yeniden bakar.

## Tasarım

### Veri eşlemesi (göç yok)

| Panel | Kayıt |
|---|---|
| 1. satırın karşılığı | `glossary.target` ("İngilizce kalsın" = kaynakla aynı) |
| 1. satırın "ne zaman"ı | `glossary.kosul` ("her yerde" ya da "diğer durumlarda" = `NULL`) |
| 2., 3. … satır | `sozluk_anlam` (`target`, `kosul` = ne zaman) |
| "Başka her yerde bağlama göre" | saklanmaz; koşullu kaydın zaten bilinen davranışı |

Başka satırlar varken 1. satır koşulsuzsa "diğer durumlarda" diye görünür. `ceviri_kosullari` bu
durumda zaten "yukarıdaki diğer anlamlar dışında" yazar.

### Öneri işlevi — `app/core/anlam_onerisi.py` (yeni)

- **`ornek_sec(slug, kaynak, son_bolum, adet=6)`** her geçişi beş biçimden birine ayırır:
  - yalın, artikelli, küçük harfli, cümle başında, bileşik içinde;
  - her biçimden sırayla ortanca, baştaki ve sondaki geçiş alınır;
  - ayrı kaydı olan uzun ifadelerin içindeki geçiş sayılmaz (Queen of Worms);
  - deneme betiğindeki bir hata düzeltilir: büyük harfli sözcüğün küçük harfli geçişi de aranır.
- **`oner(slug, kaynak, hedef, okunan="", son_bolum)`** şunları yapar:
  - denemenin ikinci istemiyle modeli çağırır;
  - JSON yanıtı ayrıştırır;
  - `toparla` ile satırları kurar: kayıtlı karşılık sabit, aynı karşılıklar birleşik, boş karşılık
    "gündelik" notuna iner;
  - yukarıdaki iki kuralı uygular.
- **Uç nokta:** `POST /api/book/{slug}/glossary/anlam-onerisi`.
  - **İstek:** `{source, target?, paragraf?}`.
  - **Yanıt:** `{tek_anlam, satirlar: [{ne_zaman, karsilik, ornek: {bolum, metin}}], gundelik: [{ne_zaman, olasi}], ornek_sayisi, son_bolum}`.
  - `api_durum` amacı: `sozluk_anlam_onerisi`.
- **Yeni sözcük:** karşılık bilinmediği için önce mevcut `suggest_term` çalışır, ardından öneri. Okur
  karşılığı elle yazdıysa doğrudan öneri çalışır.

### Panel

- **Kalkanlar:** KOŞUL alanı, hazır ekler ve EK ANLAMLAR bölümü kalkar; yerlerine ANLAMLAR gelir.
- **Değişen:** "Aynen koru", 1. satırın karşılığının yanında "İngilizce kalsın" kutusu olur.
- **GELİŞMİŞ altına taşınanlar:** tür, türleri yönet, kişi fişi, alternatif yazımlar ve "Bu bir ad"
  alanları. Bunlar çeviriyi etkilemez.
- **Kaydetme:**
  - Kaydet önce mevcut kayıt isteğini gönderir (karşılık ve koşul).
  - Satırlar değiştiyse ardından `PUT /glossary/anlamlar` gider. `taban_surum` ilk yanıttan alınır.
- **Denetim:** ek satırda "ne zaman" ve karşılık ikisi de dolu olmalı. Mevcut hata mesajı korunur.
- **Öneri hâli:**
  - Model satırları doldurduysa kesik çizgili çerçeve ve şu şerit görünür: "Bu sözcük kitapta iki
    anlamda geçiyor. Öneriye bak, düzelt, Kaydet'e bas."
  - "Tek anlamlı" düğmesi öneriyi bırakır.
- **Kayıtlı sözcük:**
  - Mevcut koşul olduğu gibi 1. satırda görünür.
  - "Kitaba bak" yeni bir anlam bulursa "Ekle / Gerek yok" kartı çıkar.

### İnceleme listesi

- **Sistemin eklediği sözcük:** otomatik doğrulamadan sonra `oner` çalışır. Tek anlam değilse listeye
  "İKİ ANLAM" olarak hazır satırlarla girer.
  - "Uygula", panelle aynı uç noktalarla yazar.
  - "Gerek yok", mevcut inceleme kararı düzeneğiyle reddeder.
- **`grafik_kosul_onerisi` ve `grafik_genel_sozcuk`:** satırlarına "Kitaba bak" düğmesi gelir. Öneri
  istek üzerine çalışır.

### Anlam nöbeti (sonradan çıkan anlam)

Akış şöyledir:

1. Bölüm çevrilip kaydedilince o bölümde geçen kayıtların kullanım biçimleri sayılır. Bu adımda model
   çağrılmaz.
2. Tetiklenen kayıt arka plan sırasına girer ve okumayı bekletmez.
3. Model kayda bakar; sonuç ya bir kart ya da sessizliktir.

- **Sayım:** her kayıt için bölüm başına beş biçim sayılır:
  - yalın (artikelsiz, ad gibi);
  - artikelli (the, a, his … ile);
  - bileşik (ardından büyük harfli bir sözcük gelir);
  - cümle başı;
  - küçük harf.

  Ayrı kaydı olan uzun ifadenin içindeki geçiş sayılmaz; uzun ifadenin çoğulu ("Great Clans") da
  dışlanır. Sayım `sozluk_kullanim (book_slug, kimlik, bolum, yalin, artikelli, bilesik, cumle_basi,
  kucuk)` tablosunda tutulur.
- **Tetik:** pencere son 15 bölümdür. Aşağıdaki eşikler denemede ölçülen başlangıç değerleridir.
  - **Kayma:** bir biçimin penceredeki payı en az %25 olmalı ve geçmişteki payının en az 4 katına
    çıkmalı; geçmiş pay %1'in altındaysa %1 sayılır. O biçimden en az 3 bölüme yayılmış 6 geçiş ve
    geçmişte en az 30 geçiş gerekir.
  - **Patlama:** pencerede en az 4 bölüme yayılmış en az 10 geçiş olmalı. Penceredeki sıklık geçmiş
    sıklığın en az 5 katı olmalı; geçmiş sıklık bölüm başına 0,02'nin altındaysa 0,02 sayılır.
    Geçmiş en az 30 bölümü kapsamalı.
  - **Bekleme:** tetikten sonra o biçim ve o sıklık bilinir sayılır. Aynı kayıt en erken bir pencere
    sonra yeniden tetiklenir.
  - **Kayıt:** tetikler `anlam_nobeti (book_slug, kimlik, bolum, neden, bicim, hiz, durum, oneri, karar)`
    tablosuna yazılır. Sonraki değerlendirme bilinen biçimleri ve hızı buradan okur.
- **Modelin bakışı:** Öner zinciri kullanılır; istem denemedeki ikinci istemdir.
  - Modele kayıt, koşul ve diğer anlamlar verilir.
  - Kaydın dayandığı en çok 3 eski örnek verilir.
  - Pencereden 5 yeni örnek verilir: kayan biçim önce, her bölümden bir tane, yeniden eskiye.
  - Yanıt JSON'dur; bozuk yanıt atlanır.
- **Kart kuralları (deterministik):**
  - Kart olmak için öneri sabit bir karşılık taşımalı ve yeni örneklerden birine dayanmalı. Gündelik
    (karşılıksız) anlam kart olmaz.
  - Karşılık kayıtlı satırlardan biriyle aynı köktense (`turkce_eslesme.ayni_karsilik`) kapsanmıştır.
  - Karşılık eski serbest metinli koşulda geçiyorsa kapsanmıştır. "İngilizce kalsın" önerisi, koşulda
    zaten "İngilizce" diye yazılıysa yine kapsanmış sayılır.
  - Artikelli örneğe "İngilizce kalsın" önerilmez.
- **Kart:** inceleme listesinde "YENİ ANLAM" türüyle durur ve okuma konumu kartın bölümüne gelince
  görünür. Böylece önceden çeviri ileride olsa bile ileriki bölümden örnek gösterilmez.
  - **İçerik:** kayıtlı satır (modelin "kayıtlı" tarifi ve karşılık), düzeltilebilir önerilen satır,
    bölüm numarasıyla örnek cümle, "Ekle" ve "Gerek yok" düğmeleri.
  - **Ekle:** satırı `PUT glossary/anlamlar` ile ek anlam olarak yazar. Kayıt koşulsuzsa 1. satırın
    "ne zaman"ı için modelin "kayıtlı" tarifi önerilir; okur düzeltebilir.
  - **Gerek yok:** karar saklanır; aynı kayda aynı karşılık bir daha önerilmez.
- **Başlangıç:** nöbet açılınca o ana kadarki bölümler sayılır ve taban olur. Bu kitapta bu iş sunucuda
  yaklaşık 2,5 dk sürer. Geriye dönük kart açılmaz.
- **Bayrak:** nöbet öteki `SOZLUK_*` bayrakları gibi `SOZLUK_ANLAM_NOBETI=1` ile açılır. Kapalıyken ne
  sayım ne model çağrısı yapılır.
- **Çeviri tarafı:** eklenen satır `ceviri_kosullari` üzerinden istemde `BAŞKA ANLAM` olarak görünür.
  Eski bölümler yeniden çevrilmez; okur isterse paragrafı yeniden çevirir.
- **"Kitaba bak":** aynı bakışı istek üzerine çalıştırır. Pencere yerine, okuma konumuna kadarki bütün
  kitaptan biçim biçim örnek seçer.

### Çeviri tarafı

İstem biçimi değişmez. Yalnız şu kontrol edilir: İngilizce kalan bir kayıt `BAŞKA ANLAM` satırı
taşıyınca (Queen → Queen, ek anlam Kraliçe) model bunu doğru uyguluyor mu? Queen v8 koşulu bu biçimde
değil, düz metin olarak ölçüldü.

## Doğrulama

- **Birim testleri:**
  - `ornek_sec`: biçimler, uzun kayıt hariç tutma, `son_bolum` sınırı.
  - `toparla`: sabit karşılık, birleştirme, gündelik satır, iki kural.
  - Uç nokta.
  - Panelin kaydetme eşlemesi: JS testleri ve `tests/tarayici`.
  - `ceviri_kosullari` çıktısı değişmemeli.
- **Model ölçümü:** 15 sözcüklük set iki zamanda yeniden koşulur. Eşik: en az 12/15. Betik
  `scripts/anlam_onerisi_olc.py` olarak depoya girer.
- **Nöbet testleri:**
  - Biçim sınıflama: beş biçim; uzun kaydın ve çoğulunun dışlanması.
  - Tetik eşikleri: kayma, patlama, bilinen biçim, pencere beklemesi.
  - Kart kuralları: aynı kök, koşul metni, artikelli geçişe "İngilizce kalsın" önerisi, gündelik anlam.
  - Görünürlük: okuma konumundan ilerideki kart görünmez.
  - Ekle ve Gerek yok akışı: sahte modelle uçtan uca.
- **Nöbet ölçümü (yeni sözcüklerle):**
  - **Yakalama seti:** kayıt geçmişinde eklenişinden en az 50 bölüm sonra koşul ya da ek anlam yazılmış
    ve bu denemede kullanılmamış kayıtlar.
  - **Sessizlik seti:** bugünkü kayıtlar.
  - **Eşik:** yakalama en az %75; bugünkü kayıtta yersiz kart, tetiklerin en çok %5'i.
  - Betik `scripts/anlam_nobeti_olc.py` olarak depoya girer. Eşik tutmadan bayrak canlıda açılmaz.
- **Çeviri ölçümü:** Queen için 2201 ve 545 ek anlam satırıyla denenir. DeepSeek ve Gemma ile
  v8'deki gibi 8/8 beklenir.

## Riskler

- **Kararsız öneri:** öneri Saint gibi sözcüklerde değişebilir. Okur onayı bu yüzden zorunlu.
- **Panel yeniden yazımı:** `terim-paneli.js` (1222 satır) büyük ölçüde değişir; tarayıcı testleri
  güncellenmeli.
- **Maliyet:** her yeni sözcük için bir ek çağrı yapılır (yaklaşık 1,5 bin giriş token'ı).
- **Nöbetin ayarı aynı veriye bakılarak yapıldı:** istem ve iki kural bu 22 sözcükle ayarlandı. Yeni
  sözcüklerle ölçülmeden açılmamalı.
- **Biçim sınıflama sezgisel:** araya büyük harfli sözcük giren geçişler ("the Stone Saint") yalın
  sayılabilir. Tetik yalnız modeli çağırır; kart kararını model ve kurallar verir. Yanlış sınıflamanın
  bedeli en çok boşa giden bir çağrıdır.
- **Önerilen karşılık tutmayabilir:** Hollow'da öneri "İçi Boş" oldu, kullanıcı "oyuk" seçmişti. Okur
  kartta düzeltip ekler.
- **Nöbetin maliyeti:** bölüm başına yaklaşık 0,2 çağrı, yani ortalama 400 token civarı. Öner zincirinin
  başı OpenRouter'dır ve anahtarın 1 $'lık sınırı var; sınır dolarsa zincir Gemini'ye düşer.
- **Geçmiş bölümler düzelmez:** yeni anlamın çıktığı ilk bölümler eski karşılıkla çevrilmiş kalır.

## Uygulayıcıya kalanlar

- Metinlerin son hâli, örnek sayısı (6) ve biçim sırası.
- "Bu bir ad" alanlarının GELİŞMİŞ'te kalıp kalmayacağı. Grafik ikinci düğümü kullanıyor, kaldırılmamalı.
- Nöbet eşikleri (15 bölüm, %25, 4 kat, 5 kat) başlangıç değerleridir; ölçümle ayarlanabilir.
- `_kayit_deseni` çoğulu tanımıyor. Bu, çeviri tarafında uzun kaydı dışlamayı ve karşılık sapması
  ölçütünü de etkiliyor. Bu işte yalnız nöbet sayımında düzeltilir; çeviri tarafı ayrı bir iştir.
