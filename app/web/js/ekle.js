/* Kitap ekle: tek alan. Bağlantı, bölüm metni ya da dosya (EPUB, PDF, manga); türü uygulama anlar. */

import { diyalogAc, diyalogKapat } from "./diyalog.js";
import { girdiyiCoz } from "./ekle-yardimci.js";
import { navigate } from "./gezinme.js";
import { fetchBooks } from "./kutuphane.js";
import { el } from "./temel.js";

/* ---------- kitap ekle ---------- */
/* Metin taslağı localStorage'da yaşar — modal kapansa da kaybolmaz; başarılı gönderimde temizlenir. */
export const LS_PASTE_DRAFT = "novellink:pasteDraft";

const seciliDosya = () => el("fileInput").files[0] || null;

const TUR_METNI = {
  url: "Bağlantı: bölüm çekilir, çevrilir ve açılır.",
  manga: "Manga bağlantısı: sayfalar çekilir, balonlar çevrilir.",
  metin: "Bölüm metni: arka planda çevrilir, rafa eklenir. Kapatsan da taslağın kaybolmaz.",
  dosya: "Dosya: PDF sayfa sayfa, EPUB bölüm bölüm, manga balon balon, okudukça çevrilir.",
};

function turuGoster() {
  const girdi = girdiyiCoz(el("addGirdi").value);
  const tur = seciliDosya() ? "dosya" : isMangaUrl(girdi.url) ? "manga" : girdi.tur;
  el("addTur").textContent = TUR_METNI[tur] || "";
  el("addMetinAlanlari").hidden = tur !== "metin";
  el("addConfirm").textContent = tur === "dosya" ? "Yükle ve Oku" : "Ekle ve Oku";
}

// EPUB/PDF dosyasını içe aktar: ham gövde + XHR (yükleme yüzdesi). Başarıda ilk bölüme
// gider (reader sayfayı/bölümü OKUDUKÇA çevirir: PDF sayfa görseli, EPUB yerinde HTML).
// İçe aktarım ÇEVİRMEZ, yalnız sahneler → kota tek dosyayla tükenmez.
export function uploadFile() {
  const f = seciliDosya();
  const isPdf = /\.pdf$/i.test(f.name);
  const isEpub = /\.epub$/i.test(f.name);
  const isManga = /\.(cbz|zip|jpe?g|png|webp)$/i.test(f.name);
  if (!isPdf && !isEpub && !isManga)
    return alert("Yalnız EPUB, PDF veya manga (CBZ/ZIP/görsel) dosyası seçilebilir.");
  if (f.size > 50 * 1024 * 1024) return alert("Dosya 50MB sınırını aşıyor.");
  const path = isPdf ? "/api/import/pdf" : isEpub ? "/api/import/epub" : "/api/import/manga";
  const endpoint = path + `?filename=${encodeURIComponent(f.name)}`;

  const prog = el("uploadProgress");
  const bar = prog.querySelector(".upload-bar span");
  const status = el("uploadStatus");
  const btn = el("addConfirm");
  prog.hidden = false;
  bar.style.width = "0%";
  status.textContent = "Yükleniyor…";
  btn.disabled = true;

  const xhr = new XMLHttpRequest();
  xhr.open("POST", endpoint);
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable) bar.style.width = Math.round((e.loaded / e.total) * 100) + "%";
  };
  xhr.upload.onload = () => {
    bar.style.width = "100%";
    status.textContent = "İşleniyor… (bölümler ayıklanıyor)";
  };
  xhr.onload = () => {
    btn.disabled = false;
    if (xhr.status >= 200 && xhr.status < 300) {
      let data;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        status.textContent = "Geçersiz sunucu yanıtı.";
        return;
      }
      status.textContent = `${data.chapter_count} bölüm eklendi.`;
      el("fileInput").value = "";
      closeAddModal();
      navigate({ view: "reader", url: data.first_url });
    } else {
      let msg = `Hata (${xhr.status})`;
      try {
        msg = JSON.parse(xhr.responseText).detail || msg;
      } catch {}
      status.textContent = "Yüklenemedi: " + msg;
    }
  };
  xhr.onerror = () => {
    btn.disabled = false;
    status.textContent = "Yüklenemedi: ağ hatası.";
  };
  xhr.send(f);
}

export function savePasteDraft() {
  try {
    localStorage.setItem(LS_PASTE_DRAFT, JSON.stringify({
      book: el("pasteBookTitle").value,
      title: el("pasteChapterTitle").value,
      no: el("pasteChapterNo").value,
      text: girdiyiCoz(el("addGirdi").value).metin || "",
    }));
  } catch {}
}

export function restorePasteDraft() {
  try {
    const d = JSON.parse(localStorage.getItem(LS_PASTE_DRAFT)) || {};
    el("pasteBookTitle").value = d.book || "";
    el("pasteChapterTitle").value = d.title || "";
    el("pasteChapterNo").value = d.no || "";
    el("addGirdi").value = d.text || "";
  } catch {}
}

