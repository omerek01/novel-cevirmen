/* Terim paneli: sözlük ayrıntısı + okurken terim düzenleme + etkilenen bölümler.

   Belge kararı (2026-09-16): üç ayrı yüzey TEK bileşendir. Sözlük listesinde bir
   satıra dokunmak da, okurken metin seçip "+ SÖZLÜĞE EKLE"ye basmak da aynı paneli
   açar; eski hızlı ekleme penceresi yalnız kaynak + karşılık taşıyordu — koşul,
   köken ve "bu düzeltme hangi bölümleri etkiler" sorusu okuma akışının DIŞINDA
   kalıyordu ve pratikte hiç sorulmuyordu.

   Üç kural load-bearing:
     * Türkçe metinden yapılan seçim İngilizce kaynağı OTOMATİK DOLDURMAZ. Hizalı
       paragraf bir paragraf eşlemesidir, kelime hizalaması değil; adaylar gösterilir,
       kullanıcı seçer.
     * Kayıt durumu dürüsttür: kuyruğa yazılan değer "Cihazda bekliyor" der, sunucu
       onaylayınca "Sunucuya kaydedildi" olur.
     * Yeniden çevrilen bölüm telefonun Service Worker önbelleğinde de tazelenir;
       yoksa kullanıcı düzeltilmiş bölümün ESKİ kopyasını okumaya devam ederdi. */

import { bildir } from "./bildirim.js";
import { kopyayiYenile } from "./cevrimdisi.js";
import { diyalogAc, diyalogAcikMi, diyalogKapat } from "./diyalog.js";
import { durum, views } from "./durum.js";
import {
  activeEntry,
  entryFor,
  fetchChapterData,
  kunyeAlanlari,
  renderHtmlContent,
  renderParagraphs,
} from "./okuyucu.js";
import {
  fetchGlossary,
  fetchWithTimeout,
  flushGlossQueue,
  glossKosullarSonHal,
  ekAnlamlari,
  glossEkler,
  glossRows,
  glossTermsSonHal,
  kokeneGit,
  kuyruk,
  kuyrukDinle,
  listeyiTazele,
  overlayGloss,
  saveTerm,
  sozlukBellekte,
  sozluguIsit,
  spoilerParam,
  sunucudakiMetin,
  terimDurumu,
  terimSatiri,
  terimiSilGeriAlinabilir,
  yenidenSuz,
} from "./sozluk.js";
import { anahtarla } from "./sozluk-kuyruk.js";
import { DIGER, HER_YERDE, anlamlarDegisti, eksikSatir, oneriyiUygula, satirlardanKayit } from "./anlam-yardimci.js";
import { adayTerimler, cumleBul, sonucEtiketi, trimSecim } from "./terim-yardimci.js";
import { el } from "./temel.js";
import { turYoneticisiniBagla } from "./sozluk-turler.js";
import { kisiKutusuCiz } from "./kisi-fisi.js";

const PANEL = "terimPaneli";
const IS_YOKLAMA_MS = 3000;

/* Açık panelin bağlamı. `secim` yalnız okuyucudan açılınca dolar:
   { terim, kaynaktan, enParagraf, url, no }. */
let panel = null;
let durumDinleyici = null;

function yaz(id, metin) {
  const d = el(id);
  if (d) d.textContent = metin || "";
}

function kayitliAnahtar(terms, source) {
  const k = anahtarla(source);
  return Object.keys(terms).find((s) => anahtarla(s) === k) ??
    Object.keys(terms).find((s) => (glossEkler[s]?.yazimlar || []).some((y) => anahtarla(y) === k));
}

function gorunenSozluk(slug) {
  return overlayGloss(slug, glossTermsSonHal, glossKosullarSonHal);
}

/* ---------- açma ---------- */

export async function terimPaneliAc({ slug, source = "", secim = null, kitabaBak = false }) {
  if (!slug) return;
  panel = { slug, secim, kayitli: null, eskiKosul: "", eskiAnlamlar: [], ornek: null, gorulen: {} };
  formuSifirla();
  diyalogAc(PANEL);
  baglamiCiz();
  // Sözlük o kitap için hiç çekilmediyse (okuyucudan açılış) önce çekilir; çevrimdışı
  // ve önbelleksizse boş döner, panel yine çalışır (yazım kuyruğa gider).
  // Sözlük ekranı AYNI kitapla açıkken yeniden çekilmez: çevrimdışıyken boş yanıt
  // ekrandaki listenin tabanını silerdi.
  const listeHazir = !views.glossary.hidden && durum.currentBookSlug === slug;
  // Bellekteki sözlük (ya da seçimle başlamış ön yükleme) varsa panel BEKLEMEZ: kayıtlı mı
  // sorusu hemen yanıtlanır, sunucu kopyası arkada tazelenir (canlı ölçüm 2026-11-09:
  // 676 KB'lık çekim telefonda ~7 sn panelin hiçbir şey söylememesi demekti).
  let arkada = null;
  if (!listeHazir) {
    if (sozlukBellekte(slug)) {
      if (!sozlukBellekte(slug, ARKADA_TAZELEME_MS)) arkada = sozluguIsit(slug);
    } else {
      await sozluguIsit(slug);
    }
  }
  if (secim && !secim.kaynaktan && !secim.enParagraf && secim.url && secim.idx != null) {
    await kaynagiYukle(secim);
  }
  if (!panel || panel.slug !== slug || !diyalogAcikMi(PANEL)) return;
  baglamiCiz();
  adaylariCiz();
  const baslangic = source || (secim && secim.kaynaktan ? secim.terim : "");
  if (baslangic) kaynagiSec(baslangic, { oner: !!secim });
  else if (el("terimKaynak").value.trim()) tazeSozlukGeldi(slug); // liste yoldayken yazıldı
  else el("terimKaynak").focus();
  // İnceleme kartından "Kitaba bak": kayıtlı terimde bakış kendiliğinden başlar.
  if (kitabaBak && panel && panel.kayitli) kitabaBakIste();
  if (arkada) arkada.then(() => tazeSozlukGeldi(slug));
}

// Bu süreden yeni bellek kopyası tazelenmez (seçimle başlayan ön yükleme az önce çekti).
const ARKADA_TAZELEME_MS = 60000;

/* Arka plan tazelemesi bitti: aday çipleri yenilenir; yazılı terim bu arada başka
   cihazdan kaydedildiyse panel kayda geçer. Kayıtlı terimde kullanıcının girdisine dokunmaz.
   Henüz aranmamış (hâlâ yazılan) kaynakta da beklenir, alandan çıkınca aranır: yarım ada geçen
   panel sonunda o kaydı yeniden adlandırırdı ("Silver" › "Silver Crown"). */
function tazeSozlukGeldi(slug) {
  if (!panel || panel.slug !== slug || !diyalogAcikMi(PANEL)) return;
  adaylariCiz();
  const kaynak = el("terimKaynak").value.trim();
  if (kaynak && kaynak === panel.kaynak && !panel.kayitli && !panel.kaydetti &&
      kayitliAnahtar(gorunenSozluk(slug).terms, kaynak) !== undefined) {
    panel.kaynak = null; // aynı kaynak kısa devresini aş: kayıt yüklensin
    kaynagiSec(kaynak);
  }
}

function formuSifirla() {
  for (const id of ["terimKaynak", "terimKarsilik", "terimKosul"]) el(id).value = "";
  el("terimAynen").checked = false;
  el("terimKarsilik").disabled = false;
  el("terimSil").hidden = true;
  el("terimSonrasi").hidden = true;
  el("terimBuBolum").hidden = true;
  el("terimEtki").hidden = true;
  el("terimEtki").replaceChildren();
  el("terimGecmis").hidden = true;
  el("terimGecmis").replaceChildren();
  el("terimTur").value = "";
  el("terimEkler").hidden = true;
  el("terimGelismis").open = false;
  el("terimAnlamlar").replaceChildren();
  el("terimYazimYeni").value = "";
  yaz("terimEkDurum", "");
  el("terimKoken").hidden = true;
  el("terimKoken").replaceChildren();
  yaz("terimDurum", "");
  yaz("terimPaneli-baslik", "TERİM");
  oneriyiKapat();
  el("terimKitabaBak").hidden = true;
  notuGuncelle();
  durumuBirak();
}

function baglamiCiz() {
  const s = panel.secim;
  el("terimBaglam").hidden = !s;
  if (!s) return;
  yaz("terimSecilen", s.terim);
  el("terimSecilenSatir").hidden = !!s.kaynaktan;
  yaz(
    "terimEnParagraf",
    s.enParagraf || "Bu paragrafın İngilizce kaynağı yok — kaynak terimi elle yaz."
  );
  el("terimAdayBaslik").hidden = !!s.kaynaktan;
}

/* Okuyucu hizalı kaynağı bölüm yüklenirken getirmemiş olabilir (eski önbellek
   girdisi); çift dokunmadaki `loadSourceForChapter` ile aynı uç. */
async function kaynagiYukle(secim) {
  yaz("terimEnParagraf", "İngilizce getiriliyor…");
  try {
    const res = await fetch(`/api/chapter?url=${encodeURIComponent(secim.url)}&source=1&track=0`);
    if (!res.ok) throw new Error();
    const data = await res.json();
    const kaynak = data.source ? data.source.split(/\n\n+/).map((s) => s.trim()) : [];
    const entry = entryFor(secim.url);
    if (entry && kaynak.length) entry.source = kaynak;
    secim.enParagraf = kaynak[secim.idx] || "";
  } catch {
    secim.enParagraf = "";
  }
}

