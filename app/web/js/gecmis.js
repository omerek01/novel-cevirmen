/* Okuma geçmişi: hangi bölüm ne zaman okundu (`/api/reading-log`), güne göre gruplu. */

import { durum } from "./durum.js";
import { navigate, showView } from "./gezinme.js";
import { el, localDay } from "./temel.js";

let yuklenen = 0;
let sonGun = null;
let nesil = 0; // ekran yeniden açılınca geç gelen eski yanıt atılır

function gunAdi(gun) {
  const d = new Date(gun + "T12:00");
  const dun = new Date();
  dun.setDate(dun.getDate() - 1);
  if (gun === localDay()) return "Bugün";
  if (gun === localDay(dun)) return "Dün";
  return d.toLocaleDateString("tr-TR", { day: "numeric", month: "long", year: "numeric", weekday: "long" });
}

function satir(k) {
  const b = document.createElement("button");
  b.className = "gecmis-satir";
  const saat = document.createElement("time");
  saat.dateTime = new Date(k.ts * 1000).toISOString();
  saat.textContent = new Date(k.ts * 1000).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" });
  const bolum = document.createElement("span");
  bolum.className = "gecmis-bolum";
  bolum.textContent = k.var ? k.bolum || `Bölüm ${k.bolum_no ?? ""}` : "Silinmiş bölüm";
  if (k.var) bolum.lang = "en";
  const kitap = document.createElement("small");
  kitap.lang = "en";
  kitap.textContent = k.kitap;
  b.append(saat, bolum, kitap);
  b.disabled = !k.var; // silinmiş bölümü açmak yeniden çevirtirdi
  b.addEventListener("click", () => {
    durum.currentBookSlug = k.slug;
    navigate({ view: "reader", url: k.url });
  });
  return b;
}

async function devaminiYukle() {
  const benim = nesil;
  const dugme = el("gecmisDevam");
  const bilgi = el("gecmisBilgi");
  dugme.disabled = true;
  bilgi.textContent = "Yükleniyor…";
  let veri;
  try {
    const res = await fetch(`/api/reading-log?atla=${yuklenen}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    veri = await res.json();
  } catch {
    if (benim !== nesil) return;
    bilgi.textContent = "Okuma geçmişi alınamadı. Bağlantını kontrol edip tekrar dene.";
    dugme.textContent = "Tekrar dene";
    dugme.hidden = dugme.disabled = false;
    return;
  }
  if (benim !== nesil) return;
  for (const k of veri.kayitlar) {
    if (k.gun !== sonGun) {
      sonGun = k.gun;
      const baslik = document.createElement("h2");
      baslik.className = "gecmis-gun";
      baslik.textContent = gunAdi(k.gun);
      el("gecmisListe").appendChild(baslik);
    }
    el("gecmisListe").appendChild(satir(k));
  }
  yuklenen += veri.kayitlar.length;
  bilgi.textContent = yuklenen ? "" : "Henüz okuduğun bir bölüm yok.";
  dugme.textContent = "Daha eski";
  dugme.disabled = false;
  dugme.hidden = !veri.devami;
}

export function openGecmis() {
  nesil += 1;
  yuklenen = 0;
  sonGun = null;
  el("gecmisListe").replaceChildren();
  el("gecmisDevam").hidden = true;
  showView("gecmis");
  window.scrollTo(0, 0);
  return devaminiYukle();
}

export function kur() {
  el("gecmisBtn").addEventListener("click", () => navigate({ view: "gecmis" }));
  el("gecmisGeri").addEventListener("click", () => history.back());
  el("gecmisDevam").addEventListener("click", devaminiYukle);
}
