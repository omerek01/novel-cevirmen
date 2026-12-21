/* Sözlük İNCELEME listesi: otomatik eklenen ve çakışan/belirsiz kayıtlar, nedenleriyle.

   Belge kararı: okumayı durduran zorunlu onay YOK. Liste sözlük ekranında katlanır
   bir kutudur; çakışanlar öne çıkar. Kararlar (onay, ret) sunucuda saklanır ve
   reddedilen aday bir daha otomatik eklenmez. Nedenleri üreten ikinci bir denetim
   motoru yazılmadı — sunucudaki bakım fonksiyonları açıklanabilir uyarıya dönüşüyor.

   Kararlar ÇEVRİMİÇİ yapılır (kuyruğa girmez): ret bir silme + kalıcı bir kural,
   çevrimdışı birikip ertesi gün sessizce uygulanması kullanıcıyı şaşırtırdı. */

import { bildir } from "./bildirim.js";
import { durum, views } from "./durum.js";
import {
  fetchGlossary,
  fetchWithTimeout,
  glossRows,
  glossSpoiler,
  kuyruk,
  kuyrukDinle,
  flushGlossQueue,
  renderGlossary,
  sunucudaSilindi,
} from "./sozluk.js";
import { anahtarla } from "./sozluk-kuyruk.js";
import { terimPaneliAc } from "./terim-paneli.js";
import { el } from "./temel.js";

// Süzgeç için: incelenecek kayıtların anahtarları (yazım varyantından bağımsız).
export let incelenecekler = new Set();

/* Modelin kararlarınla uyumu: düşükse model onayı kendiliğinden kural olmaz (sunucu eşiği). */
export function uyumMetni(v) {
  const u = v && v.uyum;
  if (!u || !u.n) return "";
  const yuzde = Math.round(u.uyum * 100);
  const oto = u.n < v.uyum_en_az || u.uyum >= v.uyum_esigi;
  return `model uyumu %${yuzde} (${u.n} karar)` + (oto ? "" : " — model onayı senin onayını bekler");
}

const NEDEN_ETIKETI = {
  karsilik_cakismasi: "ÇAKIŞMA",
  yakin_yazim: "YAKIN YAZIM",
  kardes_tutarsizligi: "STİL",
  yeni_otomatik: "YENİ",
  // Yazma kapısı ve doğrulama (sunucu `sozluk_kapi` / `sozluk_dogrulama`).
  bicim: "BİÇİM",
  sayi_uyumsuzlugu: "TEKİL/ÇOĞUL",
  yasak_karsilik: "YASAK",
  politika: "POLİTİKA",
  kalip_tutarsizligi: "KALIP",
  ad_celiskisi: "ÇELİŞEN AD",
  ihlal_suphesi: "MODELLER UYMUYOR",
  karsilik_suphesi: "FARKLI KARŞILIK",
  dogrulama: "DOĞRULAMA",
  model_uygun: "MODEL UYGUN",
  sozcuk_karismasi: "SINIF SÖZCÜĞÜ",
  ad_tutarliligi: "AD POLİTİKASI",
  cogul_bicim: "ÇOĞUL BİÇİM",
  parca_celiskisi: "PARÇA ÇELİŞKİSİ",
  genel_sozcuk: "SIRADAN SÖZCÜK",
  kucuk_harf: "KÜÇÜK HARF",
  parcali_ad: "PARÇALI AD",
  // Karakter defteri (sunucu `karakter_defteri.sozluk_nedenleri`).
  grafik_takma_ad: "TAKMA AD?",
  grafik_genel_sozcuk: "SIRADAN SÖZCÜK",
  grafik_kosul_onerisi: "İKİ KARŞILIK",
  grafik_celiski: "İLİŞKİ ÇELİŞKİSİ",
  // Anlam nöbeti (sunucu `anlam_nobeti.kartlar`).
  yeni_anlam: "YENİ ANLAM",
  iki_anlam: "İKİ ANLAM",
};
const NOBET = new Set(["yeni_anlam", "iki_anlam"]);

/* ANLAM NÖBETİ kartı: kayıtlı satır + önerilen satırlar ("ne zaman → karşılık"), okur düzeltir ve
   Ekle/Uygula der ya da Gerek yok. Kaydı silmez; Reddet bu kartta YOK (kayıt çoğunlukla onaylı). */
