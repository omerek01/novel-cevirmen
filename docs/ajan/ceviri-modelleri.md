# Çeviri modelleri, zincir, sağlayıcılar ve ölçümler

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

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

- **Tek çeviri motoru var: Gemini.** İkinci motor (Claude CLI köprüsü) 2026-08-16'da
  DENENDİ ve KALDIRILDI — geri eklemeden önce ölçümü oku. Aynı 4200 kelimelik metin:
  Claude sonnet 82,1 sn · Claude haiku 75,5 sn · gemini-3.6-flash 32,5 sn ·
  gemini-3.5-flash-lite 18,5 sn. Yani Claude flash'ın ~2,5 katı yavaştı ve MODEL
  DEĞİŞTİRMEK KURTARMIYORDU (haiku ile sonnet pratikte aynı). Üstüne parça başına ~3 sn
  süreç doğumu ve `Semaphore(1)` — tüm Claude çağrıları tek sıradan geçtiği için
  prefetch okuyucunun canlı isteğini bekletiyordu (Gemini yolunda böyle bir kapı yok).
  Kalite farkı bu gecikmeyi karşılamadı.

- **`MAX_WORDS_PER_CHUNK` çalışma zamanında monkeypatch'lenemez**: `_split_paragraphs`'ın
  varsayılan argümanı modül yüklenirken bağlanır. Testte parça sayısını değiştirmek için
  `_split_paragraphs`'ı sahtele.
