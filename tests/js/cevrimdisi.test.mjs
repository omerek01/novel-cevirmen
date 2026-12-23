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
      // Gerçek Cache.put gövdeyi sonuna dek okur; yarıda koparsa reddeder, eski girdi kalır.
      put: async (i, yanit) => {
        await yanit.clone().arrayBuffer();
        m.set(tamUrl(i), yanit);
      },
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

test("otomatik tarama çevrilmemiş bölümü istemez", async () => {
  await cevrimdisi.otoIndirmeTur();
  assert.deepEqual(istenen, ["https://s/1", "https://s/3"]);
});

test("kitap açılınca kayıt çevrilmemiş bölümü istemez", async () => {
  durum.currentBookSlug = "k";
  await cevrimdisi.otoCevrimdisiKaydet("k", BOLUMLER);
  assert.deepEqual(istenen, ["https://s/1", "https://s/3"]);
});

test("elle çevrimdışı indir çevrilmemiş bölümü istemez", async () => {
  durum.currentBookSlug = null;
  await cevrimdisi.runOfflineDownload(["k"]);
  assert.deepEqual(istenen, ["https://s/1", "https://s/3"]);
});

test("otomatik tarama telefonda taze kopyası olan bölümü yeniden indirmez", async () => {
  const c = await caches.open(DATA);
  await c.put(`${KOK}/api/chapter?url=${encodeURIComponent("https://s/1")}`,
    new Response("{}", { headers: { date: new Date(5000 * 1000).toUTCString() } }));
  await cevrimdisi.otoIndirmeTur();
  assert.deepEqual(istenen, ["https://s/3"]);
});

/* Bayat kopya: sunucuda yeniden çevrilmiş (ceviri_zamani 1000), telefondaki 500'de inmiş. */
const ANAHTAR = `${KOK}/api/chapter?url=${encodeURIComponent("https://s/1")}`;
const metni = async (c, anahtar) => (await c.match(anahtar))?.text();
async function bayatKopya(bolumYaniti) {
  const c = await caches.open(DATA);
  for (const ek of ["", "&source=1"]) {
    await c.put(ANAHTAR + ek, new Response("eski", { headers: { date: new Date(500 * 1000).toUTCString() } }));
  }
  const liste = globalThis.fetch;
  const istekler = [];
  globalThis.fetch = async (yol, secenek) => {
    if (!yol.startsWith("/api/chapter")) return liste(yol);
    istekler.push([yol, secenek?.cache]);
    return bolumYaniti();
  };
  return { c, istekler };
}

for (const [ad, yanit] of [
  ["ağ yokken", () => { throw new TypeError("ağ yok"); }],
  ["sunucu hata verince", () => new Response("hata", { status: 503 })],
  ["indirme yarıda kopunca", () => new Response(new ReadableStream({
    start(k) { k.enqueue(new TextEncoder().encode("ye")); k.error(new TypeError("koptu")); },
  }))],
]) {
  test(`bayat kopya ${ad} silinmez: bölüm telefonda kalır`, async () => {
    const { c } = await bayatKopya(yanit);
    await cevrimdisi.otoIndirmeTur();
    assert.equal(await metni(c, ANAHTAR), "eski");
  });
}

test("depolama doluyken bayat kopya yerini yenisine bırakır", async () => {
  // Yenisi hiç konmasaydı service worker çevrimiçiyken bile eski metni açardı.
  const { c } = await bayatKopya(() => new Response("yeni"));
  const ac = globalThis.caches.open;
  globalThis.caches.open = async (ad) => {
    const depo = await ac(ad);
    return { ...depo, put: async (i, y) => {
      if ((await depo.keys()).length >= 2) throw new DOMException("dolu", "QuotaExceededError");
      return depo.put(i, y);
    } };
  };
  assert.equal(await cevrimdisi.kopyayiYenile("https://s/1"), true);
  assert.equal(await metni(c, ANAHTAR), "yeni");
});

test("inmeyen bölüm indi diye sayılmaz", async () => {
  globalThis.fetch = ((liste) => async (yol) => {
    if (yol.includes("s%2F1")) throw new TypeError("ağ yok");
    return liste(yol);
  })(globalThis.fetch);
  await cevrimdisi.otoIndirmeTur();
  assert.equal(dugum("autoOffline").textContent, "1 bölüm çevrimdışına alındı.");
});

