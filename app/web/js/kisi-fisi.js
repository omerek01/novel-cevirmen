/* Kişi fişi (2026-12-11): bir kişinin bütün adları tek fişte.

   Tasarım panosu `.stitch/designs/2026-12-11-kisi-fisi`, kararlar NovelLink
   `context/kararlar.md`. Her ad sözlükte KENDİ kaydıdır (kendi Türkçesi, koşulu);
   kişiye ad bağıyla bağlanır. Bağ çeviriyi DEĞİŞTİRMEZ (kişi notu istemine
   eklenmedi, kullanıcı kararı 7). Okunan bölümden sonra geçen kişi ve adları
   sunucu gizler (karar 8). Çakışma uyarısı yalnız uyarır (karar 4). */

import { bildir } from "./bildirim.js";
import { diyalogAc, diyalogKapat } from "./diyalog.js";
import { durum } from "./durum.js";
import {
  flushGlossQueue, foldTerim, glossRows, glossTermsSonHal, kokeneGit, kuyruk, saveTerm,
  sozlukBellekte, sozluguIsit, sunucudakiMetin,
} from "./sozluk.js";
import { terimPaneliAc } from "./terim-paneli.js";
import { el, markSegment } from "./temel.js";

const DIYALOG = "kisiFisi";
let liste = null; // { slug, bolum, kisiler, ad_turleri }
let fis = null; // { slug, kimlik, veri, tumOneriler }
let listeSuzgeci = "hepsi";
let kutuSirasi = 0;

const api = (slug, yol) => `/api/book/${encodeURIComponent(slug)}/${yol}`;
const enc = encodeURIComponent;
const taban = (k) => String(k || "").split("#")[0];

function h(etiket, ozellik = {}, ...cocuklar) {
  const d = document.createElement(etiket);
  for (const [k, v] of Object.entries(ozellik)) {
    if (v == null || v === false) continue;
    if (k === "on") for (const [olay, fn] of Object.entries(v)) d.addEventListener(olay, fn);
    else if (k === "class") d.className = v;
    else if (k.includes("-") || k === "role" || k === "style") d.setAttribute(k, v === true ? "" : v);
    else d[k] = v;
  }
  for (const c of cocuklar.flat()) if (c != null && c !== false) d.append(c);
  return d;
}

async function istek(yol, secenek = {}) {
  const r = await fetch(yol, {
    cache: "no-store", ...secenek, headers: { "Content-Type": "application/json" },
  });
  let govde = null;
  try { govde = await r.json(); } catch { /* gövdesiz yanıt */ }
  if (!r.ok) {
    const hata = new Error((govde && typeof govde.detail === "string" && govde.detail) || `Sunucu ${r.status}`);
    hata.kod = r.status;
    throw hata;
  }
  return govde;
}

const sozlukHaritasi = (slug) => (sozlukBellekte(slug) ? glossTermsSonHal : {});

function cakisanlar(slug, target, kendisi) {
  const hedef = foldTerim(target);
  if (!hedef) return [];
  return Object.entries(sozlukHaritasi(slug))
    .filter(([s, t]) => s !== kendisi && foldTerim(t) === hedef)
    .map(([s]) => s);
}

const terimCifti = (kaynak, karsilik) => h("span", { class: "terim-cifti" },
  h("span", { class: "kaynak", lang: "en", textContent: kaynak }),
  h("span", { class: "ok", "aria-hidden": "true", textContent: "→" }),
  h("span", { class: "karsilik", textContent: karsilik || kaynak }));

const etk = (metin, sinif = "") => h("span", { class: `etk ${sinif}`.trim(), textContent: metin });

function gecerlilikMetni(a) {
  let m = "";
  if (a.baslangic != null && a.bitis != null) m = `B.${a.baslangic}–${a.bitis}`;
  else if (a.baslangic != null) m = `B.${a.baslangic} →`;
  else if (a.bitis != null) m = `→ B.${a.bitis}`;
  return [m, a.donem].filter(Boolean).join(" · ");
}

/* ---------- Kişiler sekmesi ---------- */

export function sekmeSec(sekme) {
  markSegment("glossSekme", sekme, "data-gloss-sekme");
  el("glossTerimler").hidden = sekme !== "terimler";
  el("glossKisiler").hidden = sekme !== "kisiler";
}

export async function kisileriAc(slug) {
  const kutu = el("kisiListe");
  if (!liste || liste.slug !== slug) kutu.replaceChildren(h("p", { class: "loading-row", textContent: "Yükleniyor…" }));
  try {
    liste = { slug, ...(await istek(api(slug, "kisiler"))) };
  } catch (e) {
    kutu.replaceChildren(h("p", { class: "gloss-hint", textContent: `Kişiler yüklenemedi: ${e.message}` }));
    return;
  }
  listeyiCiz();
}

