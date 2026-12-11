// Okuyucuda tek paragraf önerisi: üret → göster → "Kabul et" ya da "Atla" (Ö2/Ö4).
// Öneri kaydedilmez; kabul edilirse sunucu okurun gördüğü metinle karşılaştırıp yazar.
import { bildir } from "./bildirim.js";
import { canliDurumIzle, iptalDugmesi } from "./canli-durum.js";
import { modelAdlari } from "./kunye-yardimci.js";
import { bolumuTazele } from "./terim-paneli.js";
import {
  MODLAR, bekleyenNotu, hataMetni, kaydetGovdesi, oneriDurumu, oneriGovdesi,
} from "./paragraf-oneri-yardimci.js";

async function postJson(yol, govde, signal = undefined) {
  let res;
  try {
    res = await fetch(yol, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(govde),
      signal,
    });
  } catch (e) {
    return { ok: false, durum: 0, iptal: e && e.name === "AbortError" };
  }
  let veri = null;
  try { veri = await res.json(); } catch { /* gövdesiz hata */ }
  return { ok: res.ok, durum: res.status, veri };
}

/* Öneri düğmesi + panel. `mevcutGoster`: künyeden açılırken okur paragrafı görmüyor,
   karşılaştırma için şu anki metin de gösterilir. */
export function oneriDugmesi(url, sira, mod, { mevcutGoster = false } = {}) {
  const kap = document.createElement("div");
  kap.className = "paragraf-oneri";
  const dugme = document.createElement("button");
  dugme.type = "button";
  dugme.className = "pill paragraf-oneri-dugme";
  dugme.textContent = MODLAR[mod].dugme;
  const durum = document.createElement("p");
  durum.className = "gloss-hint paragraf-oneri-durum";
  durum.setAttribute("aria-live", "polite");
  kap.append(dugme, durum);

  dugme.addEventListener("click", async (e) => {
    e.stopPropagation(); // paragraf çift dokunuşu tetiklenmesin
    dugme.disabled = true;
    kap.querySelector(".paragraf-oneri-panel")?.remove();
    kap.querySelector(".paragraf-oneri-bekleyen")?.remove();
    // Paragraf işlemi bölümün url'siyle kaydedilir: canlı durum aynı uçtan okunur.
    const ac = new AbortController();
    const iptal = iptalDugmesi(url, ac);
    const durdur = canliDurumIzle(url, (m) => { durum.textContent = m + " "; durum.append(iptal); }, MODLAR[mod].bekleme);
    const r = await postJson("/api/chapter/paragraf/oneri", oneriGovdesi(url, sira, mod), ac.signal)
      .finally(durdur);
    dugme.disabled = false;
    if (!r.ok) {
      durum.textContent = r.iptal ? "Çeviri iptal edildi." : hataMetni(r.durum, r.veri?.detail?.message || r.veri?.detail);
      return;
    }
    const not = bekleyenNotu(r.veri?.bekleyen);
    if (not) kap.appendChild(bekleyenKutusu(not, r.veri.slug, r.veri.bekleyen, dugme));
    const d = oneriDurumu(r.veri);
    if (d.tur === "yok") {
      durum.textContent = r.veri?.model ? `${d.metin} (${modelAdlari(r.veri.model)})` : d.metin;
      return;
    }
    durum.textContent = d.not;
    kap.appendChild(oneriPaneli(url, sira, r.veri, mevcutGoster, () => {
      durum.textContent = "";
    }));
  });
  return kap;
}

/* Onay bekleyen kayıt prompt'a girmez; okur bunu görmezse "sözlükte var, yine başka
   çevirdi" sanır. Onay okurun kararıdır: kayıt yalnız düğmeye basılınca kural olur. */
function bekleyenKutusu(not, slug, bekleyen, dugme) {
  const kutu = document.createElement("div");
  kutu.className = "paragraf-oneri-bekleyen";
  const p = document.createElement("p");
  p.className = "gloss-hint";
  p.textContent = not;
  const onay = document.createElement("button");
  onay.type = "button";
  onay.className = "pill";
  onay.textContent = "Onayla ve yeniden çevir";
  onay.addEventListener("click", async (e) => {
    e.stopPropagation();
    onay.disabled = true;
    for (const b of bekleyen) {
      const r = await postJson(`/api/book/${encodeURIComponent(slug)}/glossary/review`,
        { source: b.source, karar: "onayla" });
      if (!r.ok) {
        onay.disabled = false;
        bildir(hataMetni(r.durum, r.veri?.detail));
        return;
      }
    }
    dugme.click(); // kutuyu kaldırır, öneriyi artık kural olan kayıtla yeniden ister
  });
  kutu.append(p, onay);
  return kutu;
}

function metinBlogu(etiket, metin, sinif) {
  const blok = document.createElement("div");
  blok.className = "paragraf-oneri-blok " + sinif;
  const e = document.createElement("span");
  e.className = "paragraf-oneri-etiket";
  e.textContent = etiket;
  const p = document.createElement("p");
  p.textContent = metin;
  blok.append(e, p);
  return blok;
}

function oneriPaneli(url, sira, oneri, mevcutGoster, kapandi) {
  const panel = document.createElement("div");
  panel.className = "paragraf-oneri-panel";
  if (mevcutGoster) panel.appendChild(metinBlogu("Şu an", oneri.mevcut, "mevcut"));
  panel.appendChild(metinBlogu(oneri.model ? `Öneri · ${modelAdlari(oneri.model)}` : "Öneri", oneri.aday, "aday"));
  const satir = document.createElement("div");
  satir.className = "paragraf-oneri-eylem";
  const kabul = document.createElement("button");
  kabul.type = "button";
  kabul.className = "pill paragraf-oneri-kabul";
  kabul.textContent = "Kabul et";
  const atla = document.createElement("button");
  atla.type = "button";
  atla.className = "pill";
  atla.textContent = "Atla";
  satir.append(kabul, atla);
  panel.appendChild(satir);
  atla.addEventListener("click", (e) => {
    e.stopPropagation();
    panel.remove();
    kapandi();
  });
  kabul.addEventListener("click", async (e) => {
    e.stopPropagation();
    kabul.disabled = atla.disabled = true;
    kabul.textContent = "Kaydediliyor…";
    const r = await postJson("/api/chapter/paragraf/kaydet", kaydetGovdesi(url, sira, oneri));
    if (!r.ok) {
      kabul.disabled = atla.disabled = false;
      kabul.textContent = "Kabul et";
      bildir(hataMetni(r.durum, r.veri?.detail));
      return;
    }
    bildir("Paragraf güncellendi (eski hâli arşivde).");
    await bolumuTazele(url);
  });
  return panel;
}
