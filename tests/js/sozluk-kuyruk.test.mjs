// Sözlük yazma kuyruğu (sürüm 2) — saf mantık testleri. Çalıştırma:
//   node --test tests/js
// Varsayılan pytest koşusu bunu tests/test_js_birim.py üzerinden çağırır (Node
// yoksa atlar).
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  ESKI_KUYRUK_ANAHTARI,
  KUYRUK_ANAHTARI,
  anahtarla,
  kuyrukOlustur,
} from "../../app/web/js/sozluk-kuyruk.js";

function bellekDepo() {
  const m = new Map();
  return {
    m,
    bozuk: false,
    oku(k) {
      return m.has(k) ? m.get(k) : null;
    },
    yaz(k, v) {
      if (this.bozuk) throw Object.assign(new Error("dolu"), { name: "QuotaExceededError" });
      m.set(k, v);
    },
    sil(k) {
      m.delete(k);
    },
  };
}

// Her çağrıyı kaydeden, yanıtı testin elle vermesini bekleyen gönderici.
function elleGonderici() {
  const bekleyen = [];
  const gonder = (op) =>
    new Promise((coz, reddet) => bekleyen.push({ op: structuredClone(op), coz, reddet }));
  return { gonder, bekleyen };
}

const tamam = (govde = {}) => ({ durum: 200, govde });
const bekle = () => new Promise((r) => setTimeout(r, 0));

test("anahtarla yazım varyantlarını birleştirir, Türkçe yerel ayarı KULLANMAZ", () => {
  assert.equal(anahtarla("Ore Empire"), anahtarla("OreEmpire"));
  assert.equal(anahtarla("Ore-Empire"), "oreempire");
  assert.equal(anahtarla("Ice"), "ice"); // tr yerel ayarı "ıce" yapardı
});

test("YARIŞ: gönderim sürerken aynı terime yazılan yeni değer kuyrukta kalır ve gider", async () => {
  const depo = bellekDepo();
  const g = elleGonderici();
  const k = kuyrukOlustur({ depo, gonder: g.gonder });

  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz" });
  const ucus = k.bosalt();
  await bekle();
  assert.equal(g.bekleyen.length, 1);
  assert.equal(g.bekleyen[0].op.target, "Aziz");

  // A uçuştayken B yazılıyor.
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş" });
  g.bekleyen[0].coz(tamam());
  await bekle();
  await bekle();

  // A tamamlandı; B SİLİNMEDİ ve aynı turda gönderildi.
  assert.equal(g.bekleyen.length, 2);
  assert.equal(g.bekleyen[1].op.target, "Ermiş");
  g.bekleyen[1].coz(tamam());
  const sonuc = await ucus;
  assert.equal(sonuc.gonderilen, 2);
  assert.equal(k.islemler().length, 0);
});

test("gönderilmemiş işlemler birleşir: yazarken her değişiklik ayrı istek olmaz", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "A" });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Az" });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz" });
  const liste = k.islemler();
  assert.equal(liste.length, 1);
  assert.equal(liste[0].target, "Aziz");
});

test("koşul verilmeyen düzeltme az önce yazılan koşulu taşır; boş koşul temizler", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  k.ekle("kitap", "Great", { tur: "yaz", target: "Ulu", kosul: "rütbe" });
  k.ekle("kitap", "Great", { tur: "yaz", target: "Ulu!" });
  assert.equal(k.islemler()[0].kosul, "rütbe");
  k.ekle("kitap", "Great", { tur: "yaz", target: "Ulu", kosul: "" });
  assert.equal(k.islemler()[0].kosul, "");
});

test("köken örneği olmayan düzeltme az önce eklenen terimin örneğini taşır", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  const ornek = { bolum: 4, kaynak_cumle: "Great rank." };
  k.ekle("kitap", "Great", { tur: "yaz", target: "Ulu", ornek });
  k.ekle("kitap", "Great", { tur: "yaz", target: "Yüce" });
  assert.equal(k.islemler().length, 1);
  assert.deepEqual(k.islemler()[0].ornek, ornek);
  assert.equal(k.islemler()[0].target, "Yüce");
});

test("koşul hiç verilmediyse işlem koşul ALANI taşımaz (sunucu mevcut koşulu korur)", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  k.ekle("kitap", "Great", { tur: "yaz", target: "Ulu" });
  assert.equal("kosul" in k.islemler()[0], false);
});

