# API anahtarları, kota, soğuma ve API durum paneli

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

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
