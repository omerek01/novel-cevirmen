// Okuyucunun bekleme yazıları için canlı çeviri durumu: hangi model, hangi aşama.
import { modelAdlari, sureYaz } from "./kunye-yardimci.js";

/* Yükleme yazısı: "Yükleniyor…" yerine bölümü şu an hangi modelin, hangi aşamada çevirdiği
   (2026-12-11 kullanıcı isteği). Sunucu bellekteki canlı durumu verir (`/api/chapter/durum`);
   bölüm hazırsa ya da çeviri başlamadıysa etiket + geçen süre. Döner: durdurma fonksiyonu. */
const ASAMA_ADI = {
  bolum_analizi: "bölüm analizi", onceki_bolum_ozeti: "önceki bölüm özeti", cilalama: "cilalama",
  kalite_denetimi: "kalite denetimi", kalite_dogrulama: "kalite doğrulama", kalite_onarimi: "kalite onarımı",
  wayfinder_hakem: "hakem", hazirlik: "hazırlık", kisalma_onarimi: "kısalma onarımı", hizalama_onarimi: "hizalama onarımı",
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
    d.anahtar ? `anahtar #${d.anahtar}/${d.havuz}` : null,
    d.deneme > 1 ? `${d.deneme}. deneme` : null,
  ].filter(Boolean);
  // Neden beklendiğini göster: düşen anahtarlar, aynı anahtarda son hata, düşen modeller.
  const notlar = [
    d.hatalar && d.hatalar.length ? `düşen: ${d.hatalar.join(", ")}` : null,
    d.son_hata ? `son hata ${d.son_hata}` : null,
    d.dusenler && d.dusenler.length ? `çeviremedi: ${modelAdlari(d.dusenler.join(" + "))}` : null,
  ].filter(Boolean);
  const onek = d.amac === "prefetch" ? "Önden çeviri · " : "";
  return `${onek}${parcalar.join(" · ")} · ${sureYaz(d.gecen_sn)}${notlar.length ? ` (${notlar.join("; ")})` : ""}`;
}

/* "İptal" düğmesi: sunucudaki çeviriyi bırakır (sonuç kaydedilmez) ve bekleyen isteği
   keser. Süren model isteği sunucuda döndüğünde durur; okur beklemez. */
export function iptalDugmesi(url, ac) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "pill iptal-dugme";
  b.textContent = "İptal";
  b.addEventListener("click", async (e) => {
    e.stopPropagation();
    b.disabled = true;
    try {
      await fetch("/api/chapter/iptal", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }),
      });
    } catch { /* sunucuya ulaşılamasa da bekleme kesilir */ }
    ac.abort();
  });
  return b;
}

export function canliDurumIzle(url, yaz, etiket) {
  const bas = Date.now();
  let bitti = false;
  let son = null; // sunucudan son gelen durum ve işlemin yerel saatle başlangıcı
  // Yazı her saniye yerelde ilerler; sunucu 2 sn'de bir yalnız model/aşamayı tazeler
  // (eskiden sayı da sorguyla yenilendiği için 2–3 sn'de bir atlıyordu).
  const ciz = () => {
    if (bitti) return;
    const sn = (Date.now() - bas) / 1000;
    if (son) yaz(canliDurumMetni({ ...son.d, gecen_sn: (Date.now() - son.bas) / 1000 }));
    else yaz(sn >= 3 ? `${etiket} ${sureYaz(sn)}` : etiket);
  };
  const sor = async () => {
    if (bitti) return;
    let d = null;
    try {
      const r = await fetch(`/api/chapter/durum?url=${encodeURIComponent(url)}`, { cache: "no-store" });
      d = r.ok ? (await r.json()).durum : null;
    } catch { d = null; }
    // Başlangıç bir kez hesaplanır: sunucunun yuvarlanmış saniyesi sayıyı geri atlatmasın.
    // 2 sn'den çok kayarsa yeni bir işlem başlamıştır (ör. ön çeviri bitti, okuma başladı).
    const tahmin = d ? Date.now() - d.gecen_sn * 1000 : 0;
    son = d ? { d, bas: son && Math.abs(son.bas - tahmin) < 2000 ? son.bas : tahmin } : null;
    ciz();
    if (!bitti) setTimeout(sor, 2000);
  };
  yaz(etiket);
  const saat = setInterval(ciz, 1000);
  setTimeout(sor, 1200);
  return () => { bitti = true; clearInterval(saat); };
}
