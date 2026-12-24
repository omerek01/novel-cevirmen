/* Sözlük yazma KUYRUĞU (sürüm 2) — saf mantık, tarayıcıdan bağımsız.

   Her ekleme/düzeltme/silme ÖNCE kuyruğa yazılır, sonra sunucuya gönderilir:
   sunucu kapalıyken kayıt cihazda durur, bağlantı gelince kendiliğinden gider.
   Depolama ve gönderim DIŞARIDAN verilir (`kuyrukOlustur`), böylece bu dosya
   Node'da test edilir (tests/js/sozluk-kuyruk.test.mjs).

   Sürüm 1'in iki arızası (2026-09-16 araştırması, ikisi de koddan doğrulandı):

   * YARIŞ: gönderim bitince kayıt terim ANAHTARIYLA siliniyordu. İstek sürerken
     aynı terime yeni bir değer yazılırsa, sunucuya hiç gitmemiş yeni değer de
     siliniyordu. Artık her işlemin KİMLİĞİ var ve yalnız gönderilen kimlik düşer.
   * SESSİZ KAYIP: localStorage yazma hatası yutuluyordu (kayıt "kuyrukta" görünüp
     hiçbir yere yazılmıyordu) ve 500 dışındaki HER yanıtta (429 dahil) işlem
     düşürülüyordu. Artık depolama hatası görünür bir durumdur, 4xx işlemi SİLMEZ
     (kullanıcı görüp karar verir), 429/5xx/ağ hatası yeniden denenir.

   Kural: kaydedilmemiş bir değer hiçbir zaman kaydedilmiş gibi görünmez. */

export const KUYRUK_ANAHTARI = "novellink:glossQueue2";
export const ESKI_KUYRUK_ANAHTARI = "novellink:glossQueue";

// Beklemeyle düzelebilecek yanıtlar: işlem KORUNUR ve sonra yeniden gönderilir.
// Kalan 4xx isteğin kendisinin bozuk olduğunu söyler; tekrar denemek düzeltmez
// ama işlemi SESSİZCE silmek de kullanıcının yazdığını yok ederdi.
const YENIDEN_DENENIR = new Set([408, 425, 429]);

/* Terimi kuyruk içi karşılaştırma anahtarına indirger. Sunucudaki `fold_term`
   ile aynı ayırıcılar: "Ore Empire" ile "OreEmpire" aynı sözlük satırına yazar,
   kuyrukta da aynı terimdir. Yerel ayarsız küçük harf BİLİNÇLİ: Türkçe yerel
   ayarı "I"yı "ı" yapar ve İngilizce terimlerin anahtarı sunucununkinden ayrışır. */
