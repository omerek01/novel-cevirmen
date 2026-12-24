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

test("gonderildi olayı okurun yeni çakışma tabanını taşır (açık panel onunla ilerler)", async () => {
  for (const [tur, govde, taban] of [
    ["yaz", { kayit: { surum: 4 } }, 4],
    ["sil", { silinen: null }, 0],
    ["geri", { taban_surum: 7, kayit: { surum: 9 } }, 7],
    ["geri", { taban_surum: null, kayit: { surum: 9 } }, null],
  ]) {
    let veri;
    const k = kuyrukOlustur({
      depo: bellekDepo(),
      gonder: async () => tamam(govde),
      olay: (ad, v) => { if (ad === "gonderildi") veri = v; },
    });
    k.ekle("kitap", "Saint", { tur, target: "Aziz" });
    await k.bosalt();
    assert.equal(veri.taban, taban, tur);
  }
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

test("uçuştaki silme geri alınınca ondan vazgeçilmez, arkasından geri alma gider", async () => {
  const g = elleGonderici();
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: g.gonder });
  const silme = k.ekle("kitap", "Great", { tur: "sil" });
  const ucus = k.bosalt();
  await bekle();
  k.silmeyiGeriAl("kitap", "Great", silme);
  g.bekleyen[0].coz(tamam({ silinen: { source: "Great", target: "Ulu" } }));
  await bekle();
  assert.deepEqual([g.bekleyen[1].op.tur, g.bekleyen[1].op.istek], ["geri", silme.istek]);
  g.bekleyen[1].coz(tamam());
  await ucus;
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

// Taban geri yazılan kaydın sürümü olur: 3 ile gitse okur kendi kaydıyla çakışırdı. Geri alma yazmadıysa
// yanıttaki kayıt (sürüm 7) öteki cihazındır; taban ona taşınsa okur görmediği düzeltmeyi uyarısız ezerdi.
for (const [ad, yanittaki, beklenen] of [["yazdı", 7, 7], ["silme ulaşmamış", null, 3], ["yerinde başka kayıt var", 0, 0]]) {
  test(`GERİ AL beklerken kaydedilen terim: önce geri alma gider, düzenlemenin tabanını sunucu söyler (${ad})`, async () => {
    const gidenler = [];
    const k = kuyrukOlustur({
      depo: bellekDepo(),
      gonder: async (op) => {
        gidenler.push([op.tur, op.target, op.taban_surum]);
        return tamam({ kayit: { source: "Saint", surum: 7 }, taban_surum: yanittaki });
      },
    });
    k.ekle("kitap", "Saint", { tur: "geri", kayit: { source: "Saint", target: "Aziz", kosul: "rütbe" } });
    k.ekle("kitap", "Saint", { tur: "yaz", target: "Er", taban_surum: 3 });
    k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", taban_surum: 3 });
    assert.deepEqual(k.bindir("kitap", {}), { terms: { Saint: "Ermiş" }, kosullar: { Saint: "rütbe" } });
    await k.bosalt();
    assert.deepEqual(gidenler, [["geri", undefined, undefined], ["yaz", "Ermiş", beklenen]]);
  });
}

test("uçuştaki silmenin GERİ AL'ı uygulama kapanınca unutulmaz, geri alınan silme bir daha gönderilmez", async () => {
  const depo = bellekDepo();
  const g = elleGonderici();
  const k = kuyrukOlustur({ depo, gonder: g.gonder });
  const { istek } = k.ekle("kitap", "Saint", { tur: "sil" });
  k.bosalt();
  await bekle();
  k.ekle("kitap", "Saint", { tur: "geri", istek });
  // Silme sunucuda kesinleşmedi: listedeki terim koşuluyla yerinde görünür.
  assert.deepEqual(k.bindir("kitap", { Saint: "Aziz" }, { Saint: "rütbe" }),
    { terms: { Saint: "Aziz" }, kosullar: { Saint: "rütbe" } });

  const gidenler = [];
  const acilan = kuyrukOlustur({ depo, gonder: async (op) => {
    gidenler.push([op.tur, op.istek]);
    return tamam();
  } });
  await acilan.bosalt();
  assert.deepEqual(gidenler, [["geri", g.bekleyen[0].op.istek]]);
  assert.deepEqual(acilan.islemler(), []);
});

test("uçuştaki silme dönünce bekleyen GERİ AL silinen kaydı alır", async () => {
  const g = elleGonderici();
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: g.gonder });
  const { istek } = k.ekle("kitap", "Saint", { tur: "sil" });
  const bitti = k.bosalt();
  await bekle();
  k.ekle("kitap", "Saint", { tur: "geri", istek });
  const silinen = { source: "Saint", target: "Aziz", kosul: "rütbe" };
  g.bekleyen[0].coz(tamam({ silinen }));
  await bekle();
  assert.deepEqual([g.bekleyen[1].op.tur, g.bekleyen[1].op.kayit], ["geri", silinen]);
  assert.deepEqual(k.bindir("kitap", {}), { terms: { Saint: "Aziz" }, kosullar: { Saint: "rütbe" } });
  g.bekleyen[1].coz(tamam());
  await bitti;
  assert.deepEqual(k.islemler(), []);
});