function nobetBlogu(slug, x, n, kart) {
  const blok = document.createElement("div");
  blok.className = "inceleme-anlamlar";
  const satirlar = n.satirlar || [];
  const alanlar = [];
  satirlar.forEach((s, i) => {
    const r = document.createElement("div");
    r.className = "inceleme-anlam-satir";
    const ok = document.createElement("span");
    ok.className = "terim-ok";
    ok.setAttribute("aria-hidden", "true");
    ok.textContent = "→";
    if (i === 0 && !n.kosulsuz) {
      // Koşullu kayıtta kayıtlı satır düz metindir: koşula dokunulmaz.
      r.textContent = `${x.kosul || s.ne_zaman || "kayıtlı"} → ${s.karsilik}`;
      blok.appendChild(r);
      alanlar.push({ ne_zaman: () => s.ne_zaman || "", karsilik: () => s.karsilik });
      return;
    }
    const ne = document.createElement("input");
    ne.type = "text";
    ne.className = "inceleme-anlam-kosul";
    ne.value = s.ne_zaman || "";
    ne.setAttribute("aria-label", `${i + 1}. anlam: ne zaman`);
    r.append(ne, ok);
    let hedef;
    if (i === 0) {
      hedef = document.createElement("span");
      hedef.className = "inceleme-anlam-kayitli";
      hedef.textContent = s.karsilik;
      alanlar.push({ ne_zaman: () => ne.value, karsilik: () => s.karsilik });
    } else {
      hedef = document.createElement("input");
      hedef.type = "text";
      hedef.className = "inceleme-anlam-hedef";
      hedef.value = s.karsilik || "";
      hedef.setAttribute("aria-label", `${i + 1}. anlam: karşılık`);
      alanlar.push({ ne_zaman: () => ne.value, karsilik: () => hedef.value });
    }
    r.appendChild(hedef);
    blok.appendChild(r);
    if (s.ornek && s.ornek.metin) blok.appendChild(ornekBlogu(s.ornek, x.source));
  });
  if (n.gundelik && n.gundelik.length) {
    const g = document.createElement("p");
    g.className = "inceleme-aciklama";
    g.textContent = "Gündelik anlamda da geçiyor; orada bağlama göre çevrilir.";
    blok.appendChild(g);
  }
  const hata = document.createElement("p");
  hata.className = "inceleme-aciklama inceleme-hata";
  hata.hidden = true;
  const eylem = document.createElement("div");
  eylem.className = "inceleme-eylem";
  const gonder = async (kararAdi) => {
    const govde = { id: n.nobet_id, karar: kararAdi };
    if (kararAdi === "ekle") govde.satirlar = alanlar.map((a) => ({ ne_zaman: a.ne_zaman(), karsilik: a.karsilik() }));
    eylem.querySelectorAll("button").forEach((b) => (b.disabled = true));
    hata.hidden = true;
    try {
      const res = await fetchWithTimeout(`/api/book/${encodeURIComponent(slug)}/glossary/anlam-karari`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(govde),
      });
      const veri = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error((veri && veri.detail) || "sunucu " + res.status);
    } catch (err) {
      eylem.querySelectorAll("button").forEach((b) => (b.disabled = false));
      hata.textContent = `Kaydedilemedi (${err.message}).`;
      hata.hidden = false;
      return;
    }
    kart.remove();
    incelenecekler.delete(anahtarla(x.source));
    sayaciAzalt();
    bildir(kararAdi === "ekle" ? `${x.source}: anlam eklendi. Yeni çevrilen bölümlerde geçerli.`
      : `${x.source}: bu öneri bir daha gösterilmez.`);
    await tazele(slug);
  };
  eylem.append(
    dugme(n.tur === "iki_anlam" ? "Uygula" : "Ekle", () => gonder("ekle"), "next-btn"),
    dugme("Gerek yok", () => gonder("gerek_yok"), "pill")
  );
  blok.append(eylem, hata);
  return blok;
}

// Takma ad önerisine karar: "Aynı kişi" bağı onaylar (bağlar asıl kişiye taşınır), "Ayrı"
// reddeder (bir daha önerilmez). Sözlük kaydının kendisine dokunmaz.
async function takmaAdKarari(slug, n, karar, kart) {
  kart.classList.add("inceleme-isleniyor");
  kart.querySelectorAll("button").forEach((b) => (b.disabled = true));
  try {
    const res = await fetchWithTimeout(`/api/book/${encodeURIComponent(slug)}/defter/takma-ad`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ asil_kimlik: n.asil_kimlik, takma_kimlik: n.takma_kimlik, karar }),
    });
    if (!res.ok) throw new Error("sunucu " + res.status);
    bildir(karar === "ayni" ? "Takma ad onaylandı." : "Ayrı kişi olarak kaydedildi.");
  } catch (err) {
    bildir("Karar kaydedilemedi (" + err.message + ").");
  }
  await incelemeyiYukle(slug);
}

