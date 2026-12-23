# TODOS

## Kalan / sıradaki

Seçilmedi; sırayı kullanıcı belirler.

## Sözlükte GERİ AL'ın kalan açıkları (2026-12-23, Denetçi; hepsi denendi)

- [ ] Onaysız aday (reddedilen ya da künyeden silinen) geri alınınca `durum` boş yazılıyor, onaysız kural çeviriye
      giriyor (`glossary._kayitlari_yaz`).
- [ ] Terim bu arada aday olarak eklendiyse geri alınan kural `tutuldu` kalıyor (`glossary._kayitlari_yaz`).
- [ ] Gönderilmemiş düzenleme + sil + GERİ AL: `ekle` bekleyen "yaz" işlemini düşürüyor, sunucudaki eski hâl dönüyor.
      Silinip yeniden eklenen, henüz gitmemiş terimde sunucuda kayıt yok: terim hiç dönmüyor.
- [ ] GERİ AL beklerken panel gizli koşulu söylemiyor, "her yerde" yazıyor (`notuGuncelle` yalnız `glossRows`a bakıyor).
- [ ] `GET /glossary/export` ek anlam, öteki yazım ve yasak karşılıkları vermiyor (`ice_aktar` artık kabul ediyor).
- [ ] `sozluk_temizlik.onerileri_uygula` (`scripts/sozluk_temizle.py`): yazım birleştirme başarısız olursa kayıt
      koşulsuz, kökensiz ve ek anlamsız geri yazılıyor, tutulan aday kural oluyor.
- [ ] `POST glossary` koşulu ve bölüm kökenini ayrı işlemlerde yazıyor (`alan_kokeni_yaz`): araya denk gelen okumada
      koşul bir an gizli görünür. `terimi_yaz` ikisini birlikte yazabilir.

## Sözlükte GERİ AL'dan bağımsız açıklar (2026-12-23; hepsi denendi, canlıdaki kodda da var)

- [ ] Birleştirilmiş kitabın eski adresine gelen `POST` / `DELETE glossary` adresi çözmüyor (`resolve_slug` yok):
      kaydetme "tamam" deyip eski adrese yetim satır yazıyor; silme "silindi" diyor, terim duruyor.
- [ ] Yeni eklenen terimin isteği zaman aşımına uğrayıp sunucuya geç ulaşırsa, okurun bu arada sildiği terim geri
      geliyor (taban 0, "kayıt yok" ile uyuşuyor).
- [ ] Öteki cihaz terimi silip yeniden eklerse yeni kaydın `surum`u 1'den başlıyor. Telefonun gördüğü eski sürümle
      denk düşerse Kaydet yeni karşılığı uyarısız eziyor.
- [ ] `POST glossary` yanıttaki kaydı yazdıktan sonra yeniden okuyor: öteki cihaz o birkaç milisaniyede yazarsa
      okur onu görmüş sayılıyor.
- [ ] Gereksiz "Başka bir cihazda değişti" uyarısı (veri kaybı yok): kaydetmenin yanıtı kaybolur ve okur yeniden
      denemeden önce aynı terimi bir daha düzenler ya da silerse eski taban gidiyor.
- [ ] Terimin adı panelden değiştirilip panel kapatılmadan yazımı silinirse istek eski adla gidiyor ve reddediliyor
      (veri kaybı yok, paneli yeniden açınca oluyor): `adiDegistirVeKaydet` yazım düğmelerini yeniden çizmiyor.
- [ ] Çakışan kayıt ("Gönderilemedi") okuyucudan yeniden açılıp kaydedilirse öteki cihazın değeri gösterilmeden
      eziliyor (`terim-paneli.js` `kaynagiSec`).
- [ ] Geç biten sözlük isteği başka kitabın belleğine yazıyor (`sozluk.js` `fetchGlossary`). A, B, yine A açılıp
      B'nin isteği en son düşerse A'nın kayıtlı terimi "Sözlükte yok" görünür, Kaydet karşılığını uyarısız değiştirir.
- [ ] Kaydet'in yanıtı gelmeden terimin adı değiştirilirse gereksiz "Ad değiştirilemedi" çıkıyor (veri kaybı yok).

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