function listeyiCiz() {
  if (!liste) return;
  const ara = foldTerim(el("kisiAra").value);
  const satirlar = liste.kisiler
    .filter((k) => (listeSuzgeci !== "adli" || k.adlar.length) && (listeSuzgeci !== "oneri" || k.oneri))
    .filter((k) => !ara || [k.source, k.target, ...k.adlar.flatMap((a) => [a.source, a.target])]
      .some((x) => foldTerim(x).includes(ara)))
    .sort((a, b) => b.adlar.length - a.adlar.length || b.oneri - a.oneri ||
      a.source.localeCompare(b.source, "tr"));
  const adSayisi = liste.kisiler.reduce((t, k) => t + k.adlar.length, 0);
  el("kisiBilgi").textContent = `${liste.kisiler.length} kişi · ${adSayisi} bağlı ad` +
    (liste.bolum != null ? ` · B.${liste.bolum} sonrası gizli` : "");
  const kutu = el("kisiListe");
  if (!satirlar.length) {
    kutu.replaceChildren(h("p", { class: "gloss-hint", textContent: ara ? "Bu aramaya uyan kişi yok." : "Bu süzgeçte kişi yok." }));
    return;
  }
  kutu.replaceChildren(h("ul", { class: "kisiler" }, satirlar.map((k) => {
    const adlar = k.adlar.slice(0, 3).map((a) => h("span", { class: "ad-cip", textContent: a.target || a.source }));
    if (k.adlar.length > 3) adlar.push(h("span", { class: "ad-cip fazla", textContent: `+${k.adlar.length - 3}` }));
    const meta = [k.target && k.target !== k.source ? k.target : "", k.adlar.length ? `${k.adlar.length} ad` : ""]
      .filter(Boolean).join(" · ");
    return h("li", {}, h("button", {
      type: "button", class: "kisi-satir", on: { click: () => kisiFisiAc(liste.slug, k.kimlik) },
    },
    h("span", { class: "kisi-ad-satiri" },
      h("span", { class: "kisi-ad", lang: "en", textContent: k.source }),
      meta ? h("span", { class: "kisi-meta", textContent: meta }) : null),
    adlar.length ? h("span", { class: "ad-seridi" }, adlar) : null,
    k.oneri ? h("span", { class: "oneri-rozet", textContent: `${k.oneri} öneri` }) : null));
  })));
}

/* ---------- Kişi fişi ---------- */

function icerik(...c) { el("kisiFisiIcerik").replaceChildren(...c.flat(Infinity).filter((x) => x != null && x !== false)); }
function baslik(metin, geri = false) {
  el("kisiFisi-baslik").textContent = metin;
  el("kisiFisiGeri").hidden = !geri;
}

export async function kisiFisiAc(slug, kimlik) {
  fis = { slug, kimlik, veri: null, tumOneriler: false };
  baslik("Kişi fişi");
  diyalogAc(DIYALOG);
  icerik(h("p", { class: "loading-row", textContent: "Yükleniyor…" }));
  // Çakışma uyarısı ve "sözlükten seç" sözlüğün tamamını ister; beklenmez.
  if (!sozlukBellekte(slug)) sozluguIsit(slug).then(() => { if (fis && fis.slug === slug && !fis.formda) fisiCiz(); });
  await fisiYenile();
}

async function fisiYenile() {
  if (!fis) return;
  try {
    fis.veri = await istek(api(fis.slug, `kisi?kimlik=${enc(fis.kimlik)}`));
  } catch (e) {
    icerik(h("p", { class: "modal-hint", textContent: e.kod === 404
      ? "Bu kayıt okuduğun bölümden sonra geçiyor ya da sözlükte yok."
      : `Fiş açılamadı: ${e.message}` }));
    fis.veri = null;
    return;
  }
  fisiCiz();
}

function serit(v) {
  const noktalar = [v.kisi, ...v.adlar]
    .filter((x) => x.first_chapter)
    .map((x) => ({ b: x.first_chapter, ad: x.target || x.source }))
    .sort((a, b) => a.b - b.b);
  if (!noktalar.length) return null;
  const min = noktalar[0].b;
  const max = Math.max(v.bolum || 0, noktalar[noktalar.length - 1].b);
  const yuzde = (b) => (max === min ? 0 : ((b - min) / (max - min)) * 100);
  return h("div", {
    class: "bolum-seridi", role: "img",
    "aria-label": "Adların ilk geçtiği bölümler: " + noktalar.map((n) => `${n.ad}, bölüm ${n.b}`).join("; "),
  },
  h("div", { class: "hat" }),
  // Etiketler üstte ve altta sırayla durur; yakın çentiğe yer yoksa yalnız çentik çizilir
  // (adların tamamı aria-label'da ve aşağıdaki listede).
  ((son) => noktalar.map((n) => {
    const y = yuzde(n.b);
    const sira = y - son[0] >= 26 ? 0 : y - son[1] >= 26 ? 1 : -1;
    if (sira >= 0) son[sira] = y;
    return h("span", {
      class: `im${sira === 1 ? " alt" : ""}${y < 12 ? " bas" : y > 88 ? " son" : ""}`, style: `left:${y}%`,
    }, sira >= 0 ? h("span", { class: "im-yazi" }, `B.${n.b}`, h("i", { textContent: n.ad })) : null);
  }))([-99, -99]),
  v.bolum ? h("span", { class: "im sen", style: `left:${yuzde(v.bolum)}%`, title: `Okuduğun bölüm: ${v.bolum}` }) : null);
}