// İncelenen kaydı çakıştığı kayda alternatif yazım olarak bağla. Sunucu ayrı kaydı
// siler ve yazımlarını ana kayda taşır (`glossary.yazim_ekle`).
async function yazimYap(slug, x, ana, kart) {
  kart.classList.add("inceleme-isleniyor");
  kart.querySelectorAll("button").forEach((b) => (b.disabled = true));
  try {
    const res = await fetchWithTimeout(`/api/book/${encodeURIComponent(slug)}/glossary/yazim`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: ana, yazim: x.source }),
    });
    const veri = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error((veri && veri.detail) || "sunucu " + res.status);
  } catch (err) {
    kart.classList.remove("inceleme-isleniyor");
    kart.querySelectorAll("button").forEach((b) => (b.disabled = false));
    bildir(`Yazım eklenemedi (${err.message}).`);
    return;
  }
  kart.remove();
  incelenecekler.delete(anahtarla(x.source));
  sayaciAzalt();
  bildir(`${x.source}, “${ana}” kaydına yazım olarak eklendi.`);
  await sunucudaSilindi(slug, x.source);
  await tazele(slug);
}

// Kaynak paragraf alıntısı: terim <mark> ile vurgulanır. innerHTML KULLANILMAZ (paragraf model
// ve kaynak metninden gelir); parçalar metin düğümü olarak eklenir.
function ornekBlogu(o, terim) {
  const fig = document.createElement("figure");
  fig.className = "inceleme-ornek";
  const q = document.createElement("blockquote");
  q.lang = o.dil || "en";
  const metin = o.metin || "";
  const kucuk = metin.toLocaleLowerCase("tr");
  const t = (o.vurgu || terim || "").toLocaleLowerCase("tr");
  let i = 0;
  while (t) {
    const j = kucuk.indexOf(t, i);
    if (j < 0) break;
    q.append(metin.slice(i, j));
    const m = document.createElement("mark");
    m.textContent = metin.slice(j, j + t.length);
    q.append(m);
    i = j + t.length;
  }
  q.append(metin.slice(i));
  fig.appendChild(q);
  if (o.bolum) {
    const cap = document.createElement("figcaption");
    cap.textContent = "Bölüm " + o.bolum;
    fig.appendChild(cap);
  }
  return fig;
}

function dugme(metin, fn, sinif = "pill") {
  const b = document.createElement("button");
  b.type = "button";
  b.className = sinif;
  b.textContent = metin;
  b.addEventListener("click", fn);
  return b;
}

// Liste sunucuda HESAPLANIR; ilk hesap sunucuda on saniyeleri bulabiliyor (sonra
// önbellekten gelir). 8 sn'lik sınır listeyi telefonda hiç açtırmıyordu ve her
// karardan sonraki tazeleme de düşüp eski listeyi bırakıyordu.
const INCELEME_ZAMAN_ASIMI = 60000;
// Sunucu beklemeden saklı (eski) sonucu döndürüp ağır kısmı arka planda tazeleyebilir
// (`guncelleniyor`); o sürece liste yeniden istenir: 1, 2, 4 sn, sonra 5 sn arayla
// (küçük kitapta tazeleme anında biter; e2-micro'da büyük kitapta 9-60 sn sürüyor).
// Üst sınır, arka plan işi hata verirse sonsuz yoklamayı keser.
// 2026-11-24: 5 sn x 60 deneme açık kalan ekranda sunucuyu (e2-micro) sürekli meşgul ediyordu.
// Üstel artış 30 sn'de durur, en çok 10 deneme; sekme gizliyken sorulmaz.
const GUNCELLEME_ARALIK = 30000;
const GUNCELLEME_UST_SINIR = 10;
let guncellemeZamanlayici = null;
let guncellemeDenemesi = 0;

// İNCELEME MODU (2026-12-07, kullanıcı isteği): liste açıkken arka planda gelen değişiklik
// listeyi kendiliğinden yeniden ÇİZMEZ ("Liste değişti — Yenile" çıkar) ve sunucu otomatik
// sözlük doğrulamasını bekletir. Sunucu modu son yoklamadan 75 sn sonra kendisi bitirir;
// açıkken 30 sn'de bir yoklanır, kapanınca bir kez "kapandı" denir. Kullanıcının kendi
// kararları (Doğru/Reddet/Düzenle, elle doğrulama) listeyi her zamanki gibi tazeler.
const INCELEME_YOKLAMA = 30000;
let incelemeBildirilen = null; // sunucuya "açık" bildirilen kitap
let incelemeKurulu = false;
let bekleyenVeri = null; // inceleme modunda gelen, henüz çizilmemiş liste
let cizilenImza = "";

function imza({ liste, red }) {
  return JSON.stringify([liste.map((x) => [x.source, x.target, x.durum, x.nedenler.map((n) => n.tur)]),
    red.map((r) => r.source)]);
}

function incelemeModu() {
  const kutu = el("glossReviewBox");
  return Boolean(durum.currentBookSlug && kutu && !kutu.hidden && kutu.open
    && !views.glossary.hidden && !document.hidden);
}

function incelemeGonder(slug, acik) {
  fetch(`/api/book/${encodeURIComponent(slug)}/glossary/inceleme`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ acik }),
    keepalive: true,
  }).catch(() => {}); // en iyi çaba: yoklama gelmezse sunucu modu kendisi bitirir
}

