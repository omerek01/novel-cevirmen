// Kitap sayfası → "Çeviri kuralları": kayıtlı kalıp kuralları ve okur geri bildirimleri
// (yanlış alarm, beğenilmeyen öneri) listelenir, tek tek silinir (2026-12-14).
// Silme iki dokunuşludur: ilk dokunuş düğmeyi "Emin misin? Sil"e çevirir.
import { bildir } from "./bildirim.js";
import { diyalogAc, diyalogKapat } from "./diyalog.js";
import { durum } from "./durum.js";
import { el } from "./temel.js";

const BOLUMLER = [
  ["kurallar", "Kalıp kuralları",
    "Kalıp geçen paragrafta çeviriye not olarak girer; uymayan çeviri onarıma gider."],
  ["yanlis_alarmlar", "Yanlış alarmlar", "Bu bulgular denetimde bir daha şüphe sayılmaz."],
  ["yanlis_oneriler", "Beğenilmeyen öneriler", "Onarım bu karşılıkları bir daha önermez."],
];

const uc = (slug, id = "") =>
  `/api/book/${encodeURIComponent(slug)}/kurallar${id === "" ? "" : "/" + id}`;

function satir(tag, sinif, metin) {
  const e = document.createElement(tag);
  e.className = sinif;
  e.textContent = metin;
  return e;
}

function kalem(slug, tur, x, liste) {
  const li = document.createElement("li");
  li.className = "kurallar-kalem";
  const govde = document.createElement("div");
  govde.className = "kurallar-govde";
  if (tur === "kurallar") {
    govde.append(satir("p", "kurallar-aciklama", x.aciklama || x.desen));
    const dl = document.createElement("dl");
    dl.className = "kural-ayrinti";
    for (const [ad, deger] of [["Doğru çeviride", (x.gerekli || []).join(" · ")],
      ["Yasak", (x.yasak || []).join(" · ")]]) {
      if (!deger) continue;
      dl.append(satir("dt", "", ad), satir("dd", "", deger));
    }
    // Ham düzenli ifade okur için gürültü: açıklama ne yakaladığını söylüyor, desen kapalı durur.
    const teknik = document.createElement("details");
    teknik.className = "kurallar-teknik";
    teknik.append(satir("summary", "", "Teknik desen"), satir("code", "", x.desen));
    govde.append(dl, teknik);
    if (x.genel) govde.append(satir("p", "kurallar-etiket", "Bütün kitaplarda geçerli"));
  } else {
    if (x.kaynak) govde.append(satir("p", "kurallar-kaynak", x.kaynak));
    if (x.ceviri) govde.append(satir("p", "kurallar-ceviri", x.ceviri));
    if (x.aciklama) govde.append(satir("p", "kurallar-neden", "Neden: " + x.aciklama));
  }
  const sil = satir("button", "pill terim-sil kurallar-sil", "Sil");
  sil.type = "button";
  sil.setAttribute("aria-label", "Bu kaydı sil");
  sil.addEventListener("click", async () => {
    if (!sil.dataset.emin) {
      sil.dataset.emin = "1";
      sil.textContent = x.genel ? "Bütün kitaplardan sil?" : "Emin misin? Sil";
      return;
    }
    sil.disabled = true;
    try {
      const res = await fetch(uc(slug, x.id), { method: "DELETE" });
      if (!res.ok && res.status !== 404) throw new Error(String(res.status));
      li.remove();
      sayiYaz(liste);
      bildir("Silindi.");
    } catch {
      sil.disabled = false;
      bildir("Silinemedi; bağlantıyı denetleyip yeniden dene.");
    }
  });
  li.append(govde, sil);
  return li;
}

function sayiYaz(liste) {
  const kok = liste.closest(".kurallar-bolum");
  const n = liste.children.length;
  kok.querySelector(".kurallar-sayi").textContent = `(${n})`;
  kok.querySelector(".kurallar-bos").hidden = n > 0;
}

async function ac() {
  const slug = durum.currentBookSlug;
  if (!slug) return;
  const kutu = el("kurallarIcerik");
  kutu.replaceChildren();
  el("kurallarDurum").textContent = "Yükleniyor…";
  diyalogAc("kurallarModal");
  let veri;
  try {
    const res = await fetch(uc(slug));
    if (!res.ok) throw new Error(String(res.status));
    veri = await res.json();
  } catch {
    el("kurallarDurum").textContent = "Liste alınamadı; bağlantıyı denetleyip yeniden aç.";
    return;
  }
  el("kurallarDurum").textContent = "";
  for (const [tur, baslik, not] of BOLUMLER) {
    const bolum = document.createElement("section");
    bolum.className = "kurallar-bolum";
    const h = satir("h4", "kurallar-baslik", baslik + " ");
    h.append(satir("span", "kurallar-sayi", ""));
    const liste = document.createElement("ul");
    liste.className = "kurallar-liste";
    for (const x of veri[tur] || []) liste.append(kalem(slug, tur, x, liste));
    bolum.append(h, satir("p", "modal-hint kurallar-not", not), liste,
      satir("p", "modal-hint kurallar-bos", "Kayıt yok."));
    kutu.append(bolum);
    sayiYaz(liste);
  }
}

export function kurallarEkraniniKur() {
  el("kurallarBtn")?.addEventListener("click", ac);
  el("kurallarKapat")?.addEventListener("click", () => diyalogKapat("kurallarModal"));
}