function adaylariCiz() {
  const kutu = el("terimAdaylar");
  kutu.replaceChildren();
  const s = panel.secim;
  if (!s || s.kaynaktan || !s.enParagraf) return;
  const { terms } = gorunenSozluk(panel.slug);
  for (const aday of adayTerimler(s.enParagraf, terms)) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip terim-aday" + (aday.kayitli ? " terim-aday-kayitli" : "");
    b.textContent = aday.kayitli ? `${aday.source} → ${aday.target}` : aday.source;
    b.addEventListener("click", () => kaynagiSec(aday.source, { oner: !aday.kayitli }));
    kutu.appendChild(b);
  }
}

/* Kaynak terim belirlendi: kayıtlıysa kaydı yükle, değilse (isteğe bağlı) öner. */
function kaynagiSec(kaynak, { oner = false, alandan = false } = {}) {
  if (!panel) return;
  kaynak = trimSecim(kaynak);
  el("terimKaynak").value = kaynak;
  const { terms, kosullar } = gorunenSozluk(panel.slug);
  const kayitli = kaynak ? kayitliAnahtar(terms, kaynak) : undefined;
  // Aynı kaydı yeniden seçmek yazılan karşılığı ve koşulu sıfırlamamalı.
  if (kayitli && panel.kayitli === kayitli) {
    el("terimKaynak").value = kayitli;
    return;
  }
  // Açık kaydın adı alandan değiştirildi ve yeni ad başka bir kayıt değil: bu YENİDEN
  // ADLANDIRMA. Panel yeni terim kipine geçip karşılığı ve kökeni silmemeli (kullanıcı
  // vakası: "Chaos Beings" -> "Chaos Being"); kaydet adı kayıt korunarak değiştirir.
  if (alandan && !kayitli && kaynak && panel.kayitli &&
      kayitliAnahtar(terms, panel.kayitli) !== undefined) {
    yaz("terimDurum", `Kaydedince kaynak adı «${panel.kayitli}» → «${kaynak}» olur; ` +
      "karşılık ve yakalandığı paragraf korunur.");
    return;
  }
  if (!kayitli && kaynak && panel.kaynak === kaynak && !panel.kayitli) return;
  panel.kaynak = kaynak;
  durumuBirak();
  panel.kaydetti = false;
  el("terimEtki").hidden = true;
  el("terimGecmis").hidden = true;
  panel.kayitli = kayitli || null;
  goruldu(kayitli || kaynak);
  const s = panel.secim;
  panel.ornek =
    s && s.enParagraf ? { kaynak_cumle: cumleBul(s.enParagraf, kaynak), bolum: s.no } : null;
  if (kayitli) {
    el("terimKaynak").value = kayitli;
    const hedef = terms[kayitli];
    el("terimAynen").checked = anahtarla(hedef) === anahtarla(kayitli);
    el("terimKarsilik").value = hedef;
    el("terimKarsilik").disabled = el("terimAynen").checked;
    panel.eskiKosul = kosullar[kayitli] || "";
    el("terimKosul").value = panel.eskiKosul;
    el("terimSil").hidden = false;
    el("terimSonrasi").hidden = false;
    yaz("terimPaneli-baslik", kayitli);
    kokeniCiz(kayitli);
    kisiKutusuCiz(panel.slug, kayitli);
    el("terimTur").value = (glossRows[kayitli] || {}).tur || "";
    panel.eskiTur = el("terimTur").value;
    ekleriCiz(kayitli);
    oneriyiKapat();
    el("terimKitabaBak").hidden = false;
    durumuIzle(kayitli);
  } else {
    panel.eskiKosul = "";
    panel.eskiAnlamlar = [];
    panel.eskiTur = "";
    el("terimKarsilik").value = "";
    el("terimKarsilik").disabled = false;
    el("terimAynen").checked = false;
    el("terimKosul").value = "";
    el("terimTur").value = "";
    el("terimEkler").hidden = true;
    el("terimAnlamlar").replaceChildren();
    oneriyiKapat();
    el("terimKitabaBak").hidden = true;
    notuGuncelle();
    el("terimSil").hidden = true;
    el("terimSonrasi").hidden = true;
    yaz("terimPaneli-baslik", "YENİ TERİM");
    kokeniCiz(null);
    kisiKutusuCiz(null);
    yaz("terimDurum", kaynak ? "Sözlükte yok — kaydedince eklenir." : "Kaynak terim gerekli.");
    if (oner && kaynak) oneriIste();
  }
  reddedileniGor(kayitli || kaynak);
  bolumDugmesiniAyarla();
}

function kokeniCiz(kaynak) {
  const kutu = el("terimKoken");
  kutu.replaceChildren();
  const kok = (kaynak && glossRows[kaynak]) || {};
  const cumle = kok.kaynak_cumle || (panel.ornek && panel.ornek.kaynak_cumle);
  const no = kok.first_chapter || (panel.ornek && panel.ornek.bolum);
  kutu.hidden = !(cumle || no || kok.origin);
  if (kutu.hidden) return;
  const ust = document.createElement("p");
  ust.className = "terim-etiket";
  const kim = { auto: "otomatik eklendi", manual: "elle eklendi", import: "yedekten geldi" }[kok.origin];
  ust.textContent = ["ÖRNEK / KÖKEN", kim].filter(Boolean).join(" · ");
  kutu.appendChild(ust);
  if (cumle) {
    const c = document.createElement("p");
    c.className = "terim-ornek-cumle";
    c.lang = "en";
    c.textContent = "“" + cumle + "”";
    kutu.appendChild(c);
  }
  if (no && kok.first_chapter && !panel.secim) {
    const git = document.createElement("button");
    git.type = "button";
    git.className = "pill";
    git.textContent = "BÖLÜM " + no + " — cümleye git";
    git.addEventListener("click", () => {
      diyalogKapat(PANEL);
      kokeneGit(no, kok.kaynak_cumle, kaynak, (glossRows[kaynak] || {}).target);
    });
    kutu.appendChild(git);
  }
}

/* ---------- öneri ---------- */

// `acik`: kullanıcı "Öner"e bastı. Kayıtlı terimde de öneri alana yazılır (kaydetmeden
// kayıt değişmez); otomatik öneri ise kayıtlı terime dokunmaz.
async function oneriIste({ acik = false } = {}) {
  const kaynak = el("terimKaynak").value.trim();
  if (!kaynak || !panel) return;
  const istek = panel;
  yaz("terimDurum", panel.kayitli ? "Karşılık öneriliyor…" : "Sözlükte yok — karşılık öneriliyor…");
  try {
    const res = await fetchWithTimeout(
      `/api/book/${encodeURIComponent(istek.slug)}/glossary/suggest`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source: kaynak,
          context: (istek.secim && istek.secim.enParagraf) || "",
        }),
      },
      25000 // model çağrısı: sözlük yazımından uzun sürebilir
    );
    if (!res.ok) throw new Error("öneri alınamadı");
    const data = await res.json();
    if (panel !== istek || !diyalogAcikMi(PANEL) || el("terimKaynak").value.trim() !== kaynak) return;
    if (!acik && panel.kayitli) return; // bu arada kayıtlı çıktı (arka plan tazelemesi): öneri gereksiz
    if (acik || !el("terimKarsilik").value.trim()) {
      el("terimKarsilik").value = data.target || kaynak;
      if (data.is_character || acik) {
        el("terimAynen").checked = !!data.is_character;
        el("terimKarsilik").disabled = !!data.is_character;
      }
    }
    yaz(
      "terimDurum",
      data.is_character
        ? "Öneri: karakter adı → İngilizce kalsın. Yanlışsa işareti kaldırıp karşılık yaz."
        : "Önerilen karşılık dolduruldu; kaydetmeden önce kontrol et."
    );
    if (!panel.kayitli) yeniTerimAnlamlari(istek, kaynak);
  } catch {
    if (panel !== istek || !diyalogAcikMi(PANEL)) return;
    yaz("terimDurum", "Öneri alınamadı (sunucu kapalı ya da modeller meşgul) — karşılığı elle yaz.");
  }
}

/* ---------- anlam önerisi: kitaptan iki anlam ----------
   Model satır önerir, okur onaylar. Yeni terimde öneri satırları doldurur (kesik çerçeve);
   kayıtlı terimde "Kitaba bak" kaydın karşılamadığı anlamları kartta sunar. Kaydetmez. */

async function anlamOnerisiAl(istek, kaynak, hedef, kosul) {
  const res = await fetchWithTimeout(
    `/api/book/${encodeURIComponent(istek.slug)}/glossary/anlam-onerisi`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source: kaynak,
        target: hedef,
        paragraf: (istek.secim && istek.secim.enParagraf) || "",
        kosul,
      }),
    },
    25000
  );
  if (!res.ok) throw new Error("sunucu " + res.status);
  return res.json();
}

function oneriyiKapat() {
  el("terimOneriSerit").hidden = true;
  el("terimYeniAnlamKarti").hidden = true;
  el("terimYeniAnlamKarti").replaceChildren();
}

const gecerli = (istek, kaynak) =>
  panel === istek && diyalogAcikMi(PANEL) && el("terimKaynak").value.trim() === kaynak;

