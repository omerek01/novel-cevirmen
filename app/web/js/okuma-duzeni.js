/* SAYFA MODU düzeni (2026-12-12, docs/superpowers/specs/2026-12-12-sayfa-modu-design.md).

   Okuyucunun akışı (#readerBody içindeki bölüm article'ları) aynen kalır. Sayfa modunda
   #readerBody tek sütunlu bir çok-sütun kabıdır: sabit yüksekliğe sığmayan metin sağa yeni
   sütunlar açar ve her sütun ekran genişliğinde bir sayfadır. Kaydırmayı #sayfaKutusu yapar.
   Sütunlar kutu olmadığı için kendileri kaydırma durağı olamaz; duraklar #sayfaRayi'ndaki
   görünmez öğelerdir.

   Okunan yer bir ÇAPAYLA korunur: sayfa durunca o sayfadaki ilk paragraf (ve paragrafın
   kaçıncı sütun parçası) kaydedilir. Akış değişince (önceki bölüm eklenir, bölüm yeniden
   çizilir, punto değişir, ekran döner) çapanın yeni sayfasına geçilir. */

import { dokunusBolgesi, dokunusMu, oranSayfasi, sayfaIndeksi, sayfaOrani } from "./sayfa-yardimci.js";
import { el } from "./temel.js";

