import test from "node:test";
import assert from "node:assert/strict";

import { durumSatirlari } from "../../app/web/js/durum-yardimci.js";

const AN = new Date(2026, 11, 24, 14, 5).getTime();
const SUNUCU = { isler: [], veritabani_bayt: 220 * 1048576, gorsel_bayt: 0, bolum: 812 };

test("sunucu yanıt verdiyse saat, işler ve boyutlar yazılır", () => {
  const isler = [
    { kitap: "Gümüş Kule", durum: "running", done: 4, total: 10 },
    { kitap: "Öteki", durum: "paused", done: 0, total: 5 },
  ];
  assert.deepEqual(
    durumSatirlari({
      sunucu: { ...SUNUCU, isler, gorsel_bayt: 1.5 * 1073741824 }, sonYanit: AN, sozluk: 2, cihazBayt: 2048,
    }),
    [
      ["Son kontrol", "24 Aralık 14:05, sunucu yanıt verdi"],
      ["Bekleyen işler", "Gümüş Kule: 4/10 bölüm, sürüyor\nÖteki: 0/5 bölüm, bekliyor\n2 sözlük değişikliği sunucuya gitmedi"],
      ["Sunucudaki veri", "812 bölüm, veritabanı 220 MB, görseller 1,5 GB"],
      ["Bu cihazdaki veri", "2 KB"],
    ]);
});

test("bekleyen yoksa Yok yazar, bilinmeyen cihaz boyutu satır açmaz", () => {
  const satirlar = durumSatirlari({ sunucu: SUNUCU, sonYanit: AN, sozluk: 0, cihazBayt: null });
  assert.deepEqual(satirlar.slice(1), [["Bekleyen işler", "Yok"], ["Sunucudaki veri", "812 bölüm, veritabanı 220 MB"]]);
});

test("sunucuya ulaşılamayınca son yanıt söylenir, işler 'yok' sayılmaz", () => {
  assert.deepEqual(durumSatirlari({ sunucu: null, sonYanit: AN, sozluk: 0, cihazBayt: null }), [
    ["Son kontrol", "Sunucuya ulaşılamadı; son yanıt 24 Aralık 14:05"],
    ["Bekleyen işler", "Sunucudaki işler bilinmiyor"],
  ]);
  assert.equal(durumSatirlari({ sunucu: null, sonYanit: null, sozluk: 0, cihazBayt: null })[0][1], "Sunucuya ulaşılamadı");
});