function incelemeyiBildir() {
  const slug = incelemeModu() ? durum.currentBookSlug : null;
  if (incelemeBildirilen && incelemeBildirilen !== slug) incelemeGonder(incelemeBildirilen, false);
  if (slug) incelemeGonder(slug, true);
  incelemeBildirilen = slug;
  // Liste kapandı (ya da ekrandan çıkıldı): bekleyen değişiklik görünmeden uygulanır.
  if (!slug && bekleyenVeri) bekleyeniCiz();
}

function incelemeModunuKur() {
  if (incelemeKurulu) return;
  incelemeKurulu = true;
  el("glossReviewBox").addEventListener("toggle", incelemeyiBildir);
  document.addEventListener("visibilitychange", incelemeyiBildir);
  window.addEventListener("pagehide", () => {
    if (incelemeBildirilen) incelemeGonder(incelemeBildirilen, false);
    incelemeBildirilen = null;
  });
  setInterval(incelemeyiBildir, INCELEME_YOKLAMA);
}

function bekleyeniCiz() {
  if (!bekleyenVeri) return;
  const { slug, veri } = bekleyenVeri;
  bekleyenVeri = null;
  if (slug !== durum.currentBookSlug) return;
  incelenecekler = new Set(veri.liste.map((x) => anahtarla(x.source)));
  ciz(slug, veri);
}

function yenileCipi() {
  const govde = el("glossReviewList");
  if (!govde || govde.querySelector(".inceleme-yenile")) return;
  govde.prepend(dugme("Liste değişti — Yenile", bekleyeniCiz, "pill inceleme-yenile"));
}

// Panelden (Düzenle) kaydedilen ya da silinen kayıt incelenmiş sayılır: kartı hemen
// düşür, listeyi kısa bir gecikmeyle sunucudan tazele. Panel kuyruk üzerinden yazar ve
// listeyi hiç tazelemiyordu — kayıt kaydedildiği hâlde listede duruyordu.
let kuyrukBagli = false;
let tazelemeZamanlayici = null;

function kuyrugaBaglan() {
  if (kuyrukBagli) return;
  kuyrukBagli = true;
  kuyrukDinle((ad, veri) => {
    if (ad !== "gonderildi" || !veri || !veri.islem) return;
    const op = veri.islem;
    if (op.slug !== durum.currentBookSlug) return;
    const anahtar = anahtarla(op.source);
    if (!incelenecekler.has(anahtar)) return;
    const kutu = el("glossReviewList");
    for (const kart of kutu ? kutu.querySelectorAll(".inceleme-kart") : []) {
      if (anahtarla(kart.dataset.sozlukKaynak || "") === anahtar) {
        kart.remove();
        sayaciAzalt();
      }
    }
    incelenecekler.delete(anahtar);
    clearTimeout(tazelemeZamanlayici);
    tazelemeZamanlayici = setTimeout(() => incelemeyiYukle(op.slug), 800);
  });
}

function sayaciAzalt() {
  const sayi = el("glossReviewSayi");
  const m = /\((\d+)\)/.exec(sayi.textContent);
  if (m) sayi.textContent = `İNCELENECEKLER (${Math.max(0, Number(m[1]) - 1)})`;
}

// `kendiliginden`: bu yükleme arka plandan (inceleme modunda dondurulur); `sonraki`: sunucu
// "güncelleniyor" derse ardından gelen yoklamalar öyle mi sayılsın (varsayılan aynısı). Kullanıcının
// kendi kararı ve onun ardından gelen yoklamalar her zaman çizilir.
export async function incelemeyiYukle(slug, { kendiliginden = false, sonraki = kendiliginden } = {}) {
  const kutu = el("glossReviewBox");
  if (!kutu) return;
  clearTimeout(guncellemeZamanlayici);
  kuyrugaBaglan();
  incelemeModunuKur();
  const dondur = kendiliginden && incelemeModu();
  const sayi = el("glossReviewSayi");
  if (kutu.hidden || !sayi.textContent.includes("(")) {
    kutu.hidden = false;
    sayi.textContent = "İNCELENECEKLER (hesaplanıyor…)";
  }
  let veri;
  try {
    const res = await fetchWithTimeout(
      `/api/book/${encodeURIComponent(slug)}/glossary/review${glossSpoiler ? "?spoiler=1" : ""}`,
      {}, INCELEME_ZAMAN_ASIMI
    );
    if (!res.ok) throw new Error("sunucu " + res.status);
    veri = await res.json();
  } catch (err) {
    if (slug !== durum.currentBookSlug || dondur) return; // okunan liste hata yazısıyla silinmesin
    if (!navigator.onLine) {
      // Çevrimdışı: kutu gizlenir (inceleme sunucu hesabıdır), liste çalışmaya devam eder.
      incelenecekler = new Set();
      kutu.hidden = true;
      return;
    }
    // Sessizce gizlemek "kararım kaydedilmedi" gibi görünüyordu: hata görünür, yeniden denenir.
    kutu.hidden = false;
    sayi.textContent = "İNCELENECEKLER (yüklenemedi)";
    const govde = el("glossReviewList");
    const p = document.createElement("p");
    p.className = "gloss-hint";
    p.textContent = `Liste yüklenemedi (${err.name === "AbortError" ? "zaman aşımı" : err.message}). `;
    p.appendChild(dugme("Tekrar dene", () => incelemeyiYukle(slug)));
    govde.replaceChildren(p);
    return;
  }
  if (slug !== durum.currentBookSlug) return;
  if (dondur && incelemeModu()) {
    if (!veri.guncelleniyor) sayi.textContent = sayi.textContent.replace(" · güncelleniyor…", "");
    if (imza(veri) !== cizilenImza) {
      bekleyenVeri = { slug, veri };
      yenileCipi();
    }
  } else {
    bekleyenVeri = null;
    incelenecekler = new Set(veri.liste.map((x) => anahtarla(x.source)));
    ciz(slug, veri);
  }
  incelemeyiBildir();
  guncellemeyiIzle(slug, veri.guncelleniyor === true, sonraki);
}

