// Sayfa modunun saf hesapları. Çalıştırma: node --test "tests/js/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";

import { dokunusBolgesi, dokunusMu, oranSayfasi, sayfaIndeksi, sayfaOrani } from "../../app/web/js/sayfa-yardimci.js";

test("sütunun sol kenarı hangi sayfada: kenar boşluğu ve kesir kayması sayfayı değiştirmez", () => {
  assert.equal(sayfaIndeksi(20, 390), 0);
  assert.equal(sayfaIndeksi(410, 390), 1);
  assert.equal(sayfaIndeksi(5480, 390), 14);
  assert.equal(sayfaIndeksi(391.4 - 0.6, 390.7), 1); // sayfa başı yuvarlama payı
});

test("bölüm içi oran sayfanın başını gösterir; geri dönüş aynı sayfayı verir", () => {
  // bölüm 10..24. sayfalar (15 sayfa)
  assert.equal(sayfaOrani(10, 24, 10), 0);
  assert.equal(sayfaOrani(10, 24, 13), 3 / 15);
  for (let s = 10; s <= 24; s++) assert.equal(oranSayfasi(10, 24, sayfaOrani(10, 24, s)), s);
});

test("kaydırma modundan gelen oran en yakın sayfaya, sınırlar içinde", () => {
  assert.equal(oranSayfasi(10, 24, 0), 10);
  assert.equal(oranSayfasi(10, 24, 0.5), 17); // 7,5 sayfa ilerisi: o sayfanın içi
  assert.equal(oranSayfasi(10, 24, 1), 24);
  assert.equal(oranSayfasi(10, 24, -0.2), 10);
  assert.equal(oranSayfasi(3, 3, 0.9), 3);
});

test("dokunuş bölgeleri: sol üçte bir geri, sağ üçte bir ileri, ortası orta", () => {
  assert.equal(dokunusBolgesi(0.1), "geri");
  assert.equal(dokunusBolgesi(0.5), "orta");
  assert.equal(dokunusBolgesi(0.9), "ileri");
  assert.equal(dokunusBolgesi(0.35), "orta");
  assert.equal(dokunusBolgesi(0.66), "ileri");
});

test("dokunuş: kısa ve kıpırtısız; uzun basış ya da sürükleme değil", () => {
  assert.equal(dokunusMu(120, 3), true);
  assert.equal(dokunusMu(450, 2), false);
  assert.equal(dokunusMu(100, 14), false);
});