async function yeniTerimAnlamlari(istek, kaynak) {
  const hedef = el("terimAynen").checked ? kaynak : el("terimKarsilik").value.trim() || kaynak;
  const once = JSON.stringify(satirlariOku());
  let veri;
  try {
    veri = await anlamOnerisiAl(istek, kaynak, hedef);
  } catch {
    if (gecerli(istek, kaynak)) yaz("terimDurum", "Öneri alınamadı — satırları elle yazabilirsin.");
    return;
  }
  // Okur bu arada satırlara dokunduysa ya da kayıt oluştuysa öneri yazılmaz.
  if (!gecerli(istek, kaynak) || panel.kayitli || veri.tek_anlam) return;
  if (JSON.stringify(satirlariOku()) !== once) return;
  const satirlar = satirlariOku();
  const yeni = oneriyiUygula(satirlar, veri);
  if (yeni.length === satirlar.length) return;
  el("terimKosul").value = yeni[0].ne_zaman;
  panel.oneriKosul = yeni[0].ne_zaman;
  for (const s of yeni.slice(satirlar.length)) {
    el("terimAnlamlar").appendChild(anlamSatiri({ target: s.karsilik, kosul: s.ne_zaman, oneri: true }));
  }
  el("terimOneriSerit").hidden = false;
  notuGuncelle();
}

function tekAnlamli() {
  for (const s of el("terimAnlamlar").querySelectorAll(".terim-anlam.oneri")) s.remove();
  if (panel && panel.oneriKosul && el("terimKosul").value === panel.oneriKosul) el("terimKosul").value = "";
  el("terimOneriSerit").hidden = true;
  notuGuncelle();
}

async function kitabaBakIste() {
  if (!panel || !panel.kayitli) return;
  const istek = panel;
  const kaynak = panel.kayitli;
  const dugme = el("terimKitabaBak");
  dugme.disabled = true;
  oneriyiKapat();
  yaz("terimDurum", "Kitaba bakılıyor…");
  let veri;
  try {
    veri = await anlamOnerisiAl(istek, kaynak, gorunenSozluk(istek.slug).terms[kaynak] || kaynak);
  } catch {
    if (gecerli(istek, kaynak)) yaz("terimDurum", "Öneri alınamadı — satırları elle yazabilirsin.");
    return;
  } finally {
    dugme.disabled = false;
  }
  if (!gecerli(istek, kaynak)) return;
  // Sunucu kaydın karşıladıklarını eledi; panelde (kaydedilmemiş) duranlar burada elenir.
  const var_ = new Set(satirlariOku().map((s) => String(s.karsilik).trim().toLocaleLowerCase("tr")));
  const yeni = (veri.satirlar || []).slice(1)
    .filter((s) => s.karsilik && !var_.has(s.karsilik.trim().toLocaleLowerCase("tr")));
  if (!yeni.length) {
    yaz("terimDurum", "Kitapta yeni bir anlam bulunmadı.");
    return;
  }
  yaz("terimDurum", "");
  yeniAnlamKarti(yeni);
}

function yeniAnlamKarti(satirlar) {
  const kart = el("terimYeniAnlamKarti");
  kart.replaceChildren();
  const baslik = document.createElement("p");
  baslik.className = "terim-etiket";
  baslik.textContent = "KİTAPTA YENİ ANLAM";
  kart.appendChild(baslik);
  for (const s of satirlar) {
    const oge = document.createElement("div");
    oge.className = "terim-yeni-anlam-oge";
    const metin = document.createElement("p");
    metin.textContent = `${s.ne_zaman || "?"} → ${s.karsilik}`;
    oge.appendChild(metin);
    if (s.ornek && s.ornek.metin) {
      const ornek = document.createElement("p");
      ornek.className = "modal-hint";
      const q = document.createElement("q");
      q.lang = "en";
      q.textContent = s.ornek.metin;
      ornek.append(`BÖLÜM ${s.ornek.bolum} · `, q);
      oge.appendChild(ornek);
    }
    const ekle = document.createElement("button");
    ekle.type = "button";
    ekle.className = "pill";
    ekle.textContent = "Ekle";
    ekle.setAttribute("aria-label", `Ekle: ${s.ne_zaman || ""} → ${s.karsilik}`);
    ekle.addEventListener("click", () => {
      el("terimAnlamlar").appendChild(anlamSatiri({ target: s.karsilik, kosul: s.ne_zaman || "", oneri: true }));
      notuGuncelle();
      oge.remove();
      if (!kart.querySelector(".terim-yeni-anlam-oge")) oneriyiKapat();
      yaz("terimDurum", "Satır eklendi; Kaydet'e basınca yazılır.");
    });
    oge.appendChild(ekle);
    kart.appendChild(oge);
  }
  const gerekYok = document.createElement("button");
  gerekYok.type = "button";
  gerekYok.className = "pill";
  gerekYok.textContent = "Gerek yok";
  gerekYok.addEventListener("click", oneriyiKapat);
  kart.appendChild(gerekYok);
  kart.hidden = false;
}

/* KOŞULU SATIRLARA AYIR: tek koşula yazılmış birden çok anlam, model önerisiyle satırlara bölünür.
   Okur "Satırlara yaz" demeden panel, Kaydet'e basmadan sözlük değişmez. */
async function kosuluBolIste() {
  if (!panel || !panel.kayitli) return;
  const istek = panel;
  const kaynak = panel.kayitli;
  const kosul = el("terimKosul").value.trim();
  const hedef = el("terimAynen").checked ? kaynak : el("terimKarsilik").value.trim();
  const dugme = el("terimKosulBol");
  const gecerliMi = () => gecerli(istek, kaynak) && el("terimKosul").value.trim() === kosul &&
    (el("terimAynen").checked ? kaynak : el("terimKarsilik").value.trim()) === hedef;
  const DEGISTI = "Koşul ya da karşılık bu arada değişti; öneri kullanılmadı, yeniden ayırabilirsin.";
  dugme.disabled = true;
  oneriyiKapat();
  yaz("terimDurum", "Koşul satırlara ayrılıyor…");
  let veri;
  try {
    veri = await anlamOnerisiAl(istek, kaynak, hedef, kosul);
  } catch {
    if (gecerliMi()) yaz("terimDurum", "Öneri alınamadı — satırları elle yazabilirsin.");
    return;
  } finally {
    dugme.disabled = false;
  }
  if (!gecerliMi()) {
    if (gecerli(istek, kaynak)) yaz("terimDurum", DEGISTI);
    return;
  }
  const atilan = (veri.atilan || []).join(", ");
  if (veri.tek_anlam) {
    yaz("terimDurum", atilan || !veri.satirlar.length
      ? "Koşul güvenle ayrılamadı; satırları elle yazabilirsin."
      : "Koşul tek anlam anlatıyor; ayrılacak satır yok.");
    return;
  }
  yaz("terimDurum", "");
  const kart = el("terimYeniAnlamKarti");
  const baslik = document.createElement("p");
  baslik.className = "terim-etiket";
  baslik.textContent = "KOŞUL ŞÖYLE AYRILABİLİR";
  const satirlar = veri.satirlar.map((s) => {
    const p = document.createElement("p");
    p.textContent = `${s.ne_zaman} → ${s.karsilik}`;
    return p;
  });
  if (atilan) {
    const p = document.createElement("p");
    p.className = "modal-hint";
    p.textContent = `Koşulda bulunamadığı için alınmadı: ${atilan}. Gerekliyse elle ekle.`;
    satirlar.push(p);
  }
  const uygula = document.createElement("button");
  uygula.type = "button";
  uygula.className = "pill";
  uygula.textContent = "Satırlara yaz";
  uygula.addEventListener("click", () => {
    if (!gecerliMi()) {
      oneriyiKapat();
      yaz("terimDurum", DEGISTI);
      return;
    }
    const [ilk, ...ekler] = veri.satirlar;
    const kat = (s) => String(s).trim().toLocaleLowerCase("tr");
    el("terimKosul").value = ilk.ne_zaman;
    for (const s of ekler) {
      const ayni = [...el("terimAnlamlar").querySelectorAll(".terim-anlam")]
        .find((x) => kat(x.querySelector(".terim-anlam-hedef").value) === kat(s.karsilik));
      if (ayni) {
        const alan = ayni.querySelector(".terim-anlam-kosul");
        alan.value = [alan.value.trim(), s.ne_zaman].filter(Boolean).join("; ");
      } else {
        el("terimAnlamlar").appendChild(anlamSatiri({ target: s.karsilik, kosul: s.ne_zaman, oneri: true }));
      }
    }
    notuGuncelle();
    oneriyiKapat();
    yaz("terimDurum", "Satırlara yazıldı; Kaydet'e basınca sözlüğe geçer.");
  });
  const gerekYok = document.createElement("button");
  gerekYok.type = "button";
  gerekYok.className = "pill";
  gerekYok.textContent = "Gerek yok";
  gerekYok.addEventListener("click", oneriyiKapat);
  const eylem = document.createElement("div");
  eylem.className = "terim-satir-ekle";
  eylem.append(uygula, gerekYok);
  kart.replaceChildren(baslik, ...satirlar, eylem);
  kart.hidden = false;
}

/* ---------- kaydetme / silme ---------- */