for (const [ad, sonuc] of [["ağ hatası", null], ["503", { durum: 503 }], ["409", { durum: 409, guncel: null }]]) {
  test(`silme ${ad} alırsa GERİ AL yine gider, silme yinelenmez`, async () => {
    const g = elleGonderici();
    const k = kuyrukOlustur({ depo: bellekDepo(), gonder: g.gonder });
    const { istek } = k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 3 });
    const ilk = k.bosalt();
    await bekle();
    k.ekle("kitap", "Saint", { tur: "geri", istek });
    if (sonuc) g.bekleyen[0].coz(sonuc);
    else g.bekleyen[0].reddet(new TypeError("Failed to fetch"));
    await bekle();
    const son = k.bosalt(); // 409'da aynı tur sürer, ötekilerde bağlantı dönünce yeni tur
    await bekle();
    assert.deepEqual(g.bekleyen.map((b) => b.op.tur), ["sil", "geri"]);
    g.bekleyen[1].coz(tamam());
    await Promise.all([ilk, son]);
    assert.deepEqual(k.islemler(), []);
  });
}

test("GERİ AL'dan sonra yine silip vazgeçmek ilk GERİ AL'ı düşürmez", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  k.ekle("kitap", "Saint", { tur: "geri", kayit: { source: "Saint", target: "Aziz" } });
  const { id } = k.ekle("kitap", "Saint", { tur: "sil" });
  assert.deepEqual(k.bindir("kitap", {}).terms, {});
  k.vazgec(id);
  assert.deepEqual(k.bindir("kitap", {}).terms, { Saint: "Aziz" });
});

test("bekleyen silme ikinci kez istenince yinelenmez; GERİ AL'dan sonraki silme yeni numara alır", async () => {
  const gidenler = [];
  let bagli = false;
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async (op) => {
      if (!bagli) throw new TypeError("Failed to fetch");
      gidenler.push([op.tur, op.istek]);
      return tamam();
    },
  });
  const ilk = k.ekle("kitap", "Saint", { tur: "sil" });
  await k.bosalt();
  // İlk istek sunucuya ulaşmış olabilir: ikincisi ayrı numarayla gitse "silinecek kayıt yok" yanıtı alırdı.
  assert.deepEqual(k.ekle("kitap", "saint", { tur: "sil" }), ilk);
  assert.deepEqual(k.islemler().map((o) => [o.id, o.deneme]), [[ilk.id, 1]]);
  k.ekle("kitap", "Saint", { tur: "geri", istek: ilk.istek });
  const son = k.ekle("kitap", "Saint", { tur: "sil" });
  assert.notEqual(son.istek, ilk.istek);
  bagli = true;
  await k.bosalt();
  assert.deepEqual(gidenler, [["geri", ilk.istek], ["sil", son.istek]]);
});

