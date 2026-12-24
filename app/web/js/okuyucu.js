/* Okuyucu: sonsuz okuma akışı, bölüm çizimi, künye, prefetch, iki-dilli satır,
   bölümde arama, köken odağı. */

import { kalanDakika, sonrakiHal } from "./alt-cubuk.js";
import { bildir } from "./bildirim.js";
import { diyalogAcikMi, diyalogKapat } from "./diyalog.js";
import { saveSettings, settings } from "./ayarlar.js";
import { OBEK_EN_BUYUK, OBEK_EN_KUCUK, obekBoyuSinirla, obekSuresiMs, parcalar, sabitObekler } from "./obek-yardimci.js";
import { sozcukDk } from "./okuma-hizi-yardimci.js";
import { warmOffline } from "./cevrimdisi.js";
import { durum, views } from "./durum.js";
import { navigate, showView } from "./gezinme.js";
import { oneriDugmesi } from "./paragraf-oneri.js";
import { damgaOzeti, damgaSatiri } from "./paragraf-oneri-yardimci.js";
import { canliDurumIzle, iptalDugmesi } from "./canli-durum.js";
import { modelAdlari, sureYaz } from "./kunye-yardimci.js";
import { openBook } from "./kitap.js";
import { kapat as otoKaydirKapat, otoKaydirAkiyor, otoKaydirBaslat, otoKaydirCiz, otoKaydirKur } from "./oto-kaydir.js";
import { tempoBolumuBitti, yoklamaKur } from "./yoklama.js";
import { hizAdimi, hizSinirla } from "./oto-kaydir-yardimci.js";
import { beklemeBaslat, bolumHarfi, kisiselHdk, okumaHiziAktif, okumaHiziEtkinlik, okumaHiziAtlama, okumaHiziKarisik, okumaHiziKaydir, okumaHiziKur } from "./okuma-hizi.js";
import { getScrollLocal, saveLastRead, saveScrollLocal } from "./konum.js";
import {
  fetchWithTimeout, glossRows, kuyruk, kuyrukDinle, saveTerm, sozlukBellekte, sozluguIsit, sunucudakiMetin,
  tazelemeyiPlanla, terimiSilGeriAlinabilir,
} from "./sozluk.js";
import { anahtarla } from "./sozluk-kuyruk.js";
import { ICONS, SVG, el, escapeHtml, localDay } from "./temel.js";

// --- Sonsuz okuma v2 (D-B9v2): tek-bölüm singleton yerine bölüm AKIŞI ---
// Her bölüm kendi <article data-url> öğesinde; aktif bölüm = reader-bar çizgisini
// geçen SON bölüm (en-çok-görünür değil → titreme önlenir). Konum {url, bölüm-içi
// oran}; aktif değişince history.replaceState (push YOK) → geri jesti okuyucudan çıkar.
export let stream = []; // [{url,no,title,paras,source,nextUrl,prevUrl,bookSlug,bookTitle,el,loaded,empty}]
export let activeUrl = null; // reader-bar alt çizgisini geçen son bölümün url'i
export let streamBusy = false; // append/prepend uçuşta — çift tetiği engelle
// Akış NESLİ: resetStream her çağrıda artırır. Bölüm isteği 30-60 sn sürebilir; bu sürede
// okur başka bölüm açarsa (ya da Sonraki'ye art arda basarsa) geç gelen ESKİ yanıt yeni
// akışa yazılıp konumu yanlış bölüme kaydediyordu. Bekleme sonrası nesil değiştiyse atılır.
let akisNesli = 0;
export let bottomObserver = null; // akış sonu gözlemcisi (sonrakini otomatik ekle)
export const loggedReads = new Set(); // bu oturumda reading-log'a yazılmış url'ler
export const prefetched = new Set(); // ısıtma (prefetch) tetiklenmiş next url'leri
export let sourceLoading = false; // eski bölüm kaynağı yüklenirken çift-istek engeli
export let mangaNextExhausted = false; // manga: site'de sonraki bölüm kalmadı → devam deneme (resetStream'de sıfırlanır)
export let isRestoring = false; // programatik scroll sırasında kaydı baskıla
export let scrollSaveTimer = null;
export let isNavigating = false;
export let failedAttempts = 0;
/* ---------- sonsuz okuma: aktif bölüm + konum ---------- */
export function activeEntry() {
  return stream.find((c) => c.url === activeUrl) || null;
}
export function entryFor(url) {
  return stream.find((c) => c.url === url) || null;
}
export function readerBar() {
  return document.querySelector("#readerView .reader-bar");
}
export function readerBarBottom() {
  const b = readerBar();
  return b ? b.getBoundingClientRect().bottom : 0;
}

// Konum = AKTİF bölüm içindeki oran (bölüm-yerel). reader-bar alt çizgisinin, aktif
// bölümün üstünden ne kadar aşağıda olduğu / bölüm yüksekliği. İlerleme çubuğu da bunu
// gösterir (her bölümde 0→1) — sonsuz akışta "bu bölümde ne kadar ilerledim".
export function currentRatio() {
  const e = activeEntry();
  if (!e || !e.el) return 0;
  const r = e.el.getBoundingClientRect();
  if (r.height <= 0) return 0;
  return Math.min(1, Math.max(0, (readerBarBottom() - r.top) / r.height));
}

// Aktif bölümü yeniden hesapla: reader-bar çizgisini GEÇEN son bölüm. En-çok-görünür
// yerine "çizgiyi geçen son" seçilir → iki bölüm ekranı paylaşırken titremez (D-B9v2).
export function updateActiveChapter() {
  if (views.reader.hidden || !stream.length) return;
  const line = readerBarBottom() + 1;
  let active = stream[0];
  for (const e of stream) {
    if (e.el && e.el.getBoundingClientRect().top <= line) active = e;
    else break;
  }
  if (active && active.url !== activeUrl) setActiveChapter(active);
}

// Aktif bölüm değişince: reader-bar başlığı, "eski" yardımcı global'ler, konum kaydı
// (replaceState — geçmişe YENİ kayıt eklemez) ve son-okuma/okuma-günlüğü güncellenir.
export function setActiveChapter(e) {
  if (activeUrl !== e.url) altOlay("kapat");
  activeUrl = e.url;
  durum.currentUrl = e.url;
  durum.currentBookSlug = e.bookSlug || durum.currentBookSlug;
  durum.currentChapterNo = e.no;
  durum.currentChapterTitle = e.title;
  el("readerBook").textContent = e.bookTitle || "";
  el("readerChapter").textContent = e.title || "Bölüm";
  const st = history.state;
  if (st && st.view === "reader") {
    history.replaceState({ view: "reader", url: e.url, ratio: currentRatio() }, "");
  }
  if (!incelemeGezintisi) {
    saveLastRead(durum.currentBookSlug, e.url);
    logReadOnce(e);
    okumaHiziAktif(e, currentRatio(), stream);
  }
}

// Okuma günlüğü: bölüm gerçekten aktif olunca, oturum başına bir kez (karar #8 —
// SW cache-first GET sunucuya ulaşmaz; istemci olayı şart; prefetch bu yola girmez).
// İNCELEME GEZİNTİSİ (2026-11-24, kullanıcı bildirimi): sözlükte "cümleye git" bölümü normal
// okuma gibi açıyordu; kaydırınca konum, son okunan bölüm ve okuma günlüğü o bölüme yazılıyor,
// kullanıcının kaldığı yer kayıyordu. Köken ile açılan bölüm bunların HİÇBİRİNİ yazmaz; normal
// bir bölüm açılınca (`loadChapter` kökensiz) mod kapanır.
// shortcut: incelenen bölümden sonsuz kaydırmayla sonraki bölüme geçilirse de mod sürer; kullanıcı
// oradan okumaya devam etmek isterse bölümü normal açması gerekir.
let incelemeGezintisi = false;
export function incelemeGezintisiMi() {
  return incelemeGezintisi;
}

export function logReadOnce(e) {
  if (incelemeGezintisi) return;
  if (!e || !e.loaded || !e.bookSlug || loggedReads.has(e.url)) return;
  loggedReads.add(e.url);
  const kayit = { day: localDay(), slug: e.bookSlug, url: e.url, ts: Date.now() / 1000 };
  okumayiGonder(kayit).then(bekleyenOkumalariGonder, () => okumalariSakla([...bekleyenOkumalar(), kayit]));
}

/* Çevrimdışı okunan bölümün kaydı cihazda bekler, bağlantı gelince okunduğu zamanla gider. Aynı kaydın iki kez
   gitmesi zararsız: sunucu gün + bölüm başına tek satır tutar. */
const LS_BEKLEYEN_OKUMA = "novellink:bekleyenOkuma";
function bekleyenOkumalar() {
  try {
    return JSON.parse(localStorage.getItem(LS_BEKLEYEN_OKUMA)) || [];
  } catch {
    return [];
  }
}
function okumalariSakla(kayitlar) {
  try {
    localStorage.setItem(LS_BEKLEYEN_OKUMA, JSON.stringify(kayitlar));
  } catch {} // depolama kapalı ya da dolu: kayıt düşer, okuma sürer
}
async function okumayiGonder(kayit) {
  const res = await fetch("/api/reading-log", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(kayit),
  });
  if (res.status >= 500) throw new Error(`HTTP ${res.status}`);
}
async function bekleyenOkumalariGonder() {
  for (const kayit of bekleyenOkumalar()) {
    try {
      await okumayiGonder(kayit);
    } catch {
      return;
    }
    okumalariSakla(bekleyenOkumalar().filter((k) => k.url !== kayit.url || k.day !== kayit.day));
  }
}

export function persistScroll() {
  // Yalnızca başarıyla render edilmiş aktif bölümün konumunu kaydet — aksi halde
  // yarım/hatalı bir bölüm "kaldığın yer" olarak yazılır, sonraki açılış onu yeniden
  // çekmeye çalışır (gereksiz "Yükleniyor").
  if (views.reader.hidden || incelemeGezintisi) return;
  const e = activeEntry();
  if (!e || !e.loaded) return;
  const ratio = currentRatio();
  saveScrollLocal(e.url, ratio);
  saveLastRead(durum.currentBookSlug, e.url);
  const st = history.state;
  if (st && st.view === "reader") history.replaceState({ view: "reader", url: e.url, ratio }, "");
  if (durum.currentBookSlug) {
    // Konum ÜÇLÜ gider: (url, ad, numara). Ad/numara sunucuda `current_url`i
    // ANLATIR; yalnız url gönderilince satır tutarsızlaşıyor ve kütüphane fişi
    // okunan bölümden bir geride kalıyordu (bkz. library.set_position).
    // Değerler `durum.currentChapterNo`/`durum.currentChapterTitle` GLOBAL'lerinden değil,
    // konumu yazılan ENTRY'nin kendisinden alınır: url ile ad tek kaynaktan
    // gelsin, global'lerin geride kalması bu satırı yeniden bozamasın.
    fetch(`/api/book/${encodeURIComponent(durum.currentBookSlug)}/position`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: e.url,
        ratio,
        title: e.title || null,
        chapter_no: e.no != null ? e.no : null,
      }),
    }).catch(() => {});
  }
}
export function updateProgress() {
  const bar = el("readProgress");
  if (!bar) return;
  const ratio = currentRatio();
  bar.firstElementChild.style.transform = `scaleX(${ratio})`;
  bar.setAttribute("aria-valuenow", Math.round(ratio * 100));
  altCubukGuncelle(ratio);
}

/* ALT ÇUBUK (Okuma Salonu, 2026-10-13): kapalı hap ↔ açık çubuk. Durum geçişleri
   saf `alt-cubuk.js`'te; burada yalnız DOM'a yazılır. */
export let altHal = "kapali";
const HALKA = 2 * Math.PI * 11;

export function altCubukCiz() {
  const nav = el("okuyucuAlt");
  if (!nav) return;
  nav.dataset.hal = altHal;
  el("altHap").setAttribute("aria-expanded", String(altHal === "acik"));
}

export function altOlay(olay) {
  const yeni = sonrakiHal(altHal, olay);
  if (yeni === altHal) return;
  altHal = yeni;
  altCubukCiz();
}

export function altCubukGuncelle(ratio) {
  const e = activeEntry();
  // Kişisel hızla (tempo akarken onun hızıyla); ikisi yoksa eski 230 sözcük/dk.
  const hiz = otoKaydirAkiyor() ? settings.kaydirmaHizi : kisiselHdk();
  const kalan = el("altKalan");
  if (kalan) kalan.textContent = `${kalanDakika(ratio, bolumHarfi(e), hiz)} dk`;
  const dolu = document.querySelector("#okuyucuAlt .dolu");
  if (dolu) dolu.setAttribute("stroke-dasharray", `${(HALKA * ratio).toFixed(1)} ${HALKA.toFixed(1)}`);
}
/* OKUYUCU HUD'u (Stitch "Floating HUD: auto-hides on reader scroll").
   Sonsuz okuma akışında ekranın üstü de metindir; sabit duran çubuk hem alan
   yer hem uzun okumada dikkat çeker. Aşağı kaydırırken çekilir, yukarı
   kaydırırken geri gelir.

   Kendi `scroll` dinleyicisini AÇMAZ: okuyucunun zaten tek bir kaydırma girişi
   var (`onReaderScroll`) ve ikinci bir dinleyici aynı olayda iki ayrı yerde iş
   yapardı — bu projede aynı kuralın iki yere yazılması defalarca ayrışmayla
   sonuçlandı. */
export let hudSonY = 0;

export function hudGuncelle() {
  const bar = readerBar();
  if (!bar) return;
  // Ayar sheet'i ya da arama çubuğu açıkken HUD kaçmaz: kullanıcı o an onlarla
  // uğraşıyor ve dayanak aldığı çubuğun kayması yön kaybettirir.
  if (diyalogAcikMi("settingsPanel") || !el("findBar").hidden) {
    bar.classList.remove("hud-gizli");
    return;
  }
  const y = Math.max(0, window.scrollY);
  const fark = y - hudSonY;
  // Titreşim eşiği: parmak titremesi ve lastik-bant sıçraması HUD'u açıp
  // kapatmasın (eşiksiz sürümde çubuk okurken titriyordu).
  if (Math.abs(fark) < 10) return;
  // Sayfanın TEPESİNDE daima görünür: kullanıcı oraya geri dönmek için gelir,
  // orada gizli bir çubuk aramaz.
  if (fark > 0) altOlay("asagi-kaydir"); // okumaya dönüş: açık alt çubuk kapanır
  if (y < 80) bar.classList.remove("hud-gizli");
  else bar.classList.toggle("hud-gizli", fark > 0);
  hudSonY = y;
}