function kaydet() {
  if (!panel) return;
  const kaynak = trimSecim(el("terimKaynak").value);
  if (!kaynak) {
    yaz("terimDurum", "Kaynak terim gerekli.");
    el("terimKaynak").focus();
    return;
  }
  const { terms } = gorunenSozluk(panel.slug);
  const kayitli = kayitliAnahtar(terms, kaynak);
  // Var olan kaydın ADI değiştirildi (Chaos Beings -> Chaos Being): yeni kayıt açılmaz,
  // kayıt yeniden adlandırılır; köken cümlesi, ilk bölüm, yazımlar korunur.
  if (!kayitli && panel.kayitli && kayitliAnahtar(terms, panel.kayitli) !== undefined) {
    adiDegistirVeKaydet(panel.kayitli, kaynak);
    return;
  }
  const satirlar = satirlariOku();
  const eksik = eksikSatir(satirlar);
  if (eksik >= 0) {
    // Hiçbir şey gönderilmez: koşulsuz iki karşılık modele "hangisi ne zaman" demez.
    const alan = [...el("terimAnlamlar").querySelectorAll(".terim-anlam")][eksik - 1];
    const bos = alan && [...alan.querySelectorAll(".terim-anlam-kosul, .terim-anlam-hedef")].find((x) => !x.value.trim());
    if (bos) { bos.classList.add("alan-hatali"); bos.focus(); }
    const mesaj = "Kaydedilmedi: ek anlamın \"ne zaman\" ya da karşılık alanı boş. Model iki anlamdan hangisini ne zaman yazacağını bu satırdan anlar.";
    yaz("terimDurum", mesaj);
    bildir(mesaj);
    return;
  }
  const ad = kayitli || kaynak;
  const hedef = el("terimAynen").checked ? ad : el("terimKarsilik").value.trim() || ad;
  const { kosul: yeniKosul, anlamlar } = satirlardanKayit(ad, satirlar);
  // Koşul YALNIZ değiştiyse gönderilir: undefined = sunucu mevcut koşulu korur. Koşulun ve ek anlamların
  // farkı panelin GÖSTERDİĞİNE göredir: liste arkada tazelendiyse okur görmediğini silmiş sayılmaz.
  const kosul = yeniKosul !== panel.eskiKosul ? yeniKosul : undefined;
  const ornek =
    !kayitli && panel.ornek && panel.ornek.kaynak_cumle ? panel.ornek : undefined;
  // Tür yalnız DEĞİŞTİYSE gönderilir ("" = temizle): prompt'a girmez, sürüm artırmaz.
  const tur = el("terimTur").value;
  const terimTuru = tur !== (panel.eskiTur || "") ? tur : undefined;
  panel.eskiTur = tur;
  panel.kaydetti = true;
  yaz("terimEkDurum", "");
  // Ek anlamlar koşulla AYNI işlemde gider: koşul kısalıp ek anlam yolda kalırsa öteki anlam
  // kaybolurdu. Bekleyen düzenleme varsa liste sunucudakiyle aynı olsa da gönderilir (son niyet).
  const bekleyen = kuyruk.islemler(panel.slug).some((o) => o.anlamlar && anahtarla(o.source) === anahtarla(ad));
  const ekler = bekleyen || anlamlarDegisti(panel.eskiAnlamlar, anlamlar)
    ? { anlamlar, onceki_anlamlar: panel.eskiAnlamlar.map((a) => ({ target: a.target, kosul: a.kosul })) }
    : undefined;
  const { kalici } = saveTerm(panel.slug, ad, hedef, kosul, ornek, cakismaTabani(ad), terimTuru, ekler);
  panel.kayitli = ad;
  panel.eskiKosul = yeniKosul;
  el("terimSil").hidden = false;
  el("terimSonrasi").hidden = false;
  yaz("terimPaneli-baslik", ad);
  bolumDugmesiniAyarla();
  if (!kalici) {
    yaz(
      "terimDurum",
      "Cihaza YAZILAMADI (depolama dolu ya da kapalı): kayıt yalnız bu oturumda bekliyor, gönderiliyor…"
    );
  }
  durumuIzle(ad);
}

/* Yeniden adlandırma çevrimiçi yapılır (kuyruğa girmez): sonucu anında söylenir,
   ardından karşılık/koşul/tür değişiklikleri normal kaydet yolundan yeni adla gider. */
async function adiDegistirVeKaydet(eski, yeni) {
  const slug = panel.slug;
  durumuBirak(); // eski adın kaydı bitince ad değişmeden "Sunucuya kaydedildi" yazmasın
  yaz("terimDurum", "Kaynak adı değiştiriliyor…");
  // Yanıtı beklenen kayıt sürümü ilerletir: ad ondan önce giderse okur kendi kaydıyla çakışır.
  if (kuyruk.kaynakDurumu(slug, eski) === "bekliyor") {
    await flushGlossQueue();
    if (!panel || panel.slug !== slug || panel.kayitli !== eski) return;
    // Reddedildi: okur sunucudaki hâli görmeden ad değişmesin.
    if (kuyruk.kaynakDurumu(slug, eski) === "hata") return durumuIzle(eski);
  }
  let veri;
  try {
    const res = await fetch(`/api/book/${encodeURIComponent(slug)}/glossary/kaynak`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: eski, yeni, taban_surum: cakismaTabani(eski) }),
    });
    veri = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(veri.detail?.message || veri.detail || "sunucu " + res.status);
  } catch (err) {
    yaz("terimDurum", "Ad değiştirilemedi: " + err.message);
    return;
  }
  await listeyiTazele(slug, { taze: true });
  const ad = veri.kayit?.source || yeni;
  if (!panel || panel.slug !== slug) return;
  panel.kayitli = ad;
  el("terimKaynak").value = ad;
  if (kayitliAnahtar(gorunenSozluk(slug).terms, ad) === undefined) {
    yaz("terimDurum", "Ad değişti; sözlük tazelenemedi, paneli yeniden aç.");
    return;
  }
  yazimlariCiz(ad, glossEkler[ad]?.yazimlar || []); // düğmeler eski adla istek atmasın
  goruldu(ad, veri.taban_surum); // ad değişikliği de sürümü ilerletti
  // Eski adla kuyrukta kalan düzenleme yeni ada ulaşmaz: fark sunucudaki kayda göre alınır, formdakinin tamamı gider.
  const eskiler = anahtarla(ad) === anahtarla(eski) ? []
    : kuyruk.islemler(slug).filter((o) => anahtarla(o.source) === anahtarla(eski));
  if (kuyruk.kaynakDurumu(slug, eski)) {
    panel.eskiKosul = gorunenSozluk(slug).kosullar[ad] || "";
    panel.eskiAnlamlar = glossEkler[ad]?.anlamlar || [];
    panel.eskiTur = glossRows[ad]?.tur || "";
  }
  kaydet(); // artık kayıtlı: karşılık / koşul / tür normal yoldan yazılır
  // Yeni adla kuyruğa girdiyse eski addaki kopyası kalmaz: "Gönderilemedi" diye dururdu.
  if (kuyruk.kaynakDurumu(slug, ad)) eskiler.forEach((o) => kuyruk.vazgec(o.id));
}

/* Çakışma tabanı: kullanıcının panelde GÖRDÜĞÜ kaydın sürümü. Panel açıkken liste arkada
   tazelenir; görmediği bir karşılık, koşul ya da ek anlam geldiyse ESKİ sürüm gider, sunucu
   çakışmayı söyler. Yalnız sürüm arttıysa (yazım eklendi, aday serbest kaldı) yenisi geçerli. */
function cakismaTabani(ad) {
  const { surum, icerik } = panel.gorulen;
  return surum === undefined || icerik === listedekiIcerik(ad) ? listedekiSurum(ad) : surum;
}

function goruldu(ad, surum = listedekiSurum(ad)) {
  // Yanıta öteki cihazın kaydı karıştıysa listedeki içerik bu sürümün değildir.
  panel.gorulen = { surum, icerik: surum && surum === listedekiSurum(ad) ? listedekiIcerik(ad) : null };
}

/* Reddedilmiş düzenleme ("Gönderilemedi"): çakıştıysa okur sunucudaki hâli `hataMetni`nde görür, tabanı odur;
   başka hatada bildiği sürüm işleminkidir. Reddedilen silmede panel "Sözlükte yok" der, okur sunucudaki
   kaydı görmüş sayılmaz. */
function reddedileniGor(ad) {
  const op = kuyruk.sonIslem(panel.slug, ad);
  if (op?.durum !== "hata") return;
  const { kod, guncel } = op.hata;
  panel.gorulen = { surum: !panel.kayitli ? 0 : kod === 409 ? guncel?.surum ?? 0 : op.taban_surum, icerik: null };
  if (guncel?.anlamlar) panel.eskiAnlamlar = guncel.anlamlar;
}

function listedekiIcerik(ad) {
  return JSON.stringify([glossRows[ad]?.target, glossRows[ad]?.kosul, glossEkler[ad]?.anlamlar || []]);
}

/* Sunucuda kaydı olmayan terim için 0 ("yok sanıyorum"); satır bilgisi hiç yüklenemediyse
   (çevrimdışı ilk açılış) denetim istenmez — yanlış bir taban, kullanıcıyı kendi kaydıyla
   çakıştırırdı. */
function listedekiSurum(ad) {
  const satir = glossRows[ad];
  if (satir && Number.isFinite(satir.surum)) return satir.surum;
  if (kayitliAnahtar(glossTermsSonHal || {}, ad) !== undefined) return undefined;
  return Object.keys(glossRows).length ? 0 : undefined;
}

function sil() {
  if (!panel || !panel.kayitli) return;
  const { slug, kayitli } = panel;
  const tabanSurum = cakismaTabani(kayitli);
  diyalogKapat(PANEL);
  terimiSilGeriAlinabilir(slug, kayitli, { geriAlindi: yenidenSuz, tabanSurum });
  yenidenSuz();
}

