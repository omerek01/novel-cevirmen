// Okuyucunun bekleme yazıları için canlı çeviri durumu: hangi model, hangi aşama.
import { modelAdlari, sureYaz } from "./kunye-yardimci.js";

/* Yükleme yazısı: "Yükleniyor…" yerine bölümü şu an hangi modelin, hangi aşamada çevirdiği
   (2026-12-11 kullanıcı isteği). Sunucu bellekteki canlı durumu verir (`/api/chapter/durum`);
   bölüm hazırsa ya da çeviri başlamadıysa etiket + geçen süre. Döner: durdurma fonksiyonu. */
const ASAMA_ADI = {
  bolum_analizi: "bölüm analizi", onceki_bolum_ozeti: "önceki bölüm özeti", cilalama: "cilalama",
  kalite_denetimi: "kalite denetimi", kalite_dogrulama: "kalite doğrulama", kalite_onarimi: "kalite onarımı",
  wayfinder_hakem: "hakem", kisalma_onarimi: "kısalma onarımı", hizalama_onarimi: "hizalama onarımı",
  sozluk_onarimi: "sözlük onarımı", karsilik_onarimi: "karşılık onarımı", sayi_onarimi: "sayı onarımı",
  alfabe_onarimi: "alfabe onarımı", kalinti_onarimi: "kalıntı onarımı", anlam_onarimi: "anlam onarımı",
  ret_onarimi: "ret onarımı", terim_alani_onarimi: "terim onarımı",
};
export function canliDurumMetni(d) {
  const asama = d.asama ? (ASAMA_ADI[d.asama] || d.asama.replace(/_/g, " ")) : "çeviri";
  const parcalar = [
    d.model ? modelAdlari(d.model) : null,
    asama,
    !d.asama && d.parca && d.parca !== "1/1" ? `parça ${d.parca}` : null,
    d.deneme > 1 ? `${d.deneme}. deneme` : null,
  ].filter(Boolean);
  return `${parcalar.join(" · ")} · ${sureYaz(d.gecen_sn)}`;
}
export function canliDurumIzle(url, yaz, etiket) {
  const bas = Date.now();
  let bitti = false;
  const tur = async () => {
    if (bitti) return;
    let d = null;
    try {
      const r = await fetch(`/api/chapter/durum?url=${encodeURIComponent(url)}`, { cache: "no-store" });
      d = r.ok ? (await r.json()).durum : null;
    } catch { d = null; }
    if (bitti) return;
    const sn = (Date.now() - bas) / 1000;
    yaz(d ? canliDurumMetni(d) : sn >= 3 ? `${etiket} ${sureYaz(sn)}` : etiket);
    setTimeout(tur, 2000);
  };
  yaz(etiket);
  setTimeout(tur, 1200);
  return () => { bitti = true; };
}