test("eski sürümden kalan numarasız silme, başka terimin geri alınması yüzünden atlanmaz", async () => {
  const depo = bellekDepo();
  depo.yaz(KUYRUK_ANAHTARI, JSON.stringify({ surum: 2, sayac: 2, islemler: [
    { id: 1, slug: "kitap", source: "Saint", tur: "sil", durum: "bekliyor", deneme: 0 },
    { id: 2, slug: "kitap", source: "Mira", tur: "geri", kayit: { source: "Mira" }, durum: "bekliyor", deneme: 0 },
  ] }));
  const gidenler = [];
  const k = kuyrukOlustur({ depo, gonder: async (op) => (gidenler.push(op.source), tamam()) });
  await k.bosalt();
  assert.deepEqual(gidenler, ["Saint", "Mira"]);
});

test("GERİ AL beklerken düzenlenen ek anlamların tabanı okurun gördüğü listedir, sunucudaki değil", async () => {
  const ermis = { target: "Ermiş", kosul: "dinî metinde", ilk_bolum: 1 };
  const golge = { target: "Gölge", kosul: "gölge olarak" };
  // Silmenin yanıtı kaybolduysa silinen kayıt bilinmez: ekranda ek anlam yoktu, okur silmiş sayılmamalı.
  for (const [kayit, gorunen] of [[{ source: "Saint", target: "Aziz", anlamlar: [ermis] }, [ermis]], [undefined, []]]) {
    const gidenler = [];
    const k = kuyrukOlustur({
      depo: bellekDepo(),
      gonder: async (op) => (gidenler.push(op), tamam({ kayit: { source: "Saint", surum: 7 }, anlamlar: [ermis, ermis] })),
    });
    k.ekle("kitap", "Saint", { tur: "geri", istek: "n1", kayit });
    k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz" }); // künyeden yalnız karşılık
    assert.deepEqual(k.bekleyenAnlamlar("kitap", "Saint") ?? [], gorunen);
    k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz", anlamlar: [...gorunen, golge], onceki_anlamlar: gorunen });
    await k.bosalt();
    assert.deepEqual([gidenler[1].anlamlar, gidenler[1].onceki_anlamlar], [[...gorunen, golge], gorunen]);
  }
});

test("409 alan silme yeniden istenince taze tabanla yeni işlem açılır", async () => {
  const tabanlar = [];
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async (op) => (tabanlar.push(op.taban_surum) === 1 ? { durum: 409, guncel: { surum: 5 } } : tamam()),
  });
  k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 3 });
  await k.bosalt();
  k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 5 });
  await k.bosalt();
  assert.deepEqual([tabanlar, k.islemler()], [[3, 5], []]);
});

// ---------- istek numarası (2026-12-24) ----------
const agHatasi = () => { throw new TypeError("Failed to fetch"); };

test("yerine yenisi yazılan işlemlerin numaraları yeni işlemle gider", async () => {
  const gidenler = [];
  let bagli = false;
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async (op) => (bagli ? (gidenler.push(op), tamam()) : agHatasi()),
  });
  const numaralar = [];
  for (const alanlar of [{ tur: "yaz", target: "Aziz" }, { tur: "yaz", target: "Ermiş" }, { tur: "sil" }]) {
    numaralar.push(k.ekle("kitap", "Saint", { ...alanlar, taban_surum: 3 }).istek);
    await k.bosalt(); // istek yola çıktı, yanıtı gelmedi: sunucuya ulaşmış olabilir
  }
  assert.equal(new Set(numaralar.filter(Boolean)).size, 3);
  bagli = true;
  await k.bosalt();
  assert.deepEqual(gidenler.map((o) => [o.tur, o.istek, o.yerine]), [["sil", numaralar[2], numaralar.slice(0, 2)]]);
});

test("sonraki düzenlemenin tabanı yazılan sürümdür, yanıta karışan öteki cihazın kaydı değil", async () => {
  const g = elleGonderici();
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: g.gonder });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz", taban_surum: 1 });
  const ucus = k.bosalt();
  await bekle();
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", taban_surum: 1 });
  g.bekleyen[0].coz(tamam({ kayit: { source: "Saint", target: "ÖTEKİ", surum: 3 }, taban_surum: 2 }));
  await bekle();
  assert.equal(g.bekleyen[1].op.taban_surum, 2);
  g.bekleyen[1].coz(tamam());
  await ucus;
});