function adSatiri(a, { kendisi = false } = {}) {
  const etiketler = [];
  if (a.first_chapter) etiketler.push(etk(`B.${a.first_chapter}`));
  const g = kendisi ? "" : gecerlilikMetni(a);
  if (g) etiketler.push(etk(g, "donem"));
  if (a.kosul) etiketler.push(etk("Koşullu", "kosul"));
  if (foldTerim(a.target) === foldTerim(a.source)) etiketler.push(etk("Aynen"));
  const cak = cakisanlar(fis.slug, a.target, a.source);
  return h("div", { class: "ad-blok" }, h("button", {
    type: "button", class: "ad-satiri",
    "aria-label": `${a.source}, ${a.target || a.source}. ${kendisi ? "Terimi düzenle" : "Bağı düzenle"}`,
    on: { click: () => (kendisi ? terimiDuzenle(a.source) : formAc({ kip: "duzenle", ad: a })) },
  },
  terimCifti(a.source, a.target),
  etiketler.length ? h("span", { class: "etiketler" }, etiketler) : null,
  cak.length ? h("span", { class: "cakisma" },
    `«${a.target}» başka kayıtta da var: `, h("i", { lang: "en", textContent: cak.slice(0, 3).join(", ") })) : null),
  ornekSatiri(a));
}

/* Adın çevirideki cümlesi + o paragrafa bağlantı (2026-12-11 kullanıcı: İngilizce kanıt anlaşılmaz). */
function ornekSatiri(x) {
  const o = x.ornek;
  if (!o) return null;
  const i = o.vurgu ? o.metin.indexOf(o.vurgu) : -1;
  const metin = i < 0 ? [o.metin]
    : [o.metin.slice(0, i), h("b", { textContent: o.vurgu }), o.metin.slice(i + o.vurgu.length)];
  return h("p", { class: "ad-ornek" },
    h("q", {}, metin),
    h("span", { class: "alt" },
      h("span", { textContent: `Bölüm ${o.bolum}` }),
      h("button", {
        type: "button", class: "metin-baglanti", textContent: "Cümleye git",
        on: { click: () => cumleyeGit(x) },
      })));
}

function terimiDuzenle(source) {
  const slug = fis.slug;
  diyalogKapat(DIYALOG);
  terimPaneliAc({ slug, source });
}

function fisiCiz() {
  const v = fis.veri;
  if (!v) return;
  const k = v.kisi;
  fis.formda = false;
  baslik("Kişi fişi");
  const turSirasi = (t) => { const i = v.ad_turleri.findIndex((x) => x.kod === t); return i < 0 ? 99 : i; };
  const gruplar = new Map([["Asıl ad", [{ ...k, kendisi: true }]]]);
  for (const a of [...v.adlar].sort((x, y) => turSirasi(x.tur) - turSirasi(y.tur) ||
    (x.first_chapter || 0) - (y.first_chapter || 0))) {
    if (!gruplar.has(a.tur_ad)) gruplar.set(a.tur_ad, []);
    gruplar.get(a.tur_ad).push(a);
  }
  const iliskiGrup = new Map();
  for (const b of v.iliskiler) {
    const kendi = taban(b.kaynak_kimlik) === k.kimlik;
    const ad = kendi ? (b.hedef_karsilik || b.hedef) : (b.kaynak_karsilik || b.kaynak);
    if (!iliskiGrup.has(b.etiket)) iliskiGrup.set(b.etiket, []);
    iliskiGrup.get(b.etiket).push({ ad, aday: b.durum !== "onaylandi" });
  }
  const adSayisi = v.adlar.length + 1;

  icerik(
    h("article", { class: "fis" },
      h("p", { class: "fis-ust" }, h("span", { textContent: "Kişi" }),
        k.first_chapter ? h("span", { textContent: `İlk B.${k.first_chapter}` }) : null),
      h("h2", { class: "fis-ad", lang: "en", textContent: k.source }),
      h("p", { class: "fis-alt" }, "Türkçede ", h("b", { textContent: k.target || k.source }),
        v.bolum != null ? ` · okuduğun bölüm B.${v.bolum}` : ""),
      serit(v)),
    v.sahipler.length ? h("p", { class: "sahip-kutusu" }, "Bu kayıt ",
      v.sahipler.map((s) => h("button", {
        type: "button", class: "metin-baglanti", lang: "en", textContent: s.source,
        on: { click: () => kisiFisiAc(fis.slug, s.kimlik) },
      })), ` kişisine bağlı bir ad (${v.sahipler.map((s) => s.tur_ad).join(", ")}).`) : null,
    h("p", { class: "bolum-etiketi", textContent: `Adları · ${adSayisi}` }),
    [...gruplar].map(([ad, adlar]) => [
      h("p", { class: "grup-ad", textContent: ad }),
      adlar.map((a) => adSatiri(a, { kendisi: !!a.kendisi })),
    ]),
    h("p", { class: "gizli-kural", textContent: v.bolum != null
      ? `Okuduğun bölümden (B.${v.bolum}) sonra geçen adlar gizli.` : "Bütün bölümler gösteriliyor." }),
    h("div", { class: "iki-dugme" },
      h("button", { type: "button", class: "pill", textContent: "Yeni ad", on: { click: () => formAc({ kip: "yeni" }) } }),
      h("button", { type: "button", class: "pill", textContent: "Sözlükten bağla", on: { click: () => formAc({ kip: "sec" }) } })),
    oneriKutusu(v),
    iliskiGrup.size ? [
      h("p", { class: "bolum-etiketi", textContent: "İlişkiler" }),
      [...iliskiGrup].map(([etiket, adlar]) => h("div", { class: "iliski" },
        h("span", { class: "iliski-ad", textContent: etiket }),
        h("span", { class: "ciplar" }, adlar.map((x) => h("span", {
          class: `ad-cip${x.aday ? " oneri" : ""}`, textContent: x.ad + (x.aday ? " ?" : ""),
          title: x.aday ? "Öneri: henüz onaylanmadı" : null,
        }))))),
    ] : null,
    h("div", { class: "fis-alt-eylemler" },
      h("button", { type: "button", class: "pill", textContent: "Terimi düzenle", on: { click: () => terimiDuzenle(k.source) } })),
  );
}

