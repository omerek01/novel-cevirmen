# Ortam değişkenleri

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

## Ortam değişkenleri (`.env`, kök dizinde)

| Değişken | Zorunlu | Ne işe yarar |
|---|---|---|
| `GEMINI_API_KEY` | Evet | Zincirin BİRİNCİ anahtarı (yalnız yeni çeviri için; cache isabeti gerektirmez) |
| `GEMINI2_API_KEY` | Hayır | İKİNCİ anahtar: birincinin kotası dolunca (429) aynı MODELDE devralır. Yoksa sessizce atlanır. Ad esnek — `GEMINI_API_KEY_2` / `GEMINI3_API_KEY`… da tanınır, sıra addaki sayıdan gelir. **Kota PROJE başına olduğu için ayrı bir Google Cloud projesinden alınmadıkça hiçbir şey kazandırmaz** |
| `SANDBASE_API_KEY` | Hayır | Seçilebilir `sandbase/deepseek/deepseek-v4.1-flash:free` (sandbase.ai, ÜCRETSİZ). Varsayılan zincirde yok, YALNIZ okuyucudan seçilince. Yoksa seçenek anahtarsız sayılıp atlanır |
| `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` | Hayır | Seçilebilir Cloudflare Workers AI modelleri (Qwen 3.8 27B, Gemma 4 26B; ücretsiz günlük kota). İkisi birlikte gerekir; biri yoksa seçenekler anahtarsız sayılıp atlanır |
| `NVIDIA_API_KEY` | Hayır | Seçilebilir NVIDIA modelleri: Kimi K3.1 Pro, Nemotron 3 Ultra, GLM-5.3 Flash, Step 5, Qwen4 35B, Inkling 2 Small (build.nvidia.com, ÜCRETSİZ, kartsız). Zincirde NVIDIA halkası yok (`z-ai/glm-5.3` 2026-12-11'de çıktı). Yoksa seçenek sessizce atlanır |
| `VERTEX_PROJE` | Hayır | Vertex halkası (`vertex/gemini-3.6-flash`) için Google Cloud proje kimliği. **ÜCRETLİ** (deneme kredisinden düşer), YALNIZ okuyucudan seçilince. Sır değil — kimlik VM servis hesabı. `VERTEX_KONUM` boşsa `global`. Yoksa halka sessizce atlanır |
| `CLAUDE_API_KEY` | Hayır | Claude halkaları (`claude-haiku-4-5` · `claude-sonnet-5`). **ÜCRETLİ** ve YALNIZ okuyucudan açıkça seçilince kullanılır — ücretsiz zincir asla buraya inmez. `ANTHROPIC_API_KEY` de tanınır (SDK'nın kanonik adı). Yoksa halka sessizce atlanır |
| `FETCH_HTTP_FIRST` | Hayır | `0` → düz HTTP yolunu KAPAT, doğrudan tarayıcıya düş. **ACİL ÇIKIŞ**; varsayılan açık. Bölüm sayfalarında CF koruması yok, düz HTTP 1 sn'de çekiyor (tarayıcı yolu aynı bölümde 68 sn) |
| `FETCH_PROXY` | Hayır | Çekimi residential proxy üzerinden çıkarır (`http://kullanıcı:parola@host:port`; parolada `@` varsa `%40` diye yüzde-kodla). Bulut sunucuda **gerekmedi** — engel IP değil TLS'ti, `curl_cffi` çözdü. Sigorta olarak durur |
| `FETCH_BLOCK_ASSETS` | Hayır | `1` → TARAYICI yolunda resim/font/medya indirilmez. `script`/`stylesheet` ASLA engellenmez (CF challenge JS ile çözülür). Manga etkilenmez (`_extract_html`'den geçmez) |
| `FETCH_CDP_URL` | Hayır | Örn. `http://127.0.0.1:9222` → sert CF için gerçek Chrome'a bağlan. Bulut sunucuda BOŞ (gerçek Chrome yok) |
| `FETCH_HEADLESS` | Hayır | `0` → görünür pencere (CF'i bir kez elle çözmek için) |
| `NOVEL_DB_PATH` | Hayır | Test/CI'da DB'yi geçici dosyaya yönlendirir |
| `CEVIRI_ANALIZ` | Hayır | `0` → çeviriden önceki ayrı analiz/özet çağrısını kapatır (eski yol). Kodda varsayılan açık, **canlıda kapalı** (2026-10-11): 8 bölümlük kör kıyasta anlama/akışa ölçülebilir katkısı çıkmadı, süreyi ~%70 uzatıyor (`reports/anlam-baglam-arastirma/RAPOR.md`) |
| `CEVIRI_STIL` | Hayır | `0` → analiz bağlamındaki kısa üslup talimatını kaldırır. Analiz kapalıyken etkisiz |
| `CEVIRI_BELLEK` | Hayır | `1` → tutarlılık belleği (`core/ceviri_bellek.py`): önceki 30 bölümün hizalı paragraflarından bu bölümdeki adları/hitapları taşıyan en fazla 10 kısa çift istemin başına konur. Varsayılan kapalı; kıyasta kazanç ölçülmedi |
| `CEVIRI_KALITE` | Hayır | `0` → kalite katmanını (bölüm denetimi + kanıtlı paragraf onarımı) kapatır. Varsayılan açık. Önce onarır (en çok 3 tur), onaramadığını son çare olarak işaretler; çeviriyi asla düşürmez (`docs/CEVIRI-KALITE.md`) |
| `CEVIRI_CILALA` | Hayır | `1` → Türkçe cilalama turu (`core/ceviri_cilala.py`): çeviriden sonra, kalite katmanından önce tek çağrıyla çeviri kokusu giderilir (anlam ve sözlük korunur; yeni sözlük ihlali/İngilizce kalıntı getiren ya da boyu tutmayan paragraf özgün kalır, hata çeviriyi düşürmez). Varsayılan kapalı. Ölçüm 2026-10-13 (`scripts/cilalama_kiyas.py`, 12 SS bölümü, cilalı+kalite : canlı): akıcılık 41-13, anlam 37-26, bölüm akışı 5-0; bölüm başına ≈+1 çağrı |
| `CEVIRI_OZET` | Hayır | `1` → bölüm özeti zinciri (`core/ozet_zinciri.py`, AI Novel Translation yöntemi): çeviriden önce tek çağrıyla bu bölümün kısa Türkçe özeti çıkarılır (girdi: önceki bölümün kayıtlı özeti + ilgili sözlük + bölüm); çeviri istemine yalnız bu bölümün özeti eklenir, özet `ozet_zinciri` tablosuna yazılıp sonraki bölüme gider. Yeni adlar sözlüğe otomatik yazılmaz. Varsayılan kapalı; ölçülmeden açılmaz |
| `SOZLUK_SIRADAN` | Hayır | `1` → büyük harfli sözlük kaydı parçada cümle ortasında hiç büyük harfle geçmiyorsa satırına `translate.SIRADAN_ISARETI` konur; model sıradan kelimeye büyük harfli terim basmaz ("armor" → "Zırhları" sınıfı). Varsayılan kapalı; bayrak kapalıyken prompt bayt bayt aynıdır |
| `SOZLUK_TERIM_OLCUTU` | Hayır | `1` → çeviri isteminde detected_terms ölçütü "adlandıran ve tutarlılık gerektiren ifade" olur (sıradan sözcük, sıradan çoğul ve kayıtlı terime sayı/unvan eklenmiş birleşim girmez) ve sözlük satırı türünü taşır (`Tier -> Kademe  [rütbe]`). Varsayılan kapalı; kapalıyken istem bayt bayt aynıdır. Canlıda AÇIK (2026-11-24, drop-in `sozluk-terim-olcutu.conf`). Ölçüm: `scripts/terim_olcutu_kiyas.py --o-anki` (5 bölüm: kapıya takılan aday 8 → 2, temiz 14 → 15, ihlal 1 → 0) |
| `CEVIRI_ISTEM_KURALLARI` | Hayır | `1` → sistem talimatına diyalog/anlatım ayrımı, ünlem ve yansıma sözcük karşılıkları, büyük/küçük harfin kaynağı izlemesi ve sistem/rün bloğu biçim kuralları girer; kısalma, terim alanı ve hizalama onarımında yeniden denemeye reddin sebebi söylenir (`translate._ret_notu`). Varsayılan kapalı. ÖLÇÜLDÜ (2026-11-24, 12 SS bölümü, 3.8 Flash, kör 2.5 Pro hakem; `reports/istem-kurallari-2026-11-24/RAPOR.md`): hedef hatalar taban yolda da yok, anlam/akıcılık/tutarlılık farkı gürültü tabanı (L2:L) içinde. Kullanıcı okurken kendisi denemek için canlıda AÇIK (2026-11-24, drop-in `ceviri-istem-kurallari.conf`; geri almak: dosyayı sil, `daemon-reload` + restart). Lakap ve aile adı politikası (`translate.LAKAP_AILE_KURALI`, 2026-11-24) bayraksızdır: çeviri, terim önerisi, sınıflama ve doğrulama aynı metni kullanır |
| `oneri_modeli` (ayar tablosu, ortam değişkeni değil) | Hayır | Sözlük "Öner" düğmesinin (`translate.suggest_term`) modeli: tanınan bir ad kayıtlıysa zincir onunla kurulur (`translate.oneri_zinciri`), boşsa seçili çeviri zinciri. Canlıda BOŞ (2026-12-23 okundu; Vertex hesabı kapandı). 2026-11-24 ölçümü: seçili Argon 429 + 3.6 Flash 503 iken öneri 18-72 sn sürüyor ya da düşüyordu. Ölçüm (3 terim): 3.8 Flash 1,5-2 sn doğru; 3.1 Pro önizleme ~5 sn aynı; 2.5 Pro ~5 sn ve Türkçe karşılığı vermedi. Canlı uçta yeniden başlatma sonrası ilk çağrı ~30 sn (soğuk Vertex istemcisi), sonra 3-4 sn |
| `dogrulama_modeli`, `sozluk_otomatik_dogrulama` (ayar tablosu) | Hayır | Sözlük doğrulamasının (`sozluk_dogrulama.cevirinin_zinciri`) modeli: tanınan bir ad kayıtlıysa zincir onunla, boşsa seçili çeviri zinciri; canlıda `abonelik/claude-opus-5-6` (2026-12-23 okundu; ayrı model gerekçesi 2026-12-07: Argon'la 7 günde 89 çağrının 43'ü 429). `sozluk_otomatik_dogrulama=0` çeviri akışının kendiliğinden başlattığı doğrulamayı (bölüm sonrası arka plan + bölüm öncesi senkron) kapatır; yeni otomatik terim doğrulanmadan bekler (önce-bekleme: istemde yok), elle "İncelenecekleri doğrula" çalışır. Düğme inceleme listesinde (`POST /api/settings/sozluk-dogrulama`). **İnceleme modu:** liste açıkken istemci 30 sn'de bir `POST /glossary/inceleme` yoklar; sunucu bu sürede otomatik işi başlatmaz (senkron yol da atlar), son yoklamadan 75 sn sonra mod biter. İstemci arka plandan gelen listeyi çizmez, "Liste değişti — Yenile" çıkarır; kullanıcının kendi kararının sonucu her zaman çizilir |

Sunucuda bu bayraklar `.env` yerine systemd ek dosyasıyla verilir
(`/etc/systemd/system/novel-cevirmen.service.d/*.conf`, `Environment=AD=değer`):
uygulama `.env`'i `load_dotenv(override=False)` ile yükler, systemd'nin verdiği değer kazanır.
Bayrağı değiştirmek `.env`e dokunmayı gerektirmez; `daemon-reload` + servis yeniden başlatma yeter.
Kollar arası kör kıyas: `scripts/anlam_kiyas.py` (`hazirla` → `calistir` → `yargila` /
`yargila-bolum` → `ozet` / `ozet-bolum`); kollar `KOLLAR` sözlüğündeki bayrak kümeleridir.
**Karakter defteri** (2026-12-07 kullanıcı kararı: canlı işçi, Defter ekranı, çeviri kartı
`CEVIRI_GRAFIK`, hitap onarımı ve wiki araştırması KALDIRILDI; "kullanışlı değil, boşuna çeviri
istemi harcıyor"). Kalan: elle çalışan çıkarım betiği ve topladığı tablolar (`defter_iddia`,
`varlik_bag`…); sözlük incelemesi takma ad/tür önerisini bu tablolardan okur
(`karakter_defteri.sozluk_nedenleri`, `/defter/takma-ad`). Yeni bölüm artık defterden geçmez.
Pilot/doldurma: `scripts/karakter_defteri.py` (`--kuru`, `--taban`,
`--pilot N --calistir`, `--from/--to --es K --calistir`, `--uzlastir`, `--metrik`, `--ornek`).
Bölümler bağımsız işlenir (N−1 zinciri yok), paralel koşar. Bağlar `varlik_bag`a yalnız
`aday` yazılır; hitap tablosu geçmiş çeviriyi ölçer, elle karar (`defter_hitap_karar`) üstündür.
`hitap_uyumu` (ölçüm) gruba hitabı (`cogul`/`belirsiz`) SAYMAZ: çoğul "siz" tekil çiftin "sen"iyle
çelişki değildir (2026-10-15, eski işaretlerin ~%63'ü bu yanlış alarmdı).

**BAŞLIKSIZ RÜN SATIRLARI** (2026-10-15, kullanıcı bildirimi: "848'den sonra gölge parçası
güncellenmedi"). Sonraki bölümlerde Sunny rün listesini `Name:` başlığıyla AÇMADAN tek satıra
bakıyor ("Shadow Fragments: [870/4000]."); çözücü bunları atıyordu. 995 bölümlük tarama ~120
atlanan satır buldu. Kurallar (`varlik_grafigi.sistem_baglarini_bul`), hepsi "yanlış sahip, eksik
kayıttan kötüdür" ilkesiyle: sayacın sahibini PAYDA söyler (`_sayac_sahibi`; Sunny 1000 x çekirdek,
Saint 200, Nightmare 300) ve tablo bölümler arasında taşınır (`paydalar`; tek bölüm akışı onu
defterden/`varlik_deger`den okur); başlıksız küme ("Aspect: [Shadow Slave].") bölümün son
`Name:`/`Master:` öznesine, yoksa ana karaktere gider (`Rank`/`True Name`/`Class` hariç); Anı/
gölge/yankı blokları da o özneye aittir (353: Nephis'in Nameless Sun'ı Sunny'ye yazılıyordu);
başlıksız efsun satırı satıra EN YAKIN paragrafta adı geçen TEK bilinen Anıya gider. Gölge
yetenekleri, Death Charge / Vanquished Foes / Nightmares required sayaçları ve köşeli
"[Shadow Fragments: 14/1000]." biçimi de okunur. Tarama yeniden: `sistem_baglarini_bul`u her
bölümde çalıştırıp `_RUN_SATIRI`na uyan satırın değerinin çıktıda olup olmadığına bakmak.

`OPENROUTER_API_KEY` · `MISTRAL_API_KEY` · `GROQ_API_KEY` · `CEREBRAS_API_KEY` 2026-09-02'de
ARTIK OKUNMUYOR (Gemini dışı sağlayıcılar kaldırıldı). `.env`'de kalmaları zararsızdır ama
hiçbir işe yaramaz.

**Anahtar kapısı ANAHTAR HAVUZUNA bakar** (2026-09-02, `translate.ceviri_anahtari_var_mi`).
Eskiden `if not api_key` diye sorulup "GEMINI_API_KEY ayarlı değil" hatası veriliyordu; ikinci
anahtar yalnız `.env`'de durabildiği için bu, pekâlâ çalışabilecek bir kurulumu sebepsiz
reddederdi. Gemini istemcisi ayrıca TEMBEL kurulur (`translate._gemini_fabrikasi`):
`_generate_with_fallback` kurulmuş istemci değil FABRİKA alır, istemci ancak gerçekten
kullanılacağı anda kurulur — böylece hiç inilmeyen bir halka için anahtar zorunlu olmaz.
Zincirin TAMAMI anahtarsızlıktan düşerse hata mesajı "modeller meşgul" değil "API anahtarı
yok" der (yanlış teşhis kullanıcıyı beklemeye iterdi).

**Test tuzağı:** `server` importu `.env`i pytest sürecine yüklüyor, bu yüzden "anahtarsız
reddedilir" testleri anahtar değişkenlerini `translate.gemini_anahtar_degiskenleri()` ile
TÜRETİP döngüyle `delenv` etmeli. Adları tek tek yazmak, üçüncü bir anahtar eklendiğinde
testi sessizce geliştiricinin makinesindeki `.env`e bağımlı kılar.


`.env` git'e girmez (`.gitignore`); ikinci makineye elle kopyalanır — bkz. `KURULUM.md`
Şablon: `.env.example` (tüm değişkenler, değerler BOŞ). Ad `.env.ornek` DEĞİL —
güvenlik araçları `.env.<sonek>` desenini gerçek sır dosyası sayıyor ve yalnız
`.example/.sample/.template/.dist` soneklerini istisna tanıyor.
