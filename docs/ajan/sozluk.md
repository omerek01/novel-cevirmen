# Sözlük: eşleştirme, koşullar, düzenleme, anlamlar

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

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