function cumleyeGit(x) {
  diyalogKapat(DIYALOG);
  kokeneGit(x.ornek.bolum, x.ornek.metin, x.source, x.target);
}

function oneriKutusu(v) {
  if (!v.oneriler.length) return null;
  const gosterilen = fis.tumOneriler ? v.oneriler : v.oneriler.slice(0, 3);
  return h("section", { class: "oneri-kutusu", "aria-label": "Ad önerileri" },
    h("p", { class: "ust-satir" }, h("b", { textContent: String(v.oneriler.length) }), " ad önerisi bekliyor"),
    gosterilen.map((o) => h("div", { class: "oneri" },
      h("p", { class: "soru" },
        o.ters
          ? ["Bu kişi, ", h("i", { lang: "en", textContent: o.source }), " kişisinin bir adı mı?"]
          : [h("i", { lang: "en", textContent: o.source }), " bu kişinin bir adı mı?"],
        h("span", { class: "kisi-meta", textContent: ` · ${o.tur_ad} önerisi${o.ilk_bolum ? ` · B.${o.ilk_bolum}` : ""}` })),
      o.ornek ? ornekSatiri(o)
        : o.kanit ? h("p", { class: "ad-ornek" }, h("q", { lang: "en", textContent: o.kanit }),
          h("span", { class: "alt", textContent: "Çevirideki cümle bulunamadı (bölüm henüz çevrilmemiş olabilir)" })) : null,
      h("div", { class: "kucuk-dugmeler" },
        h("button", { type: "button", class: "next-btn", textContent: `Evet · ${o.tur_ad}`, on: { click: () => oneriKabul(o) } }),
        h("button", { type: "button", class: "pill", textContent: "Başka tür", on: { click: () => formAc({ kip: "duzenle", ad: o, oneri: true }) } }),
        h("button", { type: "button", class: "pill", textContent: "Ayrı", on: { click: () => oneriRed(o) } })))),
    v.oneriler.length > 3 && !fis.tumOneriler ? h("button", {
      type: "button", class: "metin-baglanti", textContent: `Hepsini göster (${v.oneriler.length})`,
      on: { click: () => { fis.tumOneriler = true; fisiCiz(); } },
    }) : null);
}

const uclar = (o) => (o.ters ? { kisi: o.kimlik, ad: fis.kimlik } : { kisi: fis.kimlik, ad: o.kimlik });

async function bagla(govde) {
  await istek(api(fis.slug, "kisi/ad"), { method: "POST", body: JSON.stringify(govde) });
  await fisiYenile();
}

async function kaldir(kisi, ad, oneriye = false) {
  await istek(api(fis.slug, `kisi/ad?kisi=${enc(kisi)}&ad=${enc(ad)}${oneriye ? "&oneriye=true" : ""}`), { method: "DELETE" });
  await fisiYenile();
}

const oncekiBag = (a) => ({ ...uclar(a), tur: a.tur, baslangic: a.baslangic, bitis: a.bitis, donem: a.donem, bolum: a.ilk_bolum });

async function oneriKabul(o) {
  try {
    await bagla({ ...uclar(o), tur: o.tur, bolum: o.ilk_bolum, kanit: o.kanit });
  } catch (e) { bildir(`Kaydedilemedi: ${e.message}`); return; }
  const { kisi, ad } = uclar(o);
  bildir(`Bağlandı: ${o.source} (${o.tur_ad})`, { eylem: { etiket: "GERİ AL", fn: () => kaldir(kisi, ad, true).catch(() => {}) } });
}

async function oneriRed(o) {
  const { kisi, ad } = uclar(o);
  try { await kaldir(kisi, ad); } catch (e) { bildir(`Kaydedilemedi: ${e.message}`); return; }
  bildir(`Ayrı kişi olarak işaretlendi: ${o.source}. Bir daha önerilmez.`);
}

/* ---------- Ad ekle / bağla / düzenle ---------- */

function formAc({ kip, ad = null, oneri = false, secilen = null }) {
  const f = { kip, ad, oneri, secilen, tur: ad ? ad.tur : "takma_adi", turler: [...fis.veri.ad_turleri] };
  if (ad && !f.turler.some((t) => t.kod === ad.tur)) f.turler.push({ kod: ad.tur, ad: ad.tur_ad });
  formuCiz(f);
}

function turCipleri(f) {
  const grup = h("div", { class: "ad-turleri", role: "group", "aria-label": "Bu ad ne?" },
    f.turler.map((t) => h("button", {
      type: "button", class: "chip", "aria-pressed": String(t.kod === f.tur), textContent: t.ad,
      on: { click: () => { f.tur = t.kod; grup.replaceWith(turCipleri(f)); } },
    })),
    h("button", {
      type: "button", class: "chip yeni-tur", textContent: "+ Yeni tür",
      on: { click: () => { el("bagYeniTurSatir").hidden = false; el("bagYeniTur").focus(); } },
    }));
  return grup;
}

