# Sözlük kalite sistemi

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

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