/* ---------- alternatif yazımlar + ek anlamlar ----------
   Yazımlar ÇEVRİMİÇİ yapılır (kuyruğa girmez): nadir düzenlemeler, sonucu anında söylenir.
   Ek anlamlar Kaydet ile, koşulla aynı kuyruk işleminde gider. */

function ekleriCiz(kaynak) {
  const yazimlar = glossEkler[kaynak]?.yazimlar || [];
  el("terimEkler").hidden = false;
  if (yazimlar.length) el("terimGelismis").open = true;
  yazimlariCiz(kaynak, yazimlar);
  const kutu = el("terimAnlamlar");
  kutu.replaceChildren();
  const anlamlar = ekAnlamlari(panel.slug, kaynak);
  for (const a of anlamlar) kutu.appendChild(anlamSatiri(a));
  // Reddedilen düzenleme ekranda durur ama sunucuda yoktur: çakışmayı gören okurun tabanı sunucudakidir.
  panel.eskiAnlamlar =
    kuyruk.kaynakDurumu(panel.slug, kaynak) === "hata" ? glossEkler[kaynak]?.anlamlar || [] : anlamlar;
  notuGuncelle();
}

/* 1. satırın yer tutucusu ve "başka her yerde" notu satırlara göre değişir. */
function notuGuncelle() {
  const ekVar = el("terimAnlamlar").querySelector(".terim-anlam") !== null;
  const kosulVar = !!el("terimKosul").value.trim();
  const kayit = panel && panel.kayitli ? terimSatiri(panel.slug, panel.kayitli) : {};
  // Spoiler süzgeci koşulu gizlediyse boş alan "koşulsuz" sanılmasın.
  const gizli = (kayit.gizli_alanlar || []).includes("kosul");
  el("terimKosul").placeholder = gizli ? "gizli koşul" : ekVar ? DIGER : HER_YERDE;
  el("terimKosulGizli").hidden = !gizli;
  el("terimKosulBol").hidden = !kosulVar || !(panel && panel.kayitli);
  // Yalnız koşullu kayıtta doğru: koşulsuz kayıtta ana karşılık öteki her yerde geçerlidir.
  el("terimAnlamNotu").hidden = !kosulVar;
}

/* Paneldeki satırlar (anlam-yardimci biçimi). */
function satirlariOku() {
  const ilk = {
    ne_zaman: el("terimKosul").value,
    karsilik: el("terimKarsilik").value,
    ingilizce: el("terimAynen").checked,
    ad_mi: false, etiket: null, ilk_bolum: null,
  };
  const ekler = [...el("terimAnlamlar").querySelectorAll(".terim-anlam")].map((s) => {
    const adMi = s.querySelector(".terim-anlam-ad-mi").checked;
    const etiket = s.querySelector(".terim-anlam-etiket").value.trim() || null;
    const kosul = s.querySelector(".terim-anlam-kosul");
    // "Bu bir ad" + kısa ad yazıldıysa koşul ondan kurulur (Saint: "gölge adı olarak geçtiğinde").
    if (adMi && etiket && !kosul.value.trim() && s.querySelector(".terim-anlam-hedef").value.trim()) {
      kosul.value = `${etiket} adı olarak geçtiğinde`;
    }
    kosul.classList.remove("alan-hatali");
    s.querySelector(".terim-anlam-hedef").classList.remove("alan-hatali");
    const ilkBolum = s.querySelector(".terim-anlam-ilk").value.trim();
    return {
      ne_zaman: kosul.value,
      karsilik: s.querySelector(".terim-anlam-hedef").value,
      ad_mi: adMi,
      etiket: adMi ? etiket : null,
      ilk_bolum: ilkBolum ? Number(ilkBolum) : null,
    };
  });
  return [ilk, ...ekler];
}

function yazimlariCiz(kaynak, yazimlar) {
  const kutu = el("terimYazimlar");
  kutu.replaceChildren();
  for (const y of yazimlar) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip terim-aday";
    b.lang = "en";
    b.textContent = `${y} ×`;
    b.setAttribute("aria-label", `${y} yazımını kaldır`);
    b.addEventListener("click", () => ekIstegi("DELETE", "yazim", kaynak, { yazim: y }));
    // Yazım ana kaydın karşılığıyla çevrilir; farklı bir ad/anlamsa (gerçek vaka:
    // `Night` -> `Nightingale`) ayrılıp kendi karşılığıyla ayrı kayıt olmalı.
    const ayir = document.createElement("button");
    ayir.type = "button";
    ayir.className = "chip terim-yazim-ayir";
    ayir.textContent = "Ayır";
    ayir.setAttribute("aria-label", `${y} yazımını ayrı kayıt yap`);
    ayir.addEventListener("click", () => yazimiAyir(kaynak, y));
    const grup = document.createElement("span");
    grup.className = "terim-yazim-grup";
    grup.append(b, ayir);
    kutu.appendChild(grup);
  }
}

/* Bağlı yazımı ana kayıttan kaldırır, sonra paneli o yazım için YENİ kayıt olarak
   açar. Sıra önemli: yazım bağlıyken `kayitliAnahtar` onu ana kayda çözer ve kaydet
   ana kaydın karşılığını değiştirirdi. */
async function yazimiAyir(kaynak, yazim) {
  if (!panel) return;
  const { slug } = panel;
  if (!(await ekIstegi("DELETE", "yazim", kaynak, { yazim }))) return;
  await terimPaneliAc({ slug, source: yazim });
  yaz("terimDurum", `"${yazim}" artık ayrı kayıt: karşılığını yazıp kaydet.`);
}

/* Giriş satırındaki kelimeyi yazım olarak bağlamadan ayrı kayıt olarak açar. */
async function ayriKayitAc() {
  if (!panel || !panel.kayitli) return;
  const yazim = el("terimYazimYeni").value.trim();
  if (!yazim) return;
  const { terms } = gorunenSozluk(panel.slug);
  const sahibi = kayitliAnahtar(terms, yazim);
  if (sahibi !== undefined && anahtarla(sahibi) !== anahtarla(yazim)) {
    yaz("terimEkDurum", `"${yazim}" zaten "${sahibi}" kaydının yazımı: önce o kayıtta “Ayır”a bas.`);
    return;
  }
  await terimPaneliAc({ slug: panel.slug, source: yazim });
}

function anlamSatiri(a = { target: "", kosul: "", ad_mi: false, etiket: "", ilk_bolum: null }) {
  const satir = document.createElement("div");
  satir.className = "terim-anlam" + (a.oneri ? " oneri" : "");
  const kosul = document.createElement("input");
  kosul.type = "text";
  kosul.className = "terim-anlam-kosul";
  kosul.placeholder = "Ne zaman (örn. unvan olarak)";
  kosul.setAttribute("aria-label", "Ek anlam: ne zaman");
  kosul.value = a.kosul || "";
  const ok = document.createElement("span");
  ok.className = "terim-ok";
  ok.setAttribute("aria-hidden", "true");
  ok.textContent = "→";
  const hedef = document.createElement("input");
  hedef.type = "text";
  hedef.className = "terim-anlam-hedef";
  hedef.placeholder = "Karşılık";
  hedef.setAttribute("aria-label", "Ek anlam: karşılık");
  hedef.value = a.target || "";
  const sil = document.createElement("button");
  sil.type = "button";
  sil.className = "pill";
  sil.textContent = "×";
  sil.setAttribute("aria-label", "Bu anlamı kaldır");
  sil.addEventListener("click", () => { satir.remove(); notuGuncelle(); });
  // GELİŞMİŞ: "Bu bir ad" — ek anlam bir varlığın ADIYSA (Saint: Sunny'nin gölgesi) grafik
  // ikinci düğüm açar ve metindeki geçişleri ayırır. Çeviri talimatına GİRMEZ.
  const gelismis = document.createElement("details");
  gelismis.className = "terim-anlam-gelismis";
  const ozet = document.createElement("summary");
  ozet.className = "style-summary";
  ozet.textContent = "GELİŞMİŞ";
  const adEtiket = document.createElement("label");
  adEtiket.className = "terim-anlam-ad";
  const ad = document.createElement("input");
  ad.type = "checkbox";
  ad.className = "terim-anlam-ad-mi";
  ad.checked = !!a.ad_mi;
  adEtiket.append(ad, document.createTextNode(" Bu bir ad"));
  const etiket = document.createElement("input");
  etiket.type = "text";
  etiket.className = "terim-anlam-etiket";
  etiket.placeholder = "Kısa ad (örn. gölge)";
  etiket.setAttribute("aria-label", "Grafikteki kısa ad");
  etiket.value = a.etiket || "";
  const ilk = document.createElement("input");
  ilk.type = "number";
  ilk.min = "0";
  ilk.className = "terim-anlam-ilk";
  ilk.placeholder = "İlk bölüm";
  ilk.setAttribute("aria-label", "Bu anlamın ilk göründüğü bölüm");
  ilk.value = a.ilk_bolum ?? "";
  const adAlanlari = document.createElement("div");
  adAlanlari.className = "terim-anlam-ad-alanlari";
  adAlanlari.append(etiket, ilk);
  gelismis.append(ozet, adEtiket, adAlanlari);
  if (a.ad_mi) gelismis.open = true;
  satir.append(kosul, ok, hedef, sil, gelismis);
  return satir;
}