function guncellemeyiIzle(slug, guncelleniyor, kendiliginden) {
  if (!guncelleniyor || guncellemeDenemesi >= GUNCELLEME_UST_SINIR) {
    guncellemeDenemesi = 0;
    return;
  }
  guncellemeDenemesi += 1;
  el("glossReviewSayi").textContent += " · güncelleniyor…";
  const bekleme = Math.min(GUNCELLEME_ARALIK, 1000 * 2 ** (guncellemeDenemesi - 1));
  guncellemeZamanlayici = setTimeout(() => {
    if (slug === durum.currentBookSlug && !views.glossary.hidden && !document.hidden) {
      incelemeyiYukle(slug, { kendiliginden });
    }
    else guncellemeDenemesi = 0;
  }, bekleme);
}

function ciz(slug, { liste, red }) {
  cizilenImza = imza({ liste, red });
  const kutu = el("glossReviewBox");
  kutu.hidden = liste.length === 0 && red.length === 0;
  el("glossReviewSayi").textContent = `İNCELENECEKLER (${liste.length})`;
  const govde = el("glossReviewList");
  govde.replaceChildren();
  govde.appendChild(dogrulamaSatiri(slug));
  if (!liste.length) {
    const p = document.createElement("p");
    p.className = "gloss-hint";
    p.textContent = "İncelenecek kayıt yok.";
    govde.appendChild(p);
  }
  for (const x of liste) govde.appendChild(satir(slug, x));
  if (red.length) {
    const baslik = document.createElement("p");
    baslik.className = "terim-etiket";
    baslik.textContent = `REDDEDİLENLER (${red.length}) — bir daha otomatik eklenmez`;
    govde.appendChild(baslik);
    for (const r of red) {
      const d = document.createElement("div");
      d.className = "inceleme-red";
      const m = document.createElement("span");
      m.lang = "en";
      m.textContent = `${r.source}${r.target ? " → " + r.target : ""}`;
      d.append(m, dugme("Reddi kaldır", () => reddiKaldir(slug, r.source)));
      govde.appendChild(d);
    }
  }
}

