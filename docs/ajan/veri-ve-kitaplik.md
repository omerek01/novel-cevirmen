# Veritabanı, önbellek, kütüphane, toplu iş, içe/dışa aktarma

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

**`app/core/cache.py`** — `chapters` tablosu: çevrilmiş bölümlerin URL-anahtarlı
kalıcı önbelleği. Cache isabeti = API çağrısı yok, anahtar gerekmez.

**`app/core/library.py`** — Sunucu-taraflı **paylaşılan kütüphane** (`books` +
`aliases`): PC ve telefon aynı kitap listesini ve okuma konumunu (`current_ratio`)
görür. `merge_books`/`resolve_slug`: aynı kitabın farklı sitelerdeki slug'larını tek
**kanonik slug**'a bağlar (bölüm + glossary tek kitapta toplanır).
Birleştirme ve silme kitaba bağlı tabloları ŞEMADAN bulur (`_kitap_tablolari`): `book_slug` sütunlu yeni
tablo kendiliğinden taşınır ve silinir. Birleştirmede iki kitapta da olan ayarda HEDEF kitap kazanır
(kullanıcı kararı, 2026-12-23); birincil anahtarın göremediği çakışmalar `_CAKISANI_SIL`de. Eskiden elle
tutulan liste 21 tabloyu geride bırakıyordu (kurallar, profil, türler, yasaklar, okur kararları, defter).
Silme, kitabın işlerini durdurur ve uçuştaki çevirisini iptal eder (`jobs.kitap_silindi`); yoksa o bölüm
kaydedilince silinen kitap rafa geri geliyordu.

**`app/core/jobs.py`** — Arka plan toplu çeviri (sekme kapansa da sürer). İlerleme her bölümde SQLite'a
yazılır; sunucu yeniden başlarsa süren iş kaldığı bölümden sürer (`resume_running`), yalnız o an çevrilen
bölüm baştan alınır.
**GEÇİCİ çeviri hatası işi ÖLDÜRMEZ** (2026-09-10): `TranslateError` alınınca aynı
bölüm `BULK_GECICI_DENEME` (3) kez, aralarında `BULK_GECICI_BEKLEME` (30 sn, sonra
90 sn) beklenerek yeniden denenir. Eskiden tek bir hata `state="error"` yazıp işi
bırakıyordu — 15 bölümlük iş ikinci bölümde ölüyor, kullanıcı kalan 13'ünü hiç almıyor
ve rafta yalnız "! HATA" rozeti kalıyordu. **ÇEKİM hatası bilerek AYRI tutulur**:
`fetch` kendi üstel geri-çekilmesini zaten yapıyor, buradan ikinci bir tekrar katmanı
Cloudflare'e üst üste inmek olurdu. Bekleme `_bekle()` ile PARÇALIDIR (1 sn'lik
adımlar, her adımda durdurma sorgulanır) — tek uzun uyku olsaydı "DURDUR" düğmesi
dakikalarca cevapsız kalırdı.
**Abonelik limiti işi `paused` yapar** (2026-12-23, `translate.LimitDoldu`): limit saatler sonra açılır,
beklemek ve yeniden denemek boşunadır. İş hemen durur, ilerlemesi kalır; kitap sayfasındaki kart sebebi ve
"Kalanı sürdür"ü gösterir (`jobs.resume`). Hata veren iş de aynı karttan sürer. Kendiliğinden sürmez.
**Okur da duraklatabilir** (2026-12-23, ilerleme penceresinde "Duraklat", `jobs.pause`): süren bölüm bitince iş
`paused` olur, aynı karttan sürer. O bölüm bitene dek durum `running` kalır; hemen `paused` yazılsaydı çabuk
sürdürülen işte iki işçi yarışırdı. Rafta "BEKLİYOR" yazar, limitteki işte "LİMİT". `Durdur` hâlâ kalıcı bitirir.
Pencere kapalıyken işi `kitap.js` `kartiBekle` izler.
Davranış sözleşmesi: `docs/superpowers/specs/2026-12-23-limit-bekleme-ve-model-listesi-design.md`.

