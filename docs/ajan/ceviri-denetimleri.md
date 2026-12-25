# Çeviri denetimleri ve otomatik onarım

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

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
