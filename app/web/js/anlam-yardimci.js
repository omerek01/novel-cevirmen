// TERİM paneli ANLAMLAR satırları ↔ sözlük kaydı (saf; Node testli).
// 1. satır = glossary.target + glossary.kosul; 2., 3. … satır = sozluk_anlam.
// Satır: { ne_zaman, karsilik, ingilizce (yalnız 1. satır), ad_mi, etiket, ilk_bolum, oneri? }

export const HER_YERDE = "her yerde";
export const DIGER = "diğer durumlarda";

const kat = (s) => String(s || "").trim().toLocaleLowerCase("tr");
const bosNeZaman = (s) => !kat(s) || kat(s) === HER_YERDE || kat(s) === DIGER;

export function kayittanSatirlar(kaynak, target, kosul, anlamlar = []) {
  const ilk = {
    ne_zaman: (kosul || "").trim() || (anlamlar.length ? DIGER : HER_YERDE),
    karsilik: target || "",
    ingilizce: !!target && kat(target) === kat(kaynak),
    ad_mi: false, etiket: null, ilk_bolum: null,
  };
  return [ilk, ...anlamlar.map((a) => ({
    ne_zaman: a.kosul || "", karsilik: a.target || "",
    ad_mi: !!a.ad_mi, etiket: a.etiket ?? null, ilk_bolum: a.ilk_bolum ?? null,
  }))];
}

function ekDolu(s) {
  return !!String(s.karsilik || "").trim() || !!String(s.ne_zaman || "").trim();
}

export function satirlardanKayit(kaynak, satirlar) {
  const [ilk, ...ekler] = satirlar;
  return {
    target: ilk.ingilizce ? kaynak : String(ilk.karsilik || "").trim() || kaynak,
    kosul: bosNeZaman(ilk.ne_zaman) ? "" : String(ilk.ne_zaman).trim(),
    anlamlar: ekler.filter(ekDolu).map((s) => ({
      target: String(s.karsilik || "").trim(),
      kosul: String(s.ne_zaman || "").trim(),
      ad_mi: !!s.ad_mi,
      etiket: s.etiket || null,
      ilk_bolum: s.ilk_bolum ?? null,
    })),
  };
}

// Ek satırda iki alan da dolu olmalı: koşulsuz iki karşılık modele "hangisi ne zaman" demez.
export function eksikSatir(satirlar) {
  for (let i = 1; i < satirlar.length; i++) {
    const s = satirlar[i];
    if (ekDolu(s) && (!String(s.karsilik || "").trim() || !String(s.ne_zaman || "").trim())) return i;
  }
  return -1;
}

const anahtar = (a) => JSON.stringify([a.target, a.kosul, !!a.ad_mi, a.etiket ?? null, a.ilk_bolum ?? null]);

export function anlamlarDegisti(eski = [], yeni = []) {
  return eski.length !== yeni.length || eski.some((a, i) => anahtar(a) !== anahtar(yeni[i]));
}

// `anlam-onerisi` yanıtını satırlara işler; kayıtlı karşılık ve okurun mevcut satırları korunur.
export function oneriyiUygula(satirlar, oneri) {
  const yeni = satirlar.map((s) => ({ ...s }));
  const [kayitli, ...ekler] = (oneri && oneri.satirlar) || [];
  if (kayitli && bosNeZaman(yeni[0].ne_zaman) && !bosNeZaman(kayitli.ne_zaman)) {
    yeni[0].ne_zaman = kayitli.ne_zaman;
  }
  const var_ = new Set(yeni.map((s) => kat(s.karsilik)));
  for (const s of ekler) {
    if (!s.karsilik || var_.has(kat(s.karsilik))) continue;
    var_.add(kat(s.karsilik));
    yeni.push({ ne_zaman: s.ne_zaman || "", karsilik: s.karsilik, ad_mi: false, etiket: null,
      ilk_bolum: null, oneri: true });
  }
  return yeni;
}