function yeniTurEkle(f) {
  const ad = el("bagYeniTur").value.replace(/\s+/g, " ").trim().slice(0, 40);
  if (!ad) return;
  const kod = `ozel:${ad}`;
  if (!f.turler.some((t) => t.kod === kod)) f.turler.push({ kod, ad, ozel: true });
  f.tur = kod;
  el("bagYeniTur").value = "";
  el("bagYeniTurSatir").hidden = true;
  document.querySelector("#kisiFisiIcerik .ad-turleri").replaceWith(turCipleri(f));
}

function cakismaCiz(target, kendisi) {
  const kutu = el("bagCakisma");
  if (!kutu) return;
  const cak = cakisanlar(fis.slug, target, kendisi);
  kutu.hidden = !cak.length;
  kutu.replaceChildren(...(cak.length ? [
    h("b", { textContent: `«${target}»` }), " başka kayıtta da var: ",
    h("i", { lang: "en", textContent: cak.slice(0, 3).join(", ") }),
    ". Okurken aynı görünür; istersen karşılığı değiştir.",
  ] : []));
}

function secimSonuclari(f) {
  const ara = foldTerim(el("bagAra").value);
  const harita = sozlukHaritasi(fis.slug);
  const bagli = new Set([fis.veri.kisi.source, ...fis.veri.adlar.map((a) => a.source)]);
  const sonuc = ara ? Object.keys(harita)
    .filter((s) => !bagli.has(s) && (foldTerim(s).includes(ara) || foldTerim(harita[s]).includes(ara)))
    .slice(0, 30) : [];
  el("bagSonuc").replaceChildren(...sonuc.map((s) => h("button", {
    type: "button", class: "secim-satiri", "aria-pressed": String(s === f.secilen),
    on: { click: () => { f.secilen = s; secimSonuclari(f); cakismaCiz(harita[s], s); } },
  }, terimCifti(s, harita[s]))));
  if (ara && !sonuc.length) {
    el("bagSonuc").append(h("p", { class: "modal-hint", textContent: sozlukBellekte(fis.slug)
      ? "Sözlükte bu aramaya uyan kayıt yok. \"Yeni ad\" ile ekleyebilirsin." : "Sözlük yükleniyor…" }));
  }
}