function satir(slug, x) {
  const kart = document.createElement("div");
  kart.className = "inceleme-kart";
  kart.dataset.sozlukSlug = slug;
  kart.dataset.sozlukKaynak = x.source;
  const ust = document.createElement("p");
  ust.className = "inceleme-ust";
  const ad = document.createElement("span");
  ad.className = "gloss-source";
  ad.lang = "en";
  ad.textContent = x.source;
  ust.append(ad, document.createTextNode(" → " + x.target));
  // TUTULDU: kapıya takılan aday prompt'a GİRMİYOR. Okuyucu bunu bilmeli —
  // "Doğru" demek terimi çeviride kural yapar.
  if (x.durum === "tutuldu") {
    const t = document.createElement("span");
    t.className = "gloss-cip inceleme-tutuldu";
    t.textContent = "TUTULDU";
    t.title = "Kapıya takıldı: çeviride kullanılmıyor. Onaylarsan kural olur.";
    ust.appendChild(t);
  }
  for (const n of x.nedenler) {
    const c = document.createElement("span");
    c.className = "gloss-cip inceleme-neden inceleme-" + n.tur;
    c.textContent = NEDEN_ETIKETI[n.tur] || n.tur;
    ust.appendChild(c);
  }
  kart.appendChild(ust);
  for (const n of x.nedenler) {
    if (n.tur === "yeni_otomatik") continue;
    const p = document.createElement("p");
    p.className = "inceleme-aciklama";
    p.textContent = n.aciklama;
    kart.appendChild(p);
    if (NOBET.has(n.tur) && n.nobet_id) {
      kart.appendChild(nobetBlogu(slug, x, n, kart));
      continue;
    }
    if (n.tur === "grafik_takma_ad" && n.asil_kimlik && n.takma_kimlik) {
      const e = document.createElement("div");
      e.className = "inceleme-eylem";
      e.append(
        dugme("Aynı kişi", () => takmaAdKarari(slug, n, "ayni", kart), "pill"),
        dugme("Ayrı", () => takmaAdKarari(slug, n, "ayri", kart), "pill")
      );
      kart.appendChild(e);
    }
    // KISAYOL: aynı karşılık / yakın yazım uyarısı çakışan kaydı `ilgili`de taşır. Okur
    // "bu ne ile aynı" diye sözlükte aramasın: düğme kaydı adıyla söyler ve bağlar.
    if ((n.tur === "karsilik_cakismasi" || n.tur === "yakin_yazim") && n.ilgili?.length) {
      const e = document.createElement("div");
      e.className = "inceleme-eylem";
      for (const ana of n.ilgili) {
        e.append(dugme(`“${ana}” yazımı yap`, () => yazimYap(slug, x, ana, kart), "pill"));
      }
      kart.appendChild(e);
    }
  }
  if (x.tanim) {
    const t = document.createElement("p");
    t.className = "inceleme-aciklama inceleme-tanim";
    t.textContent = "Tanım: " + x.tanim;
    kart.appendChild(t);
  }
  // Terimin geçtiği kaynak paragraf kartın İÇİNDE (kullanıcı bildirimi, 2026-11-24): nasıl
  // kullanıldığını görmek için "cümleye git" gerekmesin. Sunucu `ornekler`i verir.
  const ornekler = x.ornekler && x.ornekler.length
    ? x.ornekler
    : (x.kaynak_cumle ? [{ bolum: x.first_chapter, metin: x.kaynak_cumle }] : []);
  for (const o of ornekler) kart.appendChild(ornekBlogu(o, x.source));
  const eylem = document.createElement("div");
  eylem.className = "inceleme-eylem";
  // Yalnız nöbet nedeni taşıyan kartta Doğru/Reddet YOK: Reddet kaydı siler, kayıt ise çoğunlukla
  // onaylı ya da elle yazılmış; karar nöbet bloğundaki Ekle/Gerek yok'tur.
  if (!x.nedenler.every((n) => NOBET.has(n.tur))) {
    eylem.append(dugme("Doğru", () => karar(slug, x, "onayla", kart), "pill"));
    // Onaylı kayıt buraya yalnız ad çelişkisiyle düşer; Reddet onu sözlükten silerdi.
    if (x.inceleme !== "onaylandi") {
      eylem.append(dugme("Reddet", () => karar(slug, x, "reddet", kart), "pill terim-sil"));
    }
  }
  eylem.append(dugme("Düzenle", () => terimPaneliAc({ slug, source: x.source }), "pill"));
  // İki karşılık / sıradan sözcük şüphesinde model kitaptan anlamları önersin.
  if (x.nedenler.some((n) => n.tur === "grafik_kosul_onerisi" || n.tur === "grafik_genel_sozcuk")) {
    eylem.append(dugme("Kitaba bak", () => terimPaneliAc({ slug, source: x.source, kitabaBak: true }), "pill"));
  }
  kart.appendChild(eylem);
  return kart;
}

// MODEL DOĞRULAMASI: İNCELENECEK kayıtları doğrulama modeline sordurur (arka planda,
// sunucuda; model `dogrulama_modeli` ayarı, yoksa seçili çeviri zinciri). Eskiden sözlüğün TAMAMINI (1100+ kayıt) sorduruyordu; sunucu yalnız bağlam
// hazırlığında saatler harcıyor, ekran da ilerleme göstermediği için "takıldı" sanılıyordu.
// Şimdi ilerleme 4 sn'de bir okunur, iş durdurulabilir, bitince liste kendiliğinden tazelenir.
const DOGRULAMA_ARALIK = 4000;
let dogrulamaZamanlayici = null;

function dogrulamaUcu(slug) {
  return `/api/book/${encodeURIComponent(slug)}/glossary/verify`;
}

