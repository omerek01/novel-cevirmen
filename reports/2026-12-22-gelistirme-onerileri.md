# Geliştirme önerileri (2026-12-22)

Kod `193b969` sürümünde incelendi, yerelde boş veritabanı ve uydurma içerikle denendi. Canlı sunucuya bakılmadı,
model isteği atılmadı. Kod değiştirilmedi. Emek ve yarar değerlendirmeleri tahmindir.

| Sıra | Öneri | Emek | Kanıt türü |
|---|---|---|---|
| 1 | Veritabanının sunucu dışına otomatik yedeği | küçük | belge ve depo taraması, yerel kopya denemesi |
| 2 | Abonelik limiti dolunca işler durup sonra sürsün | orta | yerel benzetim ve ekran |
| 3 | Limit dolunca kalite denetimi ve onarım ücretli modele geçmesin | küçük | yerel çalıştırma |
| 4 | Önden çevrilen bölüm 60 saniyeyi aşınca da telefona insin | küçük | tarayıcı denemesi |
| 5 | Model listesi kısalsın, "Öner" düğmesinin modeli görünsün | küçük-orta | ekran ölçümü ve belge |

## 1. Otomatik yedek

**Sorun:** Bütün çeviriler, sözlük kararları ve okuma yeri tek sunucudaki tek dosyada. Disk bozulur, hesap kapanır ya da
yanlış bir işlem olursa sözlük emeği geri gelmez.

**Kanıt**
- `CLAUDE.md` "Bulut sunucu": sunucu tek kaynak, evdeki kopya taşınma gününde donmuş. AWS planı 2027-06-10'da ya da
  kredi bitince sona eriyor, hesap kapanıyor, veri 90 gün tutuluyor.
- Depoda otomatik yedek kuran betik ya da zamanlayıcı yok. Yalnız şema değişmeden önce elle yedek kuralı var.
- `PLAN-bulut-tasima-uygulama.md:753` günlük `cp` öneriyor; kurulduğuna dair kayıt bulunmadı. O satır hem aynı diske yazar
  hem de son kayıtları kaçırabilir. Yerel deneme (WAL kipi, 50 yeni satır): `cp` kopyasında 0, `backup` kopyasında 50 satır.