for (const denendi of [false, true]) {
  test(`gönderilmemiş düzenleme + sil + GERİ AL düzenlemeyi geri getirir (istek ${denendi ? "denendi" : "yola çıkmadı"})`, async () => {
    const gidenler = [];
    let bagli = false;
    const k = kuyrukOlustur({
      depo: bellekDepo(),
      gonder: async (op) => {
        if (!bagli) agHatasi();
        gidenler.push([op.tur, op.target, op.taban_surum, op.kosul]);
        return tamam(op.tur === "geri" ? { kayit: { source: "Saint", surum: 7 }, taban_surum: 7 } : {});
      },
    });
    k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", kosul: "rütbe", taban_surum: 3 });
    const silme = k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 3 });
    if (denendi) await k.bosalt();
    k.silmeyiGeriAl("kitap", "Saint", silme);
    assert.deepEqual(k.bindir("kitap", { Saint: "Aziz" }), { terms: { Saint: "Ermiş" }, kosullar: { Saint: "rütbe" } });
    bagli = true;
    await k.bosalt();
    assert.deepEqual(gidenler, denendi
      ? [["geri", undefined, undefined, undefined], ["yaz", "Ermiş", 7, "rütbe"]]
      : [["yaz", "Ermiş", 3, "rütbe"]]);
    assert.deepEqual(k.islemler(), []);
  });
}

test("sunucuda hiç olmayan terimin silinmesi geri alınınca yalnız yazma gider, yeni numarayla", () => {
  const k = kuyrukOlustur({ depo: bellekDepo(), gonder: elleGonderici().gonder });
  const ilk = k.ekle("kitap", "Neph", { tur: "yaz", target: "Nef", taban_surum: 0 });
  const silme = k.ekle("kitap", "Neph", { tur: "sil", taban_surum: 0 });
  k.vazgec(silme.id); // silme tamamlandı: sunucu "kayıt yoktu" dedi
  k.silmeyiGeriAl("kitap", "Neph", silme, null);
  const [op, ...kalan] = k.islemler();
  assert.deepEqual([op.tur, op.target, op.yerine, kalan], ["yaz", "Nef", [ilk.istek], []]);
  assert.ok(op.istek && op.istek !== ilk.istek); // eskisi sunucuda iptal edildi
});

test("reddedilmiş düzenleme + sil + GERİ AL: düzenleme reddedilmiş hâliyle döner, kendiliğinden gitmez", async () => {
  const gidenler = [];
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async (op) => {
      gidenler.push(op.tur);
      return op.tur === "yaz" ? { durum: 409, guncel: { target: "ÖTEKİ", surum: 5 } } : tamam({ taban_surum: 7 });
    },
  });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", taban_surum: 3 });
  await k.bosalt();
  const silme = k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 5 });
  await k.bosalt();
  k.silmeyiGeriAl("kitap", "Saint", silme, { source: "Saint", target: "ÖTEKİ" });
  await k.bosalt();
  assert.deepEqual(gidenler, ["yaz", "sil", "geri"]);
  assert.deepEqual(k.islemler().map((o) => [o.target, o.durum]), [["Ermiş", "hata"]]);
});

test("uçuştayken üstüne yazılan düzenleme de sil + GERİ AL ile döner, numarası ve tabanıyla", async () => {
  let bagli = false;
  const gidenler = [];
  const k = kuyrukOlustur({
    depo: bellekDepo(),
    gonder: async (op) => {
      if (!bagli) {
        // İstek yoldayken okur karşılığı da düzeltiyor, sonra bağlantı kopuyor.
        if (op.kosul) k.ekle("kitap", "Saint", { tur: "yaz", target: "Azize", taban_surum: 3 });
        agHatasi();
      }
      gidenler.push(op);
      return tamam({ taban_surum: 7 });
    },
  });
  const ilk = k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", kosul: "yeni", taban_surum: 3 });
  await k.bosalt();
  const silme = k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 3 });
  k.silmeyiGeriAl("kitap", "Saint", silme);
  assert.deepEqual(k.bindir("kitap", { Saint: "Aziz" }, { Saint: "eski" }), { terms: { Saint: "Azize" }, kosullar: { Saint: "yeni" } });
  bagli = true;
  await k.bosalt();
  const yazma = gidenler.at(-1);
  assert.deepEqual([yazma.target, yazma.kosul, yazma.taban_surum], ["Azize", "yeni", 3]);
  assert.ok(yazma.yerine.includes(ilk.istek));
});