export function anahtarla(source) {
  return (source || "").trim().replace(/[\s\-_'’.·]+/g, "").toLowerCase();
}

function bosDurum() {
  return { surum: 2, sayac: 0, islemler: [] };
}

function gecerliDurum(d) {
  return d && d.surum === 2 && Array.isArray(d.islemler) && Number.isFinite(d.sayac);
}

/* GERİ AL'ı gelen silme hiç olmamış sayılır: ekranda uygulanmaz, bir daha gönderilmez. Sunucuya
   ulaştıysa "geri" işlemi onarır, ulaşmadıysa terim (varlık bağlarıyla) yerinde durur. */
function geriAlinmis(op, islemler) {
  return op.tur === "sil" && op.istek && islemler.some((o) => o.tur === "geri" && o.istek === op.istek);
}

const yeniNumara = () => crypto.getRandomValues(new Uint32Array(4)).join("-");

export function kuyrukOlustur({ depo, gonder, simdi = () => Date.now(), olay = () => {} }) {
  let bellek = null; // son bilinen durum (depolama okunamaz/yazılamazsa tek kaynak)
  let kalici = true; // son yazım depolamaya ulaştı mı
  let ucustakiId = null;
  let ucusVaadi = null;

  function oku() {
    if (!kalici && bellek) return structuredClone(bellek);
    try {
      const ham = depo.oku(KUYRUK_ANAHTARI);
      const d = ham ? JSON.parse(ham) : null;
      if (gecerliDurum(d)) {
        bellek = d;
        return structuredClone(d);
      }
    } catch {
      // Okunamayan depolama: bellekteki kopya varsa o geçerlidir.
    }
    return structuredClone(bellek || bosDurum());
  }

  function yaz(d) {
    bellek = structuredClone(d);
    try {
      depo.yaz(KUYRUK_ANAHTARI, JSON.stringify(d));
      if (!kalici) {
        kalici = true;
        olay("depolama", { kalici: true });
      }
    } catch (hata) {
      // YUTULMAZ: işlem bellekte yaşar ama uygulama kapanırsa kaybolur ve
      // kullanıcı bunu BİLMELİ. Gönderim yine denenir.
      const ilk = kalici;
      kalici = false;
      if (ilk) olay("depolama", { kalici: false, hata: String(hata && hata.name || hata) });
    }
  }

  function eskiKuyruguTasi() {
    let eski;
    try {
      eski = JSON.parse(depo.oku(ESKI_KUYRUK_ANAHTARI) || "null");
    } catch {
      return 0;
    }
    if (!eski || typeof eski !== "object") return 0;
    const d = oku();
    let adet = 0;
    for (const [slug, terimler] of Object.entries(eski)) {
      for (const [source, target] of Object.entries(terimler || {})) {
        d.sayac += 1;
        d.islemler.push(
          target === null
            ? { id: d.sayac, slug, source, tur: "sil", zaman: simdi(), durum: "bekliyor", deneme: 0 }
            : { id: d.sayac, slug, source, tur: "yaz", target, zaman: simdi(), durum: "bekliyor", deneme: 0 }
        );
        adet += 1;
      }
    }
    yaz(d);
    // Eski anahtar YALNIZ yeni biçim depolamaya ulaştıysa silinir: ulaşmadıysa
    // eski kuyruk tek kalıcı kopyadır.
    if (kalici) {
      try {
        depo.sil(ESKI_KUYRUK_ANAHTARI);
      } catch {}
    }
    return adet;
  }

  /* Değişikliği kuyruğa al. `alanlar`:
       { tur: "yaz", target, kosul }  — kosul undefined = GÖNDERİLMEZ (sunucu
                                        mevcut koşulu korur), "" = temizle
         + anlamlar, onceki_anlamlar  — ek anlamlar koşulla AYNI işlemde gider;
                                        onceki: okurun düzenlerken gördüğü liste
       { tur: "sil" }                 — kendi numarasını (`istek`) alır; sunucu silinen
                                        kaydı bu numarayla saklar
       { tur: "geri", istek, kayit }  — o numaralı silmeyi geri al. `kayit` sunucunun
                                        döndürdüğü satırdır, ekran onu gösterir;
                                        silmenin yanıtı gelmediyse yoktur
       `taban_surum` (yaz/sil): kullanıcının düzenlemeye başlarken gördüğü kayıt
       sürümü; sunucu uyuşmazlıkta 409 döner (öteki cihazın düzeltmesi ezilmez).
       Verilmezse denetim yok.
     Aynı terimin henüz gönderilmemiş işlemi YENİSİYLE birleşir (yazarken her
     tuşa ayrı istek gitmesin); UÇUŞTAKİ işleme DOKUNULMAZ — yarışın kaynağı buydu.
     Yerine geçtiği işlemlerin numaralarını (`istek`) `yerine`de taşır: yanıtı gelmemiş
     olan sunucuya ulaşmış da olabilir, sonradan ulaşabilir de; sunucu ayırt eder.
     Bekleyen "geri" de yerinde kalır ve ÖNCE gider: silinen kaydın koşulunu ve ek
     anlamlarını o taşır. Bekleyen silme yeniden istenirse AYNI işlem döner: sunucuya
     ulaşmış olabilir, yeni numarayla giden silme "kayıt yok" yanıtı alırdı. */
  function ekle(slug, source, alanlar) {
    const d = oku();
    const anahtar = anahtarla(source);
    const son = d.islemler.filter((op) => op.slug === slug && anahtarla(op.source) === anahtar).pop();
    if (alanlar.tur === "sil" && son && son.tur === "sil" && son.durum === "bekliyor") {
      return { id: son.id, istek: son.istek, yutulan: son.yutulan, kalici };
    }
    let kosul = alanlar.kosul;
    let ornek = alanlar.ornek;
    let taban = alanlar.taban_surum;
    // `terim_turu` (kisi/yer/…): işlem TÜRÜ olan `tur` alanıyla karışmasın diye ayrı ad.
    let terimTuru = alanlar.terim_turu;
    let { anlamlar, onceki_anlamlar: oncekiAnlamlar } = alanlar;
    const yerine = [];
    let yutulan; // silmenin yerine geçtiği, sunucuya gitmemiş düzenleme (`silmeyiGeriAl`)
    const kalanlar = [];
    for (const op of d.islemler) {
      const ayniTerim = op.slug === slug && anahtarla(op.source) === anahtar;
      if (!ayniTerim || op.id === ucustakiId || op.tur === "geri") {
        kalanlar.push(op);
        continue;
      }
      if (op.istek) yerine.push(...(op.yerine || []), op.istek);
      if (alanlar.tur === "sil") yutulan = op.tur !== "yaz" ? op.yutulan : !yutulan ? op : {
        // Uçuştayken üstüne yazılmış düzenleme: ikisi birden geri döner, taban ilkininkidir.
        ...yutulan, ...op, yerine: [...(yutulan.yerine || []), yutulan.istek, ...(op.yerine || [])].filter(Boolean),
        ...(yutulan.durum === "bekliyor" && { taban_surum: yutulan.taban_surum }),
        ...(yutulan.durum === "bekliyor" && yutulan.onceki_anlamlar && { onceki_anlamlar: yutulan.onceki_anlamlar }),
      };
      // Birleşen eski işlemin koşulu, yeni işlem koşul VERMİYORSA taşınır:
      // karşılığı düzelten kullanıcı az önce yazdığı koşulu kaybetmemeli.
      if (alanlar.tur === "yaz" && alanlar.kosul === undefined && op.tur === "yaz" && op.kosul !== undefined) {
        kosul = op.kosul;
      }
      // Köken örneği de taşınır: okurken eklenip hemen düzeltilen terim, eklendiği
      // bölümü ve cümleyi kaybetmemeli.
      if (alanlar.tur === "yaz" && ornek === undefined && op.tur === "yaz" && op.ornek) {
        ornek = op.ornek;
      }
      if (alanlar.tur === "yaz" && alanlar.terim_turu === undefined && op.tur === "yaz" && op.terim_turu !== undefined) {
        terimTuru = op.terim_turu;
      }
      if (alanlar.tur === "yaz" && op.tur === "yaz" && op.anlamlar !== undefined) {
        if (alanlar.anlamlar === undefined) anlamlar = op.anlamlar;
        // Tabanla aynı kural: bekleyen işlemin gördüğü liste kazanır, reddedilmişinki bayattır.
        if (op.durum === "bekliyor" || alanlar.anlamlar === undefined) oncekiAnlamlar = op.onceki_anlamlar;
      }
      // ÇAKIŞMA TABANI: bekleyen eski işlemin tabanı KAZANIR — kullanıcı düzenlemeye
      // o sürümü görerek başladı; birleşen ara yazımlar sunucuya hiç gitmedi.
      // Reddedilmiş (hata) işlemin tabanı ise bayattır: kullanıcı çakışmayı görüp
      // yeniden yazdı, yeni taban geçerlidir.
      if (op.durum === "bekliyor" && op.taban_surum !== undefined && alanlar.tur !== "geri") {
        taban = op.taban_surum;
      }
    }
    d.sayac += 1;
    const yeni = { id: d.sayac, slug, source, tur: alanlar.tur, zaman: simdi(), durum: "bekliyor", deneme: 0 };
    if (alanlar.tur !== "geri") {
      yeni.istek = yeniNumara();
      if (yerine.length) yeni.yerine = yerine;
      if (taban !== undefined) yeni.taban_surum = taban;
    }
    if (alanlar.tur === "yaz") {
      yeni.target = alanlar.target;
      if (kosul !== undefined) yeni.kosul = kosul;
      if (ornek) yeni.ornek = ornek;
      if (terimTuru !== undefined) yeni.terim_turu = terimTuru;
      if (anlamlar !== undefined) {
        yeni.anlamlar = anlamlar;
        if (oncekiAnlamlar !== undefined) yeni.onceki_anlamlar = oncekiAnlamlar;
      }
    } else if (alanlar.tur === "geri") {
      yeni.istek = alanlar.istek;
      yeni.kayit = alanlar.kayit;
    } else if (yutulan) {
      yeni.yutulan = yutulan;
    }
    kalanlar.push(yeni);
    d.islemler = kalanlar;
    yaz(d);
    olay("eklendi", { islem: yeni, kalici });
    return { id: yeni.id, istek: yeni.istek, yutulan, kalici };
  }

  /* Okurun geri aldığı silme (`silme`: `ekle`nin döndürdüğü). `kayit`: sunucunun sildiği satır; null =
     silinecek kayıt yoktu, undefined = bilinmiyor. Hiç gönderilmemiş silmeden vazgeçilir; gönderildiyse ya
     da akıbeti belirsizse "geri" kuyruğa yazılır, uygulama kapansa da unutulmaz. Silmenin yuttuğu
     düzenleme de döner. Döner: geri alınacak bir şey var mıydı. */
  function silmeyiGeriAl(slug, source, silme, kayit) {
    const { id, istek } = silme;
    const d = oku();
    const op = d.islemler.find((o) => o.id === id);
    // Kuyruktaki silmenin yuttuğu düzenlemenin tabanı arada gönderilenlerle tazelendi; `silme`deki basıldığı ankidir.
    const yutulan = op ? op.yutulan : silme.yutulan && kayit === null ? { ...silme.yutulan, taban_surum: 0 } : silme.yutulan;
    if (op && !op.deneme && id !== ucustakiId) {
      d.islemler = d.islemler.flatMap((o) => (o.id !== id ? [o] : yutulan ? [yutulan] : []));
      yaz(d);
      olay("vazgecildi", { id });
      return true;
    }
    if (kayit !== null) ekle(slug, kayit?.source || source, { tur: "geri", istek, kayit });
    if (yutulan) {
      const son = oku();
      son.sayac += 1;
      // Yeni numara: eskisini silme sunucuda iptal etti.
      const eskiler = [...(yutulan.yerine || []), ...(yutulan.istek ? [yutulan.istek] : [])];
      son.islemler.push({ ...yutulan, id: son.sayac, istek: yeniNumara(), yerine: eskiler, deneme: 0 });
      yaz(son);
      olay("eklendi", { islem: { id: son.sayac }, kalici });
    }
    return kayit !== null || !!yutulan;
  }

  function islemler(slug) {
    const liste = oku().islemler;
    return slug === undefined ? liste : liste.filter((op) => op.slug === slug);
  }

  function sonIslem(slug, source) {
    const anahtar = anahtarla(source);
    return islemler(slug).filter((op) => anahtarla(op.source) === anahtar).pop() || null;
  }

  /* Bir terimin EN SON işleminin durumu: "bekliyor" | "hata" | null. */
  function kaynakDurumu(slug, source) {
    return sonIslem(slug, source)?.durum || null;
  }

  /* Terimin sunucuya ulaşmamış ek anlamları (son işlem kazanır); yoksa null. */
  function bekleyenAnlamlar(slug, source) {
    const anahtar = anahtarla(source);
    let son = null;
    for (const op of oku().islemler) {
      if (op.slug !== slug || anahtarla(op.source) !== anahtar) continue;
      if (op.tur === "yaz" && op.anlamlar === undefined) continue;
      son = (op.tur === "geri" ? op.kayit?.anlamlar : op.anlamlar) || null;
    }
    return son;
  }

  function islemDurumu(id) {
    const op = oku().islemler.find((o) => o.id === id);
    return op ? op.durum : "gonderildi";
  }

  /* Sunucu listesine bekleyen işlemleri bindir: ekranda daima SON hâl görünür.
     "hata" durumundaki işlem de bindirilir — kullanıcının yazdığı değer, sunucu
     reddetti diye ekrandan sessizce kaybolmamalı; satır hata rozetiyle görünür. */
  function bindir(slug, terms, kosullar = {}) {
    const t = { ...terms };
    const k = { ...kosullar };
    const hepsi = islemler(slug);
    for (const op of hepsi) {
      if (geriAlinmis(op, hepsi)) continue;
      const kayitli = Object.keys(t).find((s) => anahtarla(s) === anahtarla(op.source));
      const ad = kayitli === undefined ? op.source : kayitli;
      if (op.tur === "sil") {
        delete t[ad];
        delete k[ad];
      } else if (op.tur === "geri") {
        if (!op.kayit) continue; // silme kesinleşmedi: terim zaten sunucu listesinde
        t[ad] = op.kayit.target || op.kayit.source;
        if (op.kayit.kosul) k[ad] = op.kayit.kosul;
        else delete k[ad];
      } else {
        t[ad] = op.target;
        if (op.kosul !== undefined) {
          if (op.kosul) k[ad] = op.kosul;
          else delete k[ad];
        }
      }
    }
    return { terms: t, kosullar: k };
  }

  function guncelle(id, degis) {
    const d = oku();
    const op = d.islemler.find((o) => o.id === id);
    if (!op) return null;
    degis(op, d);
    yaz(d);
    return op;
  }

  function cikar(id) {
    const d = oku();
    const once = d.islemler.length;
    d.islemler = d.islemler.filter((o) => o.id !== id);
    if (d.islemler.length !== once) yaz(d);
  }

  async function tekTur() {
    const sonuc = { gonderilen: 0, hatali: 0, kaldi: 0, yenidenDenenecek: false };
    for (;;) {
      // Her tur TAZE okunur: gönderim sürerken eklenen işlem aynı turda gider.
      const hepsi = oku().islemler;
      const op = hepsi.find((o) => o.durum === "bekliyor");
      if (!op) break;
      if (geriAlinmis(op, hepsi)) {
        cikar(op.id);
        continue;
      }
      ucustakiId = op.id;
      let yanit;
      try {
        yanit = await gonder(op);
      } catch {
        ucustakiId = null;
        guncelle(op.id, (o) => {
          o.deneme += 1;
          o.sonHata = { kod: 0, mesaj: "sunucuya ulaşılamadı" };
        });
        sonuc.yenidenDenenecek = true;
        olay("bekliyor", { islem: op, sebep: "ag" });
        break;
      }
      ucustakiId = null;
      const kod = yanit.durum;
      if (kod >= 200 && kod < 300) {
        // YALNIZ GÖNDERİLEN KİMLİK düşer. Aynı terimin daha ESKİ "hata" işlemleri
        // de düşer: kullanıcının daha yeni niyeti sunucuya ulaştı, eski reddedilmiş
        // değeri "tekrar dene" ile geri getirmek onu ezerdi.
        const d = oku();
        const anahtar = anahtarla(op.source);
        d.islemler = d.islemler.filter(
          (o) =>
            o.id !== op.id &&
            !(o.durum === "hata" && o.id < op.id && o.slug === op.slug && anahtarla(o.source) === anahtar)
        );
        // Bu işlem uçuştayken aynı terime yazılan SONRAKİ işlemler, onun etkisini
        // yerelde görerek oluşturuldu: tabanları sunucunun yeni sürümüne taşınır.
        // Taşınmasaydı kullanıcı KENDİ önceki kaydıyla çakışırdı. Geri almanın tabanını sunucu
        // söyler: hiçbir şey yazmadıysa yanıttaki kayıt öteki cihazındır, kullanıcı onu görmedi. Yazmanınki de
        // yanıttan gelir (`taban_surum` göndermeyen eski sunucuda kaydın sürümü).
        const tabani = yanit.govde?.taban_surum;
        const yeniSurum =
          op.tur === "sil" ? 0 : op.tur === "geri" ? tabani : tabani ?? yanit.govde?.kayit?.surum;
        if (yeniSurum != null) {
          for (const o of d.islemler) {
            if (o.id > op.id && o.slug === op.slug && anahtarla(o.source) === anahtar &&
                o.taban_surum !== undefined) {
              // Geri alma hiçbir şey yazmadı, yerindeki kayıt da okurun düzenlediği: taban geçerli.
              if (op.tur === "geri" && o.taban_surum === yanit.govde?.kayit?.surum) continue;
              o.taban_surum = yeniSurum;
              if (o.yutulan?.taban_surum !== undefined) o.yutulan.taban_surum = yeniSurum;
              // Okurun gördüğü sunucu kaydı silinip geri geldi: içeriği aynı, sürümü yeni.
              if (op.tur === "geri" && o.hata?.guncel && o.hata.guncel.surum === op.kayit?.surum) o.hata.guncel.surum = yeniSurum;
            }
          }
        }
        const silinen = op.tur === "sil" && op.istek && yanit.govde && yanit.govde.silinen;
        if (silinen) {
          for (const o of d.islemler) {
            if (o.tur === "geri" && o.istek === op.istek) o.kayit = silinen;
          }
        }
        if (op.anlamlar !== undefined) {
          for (const o of d.islemler) {
            if (o.id <= op.id || o.slug !== op.slug || anahtarla(o.source) !== anahtar) continue;
            for (const y of [o, o.yutulan]) {
              if (y?.onceki_anlamlar) y.onceki_anlamlar = (yanit.govde && yanit.govde.anlamlar) || op.anlamlar;
            }
          }
        }
        yaz(d);
        sonuc.gonderilen += 1;
        olay("gonderildi", { islem: op, govde: yanit.govde, taban: yeniSurum });
        continue;
      }
      if (kod >= 500 || YENIDEN_DENENIR.has(kod)) {
        guncelle(op.id, (o) => {
          o.deneme += 1;
          o.sonHata = { kod, mesaj: yanit.mesaj || "" };
        });
        sonuc.yenidenDenenecek = true;
        olay("bekliyor", { islem: op, sebep: kod });
        break;
      }
      guncelle(op.id, (o) => {
        o.durum = "hata";
        o.hata = { kod, mesaj: yanit.mesaj || "" };
        // 409: sunucudaki güncel kayıt (silinmişse null) — kullanıcı iki değeri
        // yan yana görüp karar verir.
        if (yanit.guncel !== undefined) o.hata.guncel = yanit.guncel;
      });
      sonuc.hatali += 1;
      olay("hata", { islem: op, kod, mesaj: yanit.mesaj || "" });
    }
    sonuc.kaldi = oku().islemler.filter((o) => o.durum === "bekliyor").length;
    return sonuc;
  }

  /* Kuyruğu sunucuya boşalt. TEK UÇUŞ: eşzamanlı çağrılar aynı vaadi paylaşır,
     aynı işlem iki kez gönderilmez. */
  function bosalt() {
    if (!ucusVaadi) {
      ucusVaadi = tekTur()
        .finally(() => {
          ucusVaadi = null;
        })
        // Turun son bakışından sonra, kapanmadan eklenen işlem (uçuştaki silmenin GERİ AL'ı) beklemesin.
        .then((sonuc) =>
          !sonuc.yenidenDenenecek && oku().islemler.some((o) => o.durum === "bekliyor") ? bosalt() : sonuc
        );
    }
    return ucusVaadi;
  }

  function yenidenDene(id) {
    guncelle(id, (o) => {
      o.durum = "bekliyor";
      delete o.hata;
    });
    olay("eklendi", { islem: { id }, kalici });
  }

  /* Çakışmada "benimkini yaz": tabanı sunucudaki güncel sürüme çek ve yeniden dene.
     Kullanıcı öteki değeri GÖREREK üzerine yazmayı seçti. */
  function tabaniYenile(id, surum) {
    guncelle(id, (o) => {
      o.taban_surum = surum;
      if (o.onceki_anlamlar) o.onceki_anlamlar = (o.hata && o.hata.guncel && o.hata.guncel.anlamlar) || [];
      o.durum = "bekliyor";
      delete o.hata;
    });
    olay("eklendi", { islem: { id }, kalici });
  }

  function vazgec(id) {
    cikar(id);
    olay("vazgecildi", { id });
  }

  return {
    ekle,
    silmeyiGeriAl,
    islemler,
    sonIslem,
    kaynakDurumu,
    bekleyenAnlamlar,
    islemDurumu,
    bindir,
    bosalt,
    yenidenDene,
    tabaniYenile,
    vazgec,
    eskiKuyruguTasi,
    kalici: () => kalici,
    ucusta: () => ucustakiId !== null,
    ucustakiKimlik: () => ucustakiId,
  };
}
