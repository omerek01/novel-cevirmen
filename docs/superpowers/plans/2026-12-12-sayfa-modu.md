# Sayfa modu uygulama planı

> **Ajanlar için:** superpowers:executing-plans ile adım adım uygulanır. Adımlar `- [ ]` ile izlenir.

**Amaç:** Okuyucuya "Düzen: Kaydırma | Sayfa" ayarı ve yana kayarak geçen, satır bölmeyen sayfa düzeni eklemek.

**Mimari:** Okuyucunun akışı (`#readerBody` içindeki bölüm `article`'ları) aynen kalır. Sayfa modunda `#readerBody` tek sütunlu bir çok-sütun kabı olur; taşan sütunlar sağa dizilir ve her biri ekran genişliğinde bir sayfadır. Kaydırmayı yeni `#sayfaKutusu` sarmalayıcısı yapar; sayfa durakları sarmalayıcıdaki ayrı bir raydan gelir. Kaydırmaya dokunan yerler `okuma-duzeni.js` üzerinden çalışır.

**Teknoloji:** Düz JS modülleri, CSS çok-sütun düzeni, `scroll-snap`, `IntersectionObserver`, `MutationObserver`, `scrollend`.

**Tasarım:** `docs/superpowers/specs/2026-12-12-sayfa-modu-design.md`

## Genel kısıtlar

- Sunucu, API ve veritabanı değişmez.
- Kaydırma modunun davranışı aynen kalır; mevcut testlerin hepsi geçmeli.
- Manga bölümlerinde sayfa modu uygulanmaz (`.manga-mode`).
- Kayıtlı konum biçimi değişmez: bölüm içi oran.
- Kod, yorum ve commit'ler Türkçe.

## Ölçümle doğrulanan varsayımlar (2026-12-12)

- Sütunlara bölünmüş bir öğenin `getClientRects()` sonucu sütun başına bir dikdörtgendir; ikinci bölüm `break-before: column` ile yeni sayfada başlar.
- Taşan sütunlu kabın `scrollWidth` değeri `n·W − kenar` olur; sayfa sayısı `ceil((scrollWidth − 1) / W)`.
- Sarmalayıcıdaki mutlak konumlu duraklar programla kaydırmada sayfaya oturtuyor. Parmakla kaydırmayı test ortamı hiçbir yapıda oturtmadığı için (bilinen çalışan düz yapıda da) telefonda kullanıcı dener. Yedek: `scrollend` sonrası en yakın sayfaya oturtma.

## Dosyalar

- Yeni `app/web/js/sayfa-yardimci.js`: saf hesaplar (sayfa indeksi, oran ↔ sayfa, dokunuş bölgesi).
- Yeni `app/web/js/okuma-duzeni.js`: sayfa kutusu, ray, sayfa geçişi, çapa, dokunuş ve klavye.
- `app/web/js/okuyucu.js`: düzen geçişi, konum/aktif bölüm/arama/öbek/köken dalları, İngilizce kartı.
- `app/web/js/ayarlar.js`: `duzen` ayarı ve düğmesi.
- `app/web/index.html`: sarmalayıcı, ray, sayfa numarası, düzen düğmesi, İngilizce kartı.
- `app/web/style.css`: sayfa modu kuralları.
- `app/web/sw.js`: yeni dosyalar kabukta, sürüm v192.
- Testler: `tests/js/sayfa-yardimci.test.mjs`, `tests/tarayici/test_sayfa_modu.py`.

## Görevler

### Görev 1: Saf hesaplar ve testleri

- [ ] `tests/js/sayfa-yardimci.test.mjs`: `sayfaIndeksi`, `oranSayfasi`, `sayfaOrani`, `dokunusBolgesi`, `dokunusMu` testleri; başarısız olduğunu gör.
- [ ] `sayfa-yardimci.js` yaz; testler geçsin.
- [ ] Commit.

### Görev 2: Sayfa düzeni altyapısı

- [ ] `index.html`: `#readerBody`'yi `#sayfaKutusu` ile sar, `#sayfaRayi` ve `#sayfaNo` ekle.
- [ ] `style.css`: `body.sayfa-modu` kuralları (sabit kutu, tek sütun + taşan sütunlar, bölüm başına sütun kırığı, ray, sayfa numarası, HUD'un sayfa üstünde durması, `#altKaydir` gizli).
- [ ] `okuma-duzeni.js`: `sayfaModuMu`, `kutu`, `gecerliSayfa`, `ogeAraligi`, `sayfayaGit`, `sayfaGec`, `ogeyeGit`, `rayiKur`, `sayfaYenile`, çapa, `scrollend` hizalama, dokunuş ve klavye.
- [ ] `okuyucu.js`: `duzenUygula`, `currentRatio`/`updateActiveChapter`/`scrollToChapterRatio` dalları, akış sonu gözlemcisinin kökü, `onReaderScroll`/`hudGuncelle` dalları, `onParaTap` sayfa modunda devre dışı.
- [ ] `ayarlar.js` + `index.html`: "Düzen" düğmesi; `applySettings` sonunda `sayfaYenile`.
- [ ] Tarayıcı testi: sayfa moduna geçince sayfalara bölünür, sağa dokunuş ilerletir, konum oran olarak kaydedilir.
- [ ] Commit.

### Görev 3: İngilizce kartı

- [ ] `index.html`: `dialog#paragrafKarti`.
- [ ] `okuyucu.js`: `kaynakAl(url)` (İngilizce yükleme tek yerde), `loadSourceForChapter` onu kullanır; ortada çift dokunuş kartı açar, tek dokunuş HUD'u açıp kapatır.
- [ ] `style.css`: kart alttan açılır.
- [ ] Tarayıcı testi: çift dokunuş kartı açar, İngilizce metin görünür.
- [ ] Commit.

### Görev 4: Öbek, arama, "Cümleye git"

- [ ] `focusMatch` ve `kokeneOdaklan` `ogeyeGit` kullanır; köken sayfa modunda İngilizce satırı açmaz.
- [ ] `kilavuzAdim`: sayfa modunda öbek sayfanın dışındaysa sayfa geçer; çizgi sayfa geçince yeniden yerleşir.
- [ ] Commit.

### Görev 5: Kabuk ve doğrulama

- [ ] `sw.js`: iki yeni modül kabukta, sürüm v192.
- [ ] Tüm Python ve JS testleri; tarayıcıda telefon boyunda ekran görüntüsü.
- [ ] Commit.