export function hudGoster() {
  const bar = readerBar();
  if (bar) bar.classList.remove("hud-gizli");
  hudSonY = Math.max(0, window.scrollY);
}

export function onReaderScroll() {
  updateActiveChapter();
  updateProgress();
  okumaHiziKaydir(activeEntry(), currentRatio());
  // Kılavuz durmuşken okur kendisi kaydırıp çizgiyi ekran dışında bıraktıysa çizgi
  // ekrandaki ilk öbeğe gelir: okunacak yer orası.
  if (settings.obekModu && !kilavuz && kilavuzSpan) {
    const r = kilavuzSpan.getBoundingClientRect();
    if (r.bottom < readerBarBottom() || r.top > window.innerHeight) {
      kilavuzSpan = ilkGorunenObek();
      cizgiYerlestir(kilavuzSpan);
    }
  }
  hudGuncelle();
  if (isRestoring) return;
  if (scrollSaveTimer) return;
  scrollSaveTimer = setTimeout(() => {
    scrollSaveTimer = null;
    persistScroll();
  }, 250);
}

// Belirli bir bölümün, bölüm-içi orana denk gelen mutlak konumuna kaydır.
export function scrollToChapterRatio(e, ratio) {
  isRestoring = true;
  requestAnimationFrame(() => {
    const rect = e.el.getBoundingClientRect();
    const absTop = rect.top + window.scrollY;
    const barH = readerBar() ? readerBar().getBoundingClientRect().height : 0;
    const target = absTop + (ratio > 0 ? ratio * rect.height : 0) - barH;
    window.scrollTo(0, Math.max(0, Math.round(target)));
    updateActiveChapter();
    if (ratio > 0.1) okumaHiziAtlama(); // ortaya zıplandı: bu bölüm okunarak geçilmedi
    updateProgress();
    requestAnimationFrame(() => {
      isRestoring = false;
    });
  });
}

/* Sözlükten gelen KÖKEN odağı: cümleye kaydır, vurgula, İngilizce karşılığını aç.

   Cümle `KOKEN_CUMLE_MAX` ile kırpılmış olabilir, o yüzden tam eşleşme aranmaz —
   baştan bir parçası (`ARAMA_ONEK`) yeter. Türkçe tarafta KARŞILIK, İngilizce
   tarafta KAYNAK terim vurgulanır: iki dil arasında cümle-düzeyi hizalama yok
   (işaretçiler PARAGRAF hizalıyor), ama kullanıcı zaten bir TERİMİN kökenine
   bakıyor ve aradığı şey o terimin iki dildeki geçişi. */
export const ARAMA_ONEK = 60;

/* Cümle içinde ARANAN TERİMİ ayrıca işaretle.

   Ölçülen gerçek vaka (shadow-slave bölüm 353): tek bölümde 16 terim var ve
   bazıları AYNI cümleden geliyor (nitelik/anı listeleri). Yalnız cümleyi
   vurgulamak o durumda hangi terime baktığını kaybettiriyordu. */
export function _terimIsaretle(parca, terim) {
  if (!terim) return escapeHtml(parca);
  const j = parca.toLowerCase().indexOf(String(terim).toLowerCase());
  if (j < 0) return escapeHtml(parca);
  return (
    escapeHtml(parca.slice(0, j)) +
    '<b class="koken-terim">' + escapeHtml(parca.slice(j, j + terim.length)) +
    "</b>" + escapeHtml(parca.slice(j + terim.length))
  );
}

export function _vurgula(host, aranan, terim) {
  const metin = host.textContent || "";
  const i = aranan ? metin.indexOf(aranan) : -1;
  if (i < 0) return false;
  host.innerHTML =
    escapeHtml(metin.slice(0, i)) +
    '<mark class="koken-vurgu">' +
    _terimIsaretle(metin.slice(i, i + aranan.length), terim) +
    "</mark>" + escapeHtml(metin.slice(i + aranan.length));
  return true;
}

// Terimi İÇEREN cümleyi bul (İngilizce tarafta kullanılır).
export function _terimliCumle(metin, terim) {
  if (!terim) return null;
  const t = terim.toLowerCase();
  for (const c of (metin || "").split(/(?<=[.!?…])\s+/)) {
    if (c.toLowerCase().includes(t)) return c.trim();
  }
  return null;
}

export function kokeneOdaklan(koken, url) {
  const { cumle, source, target } = koken || {};
  const onek = (cumle || "").slice(0, ARAMA_ONEK);
  const paragraflar = [...document.querySelectorAll("#readerBody p")];
  let hedef = null;
  let idx = -1;
  paragraflar.forEach((p, i) => {
    if (hedef) return;
    const t = p.textContent || "";
    if ((onek && t.includes(onek)) || (!onek && target && t.includes(target))) {
      hedef = p;
      idx = Number(p.dataset.idx != null ? p.dataset.idx : i);
    }
  });
  if (!hedef) return; // bölüm yeniden çevrilmiş olabilir: sessizce bölüm başında kal
  hedef.scrollIntoView({ block: "center" });
  _vurgula(hedef, onek || target, target);
  // İngilizce karşılığı AÇ (çift-tık ile aynı yol) ve orada kaynak terimin
  // geçtiği cümleyi vurgula.
  const sonra = hedef.nextElementSibling;
  if (!(sonra && sonra.classList.contains("source-line"))) toggleSource(hedef, idx, url);
  setTimeout(() => {
    const kaynak = hedef.nextElementSibling;
    if (kaynak && kaynak.classList.contains("source-line")) {
      _vurgula(kaynak, _terimliCumle(kaynak.textContent, source) || source, source);
    }
  }, 260);
}

/* ---------- okuyucu ---------- */
export function setStatus(message) {
  const s = el("status");
  s.replaceChildren();
  if (!message) {
    s.hidden = true;
    return;
  }
  s.hidden = false;
  s.textContent = message;
}

export function renderError(err, url, refresh) {
  isRestoring = false;
  
  const msgText = err.message || String(err);
  const errorClass = err.errorClass || null;

  const errorCard = el("readerError");
  errorCard.replaceChildren();
  errorCard.hidden = false;

  const title = document.createElement("div");
  title.className = "error-title";
  title.textContent = "Bir Hata Oluştu";
  errorCard.appendChild(title);

  const desc = document.createElement("p");
  desc.setAttribute("aria-live", "polite");
  errorCard.appendChild(desc);

  const actions = document.createElement("div");
  actions.className = "error-actions";
  errorCard.appendChild(actions);

  const retryBtn = document.createElement("button");
  retryBtn.className = "primary-btn";
  retryBtn.textContent = "Tekrar Dene";
  retryBtn.addEventListener("click", () => {
    errorCard.hidden = true;
    loadChapter(url, { refresh });
  });

  const backToLibBtn = document.createElement("button");
  backToLibBtn.className = "secondary-btn";
  backToLibBtn.textContent = "Kitaplığa Dön";
  backToLibBtn.addEventListener("click", () => {
    errorCard.hidden = true;
    // Hatalı okuyucu kaydını kütüphaneyle DEĞİŞTİR (push değil) → geçmiş kirlenmez,
    // geri jesti bu ölü bölüme dönmez.
    navigate({ view: "library" }, true);
  });

  if (errorClass === "CloudflareChallenge") {
    title.textContent = "Doğrulama Gerekli";
    const isMobile = window.innerWidth < 768;
    if (isMobile) {
      desc.textContent = "Bu bölüm Cloudflare koruması altında ve telefondan doğrudan açılamıyor. Lütfen önce bilgisayardan (doğrulama gerektiren pencereden) doğrulamayı en az bir kere geçin; ardından telefonda okumaya devam edebilirsiniz.";
      
      backToLibBtn.className = "primary-btn";
      retryBtn.className = "secondary-btn";
      actions.append(backToLibBtn, retryBtn);
      backToLibBtn.focus();
    } else {
      desc.textContent = "Cloudflare doğrulaması geçilemedi. Çözmek için sunucuyu kapatıp FETCH_HEADLESS=0 ile başlatarak açılan pencerede doğrulamayı tamamlayın (ya da start_chrome_cdp.py kullanıyorsanız Chrome penceresinde çözün).";
      
      retryBtn.className = "secondary-btn";
      actions.append(retryBtn, backToLibBtn);
      retryBtn.focus();
    }
  } else if (errorClass === "OriginError") {
    title.textContent = "Kaynak Site Hatası";
    desc.textContent = "Romanın yayınlandığı kaynak site şu anda yanıt vermiyor (HTTP 52x). Bu durum sitenin kendi sunucu problemidir. Bir süre bekledikten sonra tekrar deneyebilirsiniz.";
    
    actions.append(retryBtn, backToLibBtn);
    retryBtn.focus();
  } else {
    failedAttempts++;
    if (failedAttempts >= 2) {
      desc.textContent = `Hata (${failedAttempts}. deneme): ${msgText}. Hata devam ediyor. Lütfen internet bağlantınızı veya kaynak sitenin açık olup olmadığını kontrol edin.`;
    } else {
      desc.textContent = `Hata: ${msgText}`;
    }

    actions.append(retryBtn, backToLibBtn);
    retryBtn.focus();
  }
}

// GİRİŞ NOKTASI: yeni bir akış başlat (kütüphane/kitap/devam/geçmiş → tek bölümden).
// Akış sıfırlanır, ilk bölüm çekilip render edilir, alt gözlemci (sonrakini otomatik
// ekle) ve üst "önceki" kartı kurulur, kaldığın orana kaydırılır ve next ısıtılır.
export async function loadChapter(url, opts = {}) {
  if (!url) return;
  const { refresh = false, restoreRatio = null, koken = null } = opts;
  incelemeGezintisi = !!koken;
  isNavigating = true;
  isRestoring = true;
  el("readerError").hidden = true;

  const wasHidden = views.reader.hidden;
  if (wasHidden) showView("reader");
  closeFind();
  diyalogKapat("settingsPanel");
  resetStream();
  const nesil = akisNesli;
  const ac = new AbortController();
  const iptal = iptalDugmesi(url, ac);
  const durdurCanli = canliDurumIzle(url, (m) => { setStatus(m); el("status").append(" ", iptal); },
    refresh ? "Yeniden çevriliyor…" : "Yükleniyor…");
  const bekleme = beklemeBaslat();

  try {
    const data = await fetchChapterData(url, refresh, true, false, ac.signal).finally(durdurCanli);
    // Okurun kendi istediği yeniden çeviri beklemeden sayılmaz; terk edilen bölümün ne zaman bırakıldığı bilinmez.
    bekleme(nesil === akisNesli && !refresh && data.book_slug, url);
    if (nesil !== akisNesli) return; // bu arada başka bölüm açıldı
    setStatus(null);
    gecisiBildir(url, data);
    failedAttempts = 0;
    isNavigating = false;
    const entry = buildChapterEntry(url, data);
    stream.push(entry);
    const body = el("readerBody");
    body.classList.toggle("manga-mode", entry.isManga); // webtoon kenardan kenara + kesintisiz
    body.replaceChildren(entry.el);
    body.hidden = false;
    ensureTopCard();
    ensureBottomSentinel();
    setActiveChapter(entry);
    // KÖKEN varken kayıtlı konum HİÇ okunmaz. `restoreRatio: null` yetmiyordu:
    // null "konum yok" değil "yerel kayıttan al" demek ve o kayıt genellikle
    // bölümün SONU (orası okunmuş) — sözlükten gelen kullanıcı bölümün dibinde
    // açılıyordu.
    const ratio = koken ? 0 : (restoreRatio != null ? restoreRatio : getScrollLocal(url));
    scrollToChapterRatio(entry, ratio || 0);
    prefetchNext(entry);
    // Bölüm listesini ısıt: akış devamının zincir KOPTUĞUNDA (kitap ikinci bir
    // siteden sürüyor / çevrimdışı) düşeceği kaynak budur; çevrimiçiyken çekilirse
    // SW önbelleğine girer ve telefon çevrimdışıyken de indirilmiş bölümlere devam eder.
    ensureChapterList(entry.bookSlug);
  } catch (err) {
    bekleme(nesil === akisNesli && !refresh && durum.currentBookSlug, url);
    if (nesil !== akisNesli) return; // eski isteğin hatası yeni bölümü bozmasın
    isNavigating = false;
    isRestoring = false;
    renderError(err, url, refresh);
  }
}

// /api/chapter → veri ya da tipli hata (error_class ile). loadChapter/append/prepend
// ve yeniden-çevir aynı çekim yolunu paylaşır (DRY).
// track=false: akışa ÖNDEN eklenen (henüz okunmamış) bölümler → kitabın konumunu
// SUNUCUDA ilerletme; konumu yalnız aktif bölümün position POST'u belirlesin. Aksi
// halde önden-ekleme okunmamış bölüme konum yazıp aktif-POST'la yarışır (gerçek
// bulgu: current_url 7'de takılırken cache'te bölüm 8 oluşuyordu).
// refetch=true: sunucuyu SİTEDEN indirmeye zorlar. Varsayılan false — önbellekte
// hizalı İngilizce kaynak varsa "yeniden çevir" web'e hiç gitmez. Yalnız kaynağın
// KENDİSİ bozuk geldiğinde ("Bölüm Boş" kartı) indirmek gerekir.
export function fetchChapterData(url, refresh, track = true, refetch = false, signal = undefined) {
  const query =
    `/api/chapter?url=${encodeURIComponent(url)}` +
    (refresh ? "&refresh=1" : "") +
    (track ? "" : "&track=0") +
    (refetch ? "&refetch=1" : "");
  return fetch(query, { signal }).catch((e) => {
    if (e && e.name === "AbortError") throw { message: "Çeviri iptal edildi.", errorClass: "Iptal" };
    throw e;
  }).then(async (res) => {
    if (!res.ok) {
      const e = await res.json().catch(() => ({}));
      throw {
        message: e.detail?.message || e.detail || `Sunucu hatası (${res.status})`,
        errorClass: e.detail?.error_class || null,
      };
    }
    return res.json();
  });
}

export function resetStream() {
  altOlay("kapat"); // yeniden açılan bölüm önceki çubuğun hâlini devralmaz
  akisNesli += 1; // uçuştaki append/prepend/loadChapter yanıtları artık geçersiz
  stream = [];
  activeUrl = null;
  streamBusy = false;
  mangaNextExhausted = false; // yeni kitap/bölüm → manga devam bayrağını sıfırla
  loggedReads.clear();
  if (bottomObserver) {
    bottomObserver.disconnect();
    bottomObserver = null;
  }
  el("readerBody").replaceChildren();
}

