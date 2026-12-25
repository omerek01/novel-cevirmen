# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> Bu proje ile ilgili tüm kod, yorum ve döküman **Türkçe**dir; aynı dili sürdür.
> (Not: proje tesadüfen `gstack\` klasörü altında duruyor ama gstack ile ilgisi
> yoktur — global gstack talimatları buraya uygulanmaz.)

## Proje ne

Kişisel bir **web roman çeviri okuyucusu**. İngilizce web romanlarını (novelbin,
novelfull, freewebnovel, webnovel) Cloudflare arkasından çeker, **özel isimleri
bozmadan** Gemini ile Türkçe'ye çevirir ve telefon-öncelikli bir PWA okuyucuda
sunar. Backend bir Windows PC'de çalışır; telefondan Tailscale (`100.x.x.x`) veya
aynı Wi-Fi LAN üzerinden `:8000`'e bağlanılır. **Sadece kişisel kullanım** —
satma/yayınlama yok (yasal gri alan). Tasarım gerekçesi: `TASARIM.md`.

## Çalışma düzeni (2026-12-21)

- Yeni iş yalnızca `repos\novel-cevirmen\.worktrees\roman-baglam` kopyasında (dal `roman-baglam`) yapılır.
  Kök klasör eski bir daldadır ve kaydedilmemiş değişiklik içerir; silinmez, geri alınmaz. Eski kopya
  `Desktop\PROJELER\gstack\novel-cevirmen` altında duruyor, orada çalışılmaz.
- Kullanıcı onayı olmadan push, dağıtım ya da sunucuda değişiklik yapılmaz. `.env` okunmaz.
- Sunucuya bakarken ve canlıya alırken `Desktop\Yonetici\.claude\skills\canli-dagitim\SKILL.md` izlenir.
- Bu kopyada `.venv` yok: `..\..\.venv\Scripts\python.exe`. Bütün testler uzun sürer; dosyalar altı parçaya
  bölünüp aynı anda koşulur (~45 sn). `DURUM.md` ve `progress.md` eskidir.
- Tarayıcı testleri (`NOVEL_TARAYICI_TEST=1`) altı parçada ~110 sn sürer. Sözlük inceleme listesi makine yüklüyken geç
  gelir (uygulamada "hesaplanıyor…" yazar, kaybolmaz); 5 sn'lik varsayılan sınır testleri boş yere düşürüyordu. Sınır
  45 sn, tıklama 60 sn yapıldı (`tests/tarayici/conftest.py`, 2026-12-23; dört test yük altında 24/24 geçti). Artık
  "zaten düşüyor" denmez: düşen test gerçek hata sayılır, nedeni bulunur.
- Açık işler `TODOS.md` dosyasında; sıradakini kullanıcı seçer.
- Kullanıcı 2026-12-23'te listeden kendisi çıkardı, yeniden önerilmez: sesli okuma, bölüm sonu anlama soruları, giriş
  koruması (parola), bölüm baştan çevrilince paragraf düzeltmelerinin korunması.
- Vertex modelleri ayar listelerinde gizli (Google Cloud hesabı kapandı, 2026-12-11); kayıtlıysa görünür ve çalışmayı dener.
- Shadow Slave sözlük kararı (kullanıcı, 2026-12-22): "Hollow" yer adları **Oyuk** ile çevrilir (Birinci Kaburga
  Oyuğu, Birinci Kaburga Oyukları, Oyuk Dağı, Büyük Oyuk); "Çukur" kullanılmaz. Princes of War = Savaş Prensleri,
  Blessing Dusk = Alacakaranlık Kutsaması. Canlı kayıtlar 2026-12-22'de buna göre düzeltildi.
- Çeviri skill'i `senshinji/claude-translation-skill` incelendi (2026-12-21), kurulmadı: resmî belge çevirisi
  için. Alınabilecek fikir: çeviriyi iki yönlü denetlemek (uydurulan metin / atlanan metin).

## Komutlar

Windows + `.venv` tabanlı. Kabuk PowerShell; Bash aracında yol `.venv/Scripts/...`.

```powershell
# Kurulum (bir kez)
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt   # KÖK requirements.txt kanonik
.\.venv\Scripts\python.exe -m playwright install chromium

# Çalıştırma — tam akış (CDP Chrome yardımcısı + sunucu, 3 erişim adresini basar)
start.bat
# Çalıştırma — sadece sunucu
.\.venv\Scripts\python.exe app\server.py      # uvicorn, 0.0.0.0:8000

# Test (kök dizinden; ağ/Gemini çağırmaz, çevrimdışı ~20 sn). `tests` VER: kökte
# koşunca takip dışı scratch/ klasöründeki betikler toplanıp çöküyor.
.\.venv\Scripts\python.exe -m pytest tests
.\.venv\Scripts\python.exe -m pytest tests\test_api.py::test_books_empty   # tek test
# Arayüz modüllerinin saf mantığı (Node; pytest de test_js_birim.py ile çağırır)
node --test "tests/js/*.test.mjs"        # klasör değil DESEN ver
# Gerçek tarayıcı testleri (Playwright, isteğe bağlı; kendi test sunucusunu açar)
$env:NOVEL_TARAYICI_TEST=1; .\.venv\Scripts\python.exe -m pytest tests\tarayici
```

Lint/format adımı **yok** (ruff/flake8/black yapılandırması yok). Kod kalitesi
elle sürdürülüyor. `pytest.ini`/`pyproject.toml` yok — testler `tests/conftest.py`
içindeki `sys.path` eklemesiyle çalışır.

## Mimari (büyük resim)

```
[Telefon/PWA]  ──GET /api/chapter?url=…──►  server.py (FastAPI)
                                               │
                                          pipeline.get_or_translate()   ◄── jobs.py (toplu) da AYNI yolu kullanır (DRY)
                                               │
                    cache HIT? ──evet──► anında dön (API'siz)
                                               │ hayır
                          fetch.py (Cloudflare'i aş, HTML ayıkla)
                                               │
                       translate.py (Gemini EN→TR, isim koru, parça+bağlam)
                                               │
                   cache.save + glossary.merge_names + library.upsert
```

## Konu dosyaları: işe başlamadan ilgili olanı oku

Ayrıntılar, ölçümler ve tuzaklar `docs/ajan/` altındadır; kendiliğinden yüklenmez. Bir alana dokunmadan önce o satırın
dosyasını oku, hepsini birden okuma. Uzun dosyada önce konuyu ara (`Grep`), sonra o bölümü oku.

| Dokunduğun yer | Dosya |
|---|---|
| `server.py`, `pipeline.py`, kaynak seçimi, "yeniden çevir" | `docs/ajan/genel-akis.md` |
| `fetch.py`, Cloudflare, yeni site, karışık paragraf sırası | `docs/ajan/bolum-cekme.md` |
| `translate.py` model zinciri, model ekleme/çıkarma, sağlayıcılar, düşünme, maliyet, parça boyutu | `docs/ajan/ceviri-modelleri.md` |
| Anahtar havuzu, 429/503, soğuma, `api_durum.py`, API durum paneli | `docs/ajan/api-anahtarlari.md` |
| Sözlük uyumu, İngilizce kalıntı, kısalma, ret, karşılık sapması, otomatik onarım | `docs/ajan/ceviri-denetimleri.md` |
| `SYSTEM_INSTRUCTION` ve prompt metni | `docs/ajan/ceviri-istemi.md` |
| `glossary.py`, terim eşleştirme, koşullu kayıt, sözlük ekranı, anlamlar | `docs/ajan/sozluk.md` |
| `sozluk_kapi.py`, sözlük doğrulama ve inceleme | `docs/ajan/sozluk-kalite.md` |
| `varlik_*.py`, bağlar, bilgi durumu, spoiler süzgeci | `docs/ajan/varlik-ve-bilgi-grafigi.md` |
| Tablolar, `cache.py`, `library.py`, `jobs.py`, `db.py`, içe aktarma, ePub, künye, bölüm numarası | `docs/ajan/veri-ve-kitaplik.md` |
| `app/web/`, service worker, çevrimdışı kayıt, okuma konumu, sonsuz okuma, okuma kaydı | `docs/ajan/arayuz-ve-okuma.md` |
| `.env` değişkenleri | `docs/ajan/ortam-degiskenleri.md` |
| Bulut sunucu, dağıtım, günlük yedek, abonelik modelleri | `docs/ajan/sunucu.md` |

Yeni bilgi buraya değil ilgili konu dosyasına yazılır. Buraya yalnız her işte gereken kural girer.

## Her işte geçerli kurallar

- **Para:** ücretli model yalnız kullanıcı açıkça seçince çalışır, ücretsiz zincirin yedeği olamaz. Çevirisi olmayan
  bölümü GET'lemek çeviri başlatır; toplu indirme yalnız `translated` olanları ister.
- **Arayüz kabuğu değişince** (`app.js`, `js/*.js`, `index.html`, `style.css`) `app/web/sw.js` içindeki `SHELL_CACHE`
  sürümünü artır; yoksa telefon eski arayüzü gösterir.
- **Veritabanı:** tek dosya `cache/chapters.db`. Bağlantı `db.connect()`ten alınır, yeni sütun `db.ensure_column()` ile
  eklenir. Asıl veri SUNUCUDADIR; yerel `start.bat`'ı gerçek kullanım için başlatma.
- **slug** her şeyin anahtarıdır: cache ya da sözlükten önce `resolve_slug` ile kanonikleştir.
- **`/api/chapter` sync kalır**, `async` yapma (Playwright sync API'si).
- Kaldırılmış bir özelliği, modeli ya da ayarı geri eklemeden önce konu dosyasındaki ölçümü oku.

## Test yazımı

Testler **çevrimdışıdır** — Playwright/Gemini çağıran endpoint'ler (`/api/chapter`,
bulk başlatma) test edilmez; saf fonksiyonlar (translate ayrıştırma, fetch nav çıkarımı),
SQLite roundtrip'leri ve ağ gerektirmeyen endpoint'ler (`TestClient`) kapsanır. `conftest.py`
`app/`'i `sys.path`'e ekler ve `NOVEL_DB_PATH`'i geçici DB'ye ayarlar (autouse), böylece
testler `from core import …` / `import server` yapabilir ve gerçek DB'ye dokunmaz.

**Test tuzakları (ölçüldü):**
* **Simetrik ilişki testleri iki yönü de aramalı:** bağ kimliğe göre sıralanıp saklanır
  ve kimlikler rastgeledir — tek yön arayan test rastgele düşer (ölçüldü: 5 koşuda 4).
- **`page.wait_for_function` ASYNC yüklemi BEKLEMEZ** — dönen Promise truthy, anında geçer
  (`"async () => false"` 0,03 sn). Sunucu durumunu fetch ile bekleyen her iddia için
  `tests/tarayici/yardimci.js_bekle`. Statik tel tuzağı var. Yeni tarayıcı testini
  MUTASYONLA sına: bu projede ilk seferde geçen testlerin ikisi dişsiz çıktı.
- **Okuyucu dışındaki bölüm GET'leri `track=0` taşır** (indirme, kaynak getirme): yoksa
  sunucu okuma konumunu o bölüme taşır. `tests/test_konum_izleme_js.py` tutar.
- Commit'i pytest ÇIKIŞ KODUNA bağla; `| tail` zincirinde kod kaybolur.