test("DEPOLAMA HATASI yutulmaz: bellekte tutulur, olay yayılır, gönderim yine olur", async () => {
  const depo = bellekDepo();
  depo.bozuk = true;
  const olaylar = [];
  const k = kuyrukOlustur({ depo, gonder: async () => tamam(), olay: (ad, v) => olaylar.push([ad, v]) });

  const sonuc = k.ekle("kitap", "Kaan", { tur: "yaz", target: "Kaan" });
  assert.equal(sonuc.kalici, false);
  assert.equal(k.kalici(), false);
  assert.ok(olaylar.some(([ad, v]) => ad === "depolama" && v.kalici === false));
  assert.equal(k.islemler().length, 1, "işlem bellekte görünmeli");

  const bosaltma = await k.bosalt();
  assert.equal(bosaltma.gonderilen, 1);
  assert.equal(k.islemler().length, 0);
});

test("depolama düzelince kalıcılık geri gelir ve bellekteki işlemler yazılır", () => {
  const depo = bellekDepo();
  depo.bozuk = true;
  const k = kuyrukOlustur({ depo, gonder: elleGonderici().gonder });
  k.ekle("kitap", "Kaan", { tur: "yaz", target: "Kaan" });
  depo.bozuk = false;
  k.ekle("kitap", "Mira", { tur: "yaz", target: "Mira" });
  assert.equal(k.kalici(), true);
  const kayitli = JSON.parse(depo.m.get(KUYRUK_ANAHTARI));
  assert.deepEqual(kayitli.islemler.map((o) => o.source), ["Kaan", "Mira"]);
});

test("4xx işlemi SİLMEZ: hata durumunda saklanır, diğer terimler gönderilmeye devam eder", async () => {
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async (op) => (op.source === "Bozuk" ? { durum: 422, mesaj: "geçersiz" } : tamam()),
  });
  k.ekle("kitap", "Bozuk", { tur: "yaz", target: "x" });
  k.ekle("kitap", "Kaan", { tur: "yaz", target: "Kaan" });
  const sonuc = await k.bosalt();
  assert.equal(sonuc.hatali, 1);
  assert.equal(sonuc.gonderilen, 1);
  const kalan = k.islemler();
  assert.equal(kalan.length, 1);
  assert.equal(kalan[0].durum, "hata");
  assert.equal(kalan[0].hata.kod, 422);
  assert.equal(k.kaynakDurumu("kitap", "Bozuk"), "hata");
});

test("aynı terimin YENİ işlemi başarılı olunca eski hata işlemi düşer", async () => {
  let reddet = true;
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async () => (reddet ? { durum: 400, mesaj: "hayır" } : tamam()),
  });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "X" });
  await k.bosalt();
  assert.equal(k.islemler()[0].durum, "hata");
  // Hata işlemi uçuşta değil ama durumu "hata": yeni yazım onu BİRLEŞTİRİR.
  reddet = false;
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz" });
  await k.bosalt();
  assert.equal(k.islemler().length, 0);
});

for (const kod of [429, 408, 500, 503]) {
  test(`${kod} yeniden denenir: işlem bekliyor kalır, tur durur`, async () => {
    const cagrilar = [];
    const k = kuyrukOlustur({
      depo: bellekDepo(),
      gonder: async (op) => {
        cagrilar.push(op.source);
        return { durum: kod, mesaj: "sonra" };
      },
    });
    k.ekle("kitap", "A", { tur: "yaz", target: "a" });
    k.ekle("kitap", "B", { tur: "yaz", target: "b" });
    const sonuc = await k.bosalt();
    assert.equal(sonuc.yenidenDenenecek, true);
    assert.deepEqual(cagrilar, ["A"], "ilk yeniden-denenir yanıtta tur durmalı");
    const [a] = k.islemler();
    assert.equal(a.durum, "bekliyor");
    assert.equal(a.deneme, 1);
    assert.equal(a.sonHata.kod, kod);
  });
}

test("ağ hatası (fırlatma) yeniden denenir", async () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: async () => { throw new Error("ağ"); } });
  k.ekle("kitap", "A", { tur: "yaz", target: "a" });
  const sonuc = await k.bosalt();
  assert.equal(sonuc.yenidenDenenecek, true);
  assert.equal(k.islemler()[0].durum, "bekliyor");
});