function formuCiz(f) {
  const v = fis.veri;
  const duzenle = f.kip === "duzenle";
  fis.formda = true;
  baslik(duzenle ? (f.oneri ? "Öneriyi bağla" : "Bağı düzenle") : "Ad ekle", true);
  const aralikta = !!(f.ad && (f.ad.baslangic != null || f.ad.bitis != null || f.ad.donem));
  const kipDugmesi = (kip, metin) => h("button", {
    type: "button", class: "seg", "aria-pressed": String(f.kip === kip), textContent: metin,
    on: { click: () => { if (f.kip !== kip) formuCiz({ ...f, kip }); } },
  });
  const gecerlilikSec = (deger, metin, alt) => h("label", { class: "gecerlilik-secenek" },
    h("input", {
      type: "radio", name: "bagGecerlilik", value: deger, checked: (deger === "aralik") === aralikta,
      on: { change: () => {
        el("bagAralik").hidden = deger !== "aralik";
        if (deger === "aralik" && !el("bagBas").value && v.bolum) el("bagBas").value = v.bolum;
      } },
    }),
    h("span", {}, h("b", { textContent: metin }), h("small", { textContent: alt })));
  const sayiAlani = (id, deger, etiket) => h("input", {
    id, type: "number", inputMode: "numeric", min: "0", class: "aralik-kutu", value: deger ?? "",
    "aria-label": etiket, placeholder: id === "bagBit" ? "açık uçlu" : "",
  });

  icerik(
    h("p", { class: "fis-kucuk" }, "Kişi: ", h("b", { lang: "en", textContent: v.kisi.source })),
    duzenle ? h("p", { class: "duzenlenen" }, terimCifti(f.ad.source, f.ad.target)) : h("div", {
      id: "bagKip", class: "segmented gloss-sekmeler", role: "group", "aria-label": "Ad nereden",
    }, kipDugmesi("yeni", "Yeni ad"), kipDugmesi("sec", "Sözlükten seç")),
    f.kip === "yeni" ? [
      h("label", { class: "terim-alan" }, h("span", { class: "terim-etiket", textContent: "KAYNAK (İNGİLİZCE)" }),
        h("input", { id: "bagKaynak", type: "text", autocomplete: "off", lang: "en", autocapitalize: "words" })),
      h("label", { class: "terim-alan" }, h("span", { class: "terim-etiket", textContent: "KARŞILIK" }),
        h("input", {
          id: "bagKarsilik", type: "text", autocomplete: "off", placeholder: "Boş = İngilizce kalsın",
          on: { input: (e) => cakismaCiz(e.target.value.trim(), el("bagKaynak").value.trim()) },
        })),
    ] : null,
    f.kip === "sec" ? [
      h("label", { class: "terim-alan" }, h("span", { class: "terim-etiket", textContent: "SÖZLÜKTE ARA" }),
        h("input", {
          id: "bagAra", type: "search", autocomplete: "off", placeholder: "Örn. Warden",
          value: f.secilen || "", on: { input: () => secimSonuclari(f) },
        })),
      h("div", { id: "bagSonuc", class: "bag-sonuc" }),
    ] : null,
    h("p", { id: "bagCakisma", class: "uyari-kutusu", role: "note", hidden: true }),
    h("p", { class: "terim-etiket", textContent: "BU AD NE?" }),
    turCipleri(f),
    h("div", { id: "bagYeniTurSatir", class: "terim-satir-ekle", hidden: true },
      h("input", {
        id: "bagYeniTur", type: "text", maxLength: 40, autocomplete: "off",
        placeholder: "Yeni tür adı (örn. Savaş adı)", "aria-label": "Yeni tür adı",
        on: { keydown: (e) => { if (e.key === "Enter") { e.preventDefault(); yeniTurEkle(f); } } },
      }),
      h("button", { type: "button", class: "pill", textContent: "Ekle", on: { click: () => yeniTurEkle(f) } })),
    h("p", { class: "terim-etiket", textContent: "NEREDE GEÇERLİ?" }),
    h("div", { class: "gecerlilik", role: "radiogroup", "aria-label": "Nerede geçerli" },
      gecerlilikSec("her", "Her yerde", "Kitabın tamamında bu kişinin adı"),
      gecerlilikSec("aralik", "Bölüm aralığında", "Örn. yalnız geçmiş hayat bölümleri")),
    h("div", { id: "bagAralik", class: "aralik-alani", hidden: !aralikta },
      h("span", { class: "aralik" },
        sayiAlani("bagBas", f.ad?.baslangic, "Başlangıç bölümü"),
        h("span", { class: "ok", "aria-hidden": "true", textContent: "→" }),
        sayiAlani("bagBit", f.ad?.bitis, "Bitiş bölümü (boş: açık uçlu)")),
      h("label", { class: "terim-alan" }, h("span", { class: "terim-etiket", textContent: "DÖNEMİN ADI (İSTEĞE BAĞLI)" }),
        h("input", { id: "bagDonem", type: "text", maxLength: 60, autocomplete: "off", placeholder: "Örn. Geçmiş hayat", value: f.ad?.donem || "" }))),
    f.kip === "yeni" ? h("label", { class: "terim-alan" },
      h("span", { class: "terim-etiket", textContent: "KOŞUL · ÇEVİRİYE GİDER (İSTEĞE BAĞLI)" }),
      h("textarea", { id: "bagKosul", rows: 2, autocomplete: "off", placeholder: `Örn. yalnız ${v.kisi.source} kastedildiğinde` })) : null,
    h("p", { class: "modal-hint", textContent: "Bağ ve geçerlilik çeviriyi değiştirmez; fişte, okurken açılan kartta ve gizlemede kullanılır." }),
    h("p", { id: "bagDurum", class: "modal-hint terim-durum", role: "status", "aria-live": "polite" }),
    h("div", { class: "modal-actions terim-eylemler" },
      duzenle && !f.oneri ? h("button", {
        type: "button", class: "pill terim-sil", textContent: "Bağı kaldır", on: { click: () => formdanKaldir(f) },
      }) : h("span"),
      h("span", { class: "terim-eylem-sag" },
        h("button", { type: "button", class: "pill", textContent: "Vazgeç", on: { click: fisiCiz } }),
        h("button", { id: "bagKaydet", type: "button", class: "next-btn", textContent: duzenle ? "Kaydet" : "Kaydet ve bağla", on: { click: () => formuKaydet(f) } }))),
  );
  if (duzenle) cakismaCiz(f.ad.target, f.ad.source);
  if (f.kip === "sec") { secimSonuclari(f); el("bagAra").focus(); }
  if (f.kip === "yeni") el("bagKaynak").focus();
}

function sayiOku(id) {
  const ham = (el(id)?.value || "").trim();
  if (!ham) return null;
  const n = Number(ham);
  return Number.isInteger(n) && n >= 0 ? n : NaN;
}

async function formuKaydet(f) {
  const durumYaz = (m) => { el("bagDurum").textContent = m; };
  const aralik = document.querySelector('input[name="bagGecerlilik"]:checked')?.value === "aralik";
  const govde = {
    kisi: fis.kimlik, tur: f.tur,
    baslangic: aralik ? sayiOku("bagBas") : null,
    bitis: aralik ? sayiOku("bagBit") : null,
    donem: aralik ? el("bagDonem").value.trim() || null : null,
  };
  if (Number.isNaN(govde.baslangic) || Number.isNaN(govde.bitis)) return durumYaz("Bölüm numarası 0 ya da daha büyük bir tam sayı olmalı.");
  if (govde.baslangic != null && govde.bitis != null && govde.bitis < govde.baslangic) {
    return durumYaz("Bitiş bölümü başlangıçtan önce olamaz.");
  }
  let adAdi;
  if (f.kip === "duzenle") {
    Object.assign(govde, uclar(f.ad));
    if (f.oneri) Object.assign(govde, { bolum: f.ad.ilk_bolum, kanit: f.ad.kanit });
    adAdi = f.ad.source;
  } else if (f.kip === "sec") {
    if (!f.secilen) return durumYaz("Sözlükten bir ad seç.");
    govde.ad_kaynak = adAdi = f.secilen;
  } else {
    adAdi = el("bagKaynak").value.trim();
    if (!adAdi) return durumYaz("Kaynak ad gerekli.");
    const kosul = el("bagKosul").value.trim();
    const { id } = saveTerm(fis.slug, adAdi, el("bagKarsilik").value.trim(), kosul || undefined, null, 0);
    await flushGlossQueue();
    if (kuyruk.islemDurumu(id) === "hata") {
      const { hata } = kuyruk.sonIslem(fis.slug, adAdi);
      kuyruk.vazgec(id); // değer formda duruyor, sözlük ekranında ikinci kez sorulmasın
      return durumYaz(hata.kod === 409
        ? `Yazılmadı: ${adAdi} sözlükte zaten var, ${sunucudakiMetin(hata.guncel)}. "Sözlükten seç" ile bağlayabilirsin.`
        : `Yazılmadı: ${hata.mesaj || hata.kod}`);
    }
    govde.ad_kaynak = adAdi;
  }
  el("bagKaydet").disabled = true;
  durumYaz("Kaydediliyor…");
  try {
    await bagla(govde);
  } catch (e) {
    el("bagKaydet").disabled = false;
    return durumYaz(e.kod === 404 && f.kip === "yeni"
      ? "Ad sözlüğe yazıldı ama sunucuya henüz ulaşmadı. Bağlantı gelince yeniden kaydet."
      : `Kaydedilemedi: ${e.message}`);
  }
  if (f.kip === "duzenle" && !f.oneri) { bildir("Bağ kaydedildi."); return; }
  if (f.oneri) {
    const { kisi, ad } = uclar(f.ad);
    bildir(`Bağlandı: ${adAdi}`, { eylem: { etiket: "GERİ AL", fn: () => kaldir(kisi, ad, true).catch(() => {}) } });
    return;
  }
  const yeni = (fis.veri?.adlar || []).find((a) => foldTerim(a.source) === foldTerim(adAdi));
  const kisi = govde.kisi;
  bildir(`Bağlandı: ${adAdi}`, yeni ? { eylem: { etiket: "GERİ AL", fn: () => kaldir(kisi, yeni.kimlik).catch(() => {}) } } : {});
}