**Raf rozetini seçen kural İKİ AŞAMALIDIR** (`get_book_job`, 2026-09-10): önce her TİP
kendi EN SON kaydıyla temsil edilir, sonra tipler arasında dikkat önceliği uygulanır
(çalışan iş > hata > gerisi). İkinci aşama tek başınayken aynı tip içinde TARİH yok
sayılıyordu: bulk 09-09'da hataya düştü, kullanıcı 09-10'da yeniden çalıştırıp 10/10
bitirdi, ama raf hâlâ "! HATA" gösteriyordu. Rozet "ilgilenmen gereken bir şey var"
demektir; sorun çözülmüşken orada durması yanlış bilgidir. İlk aşama E-5'i BOZMAZ —
gece check-updates işinin done kaydı yarım bulk hatasının rozetini yine sökmez, çünkü
iki tip ayrı temsil edilir (`tests/test_jobs_types.py` ikisini de tutar).

**`app/core/db.py`** — Paylaşılan SQLite yardımcıları: `db_path()` (`NOVEL_DB_PATH` ile
override), `connect()` (WAL + `busy_timeout`), `ensure_column()` (idempotent migration).

**`app/core/epub_export.py`** — EbookLib ile cache'teki çevrilmiş bölümlerden ePub üretir.

**`app/core/import_book.py`** — EPUB/PDF dosyalarından **GÖRSEL** kitap içe aktarır (web-
romanı gibi düz metin DEĞİL; sayfa/bölümün kendisi çevrilir, resim+düzen korunur). PDF:
her SAYFA = 1 bölüm, kaynak PDF `media`'ya saklanır (`pdf://slug/N`). EPUB: her doküman =
1 bölüm, gömülü resimler `media`'ya çıkarılır + `<img src>` `/media`'ya yeniden yazılır,
gövde HTML'i raw_source'ta (`epub://slug/N`). İkisi de `content_type="html"` sahneli satır;
İÇE AKTARIM ÇEVİRMEZ, yalnız sahneler. Uçlar `POST /api/import/epub` · `/pdf` (ham gövde,
50MB, parse threadpool).