// Bölüm listesinden (openBook doldurur) bir önceki bölümün url'i — server prev_url
// yoksa yedek (birleştirilmiş kitaplarda sayfa nav'ı eksik olabilir).
export function chapterListPrev(url) {
  if (durum.currentChapters && durum.currentChapters.length) {
    const idx = durum.currentChapters.findIndex((c) => c.url === url);
    if (idx > 0) return durum.currentChapters[idx - 1].url;
  }
  return null;
}

/* ---------- akış devamı: zincir (next_url) + kitabın bölüm listesi ----------
   Zincir TEK kaynak DEĞİLDİR. Aynı kitabı iki ayrı siteden çevirmiş olabilirsin:
   o zaman bölüm 100'ün next_url'ü A sitesinin HİÇ ÇEVRİLMEMİŞ 101'ini gösterir,
   fiilen indirilmiş 101 ise B sitesinden gelmiştir. Zincirin peşine düşmek
   çevrimdışıyken (ya da site engelliyken) akışı öldürüyordu — indirilmiş bölümler
   dururken okuma bölüm listesinden elle devam ettirilmek zorunda kalıyordu.
   Liste bölüm numarasına göre sıralı gelir (cache.list_chapters). */
export let streamChapters = { slug: null, list: [] }; // akıştaki kitabın bölüm listesi

export function chapterListFor(slug) {
  if (!slug) return [];
  if (slug === durum.currentBookSlug && durum.currentChapters.length) return durum.currentChapters;
  return streamChapters.slug === slug ? streamChapters.list : [];
}

// Listeyi hazırla (yoksa çek). GET olduğu için SW çevrimdışıyken son kaydı verir;
// hiç kaydı yoksa boş liste → davranış eskisi gibi zincire düşer.
export async function ensureChapterList(slug) {
  const yerel = chapterListFor(slug);
  if (yerel.length || !slug) return yerel;
  try {
    const res = await fetch(`/api/book/${encodeURIComponent(slug)}/chapters`);
    const data = await res.json();
    streamChapters = { slug, list: data.chapters || [] };
  } catch {
    streamChapters = { slug, list: [] };
  }
  return streamChapters.list;
}

// Akışta sıradaki bölümün url'i: zincirin next'i bu kitapta ÇEVRİLMEMİŞSE ve listede
// indirilmiş bir sonraki bölüm varsa LİSTE kazanır. Zincir listedeyse (normal akış)
// ya da liste yoksa zincir kazanır — web'den ilerleyen okumada davranış değişmez.
export function pickNextTarget(last) {
  if (!last) return null;
  const list = chapterListFor(last.bookSlug);
  const idx = list.findIndex((c) => c.url === last.url);
  const listNext = idx >= 0 && idx + 1 < list.length ? list[idx + 1].url : null;
  if (!last.nextUrl) return listNext;
  if (listNext && !list.some((c) => c.url === last.nextUrl)) return listNext;
  return last.nextUrl;
}

/* Künyenin okuduğu alanlar. Yeniden çeviri de bunları YENİLER: yenilemeyince künye
   eski çevirinin modelini (ya da hiçbirini) gösteriyor, "yeniden çevirdi mi" belli
   olmuyordu (2026-11-27, kullanıcı bildirimi). */
export function kunyeAlanlari(data) {
  return {
    // KÜNYE: hangi motor çevirdi + bu bölümde sözlüğe eklenenler. Eski önbellekteki
    // bölümlerde bu alanlar YOK (sütunlar sonradan eklendi) → rozet hiç çizilmez.
    engine: data.engine || null,
    model: data.model || null, // zincirin fiilen çeviren halkası (eski bölümlerde yok)
    addedTerms: data.added_terms || null,
    // Bu bölümde ilk kez bulunan OTOMATİK kayıtlar, sunucunun okuma anındaki
    // durumuyla ("dogrulaniyor" | "bekliyor" | "kural"). Önce-bekleme kuralından beri `added_terms`
    // otomatik kayıtlar için hep boş; doğrulamadan geçen ad görünmeden kural oluyordu.
    yeniKayitlar: Array.isArray(data.yeni_kayitlar) ? data.yeni_kayitlar : [],
    // Sözlük uyum bayrağı: karşılığı KAYITLI olduğu hâlde İngilizce kalan terimler.
    // Zincirin alt halkaları sözlük kuralına eşit uymuyor (ölçüm: flash-lite %24,
    // 3.6-flash %0,7) ve çeviri kalıcı önbelleğe yazıldığı için sessizce kalıyordu.
    glossaryLeaks: data.glossary_leaks || null,
    // İngilizce kalıntı bayrağı: onarım turundan SONRA hâlâ çevrilmemiş paragraflar.
    // Sözlük ihlalinden AYRI bir arıza sınıfı — o "terimi yanlış yazdın" der, bu
    // "bu paragrafı hiç çevirmedin" der; ikisini tek sayaçta toplamak, okuyucunun
    // hangisine baktığını belirsizleştirirdi.
    ingilizceKalinti: data.ingilizce_kalinti || null,
    // ALFABE: sözcük çevrilmiş ama YANLIŞ yazı sisteminde (Tayca/Korece/Çince...).
    // Kalıntıdan AYRI sınıf — o "çevirmedin" der, bu "çevirdin ama yanlış
    // alfabede yazdın" der; tek sayaçta toplamak hangisine baktığını gizlerdi.
    alfabeKalintisi: data.alfabe_kalintisi || null,
    ceviriKalitesi: data.ceviri_kalitesi || null,
    // KISALMA: model çevirmek yerine ÖZETLEDİ mi. Kararı SUNUCU veriyor (eşik
    // orada); okuyucuda ikinci bir eşik tutmak, model listesinde kaçınılan
    // ayrışmanın aynısını doğururdu. Oran da gelir — rozette sayı gösterilir,
    // çünkü "kısa" demek tek başına ne kadar kısa olduğunu söylemiyor.
    kisalmis: data.kisalmis === true,
    uzunlukOrani: data.uzunluk_orani ?? null,
    // Bu çeviride kullanılan sözlüğün sürümü (eski bölümlerde yok).
    sozlukSurumu: data.sozluk_surumu ?? null,
    // Çeviriden SONRA değişen ve bu bölümde geçen kayıtlar (bölüm damgası, Ö3).
    // null = damgasız eski bölüm: bilinmiyor, hiçbir şey söylenmez.
    sozlukDegisen: Array.isArray(data.sozluk_degisen) ? data.sozluk_degisen : null,
    // Bu bölümde geçen KOŞULLU / ek anlamlı kayıtlar: deterministik denetim dışı.
    // Künyede gösterilmez: "bağlam nedeniyle denetlenmedi" satırı 2026-11-01'de kaldırıldı (kullanıcı kararı).
    kosulluDenetlenmeyen: data.kosullu_denetlenmeyen || [],
    // Süre dökümü: toplam, aşama ve model başına süre (eski bölümlerde null).
    sureDokumu: data.sure_dokumu || null,
  };
}

// Bir bölüm için akış girdisi + <article data-url> öğesini kur. Ayraç "— Bölüm N —"
// (ritüel dikiş); boş/kısa çeviri → bölüm-yerel "Bölüm Boş" kartı. Render etmez,
// sadece kurar (çağıran DOM'a ekler).
export function buildChapterEntry(url, data) {
  // content_type="html": görsel içerik (PDF çevrilmiş sayfa <img> / EPUB yerinde HTML).
  // Paragraf/iki-dilli/arama yok; translation innerHTML olarak basılır.
  const isHtml = data.content_type === "html";
  const paras = isHtml
    ? []
    : (data.translation || "").split(/\n\n+/).map((p) => p.trim()).filter(Boolean);
  const source = !isHtml && data.source ? data.source.split(/\n\n+/).map((p) => p.trim()) : [];
  const entry = {
    url,
    no: data.chapter_no != null ? data.chapter_no : null,
    title: data.title || "",
    html: isHtml ? data.translation || "" : null,
    paras,
    source,
    nextUrl: data.next_url || null,
    prevUrl: data.prev_url || chapterListPrev(url),
    bookSlug: data.book_slug || null,
    bookTitle: data.book_title || "",
    ...kunyeAlanlari(data),
    el: null,
    loaded: false,
    empty: false,
  };
  // Manga (webtoon) KESİNTİSİZ akar: sayfa görselleri ayraçsız + boşluksuz üst üste
  // dizilir (kullanıcı: "sayfa sayfa bölme"). PDF/EPUB/metin ayraçlı kalır.
  const isManga = url.startsWith("manga://");
  entry.isManga = isManga;
  const art = document.createElement("article");
  art.className =
    "chapter" + (isHtml ? " chapter-html" : "") + (isManga ? " chapter-manga" : "");
  art.dataset.url = url;
  if (entry.no != null) art.dataset.no = entry.no;
  if (!isManga) {
    const sep = document.createElement("div");
    sep.className = "chapter-sep";
    // Görsel içerikte ayraç başlığı gösterir ("Sayfa 32"); metin bölümde "Bölüm N".
    sep.textContent = isHtml
      ? `— ${entry.title || (entry.no != null ? "Bölüm " + entry.no : "Bölüm")} —`
      : entry.no != null
        ? `— Bölüm ${entry.no} —`
        : `— ${entry.title || "Bölüm"} —`;
    art.appendChild(sep);
    // Okuma Salonu: ayracın altında bölümün kendi adı (Caslon); "Chapter 381:" öneki atılır.
    const ad = !isHtml && entry.title ? entry.title.replace(/^chapter\s*\d+\s*[:\-–—.]\s*/i, "") : "";
    if (ad) {
      const baslik = document.createElement("h2");
      baslik.className = "chapter-title";
      baslik.lang = "en";
      baslik.textContent = ad;
      art.appendChild(baslik);
    }
  }
  entry.el = art; // renderParagraphs/renderHtml entry.el'e yazar → sep'ten ÖNCE atanmalı
  if (data.content_type === "translating") {
    // Manga: bölüm arka planda çevriliyor, bu sayfa henüz hazır değil → yer tutucu + poll.
    entry.translating = true;
    renderTranslatingPlaceholder(entry, data.done, data.total);
    pollTranslating(entry);
  } else if (isHtml) {
    entry.loaded = true;
    renderHtmlContent(entry);
  } else if (!data.translation || data.translation.trim().length < 50) {
    entry.empty = true;
    art.appendChild(emptyChapterCard(entry));
  } else {
    entry.loaded = true;
    renderParagraphs(entry, "");
  }
  return entry;
}

// Çevriliyor yer tutucu (manga sayfası batch'te sırasını bekliyor).
export function renderTranslatingPlaceholder(entry, done, total) {
  const art = entry.el;
  [...art.children].forEach((n) => {
    if (!n.classList.contains("chapter-sep") && !n.classList.contains("chapter-title")) n.remove();
  });
  const div = document.createElement("div");
  div.className = "manga-translating";
  const prog = total ? ` (${done}/${total})` : "";
  div.innerHTML =
    `<span class="loading-spinner" aria-hidden="true"></span> Sayfa çevriliyor…${prog}`;
  art.appendChild(div);
}

// Çevriliyor sayfayı poll et: hazır olunca görsele çevir, değilse ilerlemeyi güncelle.
export async function pollTranslating(entry) {
  entry.bekleme ||= beklemeBaslat(entry.el);
  await new Promise((r) => setTimeout(r, 3500));
  if (views.reader.hidden || !stream.includes(entry)) return entry.bekleme(); // reader kapandı/akış sıfırlandı
  let data;
  try {
    data = await fetchChapterData(entry.url, false, false);
  } catch {
    return pollTranslating(entry); // ağ hatası → tekrar dene
  }
  if (!stream.includes(entry)) return entry.bekleme();
  if (data.content_type === "translating") {
    renderTranslatingPlaceholder(entry, data.done, data.total);
    return pollTranslating(entry);
  }
  entry.bekleme(entry.bookSlug, entry.url);
  if (data.content_type === "html") {
    entry.html = data.translation || "";
    entry.translating = false;
    entry.loaded = true;
    entry.nextUrl = data.next_url || entry.nextUrl;
    renderHtmlContent(entry);
    updateActiveChapter();
    updateEndCard();
    maybeAppendNext(); // sıradaki sayfayı da akışa al
  }
}

// Görsel içerik (PDF sayfa görseli / EPUB HTML): translation'ı innerHTML olarak bas.
// EPUB HTML sunucuda temizlenir (script/on* yok); PDF <img> üretilmiştir → güvenli.
export function renderHtmlContent(entry) {
  const art = entry.el;
  [...art.children].forEach((n) => {
    if (!n.classList.contains("chapter-sep") && !n.classList.contains("chapter-title")) n.remove();
  });
  const div = document.createElement("div");
  div.className = "html-content";
  div.innerHTML = entry.html || "";
  art.appendChild(div);
  appendKunye(entry, art);
}

// Bölümün paragraflarını (arama sorgusu varsa vurgulu) article içine çiz — ayraç
// dışındaki her şeyi (eski p / source-line / boş-kart) temizler, yeniden kurar.
export function renderParagraphs(entry, query) {
  const art = entry.el || document.createElement("article");
  [...art.children].forEach((n) => {
    if (!n.classList.contains("chapter-sep") && !n.classList.contains("chapter-title")) n.remove();
  });
  const q = (query || "").trim();
  // Öbek modu (hızlı okuma planı §7): sabit boylu öbekler çizimde hesaplanır.
  const boy = settings.obekModu ? obekBoyuSinirla(settings.obekBoyu) : 0;
  art.classList.toggle("obekli", boy > 0);
  // Blok okuma: öbek içi sözcükler yakın, öbekler arası geniş. Gölge: kılavuzun geçtiği
  // öbekler soluklaşır (geri bakmak yine mümkün). İkisi de öbek kumandasından açılır.
  art.classList.toggle("blok", boy > 0 && !!settings.obekBlok);
  art.classList.toggle("golge", boy > 0 && !!settings.obekGolge);
  // Kalite şüphesi yalnız metinde işaretlenir, künyede gösterilmez: okur gerekirse paragrafı
  // kaynak satırından kendisi yeniden çevirir (kullanıcı isteği 2026-12-19).
  const supheli = new Set((entry.ceviriKalitesi?.supheli || []).map((b) => b.paragraf));
  // Kalite denetiminin kendiliğinden düzelttikleri de (kullanıcı isteği 2026-12-15); şüphe öncelikli.
  const onarilan = new Set(entry.ceviriKalitesi?.onarilan || []);
  entry.paras.forEach((para, i) => {
    const p = document.createElement("p");
    p.dataset.idx = i;
    if (supheli.has(i)) p.classList.add("supheli-paragraf");
    else if (onarilan.has(i)) {
      p.classList.add("onarilan-paragraf");
      p.title = "Kalite denetimi bu paragrafı kendiliğinden düzeltti";
    }
    if (q || boy) paragrafCiz(p, para, boy ? sabitObekler(para, boy) : null, q);
    else p.textContent = para;
    art.appendChild(p);
  });
  appendKunye(entry, art);
}

