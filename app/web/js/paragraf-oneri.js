// Okuyucuda tek paragraf önerisi: üret → göster → "Kabul et" ya da "Atla" (Ö2/Ö4).
// Öneri kaydedilmez; kabul edilirse sunucu okurun gördüğü metinle karşılaştırıp yazar.
import { bildir } from "./bildirim.js";
import { canliDurumIzle, iptalDugmesi } from "./canli-durum.js";
import { diyalogAc, diyalogKapat } from "./diyalog.js";
import { el } from "./temel.js";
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
  const yanlis = document.createElement("button");
  yanlis.type = "button";
  yanlis.className = "pill paragraf-oneri-yanlis";
  yanlis.textContent = "Öneri yanlış";
  yanlis.setAttribute("aria-expanded", "false");
  satir.append(kabul, atla, yanlis);
  panel.appendChild(satir);
  const form = yanlisOneriFormu(url, sira, oneri, () => { panel.remove(); kapandi(); }, yanlis);
  panel.appendChild(form);
  yanlis.addEventListener("click", (e) => {
    e.stopPropagation();
    const ac = form.hidden;
    form.hidden = !ac;
    yanlis.setAttribute("aria-expanded", String(ac));
    if (ac) form.querySelector("textarea").focus();
  });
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
    // Okur düzeltmeyi bir kurala çevirebilir: aynı hata öteki bölümlerde baştan önlenir.
    bildir("Paragraf güncellendi (eski hâli arşivde).", {
      eylem: { etiket: "Kural yap", fn: () => kuralAkisi(url, sira, oneri.mevcut, oneri.aday) },
    });
    await bolumuTazele(url);
  });
  return panel;
}

/* "Öneri yanlış": neden isteğe bağlı. Reddedilen öneri aynı paragrafın yeni onarımında
   modele gösterilir; yazılan neden kitabın denetim ve onarımlarına ders olarak girer. */
function yanlisOneriFormu(url, sira, oneri, bitti, acanDugme) {
  const form = document.createElement("form");
  form.className = "paragraf-oneri-yanlis-form";
  form.hidden = true;
  const etiket = document.createElement("label");
  etiket.className = "paragraf-oneri-etiket";
  etiket.textContent = "Neden yanlış? (isteğe bağlı)";
  const alan = document.createElement("textarea");
  alan.rows = 2;
  alan.maxLength = 300;
  alan.placeholder = "ör. “swallowed a laugh” gülümseme değil, gülmesini bastırmak";
  const kimlik = `yanlis-neden-${sira}-${Math.random().toString(36).slice(2, 7)}`;
  alan.id = kimlik;
  etiket.htmlFor = kimlik;
  const eylem = document.createElement("div");
  eylem.className = "paragraf-oneri-eylem";
  const gonder = document.createElement("button");
  gonder.type = "submit";
  gonder.className = "pill paragraf-oneri-kabul";
  gonder.textContent = "Yanlış olarak kaydet";
  const vazgec = document.createElement("button");
  vazgec.type = "button";
  vazgec.className = "pill";
  vazgec.textContent = "Vazgeç";
  eylem.append(gonder, vazgec);
  form.append(etiket, alan, eylem);
  form.addEventListener("click", (e) => e.stopPropagation());
  vazgec.addEventListener("click", () => {
    form.hidden = true;
    acanDugme.setAttribute("aria-expanded", "false");
    acanDugme.focus();
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    gonder.disabled = vazgec.disabled = true;
    gonder.textContent = "Kaydediliyor…";
    const r = await postJson("/api/chapter/paragraf/yanlis",
      { url, sira, aday: oneri.aday, neden: alan.value.trim() });
    if (!r.ok) {
      gonder.disabled = vazgec.disabled = false;
      gonder.textContent = "Yanlış olarak kaydet";
      bildir(hataMetni(r.durum, r.veri?.detail));
      return;
    }
    bildir(alan.value.trim()
      ? "Kaydedildi: bu öneri tekrarlanmaz, nedenin sonraki denetimlere ders olur."
      : "Kaydedildi: bu öneri bu paragrafa bir daha önerilmez.");
    bitti();
  });
  return form;
}

