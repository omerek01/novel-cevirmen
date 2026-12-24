import test from "node:test";
import assert from "node:assert/strict";

import { girdiyiCoz } from "../../app/web/js/ekle-yardimci.js";

test("tek adres bağlantıdır, protokolü eksik olsa da", () => {
  const url = "https://novelbin.com/b/golge/chapter-1";
  for (const ham of [url, `  ${url}\n`, "novelbin.com/b/golge/chapter-1"]) {
    assert.deepEqual(girdiyiCoz(ham), { tur: "url", url });
  }
  assert.equal(girdiyiCoz("http://ornek.test/1").url, "http://ornek.test/1");
});

test("bölüm metni içinde bağlantı geçse de metindir, kenar boşlukları atılır", () => {
  for (const metin of ["Chapter 1\n\nKaan lit his lantern.", "Read at https://ornek.test/1", "Kaan.", "Kaan...and/or Mira left"]) {
    assert.deepEqual(girdiyiCoz(`\n${metin} `), { tur: "metin", metin });
  }
});

test("boş girdinin türü yok", () => {
  for (const ham of ["", "  \n", null, undefined]) assert.deepEqual(girdiyiCoz(ham), { tur: null });
});