/* ---------- bölüm künyesi ----------
   Bölümün BAŞINA (başlığın altına; kullanıcı isteği 2026-12-13), dokununca açılan
   küçük bir rozet: hangi motor çevirdi ve bu bölümde sözlüğe hangi terimler eklendi.
   Otomatik sözlük eklemesi sessiz çalışıyor ve hatalı bir karşılığı kalıcı kılabiliyor
   (gerçek bulgu: "Ore Empire" → "Ork İmparatorluğu"); okurken görülebilmesi gerekiyor.

   NOT: kart `renderParagraphs`/`renderHtmlContent` SONUNDA çizilir, `buildChapterEntry`
   içinde DEĞİL — iki render fonksiyonu da article'ı `.chapter-sep` dışında temizleyip
   yeniden kuruyor ve bölüm içi arama `renderParagraphs`'ı tekrar çağırıyor. Yukarıda
   eklenseydi ilk aramada sessizce kaybolurdu.
   Sözlük uyarısı SONDA kalır: geç (ağdan) gelir, başa eklenseydi kaydırma desteği
   olmayan tarayıcıda okunan metni aşağı iterdi. */
export function appendKunye(entry, art) {
  const kart = kunyeKarti(entry);
  const ust = art.querySelector(":scope > .chapter-title") || art.querySelector(":scope > .chapter-sep");
  if (kart) art.insertBefore(kart, ust ? ust.nextSibling : art.firstChild);
  sozlukUyarisiEkle(art);
}

/* Sözlük uyarısı (önce-bekleme politikası): model doğrulamasından geçemeyen ya da kapıya takılan
   kayıtlar ELLE karar ister. Kitap düzeyindedir, bölüm künyesi değil: her bölüm sonunda güncel sayı
   gösterilir, dokununca sözlüğün "İncelenecek" süzgeci açılır. Sonsuz kaydırmada aynı kitap için
   kısa süreli tek istek. */
const UYARI_ONBELLEK_MS = 60000;
let uyariSon = { slug: null, zaman: 0, veri: null, ucus: null };