/* Künyedeki şüphe satırı için "Yanlış alarm": şüphe düşer, aynı bulgu bu kitapta
   bir daha çıkmaz. Yazım tek işlemdir; düğme sonuca kadar kilitli kalır. */
export function yanlisAlarmDugmesi(url, bulgu) {
  const dugme = document.createElement("button");
  dugme.type = "button";
  dugme.className = "pill paragraf-oneri-dugme paragraf-oneri-alarm";
  dugme.textContent = "Yanlış alarm";
  dugme.addEventListener("click", async (e) => {
    e.stopPropagation();
    dugme.disabled = true;
    dugme.textContent = "Kaydediliyor…";
    const r = await postJson("/api/chapter/kalite/yanlis-alarm",
      { url, paragraf: bulgu.paragraf, aciklama: bulgu.aciklama });
    if (!r.ok) {
      dugme.disabled = false;
      dugme.textContent = "Yanlış alarm";
      bildir(hataMetni(r.durum, r.veri?.detail));
      return;
    }
    bildir("Yanlış alarm kaydedildi; bu bulgu bu kitapta bir daha çıkmaz.");
    await bolumuTazele(url);
  });
  return dugme;
}

/* "Kural yap": model kabul edilen düzeltmeden bir kalıp kuralı önerir, sunucu bu örnekte
   sınar; okur görüp onaylamadan kaydedilmez. Pencere kapanırsa bekleyen istek bırakılır. */
let kuralIstegi = null;

export async function kuralAkisi(url, sira, eski, yeni) {
  const durum = el("kuralDurum");
  const kart = el("kuralKart");
  const kaydet = el("kuralKaydet");
  if (!durum || !kart || !kaydet) return;
  kuralIstegi?.abort();
  const ac = new AbortController();
  kuralIstegi = ac;
  kart.hidden = true;
  kaydet.hidden = true;
  kaydet.disabled = false;
  kaydet.textContent = "Kuralı kaydet";
  durum.textContent = "Model düzeltmeden bir kural çıkarıyor…";
  diyalogAc("kuralModal");
  const r = await postJson("/api/kalip/oneri", { url, sira, eski, yeni }, ac.signal);
  if (ac.signal.aborted) return;
  if (!r.ok) {
    durum.textContent = r.iptal ? "Vazgeçildi." : hataMetni(r.durum, r.veri?.detail?.message || r.veri?.detail);
    return;
  }
  const kural = r.veri?.kural;
  if (!kural) {
    durum.textContent = `Kural çıkmadı: ${r.veri?.neden || "bu düzeltme genelleşmiyor"}. `
      + "Bu tek seferlik bir düzeltme olabilir.";
    return;
  }
  durum.textContent = "Kural bu düzeltmede sınandı: eski çeviriyi yakalıyor, yenisine uyuyor.";
  el("kuralAciklama").textContent = kural.aciklama;
  el("kuralDesen").textContent = kural.desen;
  const liste = (x) => (x && x.length ? x.join(" · ") : "—");
  el("kuralGerekli").textContent = liste(kural.gerekli);
  el("kuralYasak").textContent = liste(kural.yasak);
  kart.hidden = false;
  kaydet.hidden = false;
  kaydet.onclick = async () => {
    kaydet.disabled = true;
    kaydet.textContent = "Kaydediliyor…";
    const k = await postJson("/api/kalip/kaydet", { url, sira, eski, yeni, kural });
    if (!k.ok) {
      kaydet.disabled = false;
      kaydet.textContent = "Kuralı kaydet";
      durum.textContent = hataMetni(k.durum, k.veri?.detail);
      return;
    }
    diyalogKapat("kuralModal");
    bildir("Kural kaydedildi; bu kitabın sonraki çevirilerinde uygulanır.");
  };
}

export function kuralPenceresiniKur() {
  el("kuralVazgec")?.addEventListener("click", () => diyalogKapat("kuralModal"));
  el("kuralModal")?.addEventListener("close", () => kuralIstegi?.abort());
}