function dogrulamaSatiri(slug) {
  const d = document.createElement("div");
  d.className = "inceleme-eylem inceleme-dogrula";
  const durumMetni = document.createElement("span");
  durumMetni.className = "gloss-hint";
  const baslat = dugme("İncelenecekleri doğrula", async () => {
    try {
      const res = await fetchWithTimeout(dogrulamaUcu(slug), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kapsam: "bekleyen" }),
      });
      const veri = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error((veri && veri.detail) || "sunucu " + res.status);
      if (veri.basladi) bildir("Doğrulama başladı. İlerleme bu satırda görünür; bitince liste tazelenir.");
      else if (veri.calisiyor) bildir("Doğrulama zaten sürüyor.");
      else bildir("Doğrulama başlatılamadı (sunucuda kapalı ya da anahtar yok).");
      izle(slug, d, durumMetni, baslat, durdur, oto, true);
    } catch (err) {
      bildir("Doğrulama başlatılamadı (" + err.message + ").");
    }
  });
  baslat.title = "İnceleme listesindeki kayıtları doğrulama modeline, kitaptaki cümleleriyle sordurur. "
    + "Uygun bulunan otomatik kayıtlar kural olur; sorunlu olanlar burada kalır.";
  const durdur = dugme("Durdur", async () => {
    try {
      await fetchWithTimeout(dogrulamaUcu(slug), { method: "DELETE" });
      durumMetni.textContent = "durduruluyor…";
    } catch {
      bildir("Durdurulamadı (sunucuya ulaşılamadı).");
    }
  }, "pill terim-sil");
  durdur.hidden = true;
  // Kalıcı ayar (sunucuda, bütün kitaplar): kapalıyken yeni otomatik terim burada bekler.
  const otoEtiket = document.createElement("label");
  otoEtiket.className = "profil-secim inceleme-otomatik";
  const oto = document.createElement("input");
  oto.type = "checkbox";
  // Sunucudaki değer gelene kadar belirsiz ve kilitli: "işaretli" varsayılanı, sunucu yavaşken
  // durum isteği düşünce kapalı ayarı açık gösteriyordu (canlı vaka 2026-12-07).
  oto.indeterminate = oto.disabled = true;
  otoEtiket.append(oto, document.createTextNode("Yeni terimleri kendiliğinden doğrula"));
  oto.addEventListener("change", async () => {
    const istenen = oto.checked;
    try {
      const res = await fetchWithTimeout("/api/settings/sozluk-dogrulama", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ acik: istenen }),
      });
      if (!res.ok) throw new Error("sunucu " + res.status);
      oto.checked = (await res.json()).otomatik;
      bildir(oto.checked
        ? "Otomatik doğrulama açık: yeni terimler çeviri sırasında doğrulanır."
        : "Otomatik doğrulama kapalı: yeni terimler burada bekler, doğrulamayı sen başlatırsın.");
    } catch (err) {
      oto.checked = !istenen;
      bildir("Ayar kaydedilemedi (" + err.message + ").");
    }
  });
  d.append(baslat, durdur, durumMetni, otoEtiket);
  izle(slug, d, durumMetni, baslat, durdur, oto);
  return d;
}

function izle(slug, satir, durumMetni, baslat, durdur, oto, elle = false) {
  clearTimeout(dogrulamaZamanlayici);
  let sonCalisiyor = null;
  const tur = async () => {
    if (!satir.isConnected || slug !== durum.currentBookSlug) return;
    let v = null;
    try {
      const r = await fetchWithTimeout(dogrulamaUcu(slug), {}, 8000);
      v = r.ok ? await r.json() : null;
    } catch {
      v = null;
    }
    if (v) {
      if (typeof v.otomatik === "boolean") {
        oto.checked = v.otomatik;
        oto.indeterminate = oto.disabled = false;
      }
      // Sıradaki otomatik iş henüz başlamadı: düğme onu hemen (elle) başlatır.
      baslat.disabled = v.calisiyor && !v.bekliyor;
      durdur.hidden = !v.calisiyor;
      if (v.bekliyor) {
        durumMetni.textContent = "otomatik doğrulama sırada"
          + (v.inceleme ? " — liste açıkken bekler" : "…");
      } else if (v.calisiyor) {
        durumMetni.textContent = v.durduruluyor
          ? "durduruluyor…"
          : "doğrulama sürüyor" + (v.ilerleme ? " — " + v.ilerleme.mesaj : "…");
      } else if (v.son && v.son.hata) {
        durumMetni.textContent = "son doğrulama hata verdi: " + v.son.hata;
      } else if (v.son) {
        durumMetni.textContent = `son doğrulama${v.son.durduruldu ? " (durduruldu)" : ""}: `
          + `${v.son.islenen} kayıt, ${v.son.sorunlu} sorunlu`;
      } else {
        durumMetni.textContent = "";
      }
      const uyum = uyumMetni(v);
      if (uyum) durumMetni.textContent += (durumMetni.textContent ? " · " : "") + uyum;
      // Bitti: sonuçlar listeyi değiştirdi. Elle başlatılan iş listeyi tazeler; otomatik iş
      // inceleme modunda yalnız "Yenile" düğmesi çıkarır.
      if (sonCalisiyor === true && !v.calisiyor) {
        await incelemeyiYukle(slug, { kendiliginden: !elle });
        return;
      }
      sonCalisiyor = v.calisiyor;
      if (!v.calisiyor) return;
    }
    // Sırada bekleyen iş (liste açıkken saatlerce sürebilir) seyrek yoklanır.
    dogrulamaZamanlayici = setTimeout(tur, v && v.bekliyor ? GUNCELLEME_ARALIK : DOGRULAMA_ARALIK);
  };
  tur();
}

