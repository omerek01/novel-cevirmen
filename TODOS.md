# TODOS

## Kalan / sıradaki

Seçilmedi; sırayı kullanıcı belirler.

## Sözlükte GERİ AL'ın kalan açıkları (2026-12-23, Denetçi; hepsi denendi)

İlk ikisinin ortak çözümü: "geri" işlemi basıldığı an kuyruğa girsin, silme dönünce `silinen` ile dolsun.

- [ ] Bağlantı yokken GERİ AL + aynı terimi kaydetme: `sozluk-kuyruk.js` `ekle` bekleyen "geri" işlemini düşürüyor.
- [ ] Uçuştaki silmenin GERİ AL'ı yalnız bellekte (`sozluk.js` `silmeyiGeriAl`): uygulama kapanınca silme yineleniyor.
- [ ] Reddedilen aday geri alınınca `durum` boş yazılıyor, onaysız kural çeviriye giriyor (`glossary.ice_aktar`).
- [ ] Terim bu arada aday olarak eklendiyse geri alınan kural `tutuldu` kalıyor (`glossary.ice_aktar`).
- [ ] Gönderilmemiş düzenleme + sil + GERİ AL: `ekle` bekleyen "yaz" işlemini düşürüyor, sunucudaki eski hâl dönüyor.
- [ ] İstemci `gecersiz` yanıtını başarı sayıyor: tür adı 20 karakteri aşan (`_METIN_SINIRI["tur"]`; tür sınırı 30) ya da
      333'ten çok bölümde önerilmiş kayıt uyarısız kayboluyor.
- [ ] `GET /glossary/export` ek anlam, öteki yazım ve yasak karşılıkları vermiyor (`ice_aktar` artık kabul ediyor).
- [ ] `scripts/sozluk_temizle.py`: yazım birleştirme başarısız olursa kayıt koşulsuz ve kökensiz geri yazılıyor.

## Kaynak Çeşitliliği Fazı — onaylı plan (2026-07-18, /autoplan)

> Plan: `~/.gstack/projects/novel-cevirmen/OMEREK-faz-sonraki-plan-design-20260718-000427.md`
> Test planı: aynı dizinde `...-test-plan-20260718.md`. Sevk sırası planın
> "Faz 4 Final Kapı" bölümünde; 22 görev `tasks-*-review-*.jsonl` dosyalarında.

Fazdan bilinçli ERTELENENLER (inceleme kararlarıyla):
- [ ] Okuma geçmişi listesi UI (reading_log'un doğal ekranı)
- [ ] Ayarlarda "sistem" bloğu (son kontrol, bekleyen işler, cache boyutu)
- [ ] library/glossary bağlantılarını `db.connect()`'e taşı (WAL/busy_timeout tutarlılığı)
      Birlikte bakılacak: yepyeni veritabanında eşzamanlı ilk bağlantılar `PRAGMA journal_mode=WAL` satırında
      `database is locked` alıyor (4 bağlantıyla 300 denemede 197; WAL'e geçmiş veritabanında 0). `test_sozluk_kapi`
      2026-12-23'te bir kez bundan düştü.
- [ ] Bölüm-bazlı has_new takibi (discovered_at/read_at)
- [ ] Tek "İçe Aktar" kapısı UI (otomatik tür algılama — Yaklaşım C)

## Hızlı okuma planından ertelenenler (2026-11-08, /autoplan)

> Plan: `docs/superpowers/plans/2026-11-08-hizli-okuma.md`

- [ ] **Okuma hacmi kaldıracı: bölüm başına çeviri bekleme süresini ölç.**
  Neden: kalıcı hızın asıl kaynağı çok okumak; hacmi kısan şey hız tekniği değil
  bekleme olabilir. Nasıl: bölüm açılışında "çeviri bekleniyor" süresini
  `reading_speed` yanında kaydet. Öncelik P3.