test("bayat kopya yenilenir, öteki kopyası silinir; yeni çeviri başlatmaz", async () => {
  const { c, istekler } = await bayatKopya(() => new Response("yeni"));
  assert.equal(await cevrimdisi.kopyayiYenile("https://s/1"), true);
  assert.equal(await metni(c, ANAHTAR), "yeni");
  assert.equal(await c.match(`${ANAHTAR}&source=1`), undefined);
  // no-store service worker'ı atlar (yoksa eski kopya dönerdi); refresh=1 yeniden çevirtirdi.
  assert.deepEqual(istekler, [["/api/chapter?url=https%3A%2F%2Fs%2F1&track=0", "no-store"]]);
});

/* ---------- service worker: gerçek sw.js, sahte ağ ve depo ---------- */
function swKur(ag, caches = sahteCaches()) {
  const dinleyici = {};
  const self = {
    addEventListener: (ad, f) => { dinleyici[ad] = f; },
    skipWaiting() {}, clients: { claim() {} }, location: { origin: KOK },
  };
  vm.runInNewContext(
    readFileSync(new URL("../../app/web/sw.js", import.meta.url), "utf8"),
    { self, caches, fetch: ag, URL, Request, Response, AbortController, setTimeout, clearTimeout });
  return {
    caches,
    async etkinlestir() {
      let is;
      dinleyici.activate({ waitUntil: (p) => { is = p; } });
      await is;
    },
    async iste(yol) {
      let yanit;
      dinleyici.fetch({ request: new Request(KOK + yol), respondWith: (p) => { yanit = p; } });
      return (await yanit).text();
    },
  };
}
const BOLUM = "/api/chapter?url=https%3A%2F%2Fs%2F1";

test("sw: track'li indirilen bölüm okurken ağ yokken de aynı kopyadan açılır", async () => {
  let agVar = true;
  const sw = swKur(async () => {
    if (!agVar) throw new TypeError("ağ yok");
    return new Response("bölüm");
  });
  await sw.iste(`${BOLUM}&track=0`);
  agVar = false;
  assert.equal(await sw.iste(BOLUM), "bölüm");
});

test("sw: sayfanın yenilediği kopya okurken bulunur (aynı anahtar)", async () => {
  const adres = "https://s/(1)'~!*?a=b c&d=ğ";
  globalThis.fetch = async () => new Response("yeni");
  assert.equal(await cevrimdisi.kopyayiYenile(adres), true);
  const sw = swKur(async () => { throw new TypeError("ağ yok"); }, globalThis.caches);
  assert.equal(await sw.iste(`/api/chapter?url=${encodeURIComponent(adres)}`), "yeni");
});

test("sw: yeniden çeviri kopyayı yeniler; ağ düşerse eskisi okunur", async () => {
  let metin = "eski";
  const sw = swKur(async () => {
    if (!metin) throw new TypeError("ağ yok");
    return new Response(metin);
  });
  await sw.iste(BOLUM);
  metin = "yeni";
  assert.equal(await sw.iste(BOLUM), "eski"); // kopya varken ağa gidilmez
  assert.equal(await sw.iste(`${BOLUM}&refresh=1`), "yeni");
  metin = null;
  assert.equal(await sw.iste(BOLUM), "yeni");
  assert.equal(await sw.iste(`${BOLUM}&refresh=1`), "yeni");
});

test("sw: geçici (no-store) ve hatalı yanıt bölüm diye saklanmaz", async () => {
  const yanitlar = [
    new Response("çevriliyor", { headers: { "Cache-Control": "no-store" } }),
    new Response("hata", { status: 503 }),
    new Response("bölüm"),
  ];
  const sw = swKur(async () => yanitlar.shift());
  assert.equal(await sw.iste(BOLUM), "çevriliyor");
  assert.equal(await sw.iste(BOLUM), "hata");
  assert.equal(await sw.iste(BOLUM), "bölüm");
});

test("sw: uygulama güncellemesi indirilen bölümleri silmez, eski depodakini taşır", async () => {
  const sw = swKur(async () => { throw new TypeError("ağ yok"); });
  const koy = async (depo, yol, metin) =>
    (await sw.caches.open(depo)).put(KOK + yol, new Response(metin));
  const ikinci = "/api/chapter?url=https%3A%2F%2Fs%2F2";
  await koy(DATA, BOLUM, "güncel kopya");
  await koy("novellink-v1", BOLUM, "eski kopya");
  await koy("novellink-v1", ikinci, "yalnız eskide");
  await koy("novellink-shell-v1", "/app.js", "eski kabuk");

  await sw.etkinlestir();

  assert.equal(await sw.iste(BOLUM), "güncel kopya");
  assert.equal(await sw.iste(ikinci), "yalnız eskide");
  const kalan = await sw.caches.keys();
  assert.ok(!kalan.includes("novellink-v1") && !kalan.includes("novellink-shell-v1"), String(kalan));
});
