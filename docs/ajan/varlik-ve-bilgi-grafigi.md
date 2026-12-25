# Varlık grafiği ve bilgi grafiği

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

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