test("yenidenDene hatayı bekliyora çevirir, vazgec işlemi siler", async () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: async () => ({ durum: 400 }) });
  k.ekle("kitap", "A", { tur: "yaz", target: "a" });
  await k.bosalt();
  const [op] = k.islemler();
  k.yenidenDene(op.id);
  assert.equal(k.islemler()[0].durum, "bekliyor");
  k.vazgec(op.id);
  assert.equal(k.islemler().length, 0);
});

test("TEK UÇUŞ: eşzamanlı boşaltma aynı işlemi iki kez göndermez", async () => {
  let cagri = 0;
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async () => {
      cagri += 1;
      await bekle();
      return tamam();
    },
  });
  k.ekle("kitap", "A", { tur: "yaz", target: "a" });
  await Promise.all([k.bosalt(), k.bosalt(), k.bosalt()]);
  assert.equal(cagri, 1);
});

test("uçuştaki silmeyi bekleyip eklenen GERİ AL kuyrukta kalmaz, hemen gider", async () => {
  const giden = [];
  let bitti;
  const silindi = new Promise((coz) => (bitti = coz));
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async (op) => {
      giden.push(op.tur);
      await bekle();
      k.bosalt(); // gönderim sürerken gelen çağrı aynı işlemi ikinci kez göndermesin
      return tamam();
    },
    olay: (ad) => ad === "gonderildi" && bitti(),
  });
  k.ekle("kitap", "Great", { tur: "sil" });
  k.bosalt();
  await silindi; // tur son bakışını yaptı, henüz kapanmadı
  k.ekle("kitap", "Great", { tur: "geri", kayit: { source: "Great" } });
  await k.bosalt();
  assert.deepEqual(giden, ["sil", "geri"]);
  assert.deepEqual(k.islemler(), []);
});

test("eski kuyruk biçimi göç eder ve eski anahtar silinir", () => {
  const depo = bellekDepo();
  depo.m.set(ESKI_KUYRUK_ANAHTARI, JSON.stringify({ kitap: { Kaan: "Kaan", Eski: null } }));
  const k = kuyrukOlustur({ depo, gonder: elleGonderici().gonder });
  assert.equal(k.eskiKuyruguTasi(), 2);
  const liste = k.islemler("kitap");
  assert.deepEqual(liste.map((o) => [o.source, o.tur]), [["Kaan", "yaz"], ["Eski", "sil"]]);
  assert.equal(depo.m.has(ESKI_KUYRUK_ANAHTARI), false);
});

test("göç depolamaya yazılamazsa eski anahtar SİLİNMEZ (tek kalıcı kopya odur)", () => {
  const depo = bellekDepo();
  depo.m.set(ESKI_KUYRUK_ANAHTARI, JSON.stringify({ kitap: { Kaan: "Kaan" } }));
  depo.bozuk = true;
  const k = kuyrukOlustur({ depo, gonder: elleGonderici().gonder });
  k.eskiKuyruguTasi();
  assert.equal(depo.m.has(ESKI_KUYRUK_ANAHTARI), true);
});

test("bindir: bekleyen yazma/silme ve koşul sunucu listesinin üstüne gelir", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  k.ekle("kitap", "OreEmpire", { tur: "yaz", target: "Ork İmparatorluğu", kosul: "ırk" });
  k.ekle("kitap", "Eski", { tur: "sil" });
  k.ekle("kitap", "Yeni", { tur: "yaz", target: "Yeni" });
  k.ekle("baska", "Kaan", { tur: "sil" });
  const { terms, kosullar } = k.bindir(
    "kitap",
    { "Ore Empire": "Maden İmparatorluğu", Eski: "x", Kaan: "Kaan" },
    { Eski: "silinecek" }
  );
  assert.deepEqual(terms, { "Ore Empire": "Ork İmparatorluğu", Kaan: "Kaan", Yeni: "Yeni" });
  assert.deepEqual(kosullar, { "Ore Empire": "ırk" });
});

test("bindir: reddedilen (hata) değer ekrandan kaybolmaz", async () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: async () => ({ durum: 400 }) });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz" });
  await k.bosalt();
  assert.equal(k.bindir("kitap", {}).terms.Saint, "Aziz");
});