async function sozlukUyarisi(slug) {
  if (uyariSon.slug === slug && Date.now() - uyariSon.zaman < UYARI_ONBELLEK_MS) return uyariSon.veri;
  if (uyariSon.slug === slug && uyariSon.ucus) return uyariSon.ucus;
  const ucus = fetch(`/api/book/${encodeURIComponent(slug)}/glossary/uyari`, { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null)
    .then((veri) => {
      uyariSon = { slug, zaman: Date.now(), veri, ucus: null };
      return veri;
    });
  uyariSon = { ...uyariSon, slug, ucus };
  return ucus;
}

export function sozlukUyariMetni(veri) {
  if (!veri || !veri.sayi) return null;
  const adlar = (veri.terimler || []).map((t) => t.source).slice(0, 3).join(", ");
  return `⚠ Sözlükte incelemeni bekleyen ${veri.sayi} terim` + (adlar ? `: ${adlar}` : "") +
    (veri.sayi > 3 ? "…" : "");
}

async function sozlukUyarisiEkle(art) {
  const slug = durum.currentBookSlug;
  if (!slug || !navigator.onLine) return;
  const metin = sozlukUyariMetni(await sozlukUyarisi(slug));
  if (!metin || art.querySelector(".sozluk-uyari")) return;
  const btn = document.createElement("button");
  btn.className = "sozluk-uyari";
  btn.type = "button";
  btn.textContent = metin + " → İncele";
  btn.addEventListener("click", () => navigate({ view: "glossary", slug, filtre: "incelenecek" }));
  art.appendChild(btn);
}

// "dogrulaniyor": arka plan doğrulaması sürüyor (karar beklenmez); "bekliyor": kararını bekliyor.
const YENI_KAYIT_ETIKETI = { dogrulaniyor: "doğrulanıyor", bekliyor: "bekliyor" };

export function kunyeYeniKayitOzeti(kayitlar) {
  const say = (d) => kayitlar.filter((x) => x.durum === d).length;
  const dogrulaniyor = say("dogrulaniyor");
  const bekleyen = say("bekliyor");
  const dogrulanan = kayitlar.length - bekleyen - dogrulaniyor;
  const parcalar = [];
  if (dogrulanan) parcalar.push(`${dogrulanan} doğrulandı`);
  if (dogrulaniyor) parcalar.push(`${dogrulaniyor} doğrulanıyor`);
  if (bekleyen) parcalar.push(`${bekleyen} bekliyor`);
  return `${kayitlar.length} yeni kayıt bulundu (${parcalar.join(", ")})`;
}

/* ---------- künye: süre ve modeller ----------
   Kullanıcı isteği (2026-11-01): bölüm altında "çeviri ne kadar sürdü, hangi model
   ne kadar çalıştı, kalite denetimi / cilalama ne kadar süre harcattı" açıkça
   yazsın; anlaşılmayan teknik satırlar (motor rozeti, sözlük sürümü, ham model
   kimliği, "neden bu model") yazmasın. Süreler sunucuda çeviri anında toplanır
   (`ceviri_asamalari.sure_dokumu`). */
function sureSatiri(liste, etiket, sn, toplam, sinif = "") {
  const li = document.createElement("li");
  li.className = "kunye-sure-satir" + (sinif ? " " + sinif : "");
  const ad = document.createElement("span");
  ad.className = "kunye-sure-ad";
  ad.textContent = etiket;
  const deger = document.createElement("span");
  deger.className = "kunye-sure-deger";
  deger.textContent = sureYaz(sn);
  li.append(ad, deger);
  // Satırın altındaki ince çizgi toplam süredeki payı gösterir (sayı zaten yazılı).
  if (toplam > 0) li.style.setProperty("--pay", `${Math.min(100, (sn / toplam) * 100).toFixed(1)}%`);
  liste.appendChild(li);
  return li;
}

export function sureBolumu(entry) {
  const sure = entry.sureDokumu;
  const bolum = document.createElement("section");
  bolum.className = "kunye-sure";
  const baslik = document.createElement("p");
  baslik.className = "kunye-sure-baslik";
  if (!sure) {
    // Süre kaydı eklenmeden önce çevrilmiş bölüm: yalnız model söylenebilir.
    baslik.textContent = `Çeviren model: ${modelAdlari(entry.model || entry.engine)}`;
    bolum.appendChild(baslik);
    const not = document.createElement("p");
    not.className = "gloss-hint kunye-satir";
    not.textContent = "Bu bölüm süre ölçümü eklenmeden önce çevrildiği için süre bilgisi yok.";
    bolum.appendChild(not);
    return bolum;
  }
  const toplam = sure.toplam_sn || 0;
  const vurgu = document.createElement("strong");
  vurgu.textContent = sureYaz(toplam);
  baslik.append("Bu bölümün çevirisi ", vurgu, " sürdü");
  bolum.appendChild(baslik);

  const asamaBaslik = document.createElement("p");
  asamaBaslik.className = "kunye-sure-alt";
  asamaBaslik.textContent = "Süre nereye gitti";
  bolum.appendChild(asamaBaslik);
  const asamalar = document.createElement("ul");
  asamalar.className = "kunye-sure-liste";
  if (sure.indirme_sn >= 1) sureSatiri(asamalar, "Bölümü siteden indirme", sure.indirme_sn, toplam);
  if (sure.bekleme_sn >= 1)
    sureSatiri(asamalar, "Sırada bekleme (önceki bölüm çevriliyordu)", sure.bekleme_sn, toplam);
  for (const a of sure.asamalar || []) sureSatiri(asamalar, a.etiket, a.sn, toplam);
  if (sure.oteki_sn >= 1)
    sureSatiri(asamalar, "Öteki işler (sözlük, yerel denetimler)", sure.oteki_sn, toplam, "kunye-sure-oteki");
  bolum.appendChild(asamalar);

  const modeller = sure.modeller || [];
  if (!modeller.length && (entry.model || entry.engine)) {
    // Model istekleri kaydedilmemişse (Bedrock, 2026-12-14 öncesi) en azından çeviren model yazsın.
    const mb = document.createElement("p");
    mb.className = "kunye-sure-alt";
    mb.textContent = `Çeviren model: ${modelAdlari(entry.model || entry.engine)}`;
    bolum.appendChild(mb);
  }
  if (modeller.length) {
    const mb = document.createElement("p");
    mb.className = "kunye-sure-alt";
    mb.textContent = modeller.length > 1 ? "Kullanılan modeller" : "Kullanılan model";
    bolum.appendChild(mb);
    const ml = document.createElement("ul");
    ml.className = "kunye-sure-liste";
    for (const m of modeller) {
      const li = sureSatiri(ml, m.etiket, m.sn, toplam);
      const ek = document.createElement("span");
      ek.className = "kunye-sure-ek";
      const parcalar = [`${m.istek} istek`];
      if (m.basarisiz) {
        const nedenler = Object.entries(m.nedenler || {})
          .map(([n, k]) => (k > 1 ? `${n} ×${k}` : n))
          .join(", ");
        parcalar.push(
          `${m.basarisiz} deneme başarısız (${nedenler}), ${sureYaz(m.basarisiz_sn)} boşa gitti`,
        );
        li.classList.add("kunye-sure-kayip");
      }
      ek.textContent = parcalar.join(" · ");
      li.appendChild(ek);
    }
    bolum.appendChild(ml);
  }

  const kalite = entry.ceviriKalitesi;
  if (kalite && ["denetlendi", "supheli"].includes(kalite.durum) && kalite.denetlenen) {
    const k = document.createElement("p");
    k.className = "gloss-hint kunye-satir";
    const n = (kalite.onarilan || []).length;
    const s = (kalite.supheli || []).length;
    k.textContent =
      `Kalite denetimi ${kalite.denetlenen} paragrafı kaynakla karşılaştırdı` +
      (n ? `, ${n} paragrafı düzeltti (metinde kenarda düz çizgiyle işaretli).`
         : s ? "." : "; düzeltilecek bir şey bulmadı.") +
      (s ? ` Şüphelendiği ${s} paragraf noktalı çizgiyle işaretli.` : "");
    bolum.appendChild(k);
  }
  if ((sure.kapali || []).length) {
    const k = document.createElement("p");
    k.className = "gloss-hint kunye-satir kunye-sure-kapali";
    k.textContent = `Kapalıydı, süre harcamadı: ${sure.kapali.join(", ")}`;
    bolum.appendChild(k);
  }
  return bolum;
}

export function kunyeKarti(entry) {
  const motor = entry.engine;
  const terimler = entry.addedTerms || {};
  const adlar = Object.keys(terimler);
  // Sözlüğe UYULMAMIŞ terimler. Boş dict ("denetlendi, temiz") ile null ("hiç
  // denetlenmedi", eski satır) arasında okuyucu için fark yok: ikisinde de uyarı yok.
  const ihlaller = entry.glossaryLeaks || {};
  const ihlalAdlari = Object.keys(ihlaller).sort();
  // Çevrilmeden İngilizce kalan paragraflar (onarım turundan SONRA kalanlar).
  const kalinti = entry.ingilizceKalinti || {};
  const kalintiIndeksleri = Object.keys(kalinti);
  // Yabancı alfabeye kayan sözcükler (onarım turundan SONRA kalanlar).
  const alfabe = entry.alfabeKalintisi || {};
  const alfabeIndeksleri = Object.keys(alfabe);
  // Kalite şüphesi burada yok: yalnız metinde işaretlenir (kullanıcı isteği 2026-12-19).
  // KAYDET, İŞARETLE (2026-10-11): kalite denetimi tamamlanamasa da çeviri kaydedilir;
  // okur bunu görmeli, yoksa denetlenmemiş bölüm "temiz" sanılır.
  const denetlenemedi = entry.ceviriKalitesi?.durum === "denetlenemedi";
  // Çeviri anında kural olarak eklenenler (`adlar`) zaten listeleniyor; aynı ad
  // iki kez görünmesin.
  const yeniKayitlar = (entry.yeniKayitlar || []).filter((x) => !(x.kaynak in terimler));
  // Kısalma bir UYARIDIR ve tek başına da rozeti açtırır: özetlenmiş bir bölümde
  // sözlük/kalıntı bayrakları çoğu zaman TEMİZ döner (atılan metinde ihlal de
  // olmaz), yani öteki koşullara bağlansaydı en bozuk bölüm sessiz kalırdı.
  const kisalmis = entry.kisalmis === true;
  const damga = damgaOzeti(entry.sozlukDegisen);
  const sure = entry.sureDokumu;
  // Eski önbellekteki bölümde künye yok: "bilinmiyor" yazmak yanıltıcı olur, sessizce atla.
  if (
    !motor &&
    adlar.length === 0 &&
    ihlalAdlari.length === 0 &&
    kalintiIndeksleri.length === 0 &&
    alfabeIndeksleri.length === 0 &&
    yeniKayitlar.length === 0 &&
    !kisalmis && !denetlenemedi && !damga && !sure
  )
    return null;

  const uyariVar =
    ihlalAdlari.length > 0 || kalintiIndeksleri.length > 0 || alfabeIndeksleri.length > 0 ||
    kisalmis || denetlenemedi;
  const kutu = document.createElement("details");
  kutu.className = "kunye" + (uyariVar ? " kunye-uyarili" : "");
  const ozet = document.createElement("summary");
  ozet.className = "kunye-ozet";
  // Uyarı özete ÇIKAR: rozet kapalı duruyor ve açılmazsa bayrak görünmezdi — tek
  // işi zaten sessiz kalan bir bozukluğu görünür kılmak. İki arıza sınıfı AYRI
  // sayılır: biri "terim yanlış", öteki "paragraf hiç çevrilmemiş".
  const uyarilar = [];
  // Uyarı değil bilgi: çeviri o günkü sözlüğe uygundu, sözlük sonradan değişti.
  if (damga) uyarilar.push(damga);
  if (denetlenemedi) uyarilar.push("kalite denetimi tamamlanamadı");
  // Kısalma ÖNCE yazılır: ötekiler "bir terim/paragraf bozuk" der, bu "metnin bir
  // kısmı hiç YOK" der — okurun önce görmesi gereken bu.
  if (kisalmis) {
    const yuzde =
      entry.uzunlukOrani != null ? ` (%${Math.round(entry.uzunlukOrani * 100)})` : "";
    uyarilar.push(`çeviri kaynaktan belirgin KISA${yuzde} — özetlenmiş olabilir`);
  }
  if (kalintiIndeksleri.length)
    uyarilar.push(`${kalintiIndeksleri.length} paragraf İngilizce kaldı`);
  // Sızan sözcüğün KENDİSİ yazılır: "1 paragrafta yabancı alfabe" dedirtip hangi
  // sözcük olduğunu gizlemek, okuru bütün paragrafı taramaya zorlardı.
  if (alfabeIndeksleri.length)
    uyarilar.push(
      `${alfabeIndeksleri.length} paragrafta yabancı alfabe (${alfabeIndeksleri
        .map((i) => alfabe[i])
        .join(" · ")
        .slice(0, 60)})`,
    );
  if (ihlalAdlari.length)
    uyarilar.push(`${ihlalAdlari.length} terim sözlüğe uymadı`);
  // Kapalı satır: önce süre ve model (her bölümde merak edilen), sonra terim haberleri.
  const kisaModel = entry.model ? modelAdlari(entry.model) : "";
  ozet.textContent = uyarilar.length
    ? `⚠ ${uyarilar.join(" · ")}`
    : [sure ? sureYaz(sure.toplam_sn) : "", kisaModel,
       adlar.length ? `sözlüğe ${adlar.length} terim eklendi` : "",
       yeniKayitlar.length ? kunyeYeniKayitOzeti(yeniKayitlar) : ""]
        .filter(Boolean).join(" · ") || "Çeviri bilgisi";
  kutu.appendChild(ozet);

  const govde = document.createElement("div");
  govde.className = "kunye-govde";
  if (denetlenemedi) {
    const satir = document.createElement("p");
    satir.className = "gloss-hint kunye-satir kunye-ihlal";
    const neden = entry.ceviriKalitesi?.neden ? ` (${entry.ceviriKalitesi.neden})` : "";
    satir.textContent =
      `Çeviri kaydedildi ama kaynakla kalite denetimi yapılamadı${neden}. ` +
      "“Yeniden Çevir” ile tekrar denenebilir.";
    govde.appendChild(satir);
  }
  if (damga) {
    const bilgi = document.createElement("p");
    bilgi.className = "gloss-hint kunye-satir";
    bilgi.textContent =
      "Bu bölüm çevrildikten sonra sözlükte değişen kayıtlar (metinde eski karşılık " +
      "duruyor; “Yeniden Çevir” ile güncellenebilir):";
    govde.appendChild(bilgi);
    const liste = document.createElement("ul");
    liste.className = "kunye-liste kunye-damga-liste";
    for (const d of entry.sozlukDegisen) {
      const li = document.createElement("li");
      li.textContent = damgaSatiri(d);
      liste.appendChild(li);
    }
    govde.appendChild(liste);
  }
  if (motor || sure) govde.appendChild(sureBolumu(entry));
  if (kalintiIndeksleri.length) {
    const uyari = document.createElement("p");
    uyari.className = "gloss-hint kunye-satir kunye-ihlal";
    uyari.textContent =
      "Bu paragraflar çevrilmeden İngilizce kaldı ve hedefli yeniden çeviri de " +
      "düzeltemedi. “Yeniden Çevir” ile tekrar denenebilir (kaynak önbellekte, " +
      "siteye yeniden inilmez).";
    govde.appendChild(uyari);
    const liste = document.createElement("ul");
    liste.className = "kunye-liste kunye-ihlal-liste";
    // Sıra SAYISAL olmalı: anahtarlar JSON'dan string geliyor ve düz sort()
    // "10" < "9" der, yani paragraflar okuma sırasının dışında listelenirdi.
    for (const i of kalintiIndeksleri.sort((a, b) => Number(a) - Number(b))) {
      const li = document.createElement("li");
      li.className = "kunye-ihlal-terim";
      const metin = String(kalinti[i] || "");
      li.textContent = metin.length > 120 ? `${metin.slice(0, 120)}…` : metin;
      liste.appendChild(li);
    }
    govde.appendChild(liste);
  }
  if (ihlalAdlari.length) {
    const uyari = document.createElement("p");
    uyari.className = "gloss-hint kunye-satir kunye-ihlal";
    uyari.textContent =
      "Sözlükte karşılığı olduğu hâlde İngilizce bırakılan terimler. Bu genellikle " +
      "zincirin alt halkası çevirdiğinde olur; “Yeniden Çevir” ile düzelir " +
      "(kaynak önbellekte, siteye yeniden inilmez).";
    govde.appendChild(uyari);
    const liste = document.createElement("ul");
    liste.className = "kunye-liste kunye-ihlal-liste";
    for (const kaynak of ihlalAdlari) {
      // `kunye-terim` DEĞİL: o sınıf sözlük ekranıyla ortak DÜZENLENEBİLİR satır
      // düzenidir (`:has(.kunye-terim)` madde imini kaldırıp satır kenarlığı verir).
      // İhlal satırı düzenlenmez, sade madde kalmalı.
      const li = document.createElement("li");
      li.className = "kunye-ihlal-terim";
      li.textContent = `${kaynak} → ${ihlaller[kaynak]}`;
      liste.appendChild(li);
    }
    govde.appendChild(liste);
  }
  if (yeniKayitlar.length) {
    const bilgi = document.createElement("p");
    bilgi.className = "gloss-hint kunye-satir";
    bilgi.textContent =
      "Bu bölümde bulunan yeni kayıtlar. Doğrulanan kayıt sonraki bölümlerde kuraldır. " +
      "Doğrulanıyor: arka planda kontrol ediliyor; geçerse kendiliğinden kural olur, sorun " +
      "bulunursa incelemene düşer. Bekliyor: senin kararını bekliyor; o zamana dek çeviriye girmez.";
    govde.appendChild(bilgi);
    const liste = document.createElement("ul");
    liste.className = "kunye-liste kunye-yeni-liste";
    const sirali = [...yeniKayitlar].sort((a, b) => a.kaynak.localeCompare(b.kaynak));
    for (const kayit of sirali) {
      const li = kunyeTerimSatiri(entry, kayit.kaynak, kayit.karsilik);
      const etiket = document.createElement("span");
      etiket.className = "kunye-yeni-durum kunye-yeni-" + kayit.durum;
      etiket.textContent = YENI_KAYIT_ETIKETI[kayit.durum] || "doğrulandı";
      li.appendChild(etiket);
      liste.appendChild(li);
    }
    govde.appendChild(liste);
    if (sirali.some((x) => x.durum === "bekliyor")) {
      const slug = entry.bookSlug || durum.currentBookSlug;
      if (slug) {
        const btn = document.createElement("button");
        btn.className = "sozluk-uyari";
        btn.type = "button";
        btn.textContent = "Bekleyenleri incele →";
        btn.addEventListener("click", () => navigate({ view: "glossary", slug, filtre: "incelenecek" }));
        govde.appendChild(btn);
      }
    }
  }
  if (adlar.length) {
    const liste = document.createElement("ul");
    liste.className = "kunye-liste";
    for (const kaynak of adlar.sort()) {
      liste.appendChild(kunyeTerimSatiri(entry, kaynak, terimler[kaynak]));
    }
    govde.appendChild(liste);
    const ipucu = document.createElement("p");
    ipucu.className = "gloss-hint kunye-satir";
    ipucu.textContent =
      "Bu terimler sonraki bölümlerde de aynı kalır. Karşılığı burada düzeltebilir " +
      "ya da × ile silebilirsin; değişiklik yeni çevrilen bölümlerde geçerli olur. " +
      "Üstü çizili terimin kendi kaydı yok.";
    govde.appendChild(ipucu);
  }
  kutu.appendChild(govde);
  kutu.addEventListener("toggle", () => { if (kutu.open) kunyeTerimleriniTazele(kutu); });
  return kutu;
}

/* Künye bölümün çevrildiği günkü karşılığı taşır; açılınca satırlar sözlüğün BUGÜNKÜ hâline geçer, düzeltme
   ve silme onun üstüne yapılır. Ortak sözlük listesi kullanılmaz: spoiler süzgeci yeni açılan bölümün
   terimlerini ondan gizleyebilir. Sunucuya ulaşılamazsa önbellekteki sözlüğe düşülür. */
async function kunyeTerimleriniTazele(kutu) {
  const satirlar = [...kutu.querySelectorAll(".kunye-terim")];
  const slug = satirlar[0]?.dataset.sozlukSlug;
  if (!slug) return;
  const basladi = performance.now();
  let kayitlar;
  try {
    const adlar = new URLSearchParams(satirlar.map((li) => ["source", li.dataset.sozlukKaynak]));
    const res = await fetchWithTimeout(
      `/api/book/${encodeURIComponent(slug)}/glossary/kayitlar?${adlar}`, { cache: "no-store" }, 3000);
    if (!res.ok) throw new Error("sunucu " + res.status);
    ({ kayitlar } = await res.json());
  } catch {
    // Asılı kalan sunucu satırları kilitlemesin; Service Worker önbelleğe 4 sn'de düşer.
    if (!sozlukBellekte(slug)) await Promise.race([sozluguIsit(slug), new Promise((r) => setTimeout(r, 5000))]);
    kayitlar = sozlukBellekte(slug) ? glossRows : {};
  }
  for (const li of satirlar) {
    // İstek yoldayken okurun kendi kaydı ulaştıysa yanıt ondan eski olabilir.
    if (!(li.kendiKaydi >= basladi)) li.guncelle(kayitlar[li.dataset.sozlukKaynak]);
  }
}

/* Künyedeki terim satırı DÜZENLENEBİLİR.

   Neden: otomatik ekleme sessizce yanlış bir karşılığı KALICI kılabiliyor (gerçek
   örnekler, DB'deki `added_terms` kayıtlarından: "Sleeper Center → Uyuyan Merkezi",
   doğrusu "Uyuyanlar Merkezi"; "Star-Moon City → yıldız ay şehri", oysa kardeş
   kayıt "Star-Moon Kingdom → Yıldız-Ay Krallığı"). Rozet eskiden yalnız SÖYLÜYORDU;
   düzeltmek için okumayı bırakıp sözlük ekranında terimi aramak gerekiyordu — yani
   onay anı okuma akışının dışındaydı ve pratikte hiç gelmiyordu.

   Satır künye açılıp sözlükteki hâli gelene dek kapalıdır (`kunyeTerimleriniTazele`);
   `surum` okurun satırda gördüğü kaydın sürümüdür, öteki cihazın değeri uyarısız ezilmez.

   Yazma yolu sözlük ekranıyla AYNI kuyruk (`saveTerm`/`terimiSilGeriAlinabilir`)
   → sunucu kapalıyken de çalışır, bağlanınca gönderilir. Kayıt durumu rozeti de
   aynı yerden çizilir (`data-sozluk-*` → `refreshGlossPendingUi`). */
export function kunyeTerimSatiri(entry, kaynak, karsilik) {
  const slug = entry.bookSlug || durum.currentBookSlug;
  let surum = 0; // 0: sözlükteki hâli bilinmiyor ya da orada yok
  const li = document.createElement("li");
  li.className = "kunye-terim";
  if (slug) {
    li.dataset.sozlukSlug = slug;
    li.dataset.sozlukKaynak = kaynak;
  }
  const basligiYaz = (deger) => {
    li.title = deger === kaynak ? `${kaynak} İngilizce korunuyor` : `${kaynak} → ${deger}`;
  };
  basligiYaz(karsilik || kaynak);

  const ad = document.createElement("span");
  ad.className = "gloss-source";
  ad.textContent = kaynak;

  const ok = document.createElement("span");
  ok.className = "gloss-arrow";
  ok.textContent = "→";

  // textarea: uzun karşılık alt satıra insin; Enter yeni satır açmaz (karşılık tek satırlık ad).
  const alan = document.createElement("textarea");
  alan.className = "gloss-target";
  alan.rows = 1;
  alan.value = karsilik || kaynak;
  alan.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); alan.blur(); }
  });
  alan.setAttribute("aria-label", kaynak + " karşılığı");
  alan.addEventListener("change", () => {
    if (!slug) return;
    saveTerm(slug, kaynak, alan.value.replace(/\s+/g, " ").trim() || kaynak, undefined, undefined, surum);
  });

  const sil = document.createElement("button");
  sil.className = "gloss-del";
  sil.textContent = "×";
  sil.setAttribute("aria-label", kaynak + " terimini sözlükten sil");
  const silindiIsaretle = (silindi) => {
    // Satır KALDIRILMAZ, üstü çizilir: GERİ AL basılınca yerinde geri gelebilsin.
    li.classList.toggle("kunye-terim-silindi", silindi);
    alan.disabled = silindi;
    sil.disabled = silindi;
  };
  sil.addEventListener("click", () => {
    if (!slug) return;
    silindiIsaretle(true);
    terimiSilGeriAlinabilir(slug, kaynak, { geriAlindi: () => silindiIsaretle(false), tabanSurum: surum });
  });
  // `kayit`: sözlükteki hâli; null = orada yok, undefined = öğrenilemedi. `kendi`: okurun kendi işlemi kaydedildi.
  li.guncelle = (kayit, kendi = false) => {
    const yaziyor = document.activeElement === alan;
    if (kendi) li.kendiKaydi = performance.now();
    else if (yaziyor) return;
    // Kuyrukta düzenleme varken satır onu gösterir, okur sunucudakini görmedi: taban düzenlemeninki kalır.
    // Reddedildiyse 0: buradan ezemez, sözlükte seçer.
    const son = kuyruk.sonIslem(slug, kaynak);
    surum = !son ? kayit?.surum ?? 0 : son.durum === "hata" ? 0 : son.taban_surum ?? surum;
    if (yaziyor) return;
    // Bekleyen düzenleme sunucudaki değerin üstünde görünür.
    const { terms } = kuyruk.bindir(slug, kayit === null ? {} : { [kaynak]: kayit ? kayit.target : alan.value });
    const deger = terms[Object.keys(terms).find((s) => anahtarla(s) === anahtarla(kaynak))];
    silindiIsaretle(deger === undefined);
    if (deger !== undefined) alan.value = deger;
    basligiYaz(alan.value);
  };
  alan.disabled = sil.disabled = !!slug;

  li.append(ad, ok, alan, sil);
  if (slug) tazelemeyiPlanla(); // bekleyen/hatalı kayıt rozeti
  return li;
}


