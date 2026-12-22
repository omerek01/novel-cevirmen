/* Künye yardımcıları (DOM'suz, node testli): süre biçimi ve okunur model adı. */
export function sureYaz(sn) {
  const t = Math.max(0, Math.round(Number(sn) || 0));
  if (t < 60) return `${t} sn`;
  const sa = Math.floor(t / 3600), dk = Math.floor((t % 3600) / 60), kalan = t % 60;
  if (sa) return `${sa} sa ${dk} dk`;
  return kalan ? `${dk} dk ${kalan} sn` : `${dk} dk`;
}

// "vertex/gemini-4-argon" -> "4 Argon (ücretli)", "gemini-3.6-flash" -> "3.6 Flash".
export function modelAdi(ham) {
  // "...+gemma-onarim": Qwen çevirir, onarımı Gemma yapar (seçenek adı, API modeli değil).
  const onarimli = /\+gemma-onarim$/.test(String(ham || "").trim());
  const ad = String(ham || "").trim().replace(/\+gemma-onarim$/, "");
  const ucretli = /^(vertex|claude)\//.test(ad) || ad.startsWith("claude-");
  const kisa = ad
    .replace(/^[a-z0-9]+[:/]/, "")
    .replace(/:free$/, "")
    .replace(/^.*\//, "") // "google/gemma-4-31b-it" (OpenRouter) -> "gemma-4-31b-it"
    .replace(/^[a-z]+\./, "") // "google.gemma-4-31b" (Bedrock) -> "gemma-4-31b"
    .replace(/-e(\d+)b$/, "-E$1B") // "gemma-4-e2b" -> "Gemma 4 E2B"
    .replace(/^gemini-/, "")
    .replace(/-it$/, "")
    .replace(/-(\d+)b(?=-|$)/, "-$1B")
    .replace(/-a(\d+)b(?=-|$)/, "") // "gemma-4-26b-a4b" -> "Gemma 4 26B" (adım başına 4B: MoE ayrıntısı)
    .split("-")
    .map((p) => (p ? p[0].toUpperCase() + p.slice(1) : p))
    .join(" ");
  if (ad.startsWith("openrouter/")) return `${kisa} (OpenRouter)`; // aynı model Gemini'de de var
  if (ad.startsWith("cloudflare/")) return `${kisa} (Cloudflare)`; // Gemma 4 26B üç yoldan da var
  if (ad.startsWith("bedrock/")) return `${kisa} (Bedrock${onarimli ? ", Gemma onarımlı" : ""})`; // AWS kredisinden
  if (ad.startsWith("abonelik/")) return `${kisa} (abonelik)`; // aynı model API'den de var
  return ucretli ? `${kisa} (ücretli)` : kisa;
}

export function modelAdlari(ham) {
  return [...new Set(String(ham).split(" + ").map(modelAdi))].join(" + ");
}
