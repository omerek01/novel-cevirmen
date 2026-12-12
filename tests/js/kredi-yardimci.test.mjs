// AWS kredisi satırının saf yardımcıları. Çalıştırma: node --test "tests/js/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";

import { awsKrediMetni, tarihMetni } from "../../app/web/js/kredi-yardimci.js";

test("tarih Türkçe ay adıyla yazılır", () => {
  assert.equal(tarihMetni("2026-12-10"), "10 Aralık 2026");
  assert.equal(tarihMetni("2026-10-23T10:15:00+00:00"), "23 Ekim 2026");
});

test("AWS kredisi satırı: tutar kuruşuyla, anahtar yoksa boş", () => {
  assert.equal(awsKrediMetni({ kalan: 199.750465, bitis: "2027-06-10", plan: "FREE" }),
    "AWS kredisi: 199,75 $ kaldı · bitiş 10 Haziran 2027 (AWS günde birkaç kez günceller)");
  assert.equal(awsKrediMetni({ yok: true }), "");
  assert.equal(awsKrediMetni({ hata: "AWS HTTP 403" }), "AWS kredisi okunamadı: AWS HTTP 403");
});