export function emptyChapterCard(entry) {
  const card = document.createElement("div");
  card.className = "empty-card reader-error-card";
  card.style.position = "static";
  card.style.margin = "2rem auto";
  const title = document.createElement("div");
  title.className = "error-title";
  title.textContent = "Bölüm Boş";
  const desc = document.createElement("p");
  desc.textContent = "Bu bölümün çeviri metni boş veya çok kısa geldi. Çeviri başarısız olmuş olabilir.";
  const actions = document.createElement("div");
  actions.className = "error-actions";
  const btn = document.createElement("button");
  btn.className = "primary-btn";
  // Burada sorun ÇEVİRİ değil KAYNAK olabilir (site yarım/bozuk sayfa vermiş) →
  // indirmeyi zorla. Etiket bunu söylüyor: bu yol siteye iner, yavaştır.
  btn.textContent = "Siteden Yeniden Çek";
  btn.addEventListener("click", () => retranslateChapter(entry, true));
  actions.appendChild(btn);
  card.append(title, desc, actions);
  return card;
}

/* ---------- prefetch: sonraki bölümü sessizce ısıt ---------- */
export const PREFETCH_YOKLAMA_MS = 5000;
export const PREFETCH_YOKLAMA_EN_COK_MS = 30000;
export const PREFETCH_YOKLAMA_MAX = 23; // aralık açılarak toplam ~10 dk

export function prefetchNext(entry) {
  const u = entry && entry.nextUrl;
  if (!u || !/^https?:\/\//.test(u) || prefetched.has(u)) return;
  prefetched.add(u);
  isitVeKaydet(u, PREFETCH_YOKLAMA_MAX);
}

// Isıtma POST'u bölümü sunucuda hazırlar ama telefona içerik göndermez; hazır olunca
// bir GET atılır ve SW onu önbelleğe yazar. Sabit gecikme yerine YOKLAMA kullanılır:
// çeviri süresi oynak (ölçüm 2026-08-31: aynı kitapta 45 sn ve 15,7 sn). Erken atılan
// GET, prefetch'in bitmesini beklemek yerine ikinci bir çeviri tetikleyebilirdi.
// Yoklama POST'u güvenle tekrarlanır: uç `_PREFETCH_INFLIGHT` ile aynı url için ikinci
// işi başlatmaz, yalnız "hazır mı" der (DB araması).
export async function isitVeKaydet(url, kalanDeneme, bekleme = PREFETCH_YOKLAMA_MS) {
  let veri;
  try {
    const r = await fetch("/api/prefetch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    veri = await r.json();
  } catch {
    // Çevrimdışı / sunucu yeniden başlıyor: VAZGEÇME, deneme hakkıyla yoklamaya devam et.
    // Vaka #1043 (2026-10-19): ısıtma sürerken sunucu yeniden başladı, iş parçacığı
    // öldü; yoklama ilk hatada durduğu için bölüm bir daha istenmedi ve okur
    // çevirinin tamamını baştan bekledi. Sonraki POST işi yeniden kuyruğa koyar.
    veri = null;
  }
  if (veri && veri.cached) {
    await warmOffline(url);
    return;
  }
  if (kalanDeneme > 0) {
    const sonraki = Math.min(bekleme * 1.5, PREFETCH_YOKLAMA_EN_COK_MS);
    setTimeout(() => isitVeKaydet(url, kalanDeneme - 1, sonraki), bekleme);
  }
}

/* ---------- akış sonu: sonraki bölümü otomatik ekle (IntersectionObserver) ---------- */
export function ensureBottomSentinel() {
  let s = el("streamEnd");
  if (!s) {
    s = document.createElement("div");
    s.id = "streamEnd";
    s.className = "stream-end";
  }
  el("readerBody").appendChild(s); // her zaman en sona
  updateEndCard();
  if (bottomObserver) bottomObserver.disconnect();
  bottomObserver = null;
  // Sonsuz okuma kapalıysa gözlemci HİÇ kurulmaz: bölüm sonunda akış büyümez,
  // devam elle olur (updateEndCard "SONRAKİ BÖLÜM →" düğmesini çizer).
  if (!settings.infinite) return;
  bottomObserver = new IntersectionObserver(
    (entries) => {
      if (entries.some((en) => en.isIntersecting)) maybeAppendNext();
    },
    { rootMargin: "800px 0px" } // görünmeden ~800px önce hazırla (dikişsiz akış)
  );
  bottomObserver.observe(s);
}

// Ayar değişince (sonsuz okuma aç/kapa) akışın sonunu yeniden kur: gözlemci
// kurulur/kaldırılır ve bitiş kartı doğru düğmeye döner.
export function refreshStreamEnd() {
  if (views.reader.hidden || !stream.length) return;
  ensureBottomSentinel();
}

// Akışın sonuna göre uygun kartı göster: next varsa "hazırlanıyor" ipucu (gözlemci
// birazdan ekler); web bölümü ama next yok → "SONRAKINI WEB'DEN GETİR"; sentetik/son
// → "— Son bölüm —".
export function updateEndCard() {
  const s = el("streamEnd");
  if (!s || !stream.length) return;
  const last = stream[stream.length - 1];
  // Hedef: zincirin next'i ya da (o kitapta çevrilmemişse) listedeki sıradaki bölüm.
  const target = pickNextTarget(last);
  const mangaContinue = !target && last.isManga && last.bookSlug && !mangaNextExhausted;
  s.replaceChildren();
  s.className = "stream-end";
  if (!settings.infinite && (target || mangaContinue)) {
    // Sonsuz okuma KAPALI: bölüm sonu bir duraktır, devam elle.
    const btn = document.createElement("button");
    btn.className = "primary-btn stream-cta";
    btn.textContent = "SONRAKİ BÖLÜM →";
    btn.addEventListener("click", () => goNextManual(btn));
    s.appendChild(btn);
  } else if (target || mangaContinue) {
    const d = document.createElement("div");
    d.className = "stream-hint";
    d.textContent = "Sonraki bölüm hazırlanıyor…";
    s.appendChild(d);
  } else if (/^https?:\/\//.test(last.url || "")) {
    const btn = document.createElement("button");
    btn.className = "primary-btn stream-cta";
    btn.textContent = "SONRAKINI WEB'DEN GETİR";
    btn.addEventListener("click", () => discoverNextForLast(btn));
    s.appendChild(btn);
  } else {
    const d = document.createElement("div");
    d.className = "stream-end-note";
    d.textContent = "— Son bölüm —";
    s.appendChild(d);
  }
}

export async function maybeAppendNext() {
  if (streamBusy || !stream.length || !settings.infinite) return;
  const last = stream[stream.length - 1];
  if (last.translating) return; // sayfa çevriliyorsa sıradakini bekle
  streamBusy = true;
  const nesil = akisNesli;
  let ok = false;
  let bekleme = null;
  let targetUrl = null;
  const s = el("streamEnd");
  try {
    // Zincir + bölüm listesi (liste ilk kullanımda çekilir; çevrimdışıysa SW verir).
    await ensureChapterList(last.bookSlug);
    if (nesil !== akisNesli) return; // akış sıfırlandı: eski kitabın devamı yazılmaz
    targetUrl = pickNextTarget(last);
    // Sıradaki bölüm yok ama manga'nın site'de devamı olabilir → otomatik devam.
    const mangaContinue =
      !targetUrl && last.isManga && last.bookSlug && !mangaNextExhausted;
    if (!targetUrl && !mangaContinue) return; // finally streamBusy'yi bırakır
    s.replaceChildren();
    const load = document.createElement("div");
    load.className = "stream-loading";
    const ac = new AbortController();
    const iptal = iptalDugmesi(targetUrl, ac);
    const yukYaz = (m) => {
      load.innerHTML = `<span class="loading-spinner" aria-hidden="true"></span> ${escapeHtml(m)} `;
      load.append(iptal);
    };
    yukYaz("Sonraki bölüm yükleniyor…");
    s.appendChild(load);
    bekleme = beklemeBaslat(load); // önden istenir: okur bölümün sonuna varana dek bekleme sayılmaz
    if (mangaContinue) {
      // Site'den SONRAKİ bölümü çek + zincire ekle (novel sonsuz okumanın manga karşılığı).
      const cont = await fetch("/api/manga/continue", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ slug: last.bookSlug }),
      }).then((r) => r.json());
      if (nesil !== akisNesli) return;
      if (!cont.available || !cont.first_url) {
        mangaNextExhausted = true; // son bölüm / devam yok → bir daha deneme
        s.replaceChildren();
        updateEndCard();
        return; // finally streamBusy'yi bırakır
      }
      targetUrl = cont.first_url;
      last.nextUrl = targetUrl; // JS zincirini bağla (aynı bölümü tekrar tetikleme)
      if (!cont.has_next) mangaNextExhausted = true; // bu son bölümdü
    }
    // track=false: önden eklenen bölüm okunmuş sayılmaz → konumu ilerletmez.
    const data = await fetchChapterData(targetUrl, false, false, false, ac.signal)
      .finally(canliDurumIzle(targetUrl, yukYaz, "Sonraki bölüm yükleniyor…"));
    if (nesil !== akisNesli) return;
    gecisiBildir(targetUrl, data);
    const entry = buildChapterEntry(targetUrl, data);
    stream.push(entry);
    el("readerBody").insertBefore(entry.el, s);
    updateEndCard();
    updateActiveChapter();
    prefetchNext(entry);
    ok = true;
  } catch (err) {
    if (nesil !== akisNesli) return;
    // D-B8: dikiş hatası → tam-ekran kart DEĞİL, ince satır-içi bant + TEKRAR DENE.
    s.replaceChildren();
    const band = document.createElement("div");
    band.className = "stitch-error";
    const msg = document.createElement("span");
    msg.textContent = err && err.errorClass === "Iptal" ? "Çeviri iptal edildi." : "Sonraki bölüm yüklenemedi.";
    const retry = document.createElement("button");
    retry.className = "pill";
    retry.textContent = "TEKRAR DENE";
    retry.addEventListener("click", () => {
      updateEndCard();
      maybeAppendNext();
    });
    band.append(msg, retry);
    s.appendChild(band);
  } finally {
    bekleme?.(nesil === akisNesli && last.bookSlug, targetUrl);
    // Akış sıfırlandıysa yeni akışın kendi uçuşu olabilir: onun meşgul bayrağına dokunma.
    if (nesil !== akisNesli) return;
    streamBusy = false;
    // Kısa bölümlerde (PDF sayfası) sentinel margin İÇİNDE kalabilir; IntersectionObserver
    // kenar-tetiklemeli olduğundan yeniden ateşlenmez ve akış "hazırlanıyor"da takılır.
    // Yeniden gözlemle → hâlâ görünürdeyse gözlemci tekrar tetikler, sonraki eklenir.
    // Görsel yüksekliği önden ayrıldığından (img width/height) sentinel gerçekten kayar,
    // sonsuz döngü olmaz. Yalnız BAŞARIDA (kalıcı hatada TEKRAR DENE'yi döngüye sokma).
    if (ok && bottomObserver) {
      const sen = el("streamEnd");
      if (sen) {
        bottomObserver.unobserve(sen);
        bottomObserver.observe(sen);
      }
    }
  }
}

/* Sonsuz okuma KAPALIYKEN "SONRAKİ BÖLÜM →": bölümü akışa eklemek yerine TEMİZ bir
   sayfa olarak açar (baştan başlar, bellek şişmez). history'ye replace ile yazılır —
   geri tuşu bölüm bölüm geri sarmaz, okuyucudan çıkar (akış modundaki davranışın
   aynısı). Manga zincir sonundaysa önce site'den sonraki bölümü çekmek gerekir. */
export async function goNextManual(btn) {
  if (isNavigating || streamBusy) return;
  const last = stream[stream.length - 1];
  if (!last) return;
  await ensureChapterList(last.bookSlug);
  let target = pickNextTarget(last);
  if (!target) {
    if (!(last.isManga && last.bookSlug && !mangaNextExhausted)) return;
    btn.disabled = true;
    btn.textContent = "Sonraki bölüm getiriliyor…";
    try {
      const cont = await fetch("/api/manga/continue", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ slug: last.bookSlug }),
      }).then((r) => r.json());
      if (!cont.available || !cont.first_url) {
        mangaNextExhausted = true;
        updateEndCard();
        return;
      }
      target = cont.first_url;
    } catch {
      btn.disabled = false;
      btn.textContent = "SONRAKİ BÖLÜM →";
      return;
    }
  }
  navigate({ view: "reader", url: target }, true);
}

// "Sonrakini web'den getir": son bölümün sayfasını çekip next'ini öğrenir (çeviri
// yakmaz, E-3); bulursa akışa ekler. Site engelliyse kullanıcıyı bilgilendirir.
export async function discoverNextForLast(btn) {
  const last = stream[stream.length - 1];
  if (!last) return;
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Aranıyor…";
  try {
    const res = await fetch("/api/chapter/refresh-nav", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: last.url }),
    });
    if (!res.ok) throw new Error();
    const data = await res.json();
    if (data.next_url) {
      last.nextUrl = data.next_url;
      updateEndCard();
      // Sonsuz okuma kapalıyken akış büyümez: kullanıcı düğmeye bastı, bölümü aç.
      if (settings.infinite) maybeAppendNext();
      else navigate({ view: "reader", url: data.next_url }, true);
    } else {
      btn.disabled = true;
      btn.textContent = "SON BÖLÜM";
    }
  } catch {
    btn.disabled = false;
    btn.textContent = orig;
    alert("Sonraki bölüm bulunamadı — site engelli olabilir. Kitap görünümünden 'BÖLÜM EKLE' ile metni de yapıştırabilirsiniz.");
  }
}

/* ---------- akış başı: önceki bölümü kaydırma-sabitlemeli ekle ---------- */
export function ensureTopCard() {
  const first = stream[0];
  const body = el("readerBody");
  let t = el("streamTop");
  if (first && first.prevUrl) {
    if (!t) {
      t = document.createElement("button");
      t.id = "streamTop";
      t.className = "stream-top";
      t.textContent = "↑ ÖNCEKİ BÖLÜM";
      t.addEventListener("click", () => prependPrev(t));
    }
    if (body.firstChild !== t) body.insertBefore(t, body.firstChild);
    t.hidden = false;
    t.disabled = false;
    t.textContent = "↑ ÖNCEKİ BÖLÜM";
  } else if (t) {
    t.remove();
  }
}

