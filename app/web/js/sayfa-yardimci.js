/* Sayfa modunun saf hesapları (DOM yok; testleri tests/js/sayfa-yardimci.test.mjs). */

// Kaydırma kutusundaki mutlak x konumu hangi sayfada. Sütunlar sayfa başından kenar
// boşluğu kadar içeride başlar; +1 piksel pay kesirli genişlikteki yuvarlama kaymasını yutar.
export function sayfaIndeksi(x, genislik) {
  return Math.floor((x + 1) / genislik);
}

// Bölüm içi oran = okunan sayfanın başı (kaydırma modundaki "ekranın üstü" ile aynı anlam).
export function sayfaOrani(ilk, son, sayfa) {
  const adet = son - ilk + 1;
  return Math.min(1, Math.max(0, (sayfa - ilk) / adet));
}

export function oranSayfasi(ilk, son, oran) {
  const adet = son - ilk + 1;
  return Math.min(son, Math.max(ilk, ilk + Math.floor(oran * adet + 1e-9)));
}

export function dokunusBolgesi(xOrani) {
  if (xOrani < 0.35) return "geri";
  if (xOrani > 0.65) return "ileri";
  return "orta";
}

export function dokunusMu(sureMs, mesafePx) {
  return sureMs < 400 && mesafePx < 10;
}