export async function fillPasteBookSelect() {
  const sel = el("pasteBookSelect");
  while (sel.options.length > 1) sel.remove(1);
  const books = (await fetchBooks()) || [];
  for (const b of books) {
    if (!b.slug.startsWith("paste-")) continue; // yalnız içe aktarılan kitaplara eklenebilir
    const opt = document.createElement("option");
    opt.value = b.slug;
    opt.textContent = b.title || b.slug;
    sel.appendChild(opt);
  }
}

export async function openAddModal() {
  el("addGirdi").value = "";
  restorePasteDraft();
  // Dosyayı sıfırla (önceki hata/ilerleme kalmasın).
  el("fileInput").value = "";
  el("uploadProgress").hidden = true;
  el("uploadStatus").textContent = "";
  turuGoster();
  diyalogAc("addModal");
  fillPasteBookSelect();
  el("addGirdi").focus();
}
export function closeAddModal() {
  savePasteDraft(); // taslak kaybolmasın
  diyalogKapat("addModal");
}

export async function submitPaste() {
  const btn = el("addConfirm");
  const text = girdiyiCoz(el("addGirdi").value).metin;
  const title = el("pasteChapterTitle").value.trim();
  const slug = el("pasteBookSelect").value || null;
  const no = parseInt(el("pasteChapterNo").value, 10);
  btn.disabled = true;
  try {
    const res = await fetch("/api/import/paste", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title,
        text,
        book_title: el("pasteBookTitle").value.trim() || null,
        slug,
        chapter_no: Number.isFinite(no) && no > 0 ? no : null,
      }),
    });
    if (!res.ok) throw new Error();
    const data = await res.json();
    try {
      localStorage.removeItem(LS_PASTE_DRAFT);
    } catch {}
    ["pasteBookTitle", "pasteChapterTitle", "pasteChapterNo", "addGirdi"].forEach(
      (id) => (el(id).value = "")
    );
    diyalogKapat("addModal");
    // Kitap görünümüne git: koşan paste-import işi ilerleme ekranını kendisi açar.
    navigate({ view: "book", slug: data.slug });
  } catch {
    alert("İçe aktarma başarısız — sunucuya ulaşılamadı veya metin reddedildi.");
  } finally {
    btn.disabled = false;
  }
}
// Manga siteleri (URL bölüm linki → siteden sayfa görselleri çekip Gemini-vision ile
// çevir). Roman siteleri metin akışına gider; manga siteleri resim akışına.
export function isMangaUrl(u) {
  return /asurascans?\.com|asuracomic\.net|reaperscans|flamecomics|mangadex\.org/i.test(u || "");
}

export async function importMangaUrl(url) {
  const btn = el("addConfirm");
  const orig = btn.innerHTML;
  btn.innerHTML = `<span class="loading-spinner" aria-hidden="true"></span> Manga çekiliyor…`;
  btn.disabled = true;
  try {
    const res = await fetch("/api/import/manga-url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    if (!res.ok) {
      const e = await res.json().catch(() => ({}));
      throw new Error(e.detail?.message || e.detail || `Hata (${res.status})`);
    }
    const data = await res.json();
    closeAddModal();
    navigate({ view: "reader", url: data.first_url });
  } catch (err) {
    alert("Manga çekilemedi: " + (err.message || err));
  } finally {
    btn.innerHTML = orig;
    btn.disabled = false;
  }
}

/* Olay kayıtları: modül yüklenirken DEĞİL, giriş noktası (`app.js`) sırayla
   çağırınca kurulur — döngüsel içe aktarmalarda yarım değerlendirilmiş bir
   modülün fonksiyonuna erken dokunulmasın. */
export function kur() {

  /* ---------- kitap ekle olayları ---------- */
  el("addCancel").addEventListener("click", closeAddModal);
  ["pasteBookTitle", "pasteChapterTitle", "pasteChapterNo", "addGirdi"].forEach((id) =>
    el(id).addEventListener("input", savePasteDraft)
  );
  el("addGirdi").addEventListener("input", () => {
    el("fileInput").value = ""; // son yaptığı geçerli: yazmaya dönen okur dosyadan vazgeçti
    turuGoster();
  });
  el("fileInput").addEventListener("change", turuGoster);
  el("pasteBookSelect").addEventListener("change", () => {
    // Mevcut kitaba eklerken kitap adı alanı anlamsız — gizle.
    el("pasteBookTitle").hidden = !!el("pasteBookSelect").value;
  });

  el("addConfirm").addEventListener("click", () => {
    if (seciliDosya()) return uploadFile();
    const { tur, url } = girdiyiCoz(el("addGirdi").value);
    if (!tur) return el("addGirdi").focus();
    if (tur === "metin") return submitPaste();
    if (isMangaUrl(url)) return importMangaUrl(url); // manga sitesi → sayfaları çek+çevir
    closeAddModal();
    navigate({ view: "reader", url });
  });
  el("addGirdi").addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || girdiyiCoz(el("addGirdi").value).tur !== "url") return;
    e.preventDefault(); // bağlantıda Enter gönderir, metinde satır açar
    el("addConfirm").click();
  });
  el("addModal").addEventListener("click", (e) => {
    if (e.target === el("addModal")) closeAddModal();
  });
}