test("silmenin yanıtı kaybolur, terim yeniden yazılıp silinir ve GERİ AL: okur kendi kaydıyla çakışmaz", async () => {
  // Sunucu ilk silmeyi uyguladı, yanıtı gelmedi: terim artık yok, yeniden yazılanın tabanı 0 olmalı.
  let k, ilk = true, ikinci;
  const gidenler = [];
  const gonder = async (op) => {
    gidenler.push([op.tur, op.taban_surum]);
    if (ilk) {
      ilk = false;
      k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", taban_surum: 2 });
      agHatasi();
    }
    if (!ikinci) ikinci = k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 2 });
    return tamam({ silinen: null });
  };
  k = kuyrukOlustur({ depo: bellekDepo(), gonder });
  k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 2 });
  await k.bosalt();
  await k.bosalt();
  k.silmeyiGeriAl("kitap", "Saint", ikinci, null);
  await k.bosalt();
  assert.deepEqual(gidenler, [["sil", 2], ["sil", 2], ["sil", 0], ["yaz", 0]]);
});

test("silmenin yuttuğu düzenleme GERİ AL ile dönünce arada gönderilen ek anlamları taban alır", async () => {
  let k, silme;
  const a = [{ target: "Ermiş", kosul: "dinî" }];
  const b = [...a, { target: "Veli", kosul: "saygı" }];
  const gonder = async () => {
    if (silme) agHatasi();
    k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz", anlamlar: b, onceki_anlamlar: [], taban_surum: 3 });
    silme = k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 3 });
    return tamam({ taban_surum: 4 });
  };
  k = kuyrukOlustur({ depo: bellekDepo(), gonder });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Aziz", anlamlar: a, onceki_anlamlar: [], taban_surum: 3 });
  await k.bosalt();
  k.silmeyiGeriAl("kitap", "Saint", silme);
  const yazma = k.islemler().find((o) => o.tur === "yaz");
  assert.deepEqual([yazma.anlamlar, yazma.onceki_anlamlar], [b, a]);
});

test("kuyrukta bekleyen silmenin yuttuğu düzenleme, arada gönderilenin tabanıyla geri döner", async () => {
  let k, silme;
  const gonder = async (op) => {
    if (op.tur !== "yaz" || silme) agHatasi();
    k.ekle("kitap", "Saint", { tur: "yaz", target: "Azize", taban_surum: 3 });
    silme = k.ekle("kitap", "Saint", { tur: "sil", taban_surum: 3 });
    return tamam({ taban_surum: 4 });
  };
  k = kuyrukOlustur({ depo: bellekDepo(), gonder });
  k.ekle("kitap", "Saint", { tur: "yaz", target: "Ermiş", taban_surum: 3 });
  await k.bosalt();
  k.silmeyiGeriAl("kitap", "Saint", silme);
  const yazma = k.islemler().find((o) => o.tur === "yaz");
  assert.deepEqual([yazma.target, yazma.taban_surum], ["Azize", 4]);
});

for (const [ad, surum, beklenen] of [["okurun kendi yazdığı", 5, 5], ["öteki cihazın", 6, 0]]) {
  test(`eski silmenin GERİ AL'ı yerinde ${ad} kaydı bulur: bekleyen düzenlemenin tabanı ${beklenen}`, async () => {
    const gidenler = [];
    const k = kuyrukOlustur({
      depo: bellekDepo(),
      gonder: async (op) => {
        gidenler.push(op);
        return tamam(op.tur === "geri" ? { kayit: { source: "Saint", target: "Ermiş", surum }, taban_surum: 0 } : {});
      },
    });
    k.ekle("kitap", "Saint", { tur: "geri", istek: "eski-silme", kayit: { source: "Saint", target: "Aziz", surum: 2 } });
    k.ekle("kitap", "Saint", { tur: "yaz", target: "Azize", taban_surum: 5 });
    await k.bosalt();
    assert.deepEqual(gidenler.map((o) => [o.tur, o.taban_surum]), [["geri", undefined], ["yaz", beklenen]]);
  });
}