async function ekIstegi(yontem, tur, kaynak, alanlar) {
  if (!panel) return;
  const { slug } = panel;
  const taban = cakismaTabani(kaynak);
  let url = `/api/book/${encodeURIComponent(slug)}/glossary/${tur}`;
  const secenek = { method: yontem, headers: { "Content-Type": "application/json" } };
  if (yontem === "DELETE") {
    const q = new URLSearchParams({ source: kaynak, ...alanlar });
    if (taban !== undefined) q.set("taban_surum", taban);
    url += `?${q}&${spoilerParam()}`;
  } else {
    url += "?" + spoilerParam();
    secenek.body = JSON.stringify({ source: kaynak, ...alanlar, taban_surum: taban });
  }
  yaz("terimEkDurum", "Kaydediliyor…");
  let veri;
  try {
    const res = await fetchWithTimeout(url, secenek);
    veri = await res.json().catch(() => ({}));
    if (res.status === 409) {
      yaz("terimEkDurum", "Bu terim başka bir cihazda değişti — paneli kapatıp yeniden aç.");
      return false;
    }
    if (!res.ok) {
      const d = veri && veri.detail;
      throw new Error(typeof d === "string" ? d : "sunucu " + res.status);
    }
  } catch (err) {
    yaz("terimEkDurum", "Kaydedilemedi: " + err.message);
    return false;
  }
  if (!panel || panel.kayitli !== kaynak) return false;
  if (veri.kayit) glossRows[veri.kayit.source] = veri.kayit; // yeni çakışma tabanı
  const ek = (glossEkler[kaynak] = glossEkler[kaynak] || { yazimlar: [], anlamlar: [] });
  if (veri.yazimlar) {
    ek.yazimlar = veri.yazimlar;
    yazimlariCiz(kaynak, veri.yazimlar);
    el("terimYazimYeni").value = "";
  }
  if (veri.silinen) {
    // Yazım ayrı bir kayıttı: sunucu onu sildi ve bu kayda bağladı. Liste tazelenir.
    yaz("terimEkDurum", `"${veri.silinen}" ayrı kayıttı; silindi ve bu kaydın yazımı oldu.`);
    await fetchGlossary(slug);
    yenidenSuz();
    return true;
  }
  yaz("terimEkDurum", "Sunucuya kaydedildi. Yeni çevrilen bölümlerde geçerli.");
  return true;
}

/* ---------- geçmiş ---------- */

const ISLEM_ADI = { ekle: "Eklendi", guncelle: "Değişti", sil: "Silindi", tasi: "Kitap birleştirmede taşındı" };
const YOL_ADI = { manual: "elle", auto: "otomatik", import: "yedekten", merge: "birleştirme" };

function hal(x) {
  if (!x) return "—";
  return x.target + (x.kosul ? ` [koşul: ${x.kosul}]` : "");
}

async function gecmisiGoster() {
  if (!panel || !panel.kayitli) return;
  const { slug, kayitli } = panel;
  const kutu = el("terimGecmis");
  kutu.hidden = false;
  kutu.replaceChildren();
  const not = document.createElement("p");
  not.className = "modal-hint";
  not.textContent = "Geçmiş yükleniyor…";
  kutu.appendChild(not);
  let gecmis;
  try {
    const res = await fetch(
      `/api/book/${encodeURIComponent(slug)}/glossary/history?source=${encodeURIComponent(kayitli)}`
    );
    if (!res.ok) throw new Error("sunucu " + res.status);
    gecmis = (await res.json()).gecmis || [];
  } catch (err) {
    not.textContent = "Geçmiş alınamadı (" + err.message + ").";
    return;
  }
  if (!panel || panel.kayitli !== kayitli) return;
  not.textContent = gecmis.length
    ? "Değişiklikler, yeniden eskiye. Bir önceki hâli forma alıp Kaydet ile geri dönebilirsin."
    : "Bu kayıt için geçmiş yok (sürüm takibinden önce eklenmiş).";
  const liste = document.createElement("ol");
  liste.className = "terim-gecmis-liste";
  for (const g of gecmis) {
    const li = document.createElement("li");
    li.className = "terim-gecmis-satir";
    const ust = document.createElement("p");
    ust.className = "terim-gecmis-ust";
    ust.textContent = [
      new Date(g.zaman * 1000).toLocaleString("tr-TR", {
        day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
      }),
      ISLEM_ADI[g.islem] || g.islem,
      YOL_ADI[g.yol] || g.yol,
    ].filter(Boolean).join(" · ");
    const deger = document.createElement("p");
    deger.className = "terim-gecmis-deger";
    deger.textContent =
      g.islem === "guncelle" ? `${hal(g.onceki)} → ${hal(g.sonraki)}` : hal(g.sonraki || g.onceki);
    li.append(ust, deger);
    const eski = g.islem === "guncelle" ? g.onceki : null;
    if (eski) {
      const don = document.createElement("button");
      don.type = "button";
      don.className = "pill";
      don.textContent = "Bu hâli forma al";
      don.addEventListener("click", () => {
        el("terimAynen").checked = anahtarla(eski.target) === anahtarla(kayitli);
        el("terimKarsilik").disabled = el("terimAynen").checked;
        el("terimKarsilik").value = eski.target;
        el("terimKosul").value = eski.kosul || "";
        yaz("terimDurum", "Önceki değer forma alındı — uygulamak için Kaydet.");
        el("terimKaydet").focus();
      });
      li.appendChild(don);
    }
    liste.appendChild(li);
  }
  kutu.appendChild(liste);
}

/* Kayıt durumu satırı: kuyruk olaylarıyla canlı. */
function durumuIzle(kaynak) {
  durumuBirak();
  const guncelle = () => {
    if (!panel) return;
    const d = terimDurumu(panel.slug, kaynak);
    if (!d) {
      // Açılışta henüz bir şey kaydedilmedi: "kaydedildi" demek yanıltıcı olurdu.
      yaz("terimDurum", panel.kaydetti ? "Sunucuya kaydedildi." : "Sunucuda kayıtlı.");
      return;
    }
    const metin = {
      bekliyor: "Cihazda bekliyor — sunucuya ulaşınca kendiliğinden kaydedilecek.",
      bellekte: "KAYDEDİLMEDİ: cihaza yazılamadı; uygulamayı kapatırsan kaybolur.",
      hata: hataMetni(kaynak),
      kaydedildi: "Sunucuya kaydedildi.",
    }[d.sinif];
    yaz("terimDurum", metin || d.etiket);
  };
  guncelle();
  durumDinleyici = kuyrukDinle(() => queueMicrotask(guncelle));
}

function hataMetni(kaynak) {
  const { hata } = kuyruk.sonIslem(panel.slug, kaynak) || {};
  return hata?.kod === 409
    ? `Gönderilemedi: başka bir cihazda değişti; ${sunucudakiMetin(hata.guncel)}. Kaydedersen seninki yazılır.`
    : "Gönderilemedi — sözlük ekranındaki uyarıdan tekrar deneyebilirsin.";
}

function durumuBirak() {
  if (durumDinleyici) durumDinleyici();
  durumDinleyici = null;
}

/* ---------- eski bölümlere uygulama ---------- */

function bolumDugmesiniAyarla() {
  const s = panel && panel.secim;
  const entry = s && s.url ? entryFor(s.url) : null;
  // Yalnız ÇEVRİLMİŞ metin bölümü: görsel sayfa ve çevrilmemiş bölüm yeniden
  // çevrilemez (uç da reddeder).
  el("terimBuBolum").hidden = !(panel && panel.kayitli && entry && entry.paras && entry.paras.length);
}

function buBolumdeUygula() {
  const s = panel && panel.secim;
  if (!s || !s.url) return;
  yenidenCevir(panel.slug, [s.url], el("terimEtki"));
}

async function etkiyiGoster() {
  if (!panel || !panel.kayitli) return;
  const { slug, kayitli } = panel;
  const kutu = el("terimEtki");
  kutu.hidden = false;
  kutu.replaceChildren();
  const bekle = document.createElement("p");
  bekle.className = "modal-hint";
  bekle.textContent = "Etkilenen bölümler aranıyor…";
  kutu.appendChild(bekle);
  let veri;
  try {
    const res = await fetch(
      `/api/book/${encodeURIComponent(slug)}/glossary/impact?source=${encodeURIComponent(kayitli)}`
    );
    if (!res.ok) throw new Error("sunucu " + res.status);
    veri = await res.json();
  } catch (err) {
    bekle.textContent = "Etkilenen bölümler alınamadı (" + err.message + ").";
    return;
  }
  if (panel === null || panel.slug !== slug || panel.kayitli !== kayitli) return;
  etkiListesiCiz(kutu, slug, veri);
}

// Sunucunun `karsilik_durumu` değerleri (pipeline._karsilik_durumu) -> satır etiketi.
const ETKI_DURUMLARI = {
  guncel: "güncel karşılık kullanılmış",
  eski: "ESKİ karşılık duruyor",
  ingilizce: "terim İngilizce kalmış",
  farkli: "kayıttan farklı çevrilmiş",
};

function etkiDurumOzeti(veri) {
  const s = veri.durum_sayilari;
  if (!s) return "";
  const parca = [];
  if (s.eski) parca.push(`${s.eski} bölümde eski karşılık`);
  if (s.farkli) parca.push(`${s.farkli} bölümde farklı karşılık`);
  if (s.ingilizce) parca.push(`${s.ingilizce} bölümde İngilizce`);
  return parca.length ? ` (${parca.join(", ")})` : "";
}

