/* Çevrimdışı kayıt: indirme ÇEVİRİ TETİKLEMEZ (para güvenliği) ve kopyaları kaybetmez.

   `GET /api/chapter` çevirisi olmayan bölümü ÇEVİRİR; ücretli modelde bu paradır
   (CLAUDE.md, "`translated` bayrağı"). Sunucunun bayrağı doğru verdiğini
   test_bolum_sirasi.py tutuyor; burada istemcinin üç indirme yolunun da ona UYDUĞU ve
   service worker'ın (gerçek sw.js) inen bölümleri doğru sakladığı sınanır. */
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const KOK = "https://okuyucu.test";
const DATA = "novellink-data";
const tamUrl = (istek) => new URL(typeof istek === "string" ? istek : istek.url, KOK).href;

function sahteCaches() {
  const depolar = new Map();
  const ac = (ad) => {
    if (!depolar.has(ad)) depolar.set(ad, new Map());
    const m = depolar.get(ad);
    return {
      match: async (i) => m.get(tamUrl(i))?.clone(),
      put: async (i, yanit) => void m.set(tamUrl(i), yanit),
      delete: async (i) => m.delete(tamUrl(i)),
      keys: async () => [...m.keys()].map((url) => ({ url })),
    };
  };
  return {
    open: async (ad) => ac(ad),
    keys: async () => [...depolar.keys()],
    delete: async (ad) => depolar.delete(ad),
  };
}

/* ---------- istemci: hangi bölümler isteniyor ---------- */
const dugumler = new Map();
const dugum = (id) => {
  if (!dugumler.has(id)) {
    dugumler.set(id, {
      hidden: true, textContent: "", open: false, focus() {},
      showModal() { this.open = true; }, close() { this.open = false; }, contains: () => false,
      querySelector: () => null, querySelectorAll: () => [],
      classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, removeAttribute() {},
    });
  }
  return dugumler.get(id);
};
globalThis.window = globalThis;
globalThis.isSecureContext = true;
// Durum satırını saniyeler sonra silen zamanlayıcılar test sürecini açık tutmasın.
const gercekZamanlayici = globalThis.setTimeout;
globalThis.setTimeout = (...a) => gercekZamanlayici(...a).unref();
globalThis.document = {
  getElementById: dugum, querySelector: () => null, querySelectorAll: () => [],
  addEventListener() {}, body: dugum("body"), documentElement: dugum("html"), activeElement: null,
};
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
const cevrimdisi = await import("../../app/web/js/cevrimdisi.js");
const { durum } = await import("../../app/web/js/durum.js");

const BOLUMLER = [
  { url: "https://s/1", translated: true, ceviri_zamani: 1000 },
  { url: "https://s/2", translated: false, ceviri_zamani: 1000 }, // sahnelenmiş: GET'i çevirtir
  { url: "https://s/3", translated: true, ceviri_zamani: 1000 },
];
let istenen;

beforeEach(() => {
  istenen = [];
  globalThis.caches = sahteCaches();
  globalThis.fetch = async (yol) => {
    const u = new URL(yol, KOK);
    if (u.pathname === "/api/books") return Response.json({ books: [{ slug: "k" }] });
    if (u.pathname === "/api/book/k/chapters") return Response.json({ chapters: BOLUMLER });
    assert.equal(u.pathname, "/api/chapter");
    istenen.push(u.searchParams.get("url"));
    return Response.json({});
  };
});

test("HATA: bayat kopya, yenisi inmeden silinmemeli (ağ koparsa bölüm telefondan kaybolur)", async () => {
  const c = await caches.open(DATA);
  const anahtar = `${KOK}/api/chapter?url=${encodeURIComponent("https://s/1")}`;
  await c.put(anahtar, new Response("eski çeviri", { headers: { date: new Date(500 * 1000).toUTCString() } }));
  const liste = globalThis.fetch;
  // Kitap ve bölüm listesi service worker önbelleğinden gelir; bölüm isteği ağa çıkar ve düşer.
  globalThis.fetch = async (yol) => {
    if (yol.startsWith("/api/chapter")) throw new TypeError("ağ yok");
    return liste(yol);
  };
  await cevrimdisi.otoIndirmeTur();
  assert.ok(await c.match(anahtar), "telefondaki kopya silindi, yenisi inmedi");
});