async function formdanKaldir(f) {
  const onceki = oncekiBag(f.ad);
  try { await kaldir(onceki.kisi, onceki.ad); } catch (e) { el("bagDurum").textContent = `Kaldırılamadı: ${e.message}`; return; }
  bildir(`Bağ kaldırıldı: ${f.ad.source}`, { eylem: { etiket: "GERİ AL", fn: () => bagla(onceki).catch(() => {}) } });
}

/* ---------- Terim paneli: kişi kutusu ve kişi seçimi ---------- */

export async function kisiKutusuCiz(slug, source) {
  const kutu = el("terimKisiKutusu");
  if (!kutu) return;
  const sira = ++kutuSirasi;
  kutu.hidden = true;
  kutu.replaceChildren();
  const kimlik = slug && source ? (glossRows[source] || {}).kimlik : null;
  if (!kimlik) return;
  let v;
  try { v = await istek(api(slug, `kisi?kimlik=${enc(kimlik)}`)); } catch { return; }
  if (sira !== kutuSirasi) return;
  const fiseGit = (k) => () => { diyalogKapat("terimPaneli"); kisiFisiAc(slug, k); };
  let govde;
  if (v.sahipler.length) {
    const s = v.sahipler[0];
    govde = [h("p", {}, h("b", { lang: "en", textContent: s.source }), ` kişisinin adı · ${s.tur_ad}`),
      h("button", { type: "button", class: "pill", textContent: "Kişi fişini aç", on: { click: fiseGit(s.kimlik) } })];
  } else if (v.kisi.tur === "kisi" || v.adlar.length) {
    govde = [h("p", { textContent: `${v.adlar.length} ad bağlı` + (v.oneriler.length ? ` · ${v.oneriler.length} öneri` : "") }),
      h("button", { type: "button", class: "pill", textContent: "Kişi fişini aç", on: { click: fiseGit(kimlik) } })];
  } else {
    govde = [h("p", { textContent: "Bir kişinin adıysa bağlayabilirsin." }),
      h("button", {
        type: "button", class: "pill", textContent: "Bir kişiye bağla",
        on: { click: () => { diyalogKapat("terimPaneli"); kisiSecAc(slug, source); } },
      })];
  }
  kutu.replaceChildren(h("span", { class: "terim-etiket", textContent: "KİŞİ" }), h("div", { class: "kisi-kutusu-govde" }, govde));
  kutu.hidden = false;
}

async function kisiSecAc(slug, adKaynak) {
  fis = null;
  baslik("Kimin adı?", false);
  diyalogAc(DIYALOG);
  icerik(h("p", { class: "loading-row", textContent: "Yükleniyor…" }));
  if (!liste || liste.slug !== slug) {
    try { liste = { slug, ...(await istek(api(slug, "kisiler"))) }; } catch (e) {
      icerik(h("p", { class: "modal-hint", textContent: `Kişiler yüklenemedi: ${e.message}` }));
      return;
    }
  }
  const sonuc = h("div", { class: "bag-sonuc" });
  const ciz = (ara) => sonuc.replaceChildren(...liste.kisiler
    .filter((k) => k.source !== adKaynak && (!ara || foldTerim(k.source).includes(ara) || foldTerim(k.target).includes(ara)))
    .slice(0, 40)
    .map((k) => h("button", {
      type: "button", class: "secim-satiri",
      on: { click: async () => {
        fis = { slug, kimlik: k.kimlik, veri: null, tumOneriler: false };
        await fisiYenile();
        if (fis.veri) formAc({ kip: "sec", secilen: adKaynak });
      } },
    }, terimCifti(k.source, k.target))));
  icerik(
    h("p", { class: "fis-kucuk" }, h("b", { lang: "en", textContent: adKaynak }), " hangi kişinin adı?"),
    h("label", { class: "terim-alan" }, h("span", { class: "terim-etiket", textContent: "KİŞİ ARA" }),
      h("input", { type: "search", autocomplete: "off", on: { input: (e) => ciz(foldTerim(e.target.value)) } })),
    sonuc);
  ciz("");
}