async function karar(slug, x, tur, kart) {
  const govde = { source: x.source, karar: tur };
  // Yalnız okurun GÖRDÜĞÜ çelişki kapanır.
  if (tur === "onayla") govde.celiski = x.nedenler?.find((n) => n.tur === "ad_celiskisi")?.anahtar;
  // Taban sürüm İNCELEME satırının kendi sürümüdür: sözlük ekranının satırı (glossRows)
  // tazelenmemiş olabiliyordu ve her denemede 409 dönüyordu.
  const surum = Number.isFinite(x.surum) ? x.surum : (glossRows[x.source] || {}).surum;
  if (tur === "reddet" && Number.isFinite(surum)) govde.taban_surum = surum;
  if (kart) {
    kart.classList.add("inceleme-isleniyor");
    kart.querySelectorAll("button").forEach((b) => (b.disabled = true));
  }
  let veri;
  try {
    const res = await fetchWithTimeout(`/api/book/${encodeURIComponent(slug)}/glossary/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(govde),
    });
    veri = await res.json().catch(() => ({}));
    if (res.status === 409) {
      // Listeyi yeniden hesaplatırken düğmeler kilitli kalmasın. Güncel kaydı
      // kartta göster; ikinci ret yeni sürüme karşı kullanıcının açık kararıdır.
      const guncel = veri.detail?.guncel;
      if (guncel && kart) {
        Object.assign(x, guncel);
        kart.querySelector(".inceleme-ust").textContent = `${x.source} → ${x.target}`;
        const not = document.createElement("p");
        not.className = "inceleme-aciklama";
        not.textContent = `Kayıt bu arada değişti. Güncel karşılık: ${x.target}` +
          (x.kosul ? `; koşul: ${x.kosul}` : "") + ". Silinmedi; güncel kaydı inceleyip tekrar Reddet'e basabilirsin.";
        kart.querySelector(".inceleme-cakisma")?.remove();
        not.classList.add("inceleme-cakisma");
        kart.appendChild(not);
      }
      if (kart) {
        kart.classList.remove("inceleme-isleniyor");
        kart.querySelectorAll("button").forEach((b) => (b.disabled = false));
      }
      bildir(`${x.source} bu arada değişti — silinmedi, güncel kayıt kartta gösteriliyor.`);
      return;
    } else if (!res.ok) {
      throw new Error((veri && veri.detail) || "sunucu " + res.status);
    }
  } catch (err) {
    if (kart) {
      kart.classList.remove("inceleme-isleniyor");
      kart.querySelectorAll("button").forEach((b) => (b.disabled = false));
    }
    bildir("Karar kaydedilemedi (" + err.message + "). İnceleme çevrimiçi yapılır.");
    return;
  }
  // Karar kaydedildi: kart HEMEN düşer (liste tazelenmesi sürse bile kabul edildiği görünür).
  if (kart && veri && veri.ok) {
    kart.remove();
    incelenecekler.delete(anahtarla(x.source));
    sayaciAzalt();
    if (tur === "onayla") bildir(`${x.source} doğru olarak işaretlendi.`);
  }
  if (tur === "reddet" && veri && veri.silinen) {
    const silinen = veri.silinen;
    await sunucudaSilindi(slug, silinen.source);
    bildir(`${x.source} reddedildi; bir daha otomatik eklenmeyecek.`, {
      eylem: {
        etiket: "GERİ AL",
        fn: async () => {
          await reddiKaldir(slug, silinen.source, false);
          kuyruk.ekle(slug, silinen.source, { tur: "geri", kayit: silinen });
          await flushGlossQueue();
          await tazele(slug);
          bildir(`${x.source} geri alındı.`);
        },
      },
    });
  }
  await tazele(slug);
}

async function reddiKaldir(slug, source, tazeleSonra = true) {
  try {
    await fetchWithTimeout(
      `/api/book/${encodeURIComponent(slug)}/glossary/red?source=${encodeURIComponent(source)}`,
      { method: "DELETE" }
    );
  } catch {
    bildir("Ret kaldırılamadı (sunucuya ulaşılamadı).");
    return;
  }
  if (tazeleSonra) await tazele(slug);
}

async function tazele(slug) {
  if (slug === durum.currentBookSlug && !views.glossary.hidden) {
    renderGlossary(await fetchGlossary(slug, { taze: true }));
  }
  await incelemeyiYukle(slug);
}