export async function prependPrev(btn) {
  if (streamBusy) return;
  const first = stream[0];
  if (!first || !first.prevUrl) return;
  streamBusy = true;
  const nesil = akisNesli;
  btn.textContent = "Yükleniyor…";
  btn.disabled = true;
  const beforeH = document.documentElement.scrollHeight;
  try {
    // track=false: geri eklenen bölüm de konumu ilerletmez (aktif = okunan).
    const data = await fetchChapterData(first.prevUrl, false, false);
    if (nesil !== akisNesli) return; // bu arada başka bölüm açıldı
    const entry = buildChapterEntry(first.prevUrl, data);
    stream.unshift(entry);
    // Üst kart ile eski ilk bölüm arasına ekle → yeni ilk bölüm olur.
    el("readerBody").insertBefore(entry.el, btn.nextSibling);
    // Kaydırma sabitleme: eklenen yükseklik kadar aşağı it (görsel sıçrama olmasın).
    const delta = document.documentElement.scrollHeight - beforeH;
    window.scrollTo(0, window.scrollY + delta);
    ensureTopCard();
    prefetchNext(entry);
    updateActiveChapter();
  } catch (err) {
    if (nesil !== akisNesli) return;
    btn.disabled = false;
    btn.textContent = "↑ ÖNCEKİ BÖLÜM";
    alert("Önceki bölüm yüklenemedi.");
  } finally {
    if (nesil === akisNesli) streamBusy = false;
  }
}

// Aktif bölümü yeniden çevir (Ayarlar → "Bu bölüm"). Ayraç korunur, gövde yeniden çizilir.
export async function retranslateChapter(entry, refetch = false) {
  const btn = el("retranslate");
  const orig = btn.innerHTML;
  const durdur = canliDurumIzle(entry.url, (m) => {
    btn.innerHTML = `<span class="loading-spinner" aria-hidden="true"></span> ${escapeHtml(m)}`;
  }, refetch ? "Siteden çekiliyor…" : "Çevriliyor…");
  const ac = new AbortController();
  const iptal = iptalDugmesi(entry.url, ac);
  btn.after(iptal);
  btn.disabled = true;
  try {
    const data = await fetchChapterData(entry.url, true, true, refetch, ac.signal);
    entry.nextUrl = data.next_url || entry.nextUrl;
    entry.title = data.title || entry.title;
    Object.assign(entry, kunyeAlanlari(data)); // künye YENİ çeviriyi anlatsın
    if (data.content_type === "html") {
      entry.html = data.translation || "";
      entry.loaded = true;
      renderHtmlContent(entry);
    } else {
      entry.paras = (data.translation || "").split(/\n\n+/).map((p) => p.trim()).filter(Boolean);
      entry.source = data.source ? data.source.split(/\n\n+/).map((p) => p.trim()) : [];
      if (entry.paras.length) {
        entry.empty = false;
        entry.loaded = true;
        renderParagraphs(entry, "");
      }
    }
    if (entry.url === activeUrl) el("readerChapter").textContent = entry.title || "Bölüm";
    gecisiBildir(entry.url, data);
  } catch (err) {
    if (err && err.errorClass === "Iptal") bildir("Çeviri iptal edildi.");
    else alert("Yeniden çevrilemedi: " + (err.message || err));
  } finally {
    durdur();
    iptal.remove();
    btn.innerHTML = orig;
    btn.disabled = false;
  }
}

/* Seçilen model çeviremeyip zincirde aşağı inildiyse SÖYLE (2026-12-11 kullanıcı: Gemma
   seçiliyken 3.6 Flash çevirdi, ekranda hiçbir şey yazmadı). Okuma, ön çeviri ve yeniden
   çevirmede aynı kural: her ÇEVİRİ için bir kez (url + çeviri zamanı hatırlanır); önden
   çevrilmiş bölümde bildirim o bölüme gelince çıkar. Neden künye rozetiyle aynı uçtan. */
const GECIS_GORULEN = "novellink-gecis-bildirildi";
const GECIS_TAZELIK_SN = 6 * 3600;
async function gecisiBildir(url, data) {
  const zaman = data && data.ceviri_zamani;
  if (!zaman || Date.now() / 1000 - zaman > GECIS_TAZELIK_SN) return;
  const anahtar = `${url}|${zaman}`;
  let gorulen = [];
  try { gorulen = JSON.parse(localStorage.getItem(GECIS_GORULEN) || "[]"); } catch { gorulen = []; }
  if (gorulen.includes(anahtar)) return;
  localStorage.setItem(GECIS_GORULEN, JSON.stringify([...gorulen, anahtar].slice(-200)));
  try {
    const r = await fetch(`/api/settings/api-neden?url=${encodeURIComponent(url)}`, { cache: "no-store" });
    const j = r.ok ? await r.json() : null;
    if (j && j.durum === "gecis" && j.nedenler.length) {
      const no = data.chapter_no ? `Bölüm ${data.chapter_no}: ` : "";
      bildir(`${no}seçtiğin model çeviremedi, ${modelAdlari(j.bolum_modeli)} ile çevrildi. ${j.nedenler[j.nedenler.length - 1]}`,
        { sure: 15000 });
    }
  } catch { /* bildirim yalnız bilgi: ağ hatası çeviriyi etkilemez */ }
}

/* ---------- çift-tık/çift-dokunma: paragrafın İngilizce orijinali ----------
   Tek tık okuyucuda bir şey yapmaz; 350ms içinde aynı paragrafa ikinci tık =
   çift-tık (masaüstü + mobil tek mantık). Açıksa kapatır (toggle). */
export let lastTapIdx = -1;
export let lastTapUrl = null;
export let lastTapAt = 0;

export function onParaTap(e) {
  const p = e.target.closest("#readerBody article.chapter p[data-idx]");
  if (!p) return;
  const idx = Number(p.dataset.idx);
  const url = p.closest("article.chapter").dataset.url;
  const now = Date.now();
  if (idx === lastTapIdx && url === lastTapUrl && now - lastTapAt < 350) {
    lastTapIdx = -1;
    lastTapUrl = null;
    lastTapAt = 0;
    toggleSource(p, idx, url);
  } else {
    lastTapIdx = idx;
    lastTapUrl = url;
    lastTapAt = now;
  }
}

// Kaynak (İngilizce orijinal) bölüm-yereldir: dokunulan paragrafın ait olduğu bölümün
// source dizisinden okunur (aktif bölüm değil — akışta hangi paragrafa dokunulduysa o).
export function toggleSource(p, idx, url) {
  const sib = p.nextElementSibling;
  if (sib && sib.classList.contains("source-line")) {
    // Satırın ardındaki öneri düğmesi (Ö2) satırla birlikte kapanır.
    if (sib.nextElementSibling?.classList.contains("paragraf-oneri-kaynak")) {
      sib.nextElementSibling.remove();
    }
    sib.remove(); // ikinci çift-tık → kapat
    return;
  }
  const entry = entryFor(url);
  if (entry && entry.source[idx]) {
    insertSourceLine(p, entry.source[idx], "");
  } else {
    loadSourceForChapter(p, idx, url); // eski bölüm: kaynak yok → bir kez yükselt
  }
}

export function insertSourceLine(p, text, extraClass) {
  const div = document.createElement("div");
  div.className = "source-line" + (extraClass ? " " + extraClass : "");
  div.textContent = text;
  p.after(div);
  // Ö2: kaynağı açılan paragrafı tek başına yeniden çevirme önerisi (yükleniyor
  // satırında değil, gerçek kaynakta). Satırın İÇİNE değil ARDINA konur: satırın
  // metni İngilizce kaynağın kendisi kalmalı (arama ve testler onu okuyor).
  const url = p.closest("article.chapter")?.dataset.url;
  if (!extraClass && url && p.dataset.idx != null) {
    const oneri = oneriDugmesi(url, Number(p.dataset.idx), "yeniden");
    oneri.classList.add("paragraf-oneri-kaynak");
    div.after(oneri);
  }
  return div;
}

// Hizalı İngilizce yok (paragraf eşleşmesi kurulamamış ya da eski bölüm). Sunucu artık
// sessizce yeniden çevirmiyor (2026-12-14, 2167): okur isterse yeniden çeviriyi kendisi başlatır.
function kaynakYokSatiri(p, entry) {
  const satir = insertSourceLine(
    p, "Bu bölümde paragrafların İngilizce eşleşmesi yok. Yeniden çevrilirse kurulur (2–3 dk sürebilir).",
    "source-empty");
  if (!entry) return;
  const b = document.createElement("button");
  b.type = "button";
  b.className = "pill kaynak-yeniden-cevir";
  b.textContent = "Bölümü yeniden çevir";
  b.addEventListener("click", () => {
    satir.remove();
    b.remove();
    bildir("Bölüm yeniden çevriliyor; bitince metin yenilenir.");
    retranslateChapter(entry);
  });
  satir.after(b);
}

export async function loadSourceForChapter(p, idx, url) {
  if (!url || sourceLoading) return;
  sourceLoading = true;
  const note = insertSourceLine(p, "İngilizce getiriliyor…", "source-loading");
  try {
    const res = await fetch(`/api/chapter?url=${encodeURIComponent(url)}&source=1&track=0`);
    if (!res.ok) throw new Error();
    const data = await res.json();
    const src = data.source ? data.source.split(/\n\n+/).map((s) => s.trim()) : [];
    const entry = entryFor(url);
    if (entry) entry.source = src;
    note.remove();
    if (src[idx]) insertSourceLine(p, src[idx], "");
    else kaynakYokSatiri(p, entry);
  } catch {
    note.textContent = "İngilizce getirilemedi.";
    note.classList.add("source-empty");
  } finally {
    sourceLoading = false;
  }
}

export function appendHighlighted(p, text, q) {
  paragrafCiz(p, text, null, q);
}

// Paragrafı (varsa) öbek span'leri ve arama vurgusuyla kur. Hesap saf
// `obek-yardimci.js`'te; öbek sınırını aşan eşleşme iki `mark` olur, aynı
// `data-eslesme` ile (bölüm içi arama sayacı onu tek sayar).
export function paragrafCiz(p, metin, sinirlar, q) {
  let span = null;
  let spanSira = null;
  for (const x of parcalar(metin, sinirlar, q)) {
    let dugum;
    if (x.eslesme !== null) {
      dugum = document.createElement("mark");
      dugum.dataset.eslesme = String(x.eslesme);
      dugum.textContent = x.t;
    } else {
      dugum = document.createTextNode(x.t);
    }
    if (x.obek === null) {
      span = null;
      p.appendChild(dugum);
      continue;
    }
    if (!span || spanSira !== x.obek) {
      span = document.createElement("span");
      span.className = "obek";
      spanSira = x.obek;
      p.appendChild(span);
    }
    span.appendChild(dugum);
  }
}

/* ---------- öbek modu (hızlı okuma planı Adım C) ----------
   Sabit boylu öbekler (2-6 sözcük); boy, alt çubuktaki öbek kumandasıyla okurken
   büyütülür. Mod ya da boy değişince görünen bölümler yeniden çizilir ve okuma konumu
   ekrandaki ilk paragrafa göre korunur. */
function aktifAramaSorgusu(e) {
  return !el("findBar").hidden && e === activeEntry() ? el("findInput").value.trim() : "";
}

function konumKoruyarak(ciz) {
  const a = activeEntry();
  let capa = null;
  let ust = 0;
  if (a && a.el) {
    const cizgi = readerBarBottom();
    capa = [...a.el.querySelectorAll("p[data-idx]")].find((p) => p.getBoundingClientRect().bottom > cizgi);
    if (capa) ust = capa.getBoundingClientRect().top;
  }
  ciz();
  if (capa) {
    const yeni = a.el.querySelector(`p[data-idx="${capa.dataset.idx}"]`);
    if (yeni) window.scrollBy(0, yeni.getBoundingClientRect().top - ust);
  }
}

function hepsiniYenidenCiz() {
  konumKoruyarak(() => {
    for (const e of stream) {
      if (e.loaded && !e.html && !e.empty && e.el && Array.isArray(e.paras)) renderParagraphs(e, aktifAramaSorgusu(e));
    }
  });
  // Öbekler yeniden kuruldu: kılavuz ekrandaki ilk öbekten sürer.
  kilavuzSpan = null;
  if (kilavuz) {
    clearTimeout(kilavuz.zaman);
    kilavuzAdim();
  } else {
    cizgiBekleyen();
  }
}

// Kılavuz durmuşken çizgi okunacak öbekte bekler (öbek modu kapalıysa gizli).
function cizgiBekleyen() {
  if (!settings.obekModu) {
    el("obekCizgi").hidden = true;
    return;
  }
  if (!kilavuzSpan || !kilavuzSpan.isConnected) kilavuzSpan = ilkGorunenObek();
  cizgiYerlestir(kilavuzSpan);
}

/* Kılavuz çizgi (kullanıcı isteği 2026-11-08: "öbek altına çizgi atalım ve okuma hızına
   göre bu öbekler altındaki çizgi kayarak devam etsin"): tek bir çizgi okuma hızıyla
   (harf/dk, kaydırmayla aynı `kaydirmaHizi`) öbekten öbeğe kayar; çizgi ekranın altına
   yaklaşınca sayfa kendiliğinden kayar. Metne dokunmak, diyalog ya da gizlenen sekme
   duraklatır. Bu okumalar hız ölçümünde tempo sayılır. */
let kilavuz = null; // { span, zaman } — akıyorsa zamanlayıcı
let kilavuzSpan = null;

export function obekKilavuzAkiyor() {
  return !!kilavuz;
}

function kilavuzHizi() {
  return hizSinirla(settings.kaydirmaHizi || (kisiselHdk() ? kisiselHdk() * 1.1 : 1600));
}

function cizgiYerlestir(span) {
  const c = el("obekCizgi");
  if (!span || !span.isConnected) {
    c.hidden = true;
    return;
  }
  const kutular = span.getClientRects();
  const r = kutular[kutular.length - 1] || span.getBoundingClientRect();
  c.hidden = false;
  c.style.width = `${Math.max(8, r.width)}px`;
  c.style.transform = `translate(${r.left + window.scrollX}px, ${r.bottom + window.scrollY + 2}px)`;
}

function tumObekler() {
  return [...document.querySelectorAll("#readerBody article.obekli span.obek")];
}

function ilkGorunenObek() {
  const cizgi = readerBarBottom();
  return tumObekler().find((s) => s.getBoundingClientRect().top >= cizgi) || null;
}

function kilavuzAdim() {
  if (!kilavuz) return;
  if (document.visibilityState !== "visible" || document.querySelector("dialog[open]")) {
    kilavuz.zaman = setTimeout(kilavuzAdim, 400); // bekle, ilerleme
    return;
  }
  const liste = tumObekler();
  let i = kilavuzSpan ? liste.indexOf(kilavuzSpan) : -1;
  if (i < 0) {
    kilavuzSpan = ilkGorunenObek();
  } else if (i + 1 < liste.length) {
    kilavuzSpan.classList.add("okundu"); // gölge modunda soluklaşır
    kilavuzSpan = liste[i + 1];
  } else {
    obekKilavuzDurdur(); // akışın sonu: sonraki bölüm eklenince okur yeniden başlatır
    return;
  }
  if (!kilavuzSpan) return obekKilavuzDurdur();
  cizgiYerlestir(kilavuzSpan);
  const r = kilavuzSpan.getBoundingClientRect();
  if (r.bottom > window.innerHeight * 0.62) {
    window.scrollBy({ top: r.top - window.innerHeight * 0.35, behavior: "smooth" });
    setTimeout(() => cizgiYerlestir(kilavuzSpan), 350);
  }
  const harf = kilavuzSpan.textContent.replace(/\s+/g, "").length;
  kilavuz.zaman = setTimeout(kilavuzAdim, obekSuresiMs(harf, kilavuzHizi()));
}