export function kur() {
  for (const b of document.querySelectorAll("[data-gloss-sekme]")) {
    b.addEventListener("click", () => {
      const sekme = b.getAttribute("data-gloss-sekme");
      sekmeSec(sekme);
      if (sekme === "kisiler" && durum.currentBookSlug) kisileriAc(durum.currentBookSlug);
    });
  }
  for (const b of document.querySelectorAll("[data-kisi-suzgec]")) {
    b.addEventListener("click", () => {
      listeSuzgeci = b.getAttribute("data-kisi-suzgec");
      markSegment("kisiSuzgec", listeSuzgeci, "data-kisi-suzgec");
      listeyiCiz();
    });
  }
  el("kisiAra").addEventListener("input", listeyiCiz);
  el("kisiFisiKapat").addEventListener("click", () => diyalogKapat(DIYALOG));
  el("kisiFisiGeri").addEventListener("click", () => (fis && fis.veri ? fisiCiz() : diyalogKapat(DIYALOG)));
  el(DIYALOG).addEventListener("close", () => {
    // Fişte yapılan değişiklik listeye yansısın (sekme açıksa).
    if (liste && !el("glossKisiler").closest("[hidden]")) kisileriAc(liste.slug);
  });
}

/* ---------- Okurken ön izleme kartı (karar 5) ----------
   Okurken bir kişi adı seçilince "Sözlüğe ekle" düğmesinden ÖNCE küçük kart açılır:
   kişi, öteki adları, Kişi fişi / Düzenle. Kişiye bağlı olmayan sözcükte kart çıkmaz,
   düğme olduğu gibi kalır. */
let onizlemeSirasi = 0;

function adKaydiBul(terim) {
  const kok = foldTerim(String(terim).split(/['’]/)[0]);
  if (!kok) return null;
  return Object.values(glossRows).find((r) => r && r.kimlik &&
    (foldTerim(r.target || "") === kok || foldTerim(r.source || "") === kok)) || null;
}

export function kisiOnizlemeGizle() {
  onizlemeSirasi++;
  const kart = document.getElementById("kisiOnizleme");
  if (kart) kart.hidden = true;
}

/* Kişiye bağlı bir ad ise kartı `konum`da ({x, y}) açar ve true döner. */
export async function kisiOnizlemeGoster(slug, terim, konum) {
  const sira = ++onizlemeSirasi;
  const kayit = slug ? adKaydiBul(terim) : null;
  if (!kayit) return false;
  let v;
  try {
    v = await istek(api(slug, `kisi?kimlik=${enc(kayit.kimlik)}`));
    if (v.sahipler.length) v = await istek(api(slug, `kisi?kimlik=${enc(v.sahipler[0].kimlik)}`));
  } catch { return false; }
  if (sira !== onizlemeSirasi) return false;
  if (v.kisi.tur !== "kisi" && !v.adlar.length) return false;
  const buAd = v.adlar.find((a) => a.kimlik === kayit.kimlik);
  const digerleri = v.adlar.filter((a) => a.kimlik !== kayit.kimlik);
  let kart = document.getElementById("kisiOnizleme");
  if (!kart) {
    kart = h("div", { id: "kisiOnizleme", class: "kisi-onizleme", role: "dialog", "aria-label": "Kişi ön izlemesi" });
    document.body.append(kart);
  }
  kart.replaceChildren(...[
    h("p", { class: "terim-etiket", textContent: "KİŞİ" }),
    h("p", { class: "onizleme-ad" }, h("b", { textContent: v.kisi.target || v.kisi.source }),
      v.kisi.target && v.kisi.target !== v.kisi.source ? h("span", { lang: "en", textContent: ` · ${v.kisi.source}` }) : null),
    buAd ? h("p", { class: "fis-kucuk", textContent: `Bu ad: ${buAd.target || buAd.source} · ${buAd.tur_ad}` }) : null,
    digerleri.length ? h("p", { class: "ad-seridi" }, digerleri.slice(0, 6).map((a) =>
      h("span", { class: "ad-cip", textContent: a.target || a.source }))) : null,
    h("div", { class: "kucuk-dugmeler" },
      h("button", { type: "button", class: "next-btn", textContent: "Kişi fişi",
        on: { click: () => { kisiOnizlemeGizle(); window.getSelection()?.removeAllRanges(); kisiFisiAc(slug, v.kisi.kimlik); } } }),
      h("button", { type: "button", class: "pill", textContent: "Düzenle",
        on: { click: () => { kisiOnizlemeGizle(); window.getSelection()?.removeAllRanges(); terimPaneliAc({ slug, source: kayit.source }); } } })),
  ].filter(Boolean));
  kart.hidden = false;
  const g = Math.min(320, window.innerWidth - 16);
  kart.style.width = g + "px";
  kart.style.left = Math.min(Math.max(8, konum.x - g / 2), window.innerWidth - g - 8) + "px";
  const y = konum.y + kart.offsetHeight + 8 < window.innerHeight ? konum.y : Math.max(8, konum.ust - kart.offsetHeight - 8);
  kart.style.top = y + "px";
  return true;
}
