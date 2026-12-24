// SAF (DOM'suz, Node testli): ekleme alanına yazılan şey bağlantı mı, bölüm metni mi?
// Boşluksuz tek adres bağlantıdır, "https://" yazılmamış olsa da; gerisi metindir.
export function girdiyiCoz(ham) {
  const metin = (ham || "").trim();
  if (!metin) return { tur: null };
  if (/^https?:\/\/\S+$/i.test(metin)) return { tur: "url", url: metin };
  if (/^[\w-]+(\.[\w-]+)+\/\S+$/.test(metin)) return { tur: "url", url: "https://" + metin };
  return { tur: "metin", metin };
}
