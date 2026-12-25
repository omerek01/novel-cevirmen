# Bulut sunucu, dağıtım, yedek, abonelik modelleri

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

## Bulut sunucu (2026-09-12'den beri ASIL kurulum)

Backend **2026-12-10'dan beri AWS'de** 7/24 çalışıyor (Stockholm `eu-north-1`,
`t4g.small` Arm 2 çekirdek / 2 GB + 2 GB swap, 20 GB gp3, Ubuntu 24.04); ev bilgisayarı
devrede değil. Google Cloud deneme süresi 2026-12-11'de bitti ve hesap yükseltilmedi;
eski e2-micro tailnet'te `novel-cevirmen-eski` adıyla, servisi KAPALI durur. Erişim
`https://novel-cevirmen.<tailnet>.ts.net` (Tailscale, **tailnet-only** — `funnel`
KULLANILMAZ, proje kişisel kullanım için dışarıya kapalı kalmalı). Servis systemd
(`novel-cevirmen.service`): açılışta başlar, çökerse kalkar.

**AWS ücretsiz plan ŞARTLARI:** makine ücretsiz DEĞİL, Free Tier kredisinden düşer
(~18 $/ay: makine 0,0172 $/sa + genel IPv4 + disk). Plan 2027-06-10'da ya da kredi
bitince sona erer ve hesap KAPANIR (veri 90 gün tutulur) — o tarihten önce taşınmak
gerekir. CPU kredisi `standard` (unlimited'a çevirme, kredi yakar). Kredi/kalan süre:
`aws freetier get-account-plan-state --region us-east-1`. Güvenlik grubu
`novellink-ssh` yalnız ev IP'sinden 22'ye izin verir; 8000 dışarıya kapalıdır.

**SUNUCU TEK KAYNAKTIR.** `cache/chapters.db` sunucuda yaşar ve orada büyür: yeni
bölümler, sözlüğe OTOMATİK eklenen terimler, okuma konumu. Ev makinesindeki kopya
taşındığı gündeki hâlinde donmuştur. Yerel `start.bat`'ı BAŞLATMA — iki ayrı
kütüphane, iki ayrı okuma konumu ve iki ayrı sözlük oluşur. Gerçek vaka
(2026-09-12): `Saints -> Azizler` kaydı yalnız SUNUCUDA oluştu (orada çevrilen bir
bölümden), yerelde hiç yoktu; sözlük onarımı iki yerde ayrı ayrı koşturuldu.
Sözlük/veri düzeltmeleri SUNUCUDA yapılır; yerel kurulum yalnız geliştirme içindir.

**ESKİ Google Cloud bedava katman şartları** (tarihsel; GCP'ye dönülürse geçerli):
* Ayda **1 adet** e2-micro; ikincisi ücretli.
* Bölge **us-west1 / us-central1 / us-east1**; başka bölge ücretli.
* Boot disk **`pd-standard`**, en fazla 30 GB. Konsol varsayılanı `pd-balanced`
  getirir ve o ÜCRETLİDİR — sürpriz faturaların en yaygın sebebi. İlk kurulumda
  tam bu tuzağa düşüldü, VM silinip `--boot-disk-type=pd-standard` ile yeniden
  oluşturuldu.
* Egress ayda 1 GB bedava. Ölçülen kullanım ~50-100 MB/ay (bölüm başına ~15-20 KB),
  yani sınırın çok altında. İSTİSNA: `cache/media` (içe aktarılan kitaplar) Service
  Worker'a girmez, her erişimde egress yakar — o yüzden sunucuya hiç taşınmadı.

Fatura hesabında **10 TRY bütçe uyarısı** kurulu (%50 ve %100 eşiği). Bu projede
"sessizce paraya dönen arıza" dersi bir kez ödendi (OpenRouter `:free` soneki);
gürültüsüz fatura riskine karşı gösterge şart.

Sunucuya Chromium KURULMADI (AWS'de de): düz HTTP yolu yeterli; 2 GB RAM'de bile
Chromium sıkışık. Yani tarayıcı yedeği bu sunucuda FİİLEN yok — düz HTTP kapanırsa (site CF'i
bölümlere yayarsa) ayrı bir çözüm gerekir, `playwright install chromium` tek başına
yetmeyebilir.

**Dağıtım `git pull`'dur, `scp` DEĞİL** (2026-09-12, kullanıcı kararı). Kod
`github.com/omerek01/novel-cevirmen` (ÖZEL depo) üzerinden gider. AWS sunucusunda
TEK çalışma ağacı var: **`~/novel-cevirmen`, `roman-baglam` dalı**; `.venv`, `.env`
ve `cache/` da onun içinde. (GCP'deki ikinci ağaç `~/novel-cevirmen-sozluk` ve onu
gösteren `sozluk.conf` taşınmadı.) Kuşkuda `systemctl cat novel-cevirmen | grep -E
"WorkingDirectory|ExecStart"` son satırına bak. Sunucu depoya SALT-OKUNUR bir
**deploy key** ile bağlanır (`~/.ssh/novel-cevirmen-deploy`, `~/.ssh/config`'te
`github.com` kaydı): sunucuda yazma yetkisi olan bir token durmaz, ve anahtar
yalnız BU depoyu açar. Erişim `ssh -i ~/.ssh/novellink_aws OMEREK@novel-cevirmen`
(Tailscale MagicDNS adı; IP `100.127.103.26`). `-i` ŞART: başka anahtar kabul edilmez.
Tailscale çökerse yedek yol genel IP'dir (yalnız ev IP'sinden açık; makine durdurulup
başlatılırsa değişir: `aws ec2 describe-instances --filters Name=tag:Name,Values=novel-cevirmen`).

```bash
ssh -i ~/.ssh/novellink_aws OMEREK@novel-cevirmen 'cd ~/novel-cevirmen && git pull --ff-only && sudo systemctl restart novel-cevirmen'
```

Dört kural:
* **Şema değiştiren sürümden ÖNCE sunucu DB'sini yedekle** (`cp cache/chapters.db
  cache/chapters.db.yedek-<tarih>`; WAL açıkken `sqlite3 ... ".backup ..."` daha
  güvenli). Göçler tembel ve eklemelidir ama ilk bağlantıda canlı veriye yazar.
* **Restart'tan ÖNCE süren çeviri var mı bak** (`canli-dagitim` becerisinin betiği bakar). Restart o an
  çevrilen bölümü öldürür; toplu iş kaldığı bölümden sürer ama **uçuştaki ön ısıtma (prefetch)** iş
  değil daemon thread'dir, `/job` onu GÖSTERMEZ. API modelleri `api_olay`'dan, **abonelik modelleri
  yalnız uygulamanın alt süreçlerinden** (`pgrep -P <MainPID>`) görünür: `api_olay`'a yazılmazlar.
  Vaka 2026-10-19 (#1043): deploy restart'ı süren ısıtmayı öldürdü, okur 6 dk bekledi.
* **Yalnız `app/web/` değiştiyse restart GEREKMEZ** — statikler her istekte
  diskten okunuyor. Python değiştiyse gerekir (süreç açılışında yükleniyor).
  Açılış e2-micro'da ~8 sn sürer; hemen atılan `curl` 000 döner, panik etme.
* **`cache/`, `.env`, `.venv/` takip EDİLMEZ** (`.gitignore`), yani `git pull`
  ve hatta `git reset --hard` onlara dokunmaz — takipsiz dosyalar silinmez.
  Yine de `--hard`'a geçmeden önce `git reset` (MIXED) + `git diff
  --ignore-cr-at-eol` ile gerçek farkı gör: sunucuya elle konmuş bir düzeltme
  varsa sessizce kaybolur. (Dosyalar scp ile gittiği için sunucuda CRLF, repoda
  LF — satır sonunu yok saymazsan HER dosya "değişmiş" görünür.)
(Tailscale ile 7/24 sunucu kurulumu ve sorun giderme).

### Günlük yedek (2026-12-23)

Kullanıcı kararı: yedek ev bilgisayarında durur, yenisi alınınca eskisi silinir (tek kopya).
`repos\novel-cevirmen\yedek\chapters-<tarih>.db`; son denemenin sonucu aynı klasörde `durum.txt`.
Yalnız veritabanı alınır; `.env` anahtarları ve `cache/media` yedekte YOK.

- Windows Görev Zamanlayıcı'daki "Novel Cevirmen yedek" görevi `scripts/yedek_al.py`yi saatte bir çalıştırır; son
  yedek 20 saatten yeniyse hemen çıkar. Tailscale kapalıyken alamaz, açılınca telafi eder. 3 günden uzun süre
  alınamazsa ekranda uyarı penceresi çıkar. **Betiğin ya da `.venv`in yeri değişirse görevi de güncelle.**
- Yenisi inip `integrity_check`ten geçmeden eskisi silinmez. Bölüm ya da terim sayısı %10'dan çok azalmışsa eskisi
  `-saklandi` adıyla kalır ve silinene dek günde bir uyarı çıkar (kayıplı hâl sağlam yedeğin yerine geçmesin). Küçük
  bir kitabın silinmesi bu eşiğe takılmaz: yanlış silme ertesi yedekten önce fark edilmeli.
- Sunucudaki 5 eski elle alınmış veritabanı kopyası silindi (kullanıcı onayı, 2026-12-23). `~/novellink-yedek-20261210`
  klasörü ve arşivi DURUR: yalnız veritabanı değil, sunucu ayarları, anahtarlar ve geri yükleme rehberi de içinde.
- Geri yükleme (2026-12-23'te yedeğin kopyası uygulamayla açılarak denendi; sunucuda denenmedi): dosyayı sunucuya
  `cache/geri.db` adıyla kopyala, servisi durdur, `chapters.db`yi `-wal` ve `-shm` dosyalarıyla BİRLİKTE başka klasöre
  taşı (`-wal`de henüz işlenmemiş son bölümler olabilir), `geri.db`yi `chapters.db` yap, servisi başlat.

### Abonelik modelleri (2026-12-22)

`abonelik/…` modelleri API yerine sunucudaki iki programı çalıştırır (`_abonelik_uret`, `_agy_uret`). Yedeksizdir:
limit dolarsa çeviri durur ve sebebi yazar, toplu iş bekler (`paused`). Kalite denetimi ve paragraf onarımı
ücretsiz modele iner, cilalama atlanır. Kullanıcı, aboneliğiyle yapılabilen adımlara API ücreti ödemek istemiyor.
Abonelik çağrıları `api_olay`'a yazılmaz: "API durumu" ekranı ve aşama süreleri onları göstermez.

- **Claude** (Opus 5.6, Sonnet 5.6): `~/.local/bin/claude`. Anahtar `.env`de `CLAUDE_CODE_OAUTH_TOKEN`, bir yıl
  geçerli. Yenilemek: bilgisayarda `claude setup-token`, sonra sunucuda `~/claude-bagla.sh`.
- **Gemini** (4 Neon, Helium): `~/.local/bin/agy`, Google AI Pro. Yeniden giriş: sunucuda `agy login --no-browser`.
  Kota: `agy usage`. Araç yasağı `~/.gemini/antigravity-cli/settings.json` içindedir; eksikse Gemini çalışmaz.
  Google şartları `agy`yi "ham model vekili" yapmayı yasaklar; kullanıcı erişimin askıya alınabileceğini bilerek istedi.
- Windows'un `ssh`i anahtar dosyasını reddeder; giriş için `C:\Program Files\Git\usr\bin\ssh.exe -t` kullanılır.
- Bellek biterse site kapanmasın diye serviste `OOMPolicy=continue` var (`novel-cevirmen.service.d/oom.conf`).
