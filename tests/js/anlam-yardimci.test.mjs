// TERİM panelinin ANLAMLAR satırları ↔ sözlük kaydı eşlemesi. Çalıştırma: node --test "tests/js/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  DIGER,
  HER_YERDE,
  anlamlarDegisti,
  eksikSatir,
  kayittanSatirlar,
  oneriyiUygula,
  satirlardanKayit,
} from "../../app/web/js/anlam-yardimci.js";

const ek = (target, kosul, o = {}) => ({ target, kosul, ad_mi: false, etiket: null, ilk_bolum: null, ...o });

test("1. satır kayıt, ek satırlar sozluk_anlam", () => {
  const s = kayittanSatirlar("Queen", "Queen", "", [ek("Kraliçe", "unvan")]);
  assert.equal(s[0].ne_zaman, DIGER);
  assert.equal(s[0].ingilizce, true);
  assert.deepEqual(satirlardanKayit("Queen", s), { target: "Queen", kosul: "", anlamlar: [ek("Kraliçe", "unvan")] });
});

test("tek satırda boş koşul 'her yerde' görünür ve boş yazılır", () => {
  const s = kayittanSatirlar("Great", "Habis", "", []);
  assert.equal(s.length, 1);
  assert.equal(s[0].ne_zaman, HER_YERDE);
  assert.equal(s[0].ingilizce, false);
  assert.deepEqual(satirlardanKayit("Great", s), { target: "Habis", kosul: "", anlamlar: [] });
  s[0].ne_zaman = "YALNIZ rütbe anlamında";
  assert.equal(satirlardanKayit("Great", s).kosul, "YALNIZ rütbe anlamında");
});

test("ad_mi, etiket, ilk_bolum gidiş-dönüşte korunur", () => {
  const a = ek("Saint", "gölgenin adı", { ad_mi: true, etiket: "gölge", ilk_bolum: 956 });
  const s = kayittanSatirlar("Saint", "Aziz", "unvan", [a]);
  s[1].karsilik = "Saint";
  assert.deepEqual(satirlardanKayit("Saint", s).anlamlar, [a]);
});

test("eksik ek satır indeksi; iki alanı boş satır yok sayılır", () => {
  const s = kayittanSatirlar("Queen", "Queen", "", [ek("Kraliçe", "unvan")]);
  s.push({ ne_zaman: "", karsilik: "", ad_mi: false, etiket: null, ilk_bolum: null });
  assert.equal(eksikSatir(s), -1);
  assert.deepEqual(satirlardanKayit("Queen", s).anlamlar, [ek("Kraliçe", "unvan")]);
  s.push({ ne_zaman: "", karsilik: "Hükümdar", ad_mi: false, etiket: null, ilk_bolum: null });
  assert.equal(eksikSatir(s), 3);
});

test("anlamlarDegisti yalnız gerçek değişiklikte doğru", () => {
  assert.equal(anlamlarDegisti([ek("A", "x")], [ek("A", "x")]), false);
  assert.equal(anlamlarDegisti([ek("A", "x")], [ek("A", "y")]), true);
  assert.equal(anlamlarDegisti([], []), false);
});

test("öneri satırları doldurur, kayıtlı karşılığa dokunmaz", () => {
  const s = kayittanSatirlar("Great", "Habis", "", []);
  const o = oneriyiUygula(s, {
    tek_anlam: false,
    satirlar: [
      { ne_zaman: "rütbe olarak", karsilik: "Ulu", kayitli: true },
      { ne_zaman: "aile adı olarak", karsilik: "Büyük", kayitli: false },
      { ne_zaman: "aynı", karsilik: "habis", kayitli: false },
    ],
  });
  assert.equal(o[0].karsilik, "Habis");
  assert.equal(o[0].ne_zaman, "rütbe olarak");
  assert.equal(o.length, 2);
  assert.equal(o[1].karsilik, "Büyük");
  assert.equal(o[1].oneri, true);
  assert.equal(s.length, 1); // girdi değişmez
});