test("gonderildi olayı yanıt gövdesini taşır (liste sunucu hâliyle tazelenebilsin)", async () => {
  const olaylar = [];
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async () => tamam({ terms: { Kaan: "Kaan" } }),
    olay: (ad, v) => olaylar.push([ad, v]),
  });
  k.ekle("kitap", "Kaan", { tur: "yaz", target: "Kaan" });
  await k.bosalt();
  const [, veri] = olaylar.find(([ad]) => ad === "gonderildi");
  assert.deepEqual(veri.govde, { terms: { Kaan: "Kaan" } });
  assert.equal(veri.islem.source, "Kaan");
});

test("geri işlemi silinen kaydı karşılığı ve koşuluyla listeye bindirir", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  k.ekle("kitap", "Great", { tur: "sil" });
  k.ekle("kitap", "Great", {
    tur: "geri",
    kayit: { source: "Great", target: "Ulu", kosul: "rütbe", origin: "auto", first_chapter: 4 },
  });
  const liste = k.islemler();
  assert.equal(liste.length, 1, "geri, bekleyen silmeyle birleşir");
  assert.equal(liste[0].tur, "geri");
  const { terms, kosullar } = k.bindir("kitap", {});
  assert.equal(terms.Great, "Ulu");
  assert.equal(kosullar.Great, "rütbe");
});

test("uçuştaki silmenin kimliği okunabilir (geri alma uçuştaki işleme dokunmasın)", async () => {
  const g = elleGonderici();
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: g.gonder });
  const { id } = k.ekle("kitap", "Great", { tur: "sil" });
  const ucus = k.bosalt();
  await bekle();
  assert.equal(k.ucustakiKimlik(), id);
  g.bekleyen[0].coz(tamam({ silinen: { source: "Great", target: "Ulu" } }));
  await ucus;
  assert.equal(k.ucustakiKimlik(), null);
});

test("ÇAKIŞMA TABANI: bekleyen eski işlemin tabanı birleşmede korunur", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz", taban_surum: 3 });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", taban_surum: 4 });
  assert.equal(k.islemler()[0].taban_surum, 3);
});

test("ÇAKIŞMA TABANI: gönderilen işlemden sonra yazılanın tabanı yeni sürüme taşınır", async () => {
  const g = elleGonderici();
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: g.gonder });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz", taban_surum: 1 });
  const ucus = k.bosalt();
  await bekle();
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", taban_surum: 1 }); // uçuşta: birleşmez
  g.bekleyen[0].coz(tamam({ kayit: { source: "Saint", surum: 2 } }));
  await bekle();
  await bekle();
  assert.equal(g.bekleyen[1].op.taban_surum, 2, "kendi önceki kaydıyla çakışmamalı");
  g.bekleyen[1].coz(tamam({ kayit: { source: "Saint", surum: 3 } }));
  await ucus;
  assert.equal(k.islemler().length, 0);
});

test("409 işlemi SİLMEZ, güncel kaydı saklar; tabaniYenile ile yeniden gider", async () => {
  let cevap = { durum: 409, mesaj: "başka cihazda değişti", guncel: { target: "Evliya", surum: 5 } };
  const gonderilen = [];
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async (op) => {
      gonderilen.push(structuredClone(op));
      return cevap;
    },
  });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz", taban_surum: 4 });
  await k.bosalt();
  const [op] = k.islemler();
  assert.equal(op.durum, "hata");
  assert.deepEqual(op.hata.guncel, { target: "Evliya", surum: 5 });
  cevap = tamam();
  k.tabaniYenile(op.id, 5);
  await k.bosalt();
  assert.equal(gonderilen.at(-1).taban_surum, 5);
  assert.equal(k.islemler().length, 0);
});

test("reddedilmiş (hata) işlemle birleşen yeni yazım KENDİ tabanını kullanır", async () => {
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async () => ({ durum: 409, mesaj: "", guncel: null }),
  });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz", taban_surum: 1 });
  await k.bosalt();
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", taban_surum: 0 });
  assert.equal(k.islemler().length, 1);
  assert.equal(k.islemler()[0].taban_surum, 0);
});

