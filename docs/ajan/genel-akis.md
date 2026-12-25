# Genel akış: sunucu ve pipeline

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

**`app/server.py`** — FastAPI uygulaması + tüm HTTP endpoint'leri; giriş noktası
(`__main__` → uvicorn). Kök `.env`'i yükler, `app/web`'i statik PWA olarak `/`'e
mount eder (API rotalarından **sonra**). `/api/chapter` bilinçli olarak **sync
def**'tir: Playwright sync API'si FastAPI'nin thread havuzunda koşsun diye —
saf-heves ile `async`'e çevirme.

**`app/core/pipeline.py`** — Tek orkestrasyon noktası. Hem HTTP endpoint'i hem
arka plan toplu-çeviri işi bunu kullanır. Sıra: refresh değilse cache'e bak →
kaynak seç → slug'ı kanonikleştir → glossary çek → `translate_chapter` → cache'e yaz →
glossary/library güncelle. `FetchError`/`TranslateError` yukarı sızar.

**Kaynak seçimi siteye inmeden ÖNCE dört dala bakar** (`_do_fetch_translate_save`):
görsel içerik (`content_type="html"`) → sayfa render; içe aktarılmış `raw_source` →
ondan çevir; sentetik URL ama kaynak yok → 404; **önbellekte hizalı İngilizce kaynak
(`chapters.source_text`) → `_onbellek_kaynagi`, web'e HİÇ gitme**; hiçbiri değilse
`fetch_chapter`. Dördüncü dal 2026-08-23'te eklendi: **"yeniden çevir" (`refresh=True`)
eskiden önbelleği atlayınca doğrudan Playwright + Cloudflare'e iniyordu** (deneme başına
60 sn zaman aşımı + kendi geri-çekilmesi + tek kalıcı profil yüzünden serileşme), oysa
kullanıcı "yeniden çevir" derken genellikle SÖZLÜĞÜ değiştirmiş
oluyor ve İngilizce kaynak aynı — aynı metni yeniden indirmek tamamen boşa harcanan
süreydi (ölçülen vaka: Shadow Slave 1. bölüm 1-2 dakika). Dal KENDİNİ SEÇER: bölüm
önbellekte yoksa ya da hizalama tutmadığı için `source` NULL'sa akış fetch'e düşer.
İndirmeyi zorlamak için `refetch=True` (uçta `?refetch=1`) — kaynağın KENDİSİ bozuk
geldiğinde gerekir, okuyucudaki "Bölüm Boş → Siteden Yeniden Çek" düğmesi bunu kullanır.
Bu yol `next_url`/`prev_url`'ü önbellekten TAŞIR, tazelemez; tazeleme ayrı bir iştir
(`refresh_metadata`, check-updates).