**`app/core/import_translate.py`** — içe aktarılan sayfayı OKUDUKÇA (on-demand) çevir+üret:
PDF → sayfa metin bloklarını bbox'la çıkar, hizalı Türkçe çeviri, orijinali redaction ile
sil + Türkçe'yi aynı yere DİKEY AKIŞLA yaz (üst üste binmesin; Türkçe TTF, font küçülür),
sayfayı PNG render → `<img>` HTML. EPUB → HTML'i temizle (script/on*/href elenir), blok
metinleri yerinde çevir, resim/yapı korunur. MANGA → sayfa görselini **Gemini-vision**'a
gönder (balon metni + bbox + Türkçe), PIL ile orijinali kapat + Türkçe'yi kutuya yaz.
`pipeline._render_import_page` üçünü de çağırır (pdf://·epub://·manga://); sonuç HTML cache'lenir.

**`app/core/media.py`** — içe aktarılan kitapların medyası (`cache/media/<slug>/`: kaynak
PDF, render'lı sayfa PNG'leri, EPUB resimleri). `GET /media/<yol>` ile YALNIZ çevrimiçi
servis (SW DATA_CACHE'ine girmez); path-traversal korumalı.

## Tek veritabanı

Her şey **tek SQLite dosyasında**: `cache/chapters.db` (WAL modu). Mantıksal depolar:
`chapters` (cache) + `ceviri_arsivi`, `books`+`aliases` (kütüphane), `glossary` +
`sozluk_gecmis` / `sozluk_surumu` / `sozluk_red` / `sozluk_yazim` / `sozluk_anlam`,
`settings` (sunucu-taraflı genel ayarlar — bugün yalnız çeviri modeli seçimi) ve
`kullanim` (ücretli model token sayacı). **Merkezi şema/migration
dosyası yoktur** — her modülün `_connect()`'i kendi tablosunu `CREATE TABLE IF NOT EXISTS`
ile tembel oluşturur. Bağlantı yalnız `db.connect()`ten alınır (WAL + 10 sn kilit bekleme; 2026-12-24'ten beri
sözlük ve kütüphane de; salt okunur açan `kitap_profili` hariç). **Yeni sütun eklerken `db.ensure_column()` kullan** (idempotent;
SQLite'ta `ADD COLUMN IF NOT EXISTS` yok). `NOVEL_DB_PATH` env'i yolu değiştirir;
`tests/conftest.py` her testi geçici DB'ye yönlendiren autouse fixture ile izole eder.

- **`translated` bayrağı PARA güvenliğidir** (`cache.list_chapters`). `chapters`
  tablosu SAHNELENMİŞ satır da tutar (içe aktarılan PDF/EPUB/manga sayfaları,
  `translation` NULL, okundukça çevrilir) ve bir bölümü GET'lemek çevirisi yoksa
  ÇEVİRİ TETİKLER — ücretli model seçiliyken PARA harcar. Her iki toplu indirme yolu
  da (elle "çevrimdışı indir" ve otomatik tarama) yalnız `translated` olanları ister:
  ikisi de "indir" diyor, "çevir" demiyor. Bayrak olmadan otomatik tarama, içe
  aktarılan bir kitabı sessizce baştan sona çevirtirdi. **Listeye yeni bir toplu
  indirme yolu eklerken bu süzgeci de ekle.**

- **Bölüm künyesi cache'te saklanır** (`chapters.engine`, `chapters.model`,
  `chapters.added_terms`): hangi motor + zincirin hangi HALKASI çevirdi ve o çeviride
  sözlüğe ne eklendi. Okuyucuda bölüm sonundaki açılır rozet bunu gösterir.
  `engine` artık FİİLEN çeviren sağlayıcıdır (`translate.motor_adi`, tek tanım):
  `gemini` · `mistral` · parçalar farklı sağlayıcıya düştüyse `mistral + gemini`.
  2026-08-30'a kadar sabit `"gemini"` yazıyordu ("tek motor kaldığından sabit") ve
  Mistral zincirin ilk halkası olunca bu doğrudan YANLIŞ bilgiye dönüştü: Mistral'in
  çevirdiği bölüm rozette "GEMINI ile çevrildi" diyordu. Motoru üreten ÜÇ nokta var
  (`translate_chapter`, `_render_import_page`, `manga_engine._save_engine_page`);
  üçü de aynı yardımcıyı çağırmalı, yoksa aynı bilgi için üç ayrı kural oluşur.
  DB'de ikinci-motor denemesinden kalma `claude` satırları da var; okuyucu rozeti
  sağlayıcı adını olduğu gibi büyüttüğü için onlar da doğru etiketlenmeye devam eder
  (yeni motor eklenince rozette ayrı bir dal açmak gerekmez).
  `model` (2026-08-17) fiilen çeviren model adıdır — `_generate_with_fallback` artık
  `(response, model)` döndürüp bunu yukarı taşır; parçalar farklı halkalara düştüyse
  `" + "` ile birleşir. Eklenme sebebi somut: bir deyim hatası tartışılırken "bunu hangi
  model çevirdi" sorusu tahminle cevaplanmak zorunda kaldı. Eski satırlarda NULL.
  DB'de saklanmasının sebebi önbellek isabeti: bölüm ikinci açılışta
  `merge_*` boş döner (her şey zaten kayıtlı), künye DB'den okunmazsa kaybolurdu.
  Künye alanları `save_chapter`'da **`COALESCE(excluded.x, x)`** ile yazılır — künye
  TAŞIMAYAN bir payload (ör. çevrilecek metni olmayan görsel sayfa) aynı satırı
  güncelleyince mevcut künye NULL'a düşmesin (E-16 sınıfı hata, farklı sütunlar).
  **Künyeyi üreten DÖRT nokta var** — `_fetch_translate_save` (okuma/prefetch/toplu),
  `fetch_into_book` ("web'den devam": kitaba URL ile bölüm ekleme), `_render_import_page`
  (PDF/EPUB/manga sayfası) ve `manga_engine._save_engine_page` (yerel motor batch'i
  cache'e KENDİ yazar). Künyeye yeni alan eklerken DÖRDÜNE de ekle: `model` bir süre
  yalnız ilkindeydi, URL ile eklenen bölüm "GEMINI ile çevrildi" deyip hangi halkanın
  çevirdiğini söylemiyordu, görsel bölümde ise rozet hiç çizilmiyordu. Görsel yolda
  künye taşımak için üç çeviri fonksiyonu `(html, model)` döndürür
  (`translate_pdf_page` · `translate_epub_html` · `translate_manga_page`) — modeli
  atan tek satır rozeti sessizce söndürür. Sayfada çevrilecek metin YOKSA model None
  ve künye hiç yazılmaz: "çevrildi" demek yanlış olurdu.

- **Bölüm NUMARASI uydurulabilir bir alandır; ARADAN ekleme onu bozar.**
  `fetch_into_book` ("web'den devam") bir dönem sayfanın KENDİ numarasını yok sayıp
  kuyruk sayacı (`tail+1`) veriyordu ve her ekleme kuyruğun `next`'ini yeni bölüme
  çeviriyordu. Sona ekleme için doğru, ARAYA ekleme için yıkıcı: ölçülen gerçek vaka
  (Shadow Slave 2026-09-02) kuyruk 140'tayken eklenen `chapter-137` 141 numarasını,
  sonra eklenen `chapter-141` 142'yi aldı; zincir de koptu (140 → 137 → 141) ve
  okuma sırası kaydı. Numara önceliği artık: açık argüman → **sayfanın kendi
  numarası** → `tail+1`. Ortadaki adım KOŞULLU — yalnız kitap zaten kaynağın
  numaralandırmasını izliyorsa (kuyruğun URL'sindeki numara `chapter_no`'ya eşitse).
  Koşul şart: `fetch_into_book`'un asıl işi PASTE kitabını web'e köprülemek ve orada
  sayfanın numarası başka bir evrenden gelir (paste kitabın 2. bölümü, sitenin
  1704'ü). Zincir de yalnız gerçekten kuyruğa eklerken kurulur.
  Onarım: **`scripts/bolum_sirasi_denetle.py`** (varsayılan KURU çalıştırma,
  `--uygula` ile yazar; slug verilmezse tüm kitaplar). Üç ayrı denetim:
  numara (URL ve BAŞLIK **birbiriyle** uyuşup `chapter_no`'dan ayrıldığında —
  tek kaynağa dayanmak manga sayfalarını ve "Chapter 0" ön sözlerini bozardı),
  zincir (yalnız AYNI kitapta önbellekli bir bölümü gösteren yanlış bağ; önbellek
  BOŞLUKLU olabildiği için boş/dışarıyı gösteren bağlantı bozukluk sayılmaz) ve
  okuma konumu (`current_url` ölçüttür, ad/numara türetilmiş alanlardır).
  Konumu düzelten yardımcı `library.konum_adini_duzelt` — `upsert_book(
  update_position=False)` bu iş için KULLANILAMAZ, o var olan satıra bilerek hiç
  dokunmuyor (`INSERT OR IGNORE`).

- **slug her şeyin anahtarı**, URL'den türetilir; pipeline cache/glossary'den önce daima
  `resolve_slug` ile kanonikleştirir. Yeni endpoint yazarken bu adımı atlama.
- Durum dökümanları: `PLAN-dayaniklilik.md` (Faz 5, kısmen sevk edildi — bulk kalıcılığı
  bilinçle düşürüldü), `progress.md`, `TODOS.md`.
