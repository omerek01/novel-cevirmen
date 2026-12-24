// SAF (DOM'suz, Node testli): ayarlardaki "Durum" bölümünün satırları.
import { boyutYaz } from "./temel.js";

const an = (ms) =>
  new Date(ms).toLocaleString("tr-TR", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

/* `sunucu`: `/api/settings/durum` yanıtı, ulaşılamadıysa null. `sonYanit`: sunucunun bu cihaza en son yanıt
   verdiği an (ms). `sozluk`: sunucuya gitmemiş sözlük değişikliği. `cihazBayt`: bilinmiyorsa null. */
export function durumSatirlari({ sunucu, sonYanit, sozluk, cihazBayt }) {
  const isler = (sunucu?.isler || []).map(
    (i) => `${i.kitap}: ${i.done}/${i.total} bölüm, ${i.durum === "running" ? "sürüyor" : "bekliyor"}`);
  if (!sunucu) isler.push("Sunucudaki işler bilinmiyor");
  if (sozluk) isler.push(`${sozluk} sözlük değişikliği sunucuya gitmedi`);
  const satirlar = [
    ["Son kontrol", sunucu ? `${an(sonYanit)}, sunucu yanıt verdi`
      : "Sunucuya ulaşılamadı" + (sonYanit ? `; son yanıt ${an(sonYanit)}` : "")],
    ["Bekleyen işler", isler.join("\n") || "Yok"],
  ];
  if (sunucu) {
    const gorsel = sunucu.gorsel_bayt ? `, görseller ${boyutYaz(sunucu.gorsel_bayt)}` : "";
    satirlar.push(["Sunucudaki veri",
      `${sunucu.bolum} bölüm, veritabanı ${boyutYaz(sunucu.veritabani_bayt)}${gorsel}`]);
  }
  if (cihazBayt != null) satirlar.push(["Bu cihazdaki veri", boyutYaz(cihazBayt)]);
  return satirlar;
}