function etkiListesiCiz(kutu, slug, veri) {
  kutu.replaceChildren();
  const [kapsanan, toplam] = veri.kapsama || [0, 0];
  const ozet = document.createElement("p");
  ozet.className = "modal-hint";
  ozet.textContent = veri.count
    ? `Terim çevrilmiş ${veri.count} bölümde geçiyor${etkiDurumOzeti(veri)}. Kayıt yeni çevrilecek ` +
      "bölümlerde zaten geçerli; eskilerde görünmesi için seçtiklerini yeniden çevir. Güncel " +
      "karşılığı taşıyan bölümler seçilmez. Her bölüm bir çeviri isteği harcar."
    : kapsanan < toplam
      ? `Çevrilmiş bölümlerde bulunamadı (yalnız ${kapsanan}/${toplam} bölümün kaynak metni saklı — kesin değil).`
      : "Çevrilmiş hiçbir bölümde geçmiyor; yalnız yeni bölümleri etkiler.";
  kutu.appendChild(ozet);
  if (!veri.count) return;

  const liste = document.createElement("ul");
  liste.className = "terim-etki-liste";
  const kayit = glossRows[panel && panel.kayitli] || {};
  for (const b of veri.chapters) {
    // Varsayılan seçim bölümün BUGÜNKÜ çevirisine göre (sunucu ölçer): güncel karşılığı
    // taşıyan bölüm seçilmez. Durum bilinmiyorsa (kayıt silinmiş) eski zaman kuralı:
    // terimin son değişikliğinden SONRA çevrilmiş bölüm güncel sayılır.
    const guncel = b.karsilik_durumu
      ? b.karsilik_durumu === "guncel"
      : !!(b.ceviri_zamani && kayit.updated_at && b.ceviri_zamani > kayit.updated_at);
    const li = document.createElement("li");
    li.className = "terim-etki-satir";
    li.dataset.url = b.url;
    const etiket = document.createElement("label");
    etiket.className = "terim-etki-baslik";
    const kutucuk = document.createElement("input");
    kutucuk.type = "checkbox";
    kutucuk.checked = !guncel;
    kutucuk.value = b.url;
    const ad = document.createElement("span");
    ad.textContent =
      (b.chapter_no != null ? `Bölüm ${b.chapter_no}` : "Bölüm") + (b.title ? " — " + b.title : "");
    etiket.append(kutucuk, ad);
    li.appendChild(etiket);
    const durumMetni = ETKI_DURUMLARI[b.karsilik_durumu];
    if (b.ceviri_zamani || durumMetni) {
      const z = document.createElement("span");
      z.className = "terim-etki-zaman";
      z.textContent = [
        b.ceviri_zamani ? "çeviri: " + new Date(b.ceviri_zamani * 1000).toLocaleDateString("tr-TR") : "",
        durumMetni || (guncel ? "düzeltmeden sonra çevrilmiş (güncel)" : ""),
      ].filter(Boolean).join(" · ");
      li.appendChild(z);
    }
    for (const [alan, dil] of [["ornek_en", "en"], ["ornek_tr", "tr"]]) {
      if (!b[alan]) continue;
      const p = document.createElement("p");
      p.className = "terim-etki-ornek";
      p.lang = dil;
      p.textContent = b[alan];
      li.appendChild(p);
    }
    const sonuc = document.createElement("p");
    sonuc.className = "terim-etki-sonuc";
    sonuc.setAttribute("aria-live", "polite");
    li.appendChild(sonuc);
    liste.appendChild(li);
  }
  kutu.appendChild(liste);

  const eylem = document.createElement("div");
  eylem.className = "modal-actions terim-etki-eylem";
  const hepsi = document.createElement("button");
  hepsi.type = "button";
  hepsi.className = "pill";
  hepsi.textContent = "Seçimi tersine çevir";
  hepsi.addEventListener("click", () => {
    for (const k of liste.querySelectorAll("input[type=checkbox]")) k.checked = !k.checked;
  });
  const basla = document.createElement("button");
  basla.type = "button";
  basla.className = "next-btn";
  basla.textContent = "Seçilenleri yeniden çevir";
  basla.addEventListener("click", () => {
    const urls = [...liste.querySelectorAll("input[type=checkbox]:checked")].map((k) => k.value);
    if (!urls.length) return bildir("Bölüm seçilmedi.");
    basla.disabled = true;
    yenidenCevir(slug, urls, kutu).finally(() => (basla.disabled = false));
  });
  eylem.append(hepsi, basla);
  // Ö1: karşılık değiştiyse eski bölümler yeniden çevrilmeden (ücretsiz, anında) yerinde
  // güncellenebilir. Önce önizleme; "Onayla" yazar. Emin olunmayan geçişe dokunulmaz.
  if (veri.eski_karsiliklar && veri.eski_karsiliklar.length && veri.karsilik) {
    const yerinde = document.createElement("button");
    yerinde.type = "button";
    yerinde.className = "pill";
    yerinde.textContent = "Yerinde güncelle (ücretsiz)";
    yerinde.addEventListener("click", () => {
      const urls = [...liste.querySelectorAll("input[type=checkbox]:checked")].map((k) => k.value);
      if (!urls.length) return bildir("Bölüm seçilmedi.");
      yerinde.disabled = true;
      yerindeOnizle(slug, panel.kayitli, urls, kutu).finally(() => (yerinde.disabled = false));
    });
    eylem.append(yerinde);
  }
  kutu.appendChild(eylem);
}

async function yerindeIstek(slug, source, urls, uygula) {
  const res = await fetch(`/api/book/${encodeURIComponent(slug)}/glossary/yerinde`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source, urls, uygula }),
  });
  const veri = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(veri.detail || "sunucu " + res.status);
  return veri;
}

function yerindeSatiri(kutu, url) {
  return kutu.querySelector(`li[data-url="${CSS.escape(url)}"] .terim-etki-sonuc`);
}

/* Önizleme: hiçbir şey yazılmaz. Her bölüm satırına "önce → sonra" örneği, üstte özet,
   altta "Onayla ve güncelle". Sunucu küçük makinede birkaç saniye hesaplayabilir. */
async function yerindeOnizle(slug, source, urls, kutu) {
  let ozet = kutu.querySelector(".terim-yerinde-ozet");
  if (!ozet) {
    ozet = document.createElement("p");
    ozet.className = "modal-hint terim-yerinde-ozet";
    ozet.setAttribute("role", "status");
    kutu.appendChild(ozet);
  }
  kutu.querySelector(".terim-yerinde-onay")?.remove();
  ozet.textContent = "Değişecek yerler hesaplanıyor…";
  let veri;
  try {
    veri = await yerindeIstek(slug, source, urls, false);
  } catch (err) {
    ozet.textContent = "Önizleme alınamadı (" + err.message + ").";
    return;
  }
  const degisecek = veri.bolumler.filter((b) => b.degisen);
  for (const b of veri.bolumler) {
    const satir = yerindeSatiri(kutu, b.url);
    if (!satir) continue;
    satir.textContent = b.degisen
      ? `${b.degisen} yer değişecek` + (b.belirsiz ? `, ${b.belirsiz} yer emin olunamadığı için kalacak` : "") +
        (b.ornek_sonra ? `: «${b.ornek_once}» → «${b.ornek_sonra}»` : "")
      : `${b.belirsiz} yer emin olunamadığı için olduğu gibi kalacak (yeniden çeviri gerekir)`;
  }
  if (!degisecek.length) {
    ozet.textContent = "Seçilen bölümlerde güvenle değiştirilebilecek yer bulunamadı; " +
      "eski karşılığı kaldırmak için yeniden çevir.";
    return;
  }
  ozet.textContent =
    `${degisecek.length} bölümde ${veri.degisen} yer «${veri.eski_karsiliklar.join("», «")}» → ` +
    `«${veri.karsilik}» olacak` +
    (veri.belirsiz ? `; ${veri.belirsiz} yer emin olunamadığı için olduğu gibi kalacak` : "") +
    ". Eski metin arşive düşer, her bölüm geri alınabilir.";
  const onay = document.createElement("div");
  onay.className = "modal-actions terim-yerinde-onay";
  const dugme = document.createElement("button");
  dugme.type = "button";
  dugme.className = "next-btn";
  dugme.textContent = "Onayla ve güncelle";
  dugme.addEventListener("click", async () => {
    dugme.disabled = true;
    await yerindeUygula(slug, source, degisecek.map((b) => b.url), kutu, ozet);
    onay.remove();
  });
  onay.appendChild(dugme);
  ozet.after(onay);
}

async function yerindeUygula(slug, source, urls, kutu, ozet) {
  ozet.textContent = "Güncelleniyor…";
  let veri;
  try {
    veri = await yerindeIstek(slug, source, urls, true);
  } catch (err) {
    ozet.textContent = "Güncellenemedi (" + err.message + ").";
    return;
  }
  let yazilan = 0;
  for (const b of veri.bolumler) {
    const satir = yerindeSatiri(kutu, b.url);
    if (!b.degisen) continue;
    if (!b.yazildi) {
      if (satir) satir.textContent = "Bu arada değişmiş, atlandı; yeniden önizle.";
      continue;
    }
    yazilan += 1;
    if (satir) {
      satir.textContent = `YERİNDE GÜNCELLENDİ (${b.degisen} yer)`;
      if (b.arsiv_id) satir.appendChild(geriAlDugmesi(b.url, b.arsiv_id, satir));
    }
    await bolumuTazele(b.url);
  }
  ozet.textContent = `${yazilan} bölüm yerinde güncellendi (${veri.degisen} yer).`;
  bildir(ozet.textContent);
}

