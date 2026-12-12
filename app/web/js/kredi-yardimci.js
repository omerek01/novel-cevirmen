// AWS kredisi satırı (`/api/settings/aws-kredi`) için saf yardımcılar: DOM'a dokunmaz,
// `node --test` ile sınanır.

const AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
  "Eylül", "Ekim", "Kasım", "Aralık"];

export function tarihMetni(iso) {
  const [y, a, g] = String(iso).slice(0, 10).split("-").map(Number);
  if (!y || !a || !g) return "";
  return `${g} ${AYLAR[a - 1]} ${y}`;
}

/* AWS kredisi satırı (`/api/settings/aws-kredi`). Anahtar tanımsızsa satır hiç görünmez. */
export function awsKrediMetni(d) {
  if (!d || d.yok) return "";
  if (d.hata) return `AWS kredisi okunamadı: ${d.hata}`;
  const tutar = Number(d.kalan).toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const bitis = d.bitis ? ` · bitiş ${tarihMetni(d.bitis)}` : "";
  return `AWS kredisi: ${tutar} $ kaldı${bitis} (AWS günde birkaç kez günceller)`;
}
