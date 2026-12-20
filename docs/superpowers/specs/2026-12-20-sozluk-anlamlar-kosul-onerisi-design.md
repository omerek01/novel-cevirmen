# Sözlükte anlamlar ve koşul önerisi — tasarım

**Tarih:** 2026-12-20 · **Durum:** kullanıcı onayı bekliyor

## Amaç

Kullanıcının sözü: "sözcük ekleme kısmında bir kelimenin koşulunu ekleme, anlam ekleme kısımları çok
kafa karıştırıcı. Ben kendim doğru ekleyemiyorum. Koşul olacak bir şeyi sözlüğe eklerken koşulunu da
ekleyebilir, bunu tespit edebilirse."

İki iş var:

1. Panelde "bu sözcük şu durumda X, şu durumda Y yazılır" demenin tek ve sade bir yolu olmalı.
2. Sistem iki anlamlı sözcüğü kendisi fark edip satırları önermeli. Kullanıcı yalnız bakıp onaylamalı.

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

## Hedef dışı

- **Bölüm aralığıyla koşul.** Okur ileriki bölümleri bilemez.
- **Sessiz kural.** Hiçbir öneri onaysız yazılmaz.
- **Mevcut 16 koşul kendiliğinden değişmez.** "Kitaba bak" yeni biçimi önerir, karar okurundur.
- **Yeni model rolü yok.** Öneri, Öner zincirini kullanır (`oneri_zinciri()`).
- **Veritabanı göçü yok.**
- **İlk sürümde arka planda düzenli yeniden tarama yok.**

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
- **Çeviri ölçümü:** Queen için 2201 ve 545 ek anlam satırıyla denenir. DeepSeek ve Gemma ile
  v8'deki gibi 8/8 beklenir.

## Riskler

- **Kararsız öneri:** öneri Saint gibi sözcüklerde değişebilir. Okur onayı bu yüzden zorunlu.
- **Panel yeniden yazımı:** `terim-paneli.js` (1222 satır) büyük ölçüde değişir; tarayıcı testleri
  güncellenmeli.
- **Maliyet:** her yeni sözcük için bir ek çağrı yapılır (yaklaşık 1,5 bin giriş token'ı).

## Uygulayıcıya kalanlar

- Metinlerin son hâli, örnek sayısı (6) ve biçim sırası.
- "Bu bir ad" alanlarının GELİŞMİŞ'te kalıp kalmayacağı. Grafik ikinci düğümü kullanıyor, kaldırılmamalı.