/* Yeniden çeviri işi: sunucuda arka planda koşar (panel kapansa da sürer). Her
   biten bölüm TELEFONDA da tazelenir: yeni kopya iner, okuyucuda açıksa yerinde
   yeniden çizilir. */
export async function yenidenCevir(slug, urls, kutu) {
  let isId;
  try {
    const res = await fetch(`/api/book/${encodeURIComponent(slug)}/retranslate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ urls }),
    });
    const veri = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(veri.detail || "sunucu " + res.status);
    isId = veri.job_id;
  } catch (err) {
    bildir("Yeniden çeviri başlatılamadı: " + err.message);
    return;
  }
  return yenidenCeviriyiIzle(isId, kutu);
}

/* `kutu`: sonuçların yazıldığı panel; kitap sayfasındaki karttan sürdürülen işte yoktur. */
export async function yenidenCeviriyiIzle(isId, kutu) {
  let ilerleme = kutu && kutu.querySelector(".terim-is-durum");
  if (kutu && !ilerleme) {
    ilerleme = document.createElement("p");
    ilerleme.className = "terim-is-durum";
    ilerleme.setAttribute("role", "status");
    kutu.hidden = false;
    kutu.appendChild(ilerleme);
  }
  const islenen = new Set();
  for (;;) {
    let is;
    try {
      const r = await fetch(`/api/bulk/${encodeURIComponent(isId)}`);
      if (!r.ok) throw new Error();
      is = await r.json();
    } catch {
      await new Promise((c) => setTimeout(c, IS_YOKLAMA_MS * 2));
      continue; // bağlantı koptu: iş sunucuda sürüyor, yoklamaya devam
    }
    if (ilerleme && ilerleme.isConnected) ilerleme.textContent = is.message || "";
    const sonuclar = (is.params && is.params.sonuclar) || {};
    for (const [url, sonuc] of Object.entries(sonuclar)) {
      if (islenen.has(url)) continue;
      islenen.add(url);
      const satir = kutu && kutu.querySelector(`li[data-url="${CSS.escape(url)}"] .terim-etki-sonuc`);
      if (satir) {
        satir.textContent = sonucEtiketi(sonuc);
        if (sonuc.arsiv_id) satir.appendChild(geriAlDugmesi(url, sonuc.arsiv_id, satir));
      }
      if (sonuc.durum === "tamam") await bolumuTazele(url);
    }
    if (is.state !== "running" && is.state !== "queued") {
      bildir(is.message || "Yeniden çeviri bitti.");
      return is;
    }
    await new Promise((c) => setTimeout(c, IS_YOKLAMA_MS));
  }
}

/* Yeni çeviri daha kötü çıktıysa (hizalama kaybı, kalıntı) eski çeviriye dönüş. */
function geriAlDugmesi(url, arsivId, satir) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "pill terim-geri-al";
  b.textContent = "Eski çeviriye dön";
  b.addEventListener("click", async () => {
    b.disabled = true;
    if (await arsivdenGeriYukle(url, arsivId)) {
      satir.textContent = "ESKİ ÇEVİRİYE DÖNÜLDÜ";
    } else {
      b.disabled = false;
    }
  });
  return b;
}

export async function arsivdenGeriYukle(url, arsivId) {
  try {
    const res = await fetch("/api/chapter/arsiv/geri", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, id: arsivId }),
    });
    if (!res.ok) throw new Error("sunucu " + res.status);
  } catch (err) {
    bildir("Eski çeviriye dönülemedi: " + err.message);
    return false;
  }
  await bolumuTazele(url);
  return true;
}

/* Sunucuda yeniden çevrilmiş bölümü telefona indir, okuyucuda açıksa yerinde yeniden çiz. */
export async function bolumuTazele(url) {
  await kopyayiYenile(url);
  const entry = entryFor(url);
  if (!entry || !entry.el || views.reader.hidden) return;
  try {
    const data = await fetchChapterData(url, false, false);
    const y = window.scrollY;
    if (data.content_type === "html") {
      entry.html = data.translation || "";
      renderHtmlContent(entry);
    } else {
      entry.paras = (data.translation || "").split(/\n\n+/).map((p) => p.trim()).filter(Boolean);
      entry.source = data.source ? data.source.split(/\n\n+/).map((p) => p.trim()) : [];
      // Künyenin BÜTÜN alanları: tek tek seçilince kalite raporu unutulmuş, "Yanlış alarm"
      // sunucuda düşen şüpheyi ekranda bırakıyordu (2026-12-14, kullanıcı bildirimi, 2170).
      Object.assign(entry, kunyeAlanlari(data), { model: data.model || entry.model });
      renderParagraphs(entry, "");
    }
    window.scrollTo(0, y); // okuma konumu korunur
  } catch {} // bağlantı yok: ekrandaki ve telefondaki eski metin durur
}

/* ---------- olaylar ---------- */

export function kur() {
  el("terimKaydet").addEventListener("click", kaydet);
  el("terimSil").addEventListener("click", sil);
  el("terimOner").addEventListener("click", () => oneriIste({ acik: true }));
  el("terimKapat").addEventListener("click", () => diyalogKapat(PANEL));
  el("terimBuBolum").addEventListener("click", buBolumdeUygula);
  el("terimEtkiBtn").addEventListener("click", etkiyiGoster);
  el("terimGecmisBtn").addEventListener("click", gecmisiGoster);
  el("terimYazimEkle").addEventListener("click", () => {
    const yazim = el("terimYazimYeni").value.trim();
    if (panel && panel.kayitli && yazim) ekIstegi("POST", "yazim", panel.kayitli, { yazim });
  });
  el("terimYazimAyri").addEventListener("click", ayriKayitAc);
  el("terimYazimYeni").addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    el("terimYazimEkle").click();
  });
  el("terimAnlamEkle").addEventListener("click", () => {
    const satir = anlamSatiri();
    el("terimAnlamlar").appendChild(satir);
    notuGuncelle();
    satir.querySelector("input").focus();
  });
  el("terimKosul").addEventListener("input", notuGuncelle);
  el("terimTekAnlam").addEventListener("click", tekAnlamli);
  el("terimKitabaBak").addEventListener("click", kitabaBakIste);
  el("terimKosulBol").addEventListener("click", kosuluBolIste);
  turYoneticisiniBagla();
  // Tür silinince o türdeki kayıtların türü sunucuda boşaldı: satırları tazele.
  document.addEventListener("sozluk-turler-degisti", async () => {
    const slug = durum.currentBookSlug;
    if (slug && !views.glossary.hidden) await listeyiTazele(slug);
  });
  // Ayarlar → "Önceki çeviri — Geri dön": açık bölümün en son arşivlenen çevirisi.
  el("arsivGeri")?.addEventListener("click", async () => {
    const e = activeEntry();
    if (!e) return;
    let arsiv = [];
    try {
      const res = await fetch(`/api/chapter/arsiv?url=${encodeURIComponent(e.url)}`);
      if (!res.ok) throw new Error();
      arsiv = (await res.json()).arsiv || [];
    } catch {
      bildir("Arşiv okunamadı (sunucuya ulaşılamadı).");
      return;
    }
    if (!arsiv.length) {
      bildir("Bu bölümün önceki bir çevirisi yok.");
      return;
    }
    const a = arsiv[0];
    const ne = [
      a.model || "model bilinmiyor",
      a.ceviri_zamani ? new Date(a.ceviri_zamani * 1000).toLocaleString("tr-TR") : null,
      a.hizali ? null : "hizalama yok",
      a.ihlal ? `${a.ihlal} sözlük ihlali` : null,
    ].filter(Boolean).join(", ");
    if (!window.confirm(`Önceki çeviriye dönülsün mü? (${ne})\nŞu anki çeviri de arşive konur.`)) return;
    if (await arsivdenGeriYukle(e.url, a.id)) bildir("Önceki çeviriye dönüldü.");
  });
  el("terimAynen").addEventListener("change", () => {
    const aynen = el("terimAynen").checked;
    el("terimKarsilik").disabled = aynen;
    if (aynen) el("terimKarsilik").value = el("terimKaynak").value.trim();
  });
  // Kaynak elle değiştirilince kayıt yeniden aranır (yazım varyantı dahil).
  el("terimKaynak").addEventListener("change", () => {
    if (panel) kaynagiSec(el("terimKaynak").value, { alandan: true });
  });
  for (const id of ["terimKaynak", "terimKarsilik", "terimKosul"]) {
    el(id).addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      if (id === "terimKaynak") kaynagiSec(el("terimKaynak").value, { alandan: true });
      else kaydet();
    });
  }
  // Okurun kendi işlemi sunucuya ulaştı: açık panelin çakışma tabanı onunla ilerler.
  kuyrukDinle((olay, { islem, taban } = {}) => {
    const ad = panel && (panel.kayitli || panel.kaynak);
    if (!ad || !islem?.source || islem.slug !== panel.slug || anahtarla(islem.source) !== anahtarla(ad)) return;
    if (olay === "gonderildi" && taban != null) {
      goruldu(ad, taban);
      if (islem.anlamlar) panel.eskiAnlamlar = islem.anlamlar;
    } else if (olay === "hata") {
      reddedileniGor(ad);
    }
  });
  el(PANEL).addEventListener("close", () => {
    durumuBirak();
    panel = null;
    yenidenSuz(); // sözlük ekranı açıksa değişiklik listeye yansısın
  });
}
