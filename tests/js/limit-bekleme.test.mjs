/* Limit bekleyen işin raf rozeti ve önden çeviri yoklaması.
   Sözleşme: docs/superpowers/specs/2026-12-23-limit-bekleme-ve-model-listesi-design.md (bölüm 3, 4). */
import { test } from "node:test";
import assert from "node:assert/strict";

// Modüller yüklenirken düğüm arar; bu testler ekrana bakmaz, boş düğüm yeter.
const dugum = { hidden: true, classList: { add() {}, remove() {}, toggle() {} } };
globalThis.window = globalThis;
globalThis.document = {
  getElementById: () => dugum, querySelector: () => null, querySelectorAll: () => [],
  addEventListener() {}, body: dugum, documentElement: dugum,
};
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
const { prefetchNext } = await import("../../app/web/js/okuyucu.js");
const { applyJobBadge } = await import("../../app/web/js/kutuphane.js");

const ADIM = 0.25; // sanal saatin adımı, saniye

/* Sonraki bölümü ısıtır, sanal saati 20 dakika yürütür. `hazirSn`: bölümün sunucuda hazır olduğu an.
   Döner: yoklama anları (sn) ve telefona inen adresler. */
async function yoklat(t, url, hazirSn = Infinity) {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  const simdi = () => Date.now() / 1000;
  const anlar = [];
  const inen = [];
  t.mock.method(globalThis, "fetch", async (yol) => {
    if (yol !== "/api/prefetch") {
      inen.push(new URL(yol, "https://okuyucu.test"));
      return Response.json({});
    }
    anlar.push(simdi());
    return Response.json(simdi() >= hazirSn ? { ok: true, cached: true } : { ok: true, queued: false });
  });
  prefetchNext({ nextUrl: url });
  while (simdi() < 1200) {
    await new Promise((coz) => setImmediate(coz)); // bekleyen yanıtlar işlensin
    t.mock.timers.tick(ADIM * 1000);
  }
  return { anlar, inen };
}

test("önden çeviri 10 dakika yoklanır: ilk aralık 5 sn, giderek açılır, 30 sn'yi geçmez", async (t) => {
  const { anlar } = await yoklat(t, "https://s/hazir-olmaz");
  const araliklar = anlar.slice(1).map((an, i) => an - anlar[i]);
  const iz = araliklar.join(" ");
  assert.equal(araliklar[0], 5, iz);
  // Son aralık 10 dakikaya tamamlamak için kısalabilir; öncekiler küçülmez.
  assert.ok(araliklar.slice(1, -1).every((a, i) => a >= araliklar[i] - ADIM), iz);
  assert.ok(Math.max(...araliklar) > 5 && Math.max(...araliklar) <= 30 + ADIM, iz);
  assert.ok(Math.abs(anlar.at(-1) - 600) <= 30, `son yoklama ${anlar.at(-1)}. saniyede`);
});

test("üç dakikada hazır olan bölüm telefona bir kez iner, yoklama biter", async (t) => {
  const { anlar, inen } = await yoklat(t, "https://s/gec-hazir", 180);
  assert.deepEqual(inen.map((u) => [u.pathname, u.searchParams.get("url")]), [["/api/chapter", "https://s/gec-hazir"]]);
  assert.equal(anlar.filter((an) => an >= 180).length, 1, `hazır olduktan sonra da yokladı: ${anlar.join(" ")}`);
});

function rozet(is) {
  const r = { hidden: true, textContent: "", dataset: {} };
  applyJobBadge({ querySelector: () => r, classList: dugum.classList }, is);
  return r;
}

test("raf rozeti: limit bekleyen iş günler sonra da görünür, eski hata görünmez", () => {
  const is = { done: 7, total: 20, updated_at: Date.now() / 1000 - 3 * 86400 };
  const r = rozet({ ...is, state: "paused" });
  assert.deepEqual([r.hidden, r.textContent, r.dataset.state], [false, "7/20 · LİMİT", "paused"]);
  assert.equal(rozet({ ...is, state: "error" }).hidden, true);
  const okurun = rozet({ ...is, state: "paused", message: "Duraklatıldı, 7 / 20 bitti." });
  assert.equal(okurun.textContent, "7/20 · BEKLİYOR");
});