test("terim türü işlem türüyle karışmaz ve birleşmede taşınır", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz", terim_turu: "rutbe" });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş" });
  const [op] = k.islemler();
  assert.equal(op.tur, "yaz");
  assert.equal(op.terim_turu, "rutbe");
});


test("ek anlamlar terimle aynı işlemde durur, birleşen kayıtta kaybolmaz", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: async () => ({ durum: 200 }) });
  const oyuk = [{ target: "Oyuk", kosul: "dağda" }];
  k.ekle("kitap", "Hollow", { tur: "yaz", target: "Kovan", anlamlar: oyuk, onceki_anlamlar: [] });
  k.ekle("kitap", "Hollow", { tur: "yaz", target: "Petek" });
  let [op] = k.islemler("kitap");
  assert.deepEqual([op.target, op.anlamlar, op.onceki_anlamlar], ["Petek", oyuk, []]);
  assert.deepEqual(k.bekleyenAnlamlar("kitap", "hollow"), oyuk);
  // Okur vazgeçip satırı sildi: son niyet kazanır.
  k.ekle("kitap", "Hollow", { tur: "yaz", target: "Petek", anlamlar: [], onceki_anlamlar: [] });
  [op] = k.islemler("kitap");
  assert.deepEqual(op.anlamlar, []);
  assert.equal(k.bekleyenAnlamlar("baska", "Hollow"), null);
});

test("uçuştaki kayıttan sonraki düzenleme onun ek anlamlarını taban alır", async () => {
  let birak;
  const gidenler = [];
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: (op) => {
      gidenler.push(structuredClone(op));
      if (gidenler.length > 1) return Promise.resolve({ durum: 200, govde: { kayit: { surum: 5 } } });
      return new Promise((coz) => { birak = () => coz({ durum: 200, govde: { kayit: { surum: 4 } } }); });
    },
  });
  const a = [{ target: "Oyuk", kosul: "dağda" }];
  const b = [{ target: "Çukur", kosul: "dağda" }];
  k.ekle("kitap", "Hollow", { tur: "yaz", target: "Kovan", anlamlar: a, onceki_anlamlar: [], taban_surum: 3 });
  const bitti = k.bosalt();
  k.ekle("kitap", "Hollow", { tur: "yaz", target: "Kovan", anlamlar: b, onceki_anlamlar: [], taban_surum: 3 });
  birak();
  await bitti;
  assert.deepEqual(gidenler[1].onceki_anlamlar, a);
  assert.equal(gidenler[1].taban_surum, 4);
});

test("birleşen işlemde koşul ve ek anlam AYNI düzenlemeden gelir; Benimkini yaz sunucudaki listeyi taban alır", async () => {
  const yanitlar = [new Error("ağ"), new Error("ağ"),
    { durum: 409, guncel: { surum: 7, anlamlar: [{ target: "Boşluk", kosul: "x" }] } }, tamam()];
  const gidenler = [];
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: async (op) => {
    gidenler.push(structuredClone(op));
    const y = yanitlar.shift();
    if (y instanceof Error) throw y;
    return y;
  } });
  const a = [{ target: "Oyuk", kosul: "a" }];
  const b = [{ target: "Çukur", kosul: "b" }];
  k.ekle("kitap", "Hollow", { tur: "yaz", target: "Kovan", kosul: "1", anlamlar: a, onceki_anlamlar: [], taban_surum: 3 });
  const ucus = k.bosalt(); // ilk işlem uçuşta: ikincisi ayrı satır olur, ikisi de bekler
  k.ekle("kitap", "Hollow", { tur: "yaz", target: "Kovan", kosul: "2", anlamlar: b, onceki_anlamlar: [], taban_surum: 3 });
  await ucus;
  k.ekle("kitap", "Hollow", { tur: "yaz", target: "Petek" });
  const [op] = k.islemler("kitap");
  assert.deepEqual([op.kosul, op.anlamlar, op.onceki_anlamlar], ["2", b, []]);
  await k.bosalt();
  await k.bosalt();
  assert.equal(k.islemler("kitap")[0].durum, "hata");
  k.tabaniYenile(k.islemler("kitap")[0].id, 7);
  await k.bosalt();
  assert.deepEqual([gidenler.at(-1).taban_surum, gidenler.at(-1).onceki_anlamlar], [7, [{ target: "Boşluk", kosul: "x" }]]);
});
