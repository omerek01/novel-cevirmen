# TODOS

## Kalan / sıradaki

Seçilmedi; sırayı kullanıcı belirler.

## Sözlükte kalan açıklar (2026-12-24)

- [ ] Bölüm künyesindeki terim satırı (`okuyucu.js` `kunyeTerimSatiri`) `taban_surum` göndermiyor: karşılık bu arada
      değiştiyse künyedeki eski değerin üstüne yazılan yeni karşılık uyarısız eziyor, × da uyarısız siliyor. Satırın
      gösterdiği karşılık bölüm kaydından gelir; önce sözlükteki güncel hâli göstermesi gerekir.
- [ ] Dosyadan geri yüklerken (`dosya` stratejisi) o türden eki olan kaydın ek anlamı, öteki yazımı ve yasağı dosyadakiyle
      değiştirilmiyor (`glossary._kayitlari_yaz`; geri alma ile ortak kural). Eki olmayan kayda yazılıyor.
- [ ] Gereksiz çakışma uyarısı (veri kaybı yok): silmenin yanıtı kaybolur, okur terimi yeniden yazıp yine siler ve GERİ
      ALırsa kendi kaydıyla çakışabiliyor (Denetçi: 477 rastgele denemede 1).

## Kaynak Çeşitliliği Fazı — onaylı plan (2026-07-18, /autoplan)

> Plan: `~/.gstack/projects/novel-cevirmen/OMEREK-faz-sonraki-plan-design-20260718-000427.md`
> Test planı: aynı dizinde `...-test-plan-20260718.md`. Sevk sırası planın
> "Faz 4 Final Kapı" bölümünde; 22 görev `tasks-*-review-*.jsonl` dosyalarında.