export function obekKilavuzBaslat() {
  if (kilavuz) return;
  if (otoKaydirAkiyor()) otoKaydirKapat(); // iki ayrı tempo aynı anda akmaz
  if (!settings.obekModu) obekModuDegistir(true);
  if (kilavuzSpan && !kilavuzSpan.isConnected) kilavuzSpan = null;
  kilavuz = { zaman: 0 };
  okumaHiziEtkinlik(); // okur başlattı: ekranda
  obekKumandaCiz();
  if (kilavuzSpan) {
    cizgiYerlestir(kilavuzSpan);
    const harf = kilavuzSpan.textContent.replace(/\s+/g, "").length;
    kilavuz.zaman = setTimeout(kilavuzAdim, obekSuresiMs(harf, kilavuzHizi()));
  } else {
    kilavuzAdim();
  }
}

export function obekKilavuzDurdur() {
  if (kilavuz) clearTimeout(kilavuz.zaman);
  kilavuz = null;
  obekKumandaCiz();
}

function obekGorunumDegistir(anahtar) {
  settings[anahtar] = !settings[anahtar];
  saveSettings();
  obekKumandaCiz();
  // Sınıf değişimi yeterli; satır kırılımı değiştiği için konum korunarak uygulanır.
  konumKoruyarak(() => {
    for (const art of document.querySelectorAll("#readerBody article.obekli")) {
      art.classList.toggle("blok", !!settings.obekBlok);
      art.classList.toggle("golge", !!settings.obekGolge);
    }
  });
}

function obekHiziDegistir(yon) {
  settings.kaydirmaHizi = hizAdimi(kilavuzHizi(), yon);
  saveSettings();
  obekKumandaCiz();
}

function obekKumandaCiz() {
  const acik = !!settings.obekModu;
  const boy = obekBoyuSinirla(settings.obekBoyu);
  const b = el("altObek");
  if (b) b.setAttribute("aria-pressed", String(acik));
  el("obekBoyu").textContent = String(boy);
  el("obekKucult").disabled = boy <= OBEK_EN_KUCUK;
  el("obekBuyut").disabled = boy >= OBEK_EN_BUYUK;
  const e = activeEntry();
  el("obekHiz").textContent = String(sozcukDk(kilavuzHizi(), e && e.harf, e && e.sozcuk));
  const oynat = el("obekOynat");
  oynat.innerHTML = kilavuz
    ? '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="5" width="3.6" height="14" rx="1"/><rect x="13.9" y="5" width="3.6" height="14" rx="1"/></svg>'
    : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.2v13.6a.8.8 0 0 0 1.2.7l10.6-6.8a.8.8 0 0 0 0-1.4L9.2 4.5A.8.8 0 0 0 8 5.2z"/></svg>';
  oynat.setAttribute("aria-label", kilavuz ? "Kılavuzu duraklat" : "Kılavuzu başlat");
  oynat.setAttribute("aria-pressed", String(!!kilavuz));
  el("obekBlok").setAttribute("aria-pressed", String(!!settings.obekBlok));
  el("obekGolge").setAttribute("aria-pressed", String(!!settings.obekGolge));
  if (!acik) el("obekCizgi").hidden = true;
}

function obekKumandaGoster(goster) {
  el("obekKumanda").hidden = !goster;
  document.body.classList.toggle("obek-ayarliyor", goster);
}

export function obekModuDegistir(acik) {
  if (!!settings.obekModu === !!acik) return;
  if (!acik) {
    obekKilavuzDurdur();
    kilavuzSpan = null;
  }
  settings.obekModu = !!acik;
  saveSettings();
  okumaHiziKarisik(); // mod oturum ortasında değişti: bu bölüm ölçülmez
  obekKumandaCiz();
  hepsiniYenidenCiz();
}

export function obekBoyuDegistir(yon) {
  const yeni = obekBoyuSinirla(obekBoyuSinirla(settings.obekBoyu) + yon);
  if (yeni === obekBoyuSinirla(settings.obekBoyu)) return;
  settings.obekBoyu = yeni;
  saveSettings();
  okumaHiziKarisik(); // boy oturum ortasında değişti
  obekKumandaCiz();
  if (settings.obekModu) hepsiniYenidenCiz();
}

/* ---------- bölümde arama ---------- */
export let findMatches = [];
export let findIndex = -1;
export let findTimer = null;

export function openFind() {
  el("findBar").hidden = false;
  el("findInput").focus();
}
// Arama AKTİF bölüme kapsanır (D-B9v2) — akıştaki tüm bölümleri taramaz.
export function closeFind() {
  el("findBar").hidden = true;
  el("findInput").value = "";
  findMatches = [];
  findIndex = -1;
  el("findCount").textContent = "";
  const e = activeEntry();
  if (e && e.loaded && !e.html) renderParagraphs(e, "");
}
export function runFind() {
  const q = el("findInput").value.trim();
  const e = activeEntry();
  if (!e || !e.loaded || e.html) return; // görsel içerikte (PDF/EPUB) arama yok
  renderParagraphs(e, q);
  // Öbek sınırını aşan eşleşme birden çok `mark` olur: aynı `data-eslesme` tek sayılır.
  const gorulen = new Set();
  findMatches = q ? Array.from(e.el.querySelectorAll("mark")).filter((m) => {
    const k = m.dataset.eslesme;
    if (k === undefined) return true;
    if (gorulen.has(`${m.closest("p")?.dataset.idx}:${k}`)) return false;
    gorulen.add(`${m.closest("p")?.dataset.idx}:${k}`);
    return true;
  }) : [];
  findIndex = findMatches.length ? 0 : -1;
  updateFindUI();
  focusMatch();
}
// Kitap içi aramadan gelinince: bölümde arama çubuğu kelimeyle açılır ve ilk eşleşmeye
// gidilir. Klavye açılmasın diye kutuya odaklanılmaz.
export function bolumdeAra(q) {
  el("findBar").hidden = false;
  el("findInput").value = q;
  runFind();
}
export function updateFindUI() {
  if (findMatches.length) {
    el("findCount").textContent = `${findIndex + 1}/${findMatches.length}`;
  } else {
    el("findCount").textContent = el("findInput").value.trim() ? "0" : "";
  }
}
export function focusMatch() {
  for (const m of findMatches) m.classList.remove("find-active");
  if (findIndex >= 0 && findMatches[findIndex]) {
    const m = findMatches[findIndex];
    m.classList.add("find-active");
    m.scrollIntoView({ block: "center", behavior: "smooth" });
    okumaHiziAtlama(); // aramayla gezilen bölüm ölçülmez
  }
}
export function cycleFind(dir) {
  if (!findMatches.length) return;
  findIndex = (findIndex + dir + findMatches.length) % findMatches.length;
  updateFindUI();
  focusMatch();
}

/* Olay kayıtları: modül yüklenirken DEĞİL, giriş noktası (`app.js`) sırayla
   çağırınca kurulur — döngüsel içe aktarmalarda yarım değerlendirilmiş bir
   modülün fonksiyonuna erken dokunulmasın. */
export function kur() {
  // Okurun kendi kaydı sunucuya ulaştı: künyedeki satırın gördüğü sürüm onunla ilerler.
  kuyrukDinle((olay, { islem, govde, taban, kod } = {}) => {
    if (!islem?.source) return;
    for (const li of document.querySelectorAll(".kunye .kunye-terim")) {
      if (li.dataset.sozlukSlug !== islem.slug ||
          anahtarla(li.dataset.sozlukKaynak) !== anahtarla(islem.source)) continue;
      if (olay === "gonderildi" && taban != null) {
        li.guncelle(islem.tur === "sil" ? null : { target: islem.target, ...govde?.kayit, surum: taban }, true);
      } else if (olay === "hata" && kod === 409 && !diyalogAcikMi("terimPaneli")) {
        const { hata } = kuyruk.sonIslem(islem.slug, islem.source) || {};
        bildir(`${islem.source} gönderilemedi, başka bir cihazda değişti; ${sunucudakiMetin(hata?.guncel)}. ` +
          "Hangisi kalsın, sözlükten seç.");
      }
    }
  });
  window.addEventListener("online", bekleyenOkumalariGonder);
  bekleyenOkumalariGonder();
  el("altHap").addEventListener("click", () => altOlay("hap"));
  el("altKapat").addEventListener("click", () => altOlay("kapat"));
  const altGit = (hedef) => {
    if (!hedef) return;
    altHal = "kapali"; // her bölüm kapalı başlar
    altCubukCiz();
    navigate(hedef, hedef.view === "reader");
  };
  el("altOnceki").addEventListener("click", () => {
    const e = activeEntry();
    altGit(e && e.prevUrl ? { view: "reader", url: e.prevUrl } : null);
  });
  el("altSonraki").addEventListener("click", () => {
    const e = activeEntry();
    const url = e ? pickNextTarget(e) : null;
    altGit(url ? { view: "reader", url } : null);
  });
  el("altBolumler").addEventListener("click", () => {
    const e = activeEntry();
    const slug = (e && e.bookSlug) || durum.currentBookSlug;
    altGit(slug ? { view: "book", slug } : null);
  });
  el("altSozluk").addEventListener("click", () => {
    const e = activeEntry();
    const slug = (e && e.bookSlug) || durum.currentBookSlug;
    altGit(slug ? { view: "glossary", slug } : null);
  });
  // Otomatik kaydırma: çubuk kapanır, yerini kaydırma kumandası alır.
  otoKaydirKur();
  okumaHiziKur({ aktifBolum: activeEntry, tempoAkiyor: () => otoKaydirAkiyor() || obekKilavuzAkiyor(),
    obekModu: () => (settings.obekModu ? obekBoyuSinirla(settings.obekBoyu) : 0),
    bolumBitti: tempoBolumuBitti });
  yoklamaKur({
    tempoDurdur: () => {
      if (otoKaydirAkiyor()) otoKaydirKapat();
      obekKilavuzDurdur();
    },
    etkinlik: okumaHiziEtkinlik,
    hizDegisti: () => {
      otoKaydirCiz();
      obekKumandaCiz();
    },
  });
  // Kılavuz akarken okuma tempo sayılır (hız ölçümü): iki tempo kaynağı tek işlevde.
  // Öbek kumandası: alt çubuğun yerini alır (kaydırma kumandası gibi); mod açılır.
  el("altObek").addEventListener("click", () => {
    altHal = "kapali";
    altCubukCiz();
    obekModuDegistir(true);
    obekKumandaGoster(true);
  });
  el("obekOynat").addEventListener("click", () => (kilavuz ? obekKilavuzDurdur() : obekKilavuzBaslat()));
  el("obekYavas").addEventListener("click", () => obekHiziDegistir(-1));
  el("obekBlok").addEventListener("click", () => obekGorunumDegistir("obekBlok"));
  el("obekGolge").addEventListener("click", () => obekGorunumDegistir("obekGolge"));
  el("obekHizli").addEventListener("click", () => obekHiziDegistir(1));
  // Metne dokunmak kılavuzu duraklatır (okur yeri elle düzeltecek ya da terime bakacak).
  el("readerBody").addEventListener("pointerdown", () => { if (kilavuz) obekKilavuzDurdur(); }, { passive: true });
  window.addEventListener("resize", () => cizgiYerlestir(kilavuzSpan));
  el("obekKucult").addEventListener("click", () => obekBoyuDegistir(-1));
  el("obekBuyut").addEventListener("click", () => obekBoyuDegistir(1));
  el("obekTamam").addEventListener("click", () => obekKumandaGoster(false));
  el("obekKapat").addEventListener("click", () => {
    obekModuDegistir(false);
    obekKumandaGoster(false);
  });
  new MutationObserver(() => {
    if (!el("readerView").hidden) return;
    obekKumandaGoster(false);
    obekKilavuzDurdur();
    kilavuzSpan = null;
    el("obekCizgi").hidden = true;
  }).observe(el("readerView"), { attributes: true, attributeFilter: ["hidden"] });
  obekKumandaCiz();
  el("altKaydir").addEventListener("click", () => {
    altHal = "kapali";
    altCubukCiz();
    obekKilavuzDurdur(); // iki ayrı tempo aynı anda akmaz
    otoKaydirBaslat();
  });
  // Ayarlar → "Bu bölüm — Yeniden çevir": AKTİF bölümü yerinde yeniden çevirir
  // (akışı sıfırlamaz — dikişler korunur).
  el("retranslate").addEventListener("click", () => {
    if (isNavigating) return;
    const e = activeEntry();
    if (e) retranslateChapter(e);
  });

  /* ---------- olaylar: okuyucu ---------- */
  // Sonsuz okuma v2: gezinme = kaydırma. Alt çubuk nav düğmeleri (SONRAKI/ÖNCEKİ) ve
  // yatay swipe kaldırıldı — sonraki bölüm akışa otomatik eklenir (gözlemci), önceki
  // akış başındaki kartla eklenir. Footer gizli (D-B9v2).
  el("readerBody").addEventListener("click", onParaTap); // çift-tık → İngilizce orijinal
  el("findBtn").addEventListener("click", () => {
    if (el("findBar").hidden) openFind();
    else closeFind();
  });
  el("findInput").addEventListener("input", () => {
    clearTimeout(findTimer);
    findTimer = setTimeout(runFind, 150);
  });
  el("findInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      cycleFind(e.shiftKey ? -1 : 1);
    } else if (e.key === "Escape") {
      closeFind();
    }
  });
  el("findNext").addEventListener("click", () => cycleFind(1));
  el("findPrev").addEventListener("click", () => cycleFind(-1));
  el("findClose").addEventListener("click", closeFind);

  /* ---------- kaydırma konumu dinleyicileri ---------- */
  window.addEventListener("scroll", onReaderScroll, { passive: true });
  window.addEventListener("pagehide", persistScroll);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") persistScroll();
  });

  // Statik ikonları SVG ile doldur (emoji yerine; aria-label butonda zaten var).
  el("findBtn").innerHTML = ICONS.search;
  el("settingsBtn").innerHTML = ICONS.sliders;
}