export function sayfaModuMu() {
  return el("readerView").classList.contains("sayfa-modu");
}
export function kutu() {
  return el("sayfaKutusu");
}
function govde() {
  return el("readerBody");
}
// Kesirli genişlik: tamsayı clientWidth sütun adımından sapar ve uzun akışta kayma birikir.
function cerceve() {
  const k = kutu();
  const r = k.getBoundingClientRect();
  return { W: r.width || 1, x0: r.left - k.scrollLeft };
}
function azHareket() {
  return matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function gecerliSayfa() {
  return Math.round(kutu().scrollLeft / cerceve().W);
}

// Öğenin sütun parçalarının ilk ve son sayfası (getClientRects sütun başına bir dikdörtgen verir).
export function ogeAraligi(o) {
  const rr = o.getClientRects();
  if (!rr.length) return null;
  const { W, x0 } = cerceve();
  return { ilk: sayfaIndeksi(rr[0].left - x0, W), son: sayfaIndeksi(rr[rr.length - 1].left - x0, W) };
}

export function bolumOrani(o) {
  const a = ogeAraligi(o);
  return a ? sayfaOrani(a.ilk, a.son, gecerliSayfa()) : 0;
}

export function bolumOranaGit(o, oran) {
  rayiKur(); // durak yoksa son sayfa kaydırma alanının dışında kalır
  const a = ogeAraligi(o);
  if (!a) return;
  const gidilen = oranSayfasi(a.ilk, a.son, oran);
  sayfayaGit(gidilen, true);
  capa = capaBul();
  // Okuma yazı tipi henüz inmediyse sayfalar yedek yazı tipiyle sayıldı: inince oran yeniden
  // uygulanır (çapa burada yanlış sayfayı korurdu). Okur bu arada sayfa çevirdiyse dokunulmaz.
  if (document.fonts && document.fonts.status !== "loaded") {
    document.fonts.ready.then(() =>
      requestAnimationFrame(() => {
        if (!sayfaModuMu() || !o.isConnected || gecerliSayfa() !== gidilen) return;
        rayiKur();
        const b = ogeAraligi(o);
        if (b) sayfayaGit(oranSayfasi(b.ilk, b.son, oran), true);
        capa = capaBul();
      })
    );
  }
}

let sayfaAdedi = 1;
export function sayfayaGit(i, anlik = false) {
  const k = kutu();
  const hedef = Math.max(0, Math.min(sayfaAdedi - 1, i)) * cerceve().W;
  const yumusak = !anlik && !azHareket();
  if (!yumusak) kendiKaydirmam = hedef; // bunun kaydırma olayı okurun kaydırması sayılmaz
  // Kayma çağrıyla ilk kaydırma olayı arasında da sürüyor sayılır: o arada gelen bir
  // yeniden dizilme okuru eski sayfaya geri çekmesin.
  if (yumusak && Math.abs(hedef - k.scrollLeft) > 1) {
    kayiyor = true;
    bitisiBekle(800); // kaydırma olayı hiç gelmezse de kilit kalkar
  }
  k.scrollTo({ left: hedef, behavior: yumusak ? "smooth" : "instant" });
}
export function sayfaGec(yon) {
  sayfayaGit(gecerliSayfa() + yon);
}

// Kaydırma modunda bugünkü scrollIntoView; sayfa modunda öğenin sayfasına geçiş.
export function ogeyeGit(o, secenek) {
  if (!sayfaModuMu()) return o.scrollIntoView(secenek);
  const a = ogeAraligi(o);
  if (a) sayfayaGit(a.ilk, !(secenek && secenek.behavior === "smooth"));
}

export function rayiKur() {
  if (!sayfaModuMu()) return;
  const { W } = cerceve();
  const ray = el("sayfaRayi");
  ray.style.setProperty("--sayfa-g", `${W}px`);
  sayfaAdedi = Math.max(1, Math.ceil((govde().scrollWidth - 1) / W));
  if (ray.childElementCount !== sayfaAdedi) {
    ray.replaceChildren(...Array.from({ length: sayfaAdedi }, () => document.createElement("i")));
  }
}

/* ---------- çapa ---------- */
let capa = null; // { o, f, url?, idx? }
let bekleyen = false; // akış değişti, ray ve konum henüz yenilenmedi
let kayiyor = false;
let kendiKaydirmam = null; // anlık sayfayaGit'in hedefi
let parmak = false; // parmak ekranda: sürükleme sürerken hizalama ve geri yükleme yapılmaz
let sayac = 0;
let kare = 0;
let bildir = () => {};

function capaBul() {
  const { W, x0 } = cerceve();
  const s = Math.round(kutu().scrollLeft / W);
  const sayfasi = (r) => sayfaIndeksi(r.left - x0, W);
  for (const c of govde().children) {
    const rr = c.getClientRects();
    if (!rr.length || sayfasi(rr[rr.length - 1]) < s) continue;
    if (sayfasi(rr[0]) > s) break;
    if (c.matches("article.chapter")) {
      for (const p of c.querySelectorAll("p[data-idx]")) {
        const pr = p.getClientRects();
        if (pr.length && sayfasi(pr[0]) > s) break;
        for (let f = 0; f < pr.length; f++) {
          if (sayfasi(pr[f]) === s) return { o: p, f, url: c.dataset.url, idx: p.dataset.idx };
        }
      }
    }
    for (let f = 0; f < rr.length; f++) if (sayfasi(rr[f]) === s) return { o: c, f };
    return null;
  }
  return null;
}

function capaSayfasi() {
  if (!capa) return null;
  let o = capa.o;
  // Bölüm yeniden çizildiyse (yeni çeviri, kabul edilen öneri) aynı paragrafı yeniden bul.
  if (!o.isConnected && capa.url) {
    o = govde().querySelector(`article.chapter[data-url="${CSS.escape(capa.url)}"] p[data-idx="${capa.idx}"]`);
  }
  const rr = o && o.isConnected ? o.getClientRects() : [];
  if (!rr.length) return null;
  const { W, x0 } = cerceve();
  return sayfaIndeksi(rr[Math.min(capa.f, rr.length - 1)].left - x0, W);
}

export function sayfaYenile() {
  if (!sayfaModuMu()) return;
  bekleyen = true;
  if (!kare) kare = requestAnimationFrame(yenileUygula);
}

function yenileUygula() {
  kare = 0;
  if (!sayfaModuMu()) {
    bekleyen = false;
    return;
  }
  rayiKur();
  // Parmak sayfayı kaydırırken konuma dokunulmaz; sayfa durunca çapa yeniden alınır.
  const hedef = kayiyor ? null : capaSayfasi();
  if (hedef != null && hedef !== gecerliSayfa()) sayfayaGit(hedef, true);
  bekleyen = false;
  // Çapa yalnız okur sayfa çevirince yenilenir: her yeniden dizilmede o an sayfadaki ilk
  // paragrafa geçmek, art arda punto değişiminde okunan yeri adım adım geri kaydırıyordu.
  if (!capa && !kayiyor) capa = capaBul();
  bildir();
}

// `scrollend` her durumda gelmiyor (yerleşim değişince tarayıcının kendi yeniden oturtması
// gibi); kaydırma olayları durduktan kısa süre sonra da bitmiş sayılır.
function bitisiBekle(ms) {
  clearTimeout(sayac);
  sayac = setTimeout(kaydirmaBitti, ms);
}

function kaydirmaBitti() {
  clearTimeout(sayac);
  if (parmak) return; // parmak kalkınca yeniden denenir
  kayiyor = false;
  if (!sayfaModuMu()) return;
  const k = kutu();
  const { W } = cerceve();
  const s = Math.round(k.scrollLeft / W);
  // Yedek: duraklar oturtmadıysa (destek yoksa) en yakın sayfaya otur.
  if (Math.abs(k.scrollLeft - s * W) > 1) return sayfayaGit(s);
  if (!bekleyen) capa = capaBul();
}

/* ---------- dokunuş ve klavye ---------- */
const ETKILESIMLI = "a, button, input, select, textarea, summary, label, [role='button'], .paragraf-oneri-panel";

export function sayfaDuzeniKur({ ortaDokunus, aktifMi, sayfaDegisti }) {
  bildir = sayfaDegisti;
  const k = kutu();
  k.addEventListener(
    "scroll",
    () => {
      if (kendiKaydirmam != null && Math.abs(k.scrollLeft - kendiKaydirmam) < 1) {
        kendiKaydirmam = null;
        return;
      }
      kendiKaydirmam = null;
      kayiyor = true;
      bitisiBekle(200);
    },
    { passive: true }
  );
  k.addEventListener("scrollend", kaydirmaBitti);
  k.addEventListener("touchstart", () => (parmak = true), { passive: true });
  const birak = (e) => {
    if (e.touches.length) return;
    parmak = false;
    if (kayiyor) bitisiBekle(200);
  };
  k.addEventListener("touchend", birak, { passive: true });
  k.addEventListener("touchcancel", birak, { passive: true });
  // Sınıf ve hidden da izlenir: künye açılması gibi değişiklikler düğüm eklemeden yerleşimi değiştirir.
  new MutationObserver(sayfaYenile).observe(govde(), {
    childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["class", "hidden"],
  });
  window.addEventListener("resize", sayfaYenile);
  if (document.fonts) document.fonts.addEventListener("loadingdone", sayfaYenile);

  // Tıklama olayına güvenilmez: telefonda dokunuş ile kaydırma ayrımı işaretçi olaylarıyla
  // yapılır; kaydırma başlayınca tarayıcı `pointercancel` gönderir.
  let bas = null;
  k.addEventListener("pointerdown", (e) => {
    bas = e.isPrimary && e.button === 0 ? { x: e.clientX, y: e.clientY, an: e.timeStamp } : null;
  });
  k.addEventListener("pointercancel", () => {
    bas = null;
  });
  k.addEventListener("pointerup", (e) => {
    if (!bas || !sayfaModuMu()) return;
    const kisa = dokunusMu(e.timeStamp - bas.an, Math.hypot(e.clientX - bas.x, e.clientY - bas.y));
    bas = null;
    if (!kisa || String(getSelection()) || e.target.closest(ETKILESIMLI)) return;
    const r = k.getBoundingClientRect();
    const bolge = dokunusBolgesi((e.clientX - r.left) / r.width);
    if (bolge === "ileri") sayfaGec(1);
    else if (bolge === "geri") sayfaGec(-1);
    else ortaDokunus(e);
  });

  document.addEventListener("keydown", (e) => {
    if (!sayfaModuMu() || !aktifMi() || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
    if (document.querySelector("dialog[open]") || (e.target.closest && e.target.closest("input, textarea, select, [contenteditable]"))) return;
    const yon = { ArrowRight: 1, PageDown: 1, ArrowLeft: -1, PageUp: -1, " ": e.shiftKey ? -1 : 1 }[e.key];
    if (!yon) return;
    e.preventDefault();
    sayfaGec(yon);
  });
}