- [SQLite belgesi](https://www.sqlite.org/howtocorrupt.html) (1.2) canlı veritabanı için `VACUUM INTO`, backup API ya da `sqlite3_rsync` öneriyor.

**Ne yapılmalı:** Önce sunucuda yedek işi var mı bakılsın (yalnız okuma). Yoksa günlük `backup` + `integrity_check`,
birkaç günlük kopya ve en az bir kopyanın sunucu dışına alınması. Bir kez geri yükleme denensin.

**Yarar:** En kötü kayıp bir güne iner. **Risk:** düşük; disk 20 GB, veritabanının boyutu bilinmiyor, kopya sayısı ona göre
seçilmeli. Kopya roman metni içerir, özel yerde durmalı. Kurulum sunucuda değişiklik demektir, kullanıcı onayı ister.

## 2. Abonelik limiti dolunca iş durup sonra sürsün

**Sorun:** Toplu çeviri ya da yeniden çeviri sürerken limit dolarsa iş saatler sonra açılacak limiti iki dakika bekleyip
vazgeçiyor. Okur rafta yalnız "! HATA" görüyor.

**Kanıt** (`_abonelik_uret` limit hatası verecek biçimde sahtelendi, beklemeler sayıldı)
- `translate.py:5388` limit hatasını "beklemeyle açılmaz" diye tanımlıyor, ama `_zincir_hatasi` (6021) bu bilgiyi yukarı
  taşımıyor. `jobs.py:448` ve `601` onu geçici sayıyor.
- 20 bölümlük toplu çeviri: 3 deneme, 120 sn bekleme, 0/20, hata. Bekleme sırasındaki yazı "Modeller meşgul".
- 20 bölümlük yeniden çeviri: 60 deneme, 2.400 sn (40 dk) bekleme, 20 bölümün 20'si hatalı, durum yine de "Bitti".
  Limit bu sırada açılmazsa liste tüketilir; okur bölümleri baştan seçmek zorunda kalır.
- Önden çeviri: hata hemen dönerse telefonun 13 yoklaması 13 ayrı çeviri denemesi başlattı (`server.py:178`).
- Ekran: rafta "! HATA"; kitap sayfasında ve "Toplu çevir" penceresinde neden yazmıyor. Pencere kalan sayıyı değil 10'u öneriyor.
  Kaldığı yer veritabanında zaten duruyor (`next_url`, `done`).

**Ne yapılmalı:** Limit hatası ayrı işaretlensin; iki iş türü de yeniden denemeden "limit bekliyor, 7/20" durumunda dursun.
Kitap sayfasında neden ve "Kalanı sürdür" düğmesi çıksın. Önden çeviri limitte aynı bölümü yeniden başlatmasın.
Kendiliğinden sürdürme sonraya kalabilir. `TODOS.md`'deki "duraklat" maddesi aynı durumu kullanabilir.

**Yarar:** Yarım kalan iş tek dokunuşla sürer. **Risk:** orta; iş durumlarına yeni değer eklenir, rozet ve yeniden başlatma
yolları birlikte güncellenmeli. Canlıda limitin ne sıklıkla dolduğu ölçülmedi.

## 3. Limit dolunca ücretli modele geçilmesin

**Sorun:** Kullanıcı aboneliğiyle yapılabilen adımlara API ücreti ödemek istemiyor. Bu kural cilalamada var, kalite
denetiminde ve paragraf onarımında yok.

**Kanıt:** Çeviri modeli ücretli Gemma, üç adım da "Sonnet 5.6 (abonelik)" seçiliyken kurulan sıra:
- cilalama: yalnız abonelik (`translate.py:1545`)
- kalite denetimi ve paragraf onarımı: abonelik → ücretli Gemma → ücretsiz Gemini modelleri (`_secimli_zincir`, 1509)

Yedek bırakmak 2026-12-14 ve 12-17'de bilinçli seçildi; abonelik modelleri 12-22'de geldi. Bu yüzden yeni bir karar gerekiyor.

**Ne yapılmalı:** Abonelik seçiliyse yedekten ücretli modeller çıkarılsın, ücretsizler kalsın. Denetim böylece çoğunlukla
sürer. Alternatif, cilalamadaki gibi adımı atlamak. Seçim kullanıcının.

**Yarar:** Seçilen aboneliğin dışına habersiz harcama çıkmaz. Tutar ölçülmedi, muhtemelen küçük. **Risk:** düşük; ücretsiz
modelin denetim kalitesi farklı olabilir. Çeviri modeli de abonelikse ya da ücretsizse bu sorun oluşmaz; canlıdaki
güncel seçim bilinmiyor (2026-12-21 kaydında çeviri modeli ücretli Gemma).

## 4. Uzun süren önden çeviri de telefona insin

**Sorun:** Okurken sonraki bölüm sunucuda hazırlanıyor. Hazırlık bir dakikayı aşarsa telefon beklemeyi bırakıyor; bölüm
sunucuda kalıyor. Bağlantı kesilirse sıradaki bölüm açılmıyor.

**Kanıt**
- `okuyucu.js:1296-1297`: 12 yineleme × 5 sn; yorumdaki dayanak "çeviri 15-45 sn".
- Tarayıcı denemesi: 45 ve 60 sn'de hazır olan bölüm için indirme 1; 75 ve 120 sn'de 0.
- Güncel süreler daha uzun: Neon bir bölümde 72 sn (`translate.py:231`), yalnız cilalama 31-40 sn
  (`reports/cilalama-2026-12-22/RAPOR.md`). Cilalama canlıda açık.

**Ne yapılmalı:** Yoklama süresi uzatılsın (ör. 10 dakika, aralığı giderek açılarak). Öneri 2'deki "aynı bölümü yeniden
başlatma" düzeltmesiyle birlikte yapılmalı; yoksa başarısız çeviri daha çok kez denenir.

**Yarar:** Metro gibi bağlantısız yerlerde sıradaki bölüm hazır olur. **Risk:** düşük. **Sınır:** bağlantı varken bölüm yine
sunucudan hızlı açılır; kütüphane ekranına dönmek de eksikleri indirir. Sorun yalnız okuyucuda kalıp bağlantıyı
kaybedince görülür.

## 5. Model listesi

**Sorun:** Telefonda model seçmek uzun bir kaydırma; kullanıcının artık kullandığı abonelik modelleri listenin sonunda.

**Kanıt**
- 390×844 ekranda 68 model düğmesi, 1.574 piksel; ayar penceresinin görünen kısmı 589, tamamı 4.035 piksel. Kalite
  denetimi açılır listesinde ayrıca 71 satır var.
- "Abonelik" grubu 15 grubun sonuncusu (`translate.py:1399`).
- Listede 9 Vertex modeli duruyor; `CLAUDE.md` Google Cloud hesabının 2026-12-11'de bittiğini ve yükseltilmediğini yazıyor.
- Sözlükteki "Öner" düğmesi ve anlam önerileri `oneri_modeli` ayarını kullanıyor. Ayarın ekranı yok. `CLAUDE.md:2010`
  canlı değeri `vertex/gemini-3.8-flash` olarak kaydediyor. Hâlâ öyleyse her öneri önce kapalı hesaba gidip sonra
  ücretsiz Gemini'ye iniyor.

**Ne yapılmalı:** Seçili model ve abonelik grubu üstte, gerisi "Diğer modeller" altında kapalı dursun; Vertex seçenekleri
gizlensin. Ayarlara "Terim önerisi" modeli eklensin. Önce canlı `oneri_modeli` değeri okunsun.

**Yarar:** Daha kısa seçim, olası boş denemenin kalkması. **Risk:** düşük; gizlenen model bir adımda kayıtlıysa seçimi
sessizce değişmemeli. "Öner" gecikmesi ölçülmedi.

## İlk yapılacak iş

Yedek. Kaybı geri alınamayan tek konu bu ve ilk adımı yalnızca sunucuda yedek olup olmadığına bakmak. Ardından 2 ile 4
birlikte yapılmalı: ikisi de aynı önden çeviri yolunu değiştiriyor.

## Elenen adaylar

- **Okurun isteğine abonelik sırasında öncelik:** tek sıra var, ama benzetimde okurun önüne 5 denemenin 4'ünde 1, birinde 2 arka plan isteği
  geçti. Windows'ta denendi, Linux sunucuda farklı olabilir; şimdilik sorun kanıtı değil.
- **`translate.py`'yi bölmek:** 6.666 satır ve 2026-10-15'ten beri 322 değişikliğin yaklaşık üçte birinde yer alıyor. Okura yararı
  gösterilemedi, bozma riski yüksek.
- **Sesli okuma:** bilinçle kaldırıldı. **Çok bölümü önden çevirmek:** "Toplu çevir" bunu yapıyor, limiti de hızlı tüketir.
- **Geri tuşu tutarsızlığı, okuma geçmişi ekranı, anlama soruları:** zaten `TODOS.md`'de.

## Bakılmayan yerler

Canlı sunucu, canlı ayarlar ve gerçek hata sıklığı; gerçek telefon; içe aktarma ve manga; güvenlik. Okuma ekranının
kullanımı ayrıntılı denenmedi. Benzer uygulamalar için tek arama yapıldı ve yararlı sonuç vermedi; öneriler ona
dayanmıyor (önceki inceleme: `reports/benzer-sistemler-2026-10-18/RAPOR.md`). Test paketi koşulmadı.
