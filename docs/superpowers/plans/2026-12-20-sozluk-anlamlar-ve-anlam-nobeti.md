# Sözlükte anlamlar, koşul önerisi ve anlam nöbeti — uygulama planı

> **Ajanlar için:** GEREKLİ ALT BECERİ: görev görev uygulamak için superpowers:subagent-driven-development
> ya da superpowers:executing-plans kullan. Adımlar `- [ ]` onay kutusuyla izlenir.

**Amaç:** TERİM panelinde tek bir ANLAMLAR bölümü kurmak. Sistem bir sözcüğün iki anlamını eklerken ve
sonradan (anlam nöbeti) kendisi fark edip hazır satır olarak önerecek. Okur yalnız onaylayacak.

**Mimari:**
- Biçim sınıflama, örnek seçimi ve öneri istemi `app/core/anlam_onerisi.py` içinde durur.
- Nöbetin sayımı, tetiği, arka plan işçisi ve kartları `app/core/anlam_nobeti.py` içinde durur.
- İkisi de mevcut tablolara dokunmaz; yazma mevcut `terimi_yaz` ve `anlamlari_yaz` yollarından gider.
- Panel 1. satırı `glossary.target` + `glossary.kosul`, ek satırları `sozluk_anlam` olarak eşler.
- Kartlar mevcut inceleme listesine yeni neden türleri olarak girer.

**Teknoloji:** Python 3.12, FastAPI, SQLite; çerçevesiz JS (PWA); pytest, `node --test`, Playwright
(`tests/tarayici`).

**Tasarım:** `docs/superpowers/specs/2026-12-20-sozluk-anlamlar-kosul-onerisi-design.md`. Uygulayıcı planı
ve tasarımı birlikte okur.

**Deneme ekleri:** `docs/superpowers/plans/2026-12-20-anlam-ekleri/`
- `anlam_onerisi_deneme2.py`: ekleme anı istemi `TALIMAT`, `ornek_sec`, `toparla`, `istem`.
- `anlam_nobeti_deneme.py`: nöbet istemi `TALIMAT`, `sinif`, `gecisler`, `tetikler`, `ornekle`,
  `istem`.
- `nobet_kart.py`: kart kurallarının son hâli.

Planda "ekten aynen" denen metin bu dosyalardan değiştirilmeden alınır.

## Genel kısıtlar

- **Dil:** kod, yorum, test adı, arayüz metni ve commit mesajı Türkçedir.
- **Komutlar:**
  - Python: `../../.venv/Scripts/python.exe -m pytest tests -q -p no:warnings`.
  - JS: `node --test "tests/js/*.test.mjs"`.
  - Tarayıcı: PowerShell'de `$env:NOVEL_TARAYICI_TEST=1` ile `tests\tarayici`.
- **Testler çevrimdışıdır:** model çağrısı `monkeypatch.setattr(translate, "_izli_uret", ...)` ile
  sahtelenir.
- **Tablolar:** mevcut tablolar değişmez. Yeni tablolar `CREATE TABLE IF NOT EXISTS` ile modülün kendi
  `_connect()`'inde tembel kurulur. Merkezi göç dosyası yoktur.
- **Model zinciri:** model yalnız `translate.oneri_zinciri()` üzerinden çağrılır.
- **API kaydı:** her model çağrısı `api_durum.islem(...)` içinde yapılır. Amaç adları:
  - `sozluk_anlam_onerisi`;
  - `sozluk_anlam_nobeti`.
- **Sözlüğe yazma:** yalnız `glossary.terimi_yaz`, `glossary.anlamlari_yaz` ve `glossary.alan_kokeni_yaz`
  ile yapılır. Böylece geçmiş ve sürüm tel tuzağı (`tests/test_sozluk_surum.py`) korunur.
- **Okur konumu:** hiçbir örnek ve hiçbir kart okuma konumundan ileri bölümü göstermez.
- **Çeviri istemi:** bayt bayt aynı kalır. `ceviri_kosullari` çıktısı değişmez.
- **Bayrak:** `SOZLUK_ANLAM_NOBETI=1` ise nöbet açıktır, başka her değerde kapalıdır. Kapalıyken nöbet
  ne sayar ne model çağırır. `tests/conftest.py` bayrağı kapalı tutar.
- **Arka plan:** nöbet işi okumayı ve çeviriyi asla bekletmez ve düşürmez. Hata günlüğe yazılır.
- **Telefon:** her yeni düğme ve alan en az 44 px yüksekliktedir ve görünür bir etiket ya da
  `aria-label` taşır.
- **Önbellek:** kabuk dosyası değişen her görevde `app/web/sw.js` içindeki `SHELL_CACHE` sürümü bir
  artırılır (bugün `novellink-shell-v213`).
- **Git:** her görev tek commit'tir ve dosyalar adıyla eklenir. `.serena/` commit'e girmez. Commit
  sonuna şu iki satır eklenir:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_01YTNYJ7vrvksLKXNr9o5pD2`

## İnceleme odağı

1. **Kartta "Reddet" kaydı siler.** Nöbet kartı çoğunlukla onaylı ya da elle yazılmış bir kayda düşer.
   Yalnız nöbet nedeni taşıyan kartta Doğru/Reddet görünmemeli; yanlışlıkla basılan Reddet kaydı siler.
   Test: Görev 9.
2. **Panelde "Bu bir ad" bilgisi kaybolabilir.** Bir ek anlamın `ad_mi`, `etiket` ve `ilk_bolum`
   alanları satır düzenlenip kaydedilince silinmemeli; grafik bu alanları kullanıyor. Test: Görev 3 ve
   Görev 4.
3. **Kaydet'ten sonra panel hemen kapanabilir.** Okur Kaydet'e basıp paneli hemen kapatırsa ek
   satırlar yine de sunucuya gitmeli. Bekleyen yazım panelden bağımsızdır. Test: Görev 4.
4. **Eski bir bölüm yeniden çevrilebilir.** Bu sayımı tazeler ama tetik değerlendirmez. Tetik yalnız
   kayıt için o ana kadar değerlendirilmiş en yüksek bölümden ileri bir bölümde çalışır. Test: Görev 7.
5. **Önceden çevrilmiş ileri bölümün kartı görünmemeli.** Kart, okuma konumu kartın bölümüne gelene kadar
   inceleme listesinde ve uyarı sayısında görünmez. Test: Görev 8.

---

## Dosya haritası

| Dosya | Sorumluluk |
|---|---|
| `app/core/anlam_onerisi.py` (yeni) | biçim sınıflama, geçişler, örnek seçimi, ekleme anı istemi, `toparla`, `kapsanmis_mi`, `oner` |
| `app/core/anlam_nobeti.py` (yeni) | `sozluk_kullanim` ve `anlam_nobeti` tabloları, sayım, `tetik_hesapla`, işçi, model bakışı, kart kuralları, kartlar, karar |
| `app/core/pipeline.py` | `_sozluge_isle` sonunda `anlam_nobeti.bolum_geldi` çağrısı |
| `app/core/sozluk_dogrulama.py` | `arka_planda_dogrula` sonunda geçen kayıtlar için `anlam_nobeti.ekleme_kuyruga` çağrısı |
| `app/core/glossary.py` | `inceleme_durumu` nöbet kartlarını neden olarak ekler |
| `app/server.py` | `POST glossary/anlam-onerisi`, `POST glossary/anlam-karari`; inceleme ve uyarı uçlarında kart görünürlüğü |
| `app/web/js/anlam-yardimci.js` (yeni) | panel satırları ↔ kayıt eşlemesi (saf, Node testli) |
| `app/web/index.html`, `app/web/js/terim-paneli.js`, panel CSS'i | ANLAMLAR bölümü, GELİŞMİŞ, öneri hâli, "Kitaba bak" |
| `app/web/js/sozluk-inceleme.js` | YENİ ANLAM / İKİ ANLAM kartı |
| `scripts/anlam_onerisi_olc.py`, `scripts/anlam_nobeti_olc.py` (yeni) | canlı veriyle ölçüm (kayıt yazmaz) |
| `tests/test_anlam_onerisi.py`, `tests/test_anlam_nobeti.py`, `tests/js/anlam-yardimci.test.mjs`, `tests/tarayici/test_terim_anlamlar.py`, `tests/tarayici/test_sozluk_inceleme.py` | testler |

---

## Bölüm A — Ekleme anında öneri ve yeni panel

### Görev 1: Biçim sınıflama ve örnek seçimi

**Dosyalar:**
- Oluştur: `app/core/anlam_onerisi.py`
- Test: `tests/test_anlam_onerisi.py`

**Arayüzler:**
- Üretir:
  - `BICIMLER = ("yalın", "artikelli", "bileşik", "cümle başı", "küçük harf")`
  - `bicim(w: str, once: str, sonra: str, kelime: str) -> str`
  - `kapsayan_desenler(kaynaklar: Iterable[str], kelime: str) -> list[re.Pattern]`
  - `gecisler(metin: str, kelime: str, kapsayan: list[re.Pattern]) -> list[tuple[str, str, int, int]]`.
    Her öğe `(biçim, paragraf, bas, son)` biçimindedir.
  - `cumle(p: str, i: int, n: int) -> str`
  - `kitap_bolumleri(slug: str, son_bolum: int | None) -> list[tuple[int, str]]`: `(chapter_no,
    source_text)` listesi, bölüm sırasıyla.
  - `ornek_sec(slug: str, kaynak: str, son_bolum: int | None, adet: int = 6) -> list[dict]`. Her öğe
    `{"bolum": int, "bicim": str, "metin": str}` biçimindedir.

- [ ] **Adım 1: Başarısız testleri yaz.** Bölüm tohumlamak için `tests/test_terim_ornek.py::_bolum`
  kalıbını kullan: `chapters` tablosuna `source_text` paragrafları `"\n\n"` ile birleşik yazılır.

```python
def test_bicim_bes_bicimi_ayirir():
    assert ao.bicim("Saint", "He fed them to ", " and left.", "Saint") == "yalın"
    assert ao.bicim("Saint", "and the ", " was", "Saint") == "artikelli"
    assert ao.bicim("Saint", "and his ", " was", "Saint") == "artikelli"
    assert ao.bicim("Saint", "the ", " Tyris came", "Saint") == "bileşik"
    assert ao.bicim("Saint", "", " was standing.", "Saint") == "cümle başı"
    assert ao.bicim("Saint", "He left. ", " was standing.", "Saint") == "cümle başı"
    assert ao.bicim("saint", "a ", " of old", "Saint") == "küçük harf"

def test_uzun_kayit_ve_cogulu_sayilmaz():
    kap = ao.kapsayan_desenler(["Great", "Great Clan"], "Great")
    g = ao.gecisler("The Great Clans met.\n\nGreat one, he said.", "Great", kap)
    assert [b for b, *_ in g] == ["cümle başı"]

def test_ornek_sec_okur_konumunu_asmaz(): ...
    # bölüm 1-3'te "Saint" geçen paragraflar; ornek_sec(KITAP, "Saint", 2)
    # -> bütün "bolum" <= 2, en az iki farklı "bicim", metinler tekrar etmez
```

- [ ] **Adım 2: Testleri çalıştır, başarısız olduklarını gör.**
  `../../.venv/Scripts/python.exe -m pytest tests/test_anlam_onerisi.py -q`. Beklenen sonuç:
  `ModuleNotFoundError`.
- [ ] **Adım 3: Uygula.**
  - `bicim`: ekteki `anlam_nobeti_deneme.py::sinif` aynen alınır; `BELIRTEC` iyelik sözcüklerini de
    içerir. Tek fark: "küçük harf" yalnız `kelime[:1].isupper()` iken döner. Küçük harfli kayıtta
    sınıflama alttaki kurallarla sürer.
  - `kapsayan_desenler`: kendisinden başka, `kelime`'yi tam sözcük olarak içeren her kayıt için
    `\b<uzun>(?:s|es)?\b` deseni (büyük/küçük harf duyarsız) kurulur. Uzun olan önce gelir. Çoğulu
    burada çözülür; `translate._kayit_deseni`'ne dokunulmaz.
  - `gecisler`: ekteki `gecisler` mantığıdır; kelime deseni `\b<kelime>s?\b` (IGNORECASE). Tek bölüm
    metni alır.
  - `cumle`: ekten aynen.
  - `ornek_sec`: ekteki `anlam_onerisi_deneme2.py::ornek_sec` mantığı. Biçim sırası `BICIMLER`; her
    biçimden tur tur [ortanca, baş, son, çeyrek] indeksi alınır. Kapsayan desenler kitabın
    `glossary.get_glossary_rows(slug)` kaynaklarından kurulur.
- [ ] **Adım 4: Testleri çalıştır.** Beklenen: 3 passed.
- [ ] **Adım 5: Commit.** Mesaj: "Anlam önerisi: kullanım biçimi ve örnek seçimi".

### Görev 2: Öneri işlevi ve `anlam-onerisi` ucu

**Dosyalar:**
- Değiştir: `app/core/anlam_onerisi.py`, `app/server.py`
- Test: `tests/test_anlam_onerisi.py`

**Arayüzler:**
- Kullanır: Görev 1'deki `ornek_sec`.
- Üretir:
  - `ONERI_TALIMATI: str`: ekteki `anlam_onerisi_deneme2.py::TALIMAT`, aynen.
  - `toparla(veri: dict, hedef: str, ornekler: list[dict], korunuyor: bool) -> dict`. Dönüş:
    `{"tek_anlam": bool, "satirlar": [{"ne_zaman", "karsilik", "ornek", "kayitli"}], "gundelik":
    [{"ne_zaman", "olasi", "ornek"}]}`.
  - `katla(s: str) -> str`: İ→i, I→ı, sonra casefold.
  - `kapsanmis_mi(karsilik: str, kayit: dict, kelime: str, ornek_bicimi: str | None) -> bool`. `kayit`
    şu biçimdedir: `{"target": str, "kosul": str, "ek": [(target, kosul), ...]}`.
  - `oner(slug: str, kaynak: str, hedef: str, okunan: str = "", son_bolum: int | None = None) -> dict`.
    `toparla` çıktısına `ornek_sayisi` ve `son_bolum` alanlarını ekler.
  - Uç: `POST /api/book/{slug}/glossary/anlam-onerisi`.
    - İstek gövdesi: `{"source": str, "target": str | None, "paragraf": str | None}`.
    - Yanıt: `oner` çıktısı.

- [ ] **Adım 1: Başarısız testleri yaz.**

```python
def test_toparla_kayitli_karsilik_sabit_ayni_karsiliklar_birlesir():
    veri = {"kayitli": {"ne_zaman": "rütbe", "ornek": 1},
            "diger": [{"ne_zaman": "x", "karsilik": "Habis"}, {"ne_zaman": "kişi", "karsilik": "Kraliçe"},
                      {"ne_zaman": "kişi 2", "karsilik": "kraliçe"}]}
    p = ao.toparla(veri, "Habis", [{"bolum": 3, "bicim": "yalın", "metin": "m"}], korunuyor=False)
    assert [s["karsilik"] for s in p["satirlar"]] == ["Habis", "Kraliçe"]
    assert p["satirlar"][0]["ornek"]["bolum"] == 3 and not p["tek_anlam"]

def test_toparla_gundelik_satir_alt_nota_iner_ve_tek_anlamda_her_yerde():
    p = ao.toparla({"kayitli": {"ne_zaman": "ad"}, "diger": []}, "Aziz", [], korunuyor=False)
    assert p["tek_anlam"] and p["satirlar"][0]["ne_zaman"] == "her yerde"
    p = ao.toparla({"kayitli": {}, "diger": [{"ne_zaman": "sıfat", "karsilik": None, "olasi": ["büyük"]}]},
                   "Habis", [], korunuyor=False)
    assert p["gundelik"][0]["olasi"] == ["büyük"] and len(p["satirlar"]) == 1

def test_toparla_kural1_olasi_kayitli_karsilikla_ayniysa_ayni_anlam():
    p = ao.toparla({"kayitli": {}, "diger": [{"ne_zaman": "g", "karsilik": None, "olasi": ["habis"]}]},
                   "Habis", [], korunuyor=False)
    assert p["tek_anlam"]

def test_toparla_kural2_ingilizce_kayitta_kucuk_harfli_gundelik_atilir():
    o = [{"bolum": 1, "bicim": "küçük harf", "metin": "a queen bee"}]
    p = ao.toparla({"kayitli": {}, "diger": [{"ne_zaman": "g", "karsilik": None, "ornek": 1}]},
                   "Queen", o, korunuyor=True)
    assert p["tek_anlam"]

def test_kapsanmis_mi_dort_kural():
    k = {"target": "Aziz", "kosul": "Sunny yankısı için Saint olacak. Kraliçe değil", "ek": [("Kayıp", "x")]}
    assert ao.kapsanmis_mi("Kayıplar", k, "Saint", "yalın")    # aynı kök
    assert ao.kapsanmis_mi("Kraliçe", k, "Saint", "yalın")     # koşul metninde geçiyor
    assert ao.kapsanmis_mi("Saint", {**k, "kosul": "İngilizce yazılır"}, "Saint", "yalın")
    assert ao.kapsanmis_mi("Saint", {**k, "kosul": ""}, "Saint", "artikelli")  # artikelliye İngilizce önerilmez
    assert not ao.kapsanmis_mi("Saint", {**k, "kosul": ""}, "Saint", "yalın")

def test_anlam_onerisi_ucu_sahte_modelle(monkeypatch, client): ...
    # kayıt + bölüm tohumla; _izli_uret iki satırlık JSON döndürsün
    # POST .../glossary/anlam-onerisi {"source": "Great"} -> 200
    # satirlar[0].karsilik kayıtlı karşılık; tek_anlam False; okuma konumundan ileri bölüm örnekte yok
```

- [ ] **Adım 2: Çalıştır, başarısız olduklarını gör.**
- [ ] **Adım 3: Uygula.**
  - `toparla` ekten alınır, iki eki vardır:
    - **Kural 1:** gündelik satırın `olasi` listesinden biri, `turkce_eslesme.ayni_karsilik` ile kayıtlı
      karşılıkla aynıysa satır atılır.
    - **Kural 2:** `korunuyor` doğruyken, örneği "küçük harf" biçimli ya da örneksiz olan gündelik satır
      atılır.
  - `kapsanmis_mi` `nobet_kart.py::kart` koşullarıdır, sırası şöyledir:
    1. `kayit["target"]` ve ek karşılıklardan biriyle `ayni_karsilik` → kapsanmış.
    2. Karşılık koşul metninde geçiyorsa kapsanmış. Karşılaştırmadan önce iki metin de `katla` ile
       katlanır: İ→i, I→ı, sonra casefold.
    3. `karsilik == kelime` ve koşulda "ingilizce" geçiyorsa kapsanmış.
    4. `karsilik == kelime` ve biçim "artikelli" ise kapsanmış.
  - `oner` şu sırayla çalışır:
    1. `ornek_sec` ile örnekleri seçer.
    2. İstemi ekteki `istem` biçiminde kurar.
    3. `api_durum.islem("sozluk_anlam_onerisi")` içinde `translate._izli_uret` çağrılır:
       `translate._gemini_fabrikasi(os.getenv("GEMINI_API_KEY"))`, `translate.oneri_zinciri()`, sistem
       `ONERI_TALIMATI`, `max_tokens=700`.
    4. Yanıttaki ilk `{...}` JSON olarak ayrıştırılır. Bozuksa `TranslateError("anlam önerisi
       okunamadı")` fırlatılır.
  - **Uç:**
    - `son_bolum` `_okuma_konumu(slug)`'dur; 0 ise `None` olur.
    - `target` verilmediyse ve kayıt varsa kaydın karşılığı kullanılır. İkisi de yoksa 400 döner.
    - Kayıt varsa `satirlar[1:]` içinden `kapsanmis_mi` olanlar atılır. `kayit` koşulu ve
      `glossary._anlamlar` ek anlamlarıyla kurulur.
    - `TranslateError` yakalanır, `_pipeline_http_error` ile döner.
- [ ] **Adım 4: Çalıştır.** Beklenen: Görev 1 ve 2'nin testleri geçer.
- [ ] **Adım 5: Commit.** Mesaj: "Anlam önerisi: model istemi, toparlama ve öneri ucu".

### Görev 3: Panel satırları ↔ kayıt eşlemesi (saf JS)

**Dosyalar:**
- Oluştur: `app/web/js/anlam-yardimci.js`
- Test: `tests/js/anlam-yardimci.test.mjs`

**Arayüzler:**
- Üretir:
  - `HER_YERDE = "her yerde"`, `DIGER = "diğer durumlarda"`
  - `kayittanSatirlar(kaynak, target, kosul, anlamlar) -> satir[]`. Satır biçimi: `{ne_zaman, karsilik,
    ingilizce, ad_mi, etiket, ilk_bolum}`. Yalnız 1. satır `ingilizce` taşır.
  - `satirlardanKayit(kaynak, satirlar) -> {target, kosul, anlamlar}`. Ek anlam biçimi: `{target,
    kosul, ad_mi, etiket, ilk_bolum}`.
  - `eksikSatir(satirlar) -> number`: ilk eksik ek satırın indeksi; eksik yoksa -1.
  - `anlamlarDegisti(eski, yeni) -> boolean`
  - `oneriyiUygula(satirlar, oneri) -> satir[]`: `anlam-onerisi` yanıtını satırlara çevirir. 1. satırın
    karşılığı korunur.

- [ ] **Adım 1: Başarısız testleri yaz.**

```js
test("1. satır kayıt, ek satırlar sozluk_anlam", () => {
  const s = kayittanSatirlar("Queen", "Queen", "", [{ target: "Kraliçe", kosul: "unvan", ad_mi: false, etiket: null, ilk_bolum: null }]);
  assert.equal(s[0].ne_zaman, DIGER); assert.equal(s[0].ingilizce, true);
  assert.deepEqual(satirlardanKayit("Queen", s), { target: "Queen", kosul: "",
    anlamlar: [{ target: "Kraliçe", kosul: "unvan", ad_mi: false, etiket: null, ilk_bolum: null }] });
});
test("tek satırda boş koşul 'her yerde' görünür ve boş yazılır", ...);   // ne_zaman HER_YERDE -> kosul ""
test("ad_mi, etiket, ilk_bolum gidiş-dönüşte korunur", ...);            // inceleme odağı 2
test("eksik ek satır: karşılık var, ne zaman boş -> indeks; ikisi boş satır yok sayılır", ...);
test("öneri satırları doldurur, kayıtlı karşılığa dokunmaz", ...);
```

- [ ] **Adım 2: Çalıştır, başarısız olduklarını gör.** `node --test "tests/js/*.test.mjs"`.
- [ ] **Adım 3: Uygula.** `HER_YERDE`, `DIGER` ve boş ne_zaman 1. satırda boş koşul demektir. Ek
  satırda `karsilik` ve `ne_zaman` ikisi de boşsa satır yok sayılır. 1. satırda `ingilizce` doğruysa
  `target = kaynak` olur.
- [ ] **Adım 4: Çalıştır.** Beklenen: yeni testler geçer.
- [ ] **Adım 5: Commit.** Mesaj: "Panel: anlam satırlarıyla kayıt eşlemesi".

### Görev 4: TERİM panelinde ANLAMLAR bölümü ve tek Kaydet

**Dosyalar:**
- Değiştir: `app/web/index.html` (panel bölümü, 551–656. satırlar), `app/web/js/terim-paneli.js`, panelin
  CSS dosyası, `app/web/sw.js`.
- Test: `tests/tarayici/test_terim_anlamlar.py` (yeni). Ayrıca `tests/tarayici/test_terim_paneli.py`
  güncellenir.

**Arayüzler:**
- Kullanır: Görev 3'teki eşleme. `saveTerm`, `terimDurumu`, `kuyrukDinle`, `cakismaTabani`, `ekIstegi`
  bugünkü hâlleriyle kullanılır.
- **Korunan kimlikler** (mevcut testler ve `sozluk.js` bunları kullanıyor):
  - `#terimKarsilik`: 1. satırın karşılığı;
  - `#terimAynen`: "İngilizce kalsın";
  - `#terimKosul`: 1. satırın "ne zaman"ı, tek satırlık `input`;
  - `#terimAnlamlar`: ek satırların kabı;
  - `#terimAnlamEkle`: "Anlam ekle".
  - Ek satır sınıfları: `.terim-anlam`, `.terim-anlam-kosul` (ne zaman), `.terim-anlam-hedef` (karşılık).
- **Yeni kimlikler:**
  - `#terimAnlamlarBolumu`: ANLAMLAR `<section>`, başlığı "ANLAMLAR";
  - `#terimAnlamNotu`: "Başka her yerde bağlama göre çevrilir.";
  - `#terimGelismis`: `<details>`, başlığı "GELİŞMİŞ".
- **Kalkanlar:** `#terimKosulOrnekleri`, `#terimAnlamKaydet` ve `#terimEkler`'in "YAZIMLAR VE ANLAMLAR"
  başlığı. Yazımlar GELİŞMİŞ'in içine geçer.

- [ ] **Adım 1: Başarısız tarayıcı testlerini yaz.** Dosya `tests/tarayici/test_terim_anlamlar.py`;
  `test_terim_paneli.py`'deki `_sozluge_git` ve `tohum` kalıpları kullanılır.
  - `test_tek_kaydet_karsilik_kosul_ve_ek_anlami_yazar`:
    1. "Queen → Queen" kaydını aç.
    2. "Anlam ekle"ye bas, satıra "unvan ya da hükümdar olarak" → "Kraliçe" yaz.
    3. 1. satırın ne zaman'ına "Sunny'nin ablası olarak" yaz.
    4. `#terimKaydet`'e bas.
    5. `GET /glossary` yanıtında `kosullar.Queen` bu metindir. Ek anlam `Kraliçe` / "unvan ya da
       hükümdar olarak" olarak durur. `#terimAnlamNotu` görünür.
  - `test_eksik_ne_zaman_hicbir_sey_kaydetmez`: ek satırda yalnız karşılık var. Kaydet'ten sonra kayıt
    değişmez, `.terim-anlam-kosul` öğesi `alan-hatali` sınıfı taşır, mevcut uyarı metni görünür.
  - `test_yeni_terimde_ek_satir_kayit_olusunca_gider`: kayıtsız "Great" yeni terim olarak açılır. 1.
    satır "Habis" olur, ek satır yazılır, Kaydet'e basılır, panel HEMEN kapatılır. Sonunda (`js_bekle`)
    sunucuda ek anlam vardır (inceleme odağı 3).
  - `test_ad_alanlari_kayitta_korunur`: `ad_mi=true` ve `etiket="gölge"` taşıyan ek anlamın karşılığı
    değiştirilip kaydedilir. `ad_mi` ve `etiket` sunucuda aynı kalır.
  - `test_kosul_panelde_duzenlenir_ve_koşullu_suzgeci` (mevcut): `#terimKosul` artık `input` olduğu
    için `fill` aynen çalışmalı. Değişmeden geçmesi beklenir.
- [ ] **Adım 2: Çalıştır, başarısız olduklarını gör.**
  `$env:NOVEL_TARAYICI_TEST=1; ..\..\.venv\Scripts\python.exe -m pytest tests\tarayici\test_terim_anlamlar.py -q`.
- [ ] **Adım 3: Uygula.**
  - **Yerleşim:** sırasıyla kaynak, ANLAMLAR, köken, GELİŞMİŞ. ANLAMLAR yeni terimde de görünür.
  - **ANLAMLAR satır biçimi:** "ne zaman" alanı, ok, "karşılık" alanı. 1. satırda "İngilizce kalsın"
    kutusu da vardır. Ek satırda × düğmesi ve içinde "Bu bir ad", "kısa ad", "ilk bölüm" alanları olan
    satır başına bir `<details>` ("GELİŞMİŞ") bulunur.
  - **Yer tutucu ve not:** 1. satırın yer tutucusu ek satır yokken `HER_YERDE`, varken `DIGER` olur.
    `#terimAnlamNotu`, 1. satırın koşulu ya da en az bir ek satır varken görünür.
  - **GELİŞMİŞ içeriği:** `#terimTur`, `#terimTurYonet`, `#terimKisiKutusu` ve yazımlar.
  - **`kaydet()` akışı:**
    1. Satırları `satirlardanKayit` ile okur.
    2. `eksikSatir` ≥ 0 ise, bugünkü `anlamlariKaydet` uyarısıyla hiçbir şey göndermeden durur.
    3. Karşılık ve koşul bugünkü gibi `saveTerm` ile gönderilir.
    4. `anlamlarDegisti(glossEkler[ad]?.anlamlar || [], anlamlar)` doğruysa bekleyen yazım kurulur.
       Panelden bağımsız bir `kuyrukDinle` dinleyicisidir; `slug`, `ad` ve `anlamlar`'ı yakalar.
    5. `terimDurumu(slug, ad).sinif === "kaydedildi"` olunca dinleyici bir kez
       `PUT /glossary/anlamlar` gönderir ve kendini kaldırır. `taban_surum` `cakismaTabani(ad)`'dır;
       kuyruk yanıtı `glossRows`'u tazelediği için bu değer yenidir.
    6. Sınıf "hata" olursa dinleyici kalkar ve `bildir("Ek anlamlar kaydedilmedi: …")` gösterilir.
  - **Kaldırılanlar:** `anlamlariKaydet` ve `#terimAnlamKaydet`'in olay bağı. `ekleriCiz` yalnız
    yazımları ve ek satırları çizer.
  - **Önbellek:** `SHELL_CACHE` bir artırılır.
- [ ] **Adım 4: Çalıştır.** Önce yeni dosya, ardından `test_terim_paneli.py`, `test_terim_satiri.py` ve
  `test_dar_ekran.py`. Beklenen: hepsi geçer. Dar ekranda (375 px) yatay kaydırma olmamalı.
- [ ] **Adım 5: Görsel kontrol.** Playwright ile 375 px'te panelin PNG'si alınır ve kullanıcıya
  gösterilir:
  - kayıtlı Queen;
  - iki satır;
  - GELİŞMİŞ kapalı.
- [ ] **Adım 6: Commit.** Mesaj: "TERİM paneli: tek ANLAMLAR bölümü ve tek Kaydet".

### Görev 5: Panelde öneri hâli ve "Kitaba bak"

**Dosyalar:**
- Değiştir: `app/web/js/terim-paneli.js`, `app/web/index.html`, CSS, `app/web/sw.js`.
- Test: `tests/tarayici/test_terim_anlamlar.py`

**Arayüzler:**
- Kullanır: Görev 2'deki uç, Görev 3'teki `oneriyiUygula`.
- **Yeni kimlikler:**
  - `#terimOneriSerit`: öneri şeridi;
  - `#terimTekAnlam`: "Tek anlamlı" düğmesi;
  - `#terimKitabaBak`: yalnız kayıtlı terimde görünür;
  - `#terimYeniAnlamKarti`: içinde "Ekle" ve "Gerek yok" düğmeleri bulunur.
- `terimPaneliAc({ slug, source, secim, kitabaBak = false })`: `kitabaBak` doğruysa panel açılınca
  "Kitaba bak" kendiliğinden çalışır (Görev 9 kullanır).

- [ ] **Adım 1: Başarısız testleri yaz.** Uç `sayfa.route` ile sahtelenir, model çağrılmaz.
  - `test_yeni_terimde_oneri_satirlari_doldurur`:
    1. `glossary/suggest` → `{"target": "Habis"}`.
    2. `anlam-onerisi` → iki satır.
    3. Seçimle açılan yeni terimde ek satır dolar ve `.oneri` sınıfını (kesik çerçeve) taşır.
    4. Şerit metni: "Bu sözcük kitapta iki anlamda geçiyor. Öneriye bak, düzelt, Kaydet'e bas."
  - `test_tek_anlamli_oneriyi_birakir`: `#terimTekAnlam`'dan sonra ek satır kalmaz ve şerit gizlenir.
  - `test_okur_karsiligi_kendi_yazdiysa_oneri_karsiligi_ezmez`: karşılık elle yazılmışsa öneri
    `target` olarak alanın değerini kullanır. İstek gövdesi bunu taşır.
  - `test_kitaba_bak_yeni_anlam_karti_ekle_ve_gerek_yok`:
    - Kayıtlı terimde `#terimKitabaBak` kartı çıkarır.
    - "Ekle" satırı ek satırlara geçirir; kayıt Kaydet'e basılınca yazılır.
    - "Gerek yok" kartı kapatır.
    - Uç tek anlam dönerse durum satırında "Kitapta yeni bir anlam bulunmadı." yazar.
- [ ] **Adım 2: Çalıştır, başarısız olduklarını gör.**
- [ ] **Adım 3: Uygula.**
  - Yeni terimde `oneriIste` başarılı olunca `anlam-onerisi` çağrılır (zaman aşımı 25 sn).
    - `target`: alan doluysa alandan, değilse önerilen karşılık.
    - `paragraf`: `panel.secim.enParagraf`.
  - Yanıt `tek_anlam` değilse ve okur bu arada satırlara dokunmadıysa `oneriyiUygula` ile satırlar
    dolar, şerit görünür.
  - "Kitaba bak" aynı uca gider. `satirlar[1:]` boş değilse kart çıkar. Kart önerilen satırı ve
    örneğini bölüm numarasıyla gösterir.
  - Hata olursa durum satırı: "Öneri alınamadı — satırları elle yazabilirsin." Panel çalışmaya devam
    eder.
- [ ] **Adım 4: Çalıştır.** Beklenen: hepsi geçer. `SHELL_CACHE` bir artırılır.
- [ ] **Adım 5: Görsel kontrol.** 375 px'te öneri hâlinin ve yeni anlam kartının PNG'si alınır.
- [ ] **Adım 6: Commit.** Mesaj: "TERİM paneli: iki anlam önerisi ve Kitaba bak".

---

## Bölüm B — Anlam nöbeti

### Görev 6: Nöbet tabloları, sayım ve tetik hesabı

**Dosyalar:**
- Oluştur: `app/core/anlam_nobeti.py`
- Test: `tests/test_anlam_nobeti.py`

**Arayüzler:**
- Kullanır: Görev 1'deki `bicim`, `gecisler`, `kapsayan_desenler`, `BICIMLER`.
- **Tablolar:**

```sql
CREATE TABLE IF NOT EXISTS sozluk_kullanim (book_slug TEXT, kimlik TEXT, bolum INTEGER,
  yalin INTEGER, artikelli INTEGER, bilesik INTEGER, cumle_basi INTEGER, kucuk INTEGER,
  PRIMARY KEY (book_slug, kimlik, bolum));
CREATE TABLE IF NOT EXISTS anlam_nobeti (id INTEGER PRIMARY KEY AUTOINCREMENT, book_slug TEXT,
  kimlik TEXT, bolum INTEGER, neden TEXT, bicim TEXT, hiz REAL, durum TEXT, oneri TEXT,
  karar TEXT, zaman REAL);
```

- **Tablo kuralları:**
  - `sozluk_kullanim` satırı yalnız en az bir sayı sıfırdan büyükse yazılır.
  - `bolum = -1` satırı "bu kaydın tabanı dolduruldu" işaretidir; sayıları sıfırdır.
  - `anlam_nobeti.neden`: `kayma` | `patlama` | `ekleme`.
  - `anlam_nobeti.durum`: `bekliyor` | `kart` | `sessiz` | `hata`.
  - `anlam_nobeti.karar`: `ekle` | `gerek_yok` | NULL.
- **Üretir:**
  - `PENCERE = 15`
  - `acik_mi() -> bool`: `os.getenv("SOZLUK_ANLAM_NOBETI") == "1"`.
  - `sayilacak_kayitlar(slug) -> list[dict]`: `durum != 'tutuldu'`, en çok 3 sözcüklü kayıtlar.
  - `bolum_say(slug: str, no: int, metin: str, kayitlar: list[dict]) -> dict[str, dict[str, int]]`:
    sayar ve yazar.
  - `tetik_hesapla(sayim: dict[int, dict[str, int]], bolumler: list[int], no: int, gecmis: list[dict])
    -> dict | None`. Dönüş: `{"neden", "bicim", "once", "son", "bas"}`.

- [ ] **Adım 1: Başarısız testleri yaz.** Sayımlar elle kurulur. `bolumler = list(range(1, 61))`.

```python
def _s(**k): return {b: 0 for b in ao.BICIMLER} | k

def test_kayma_yeni_bicimde_tetikler():
    sayim = {n: _s(artikelli=2) for n in range(1, 46)} | {n: _s(yalın=1, artikelli=1) for n in range(46, 54)}
    t = an.tetik_hesapla(sayim, list(range(1, 61)), 60, [])
    assert t["neden"] == "kayma" and t["bicim"] == "yalın" and t["bas"] == 46

def test_bilinen_bicim_yeniden_tetiklemez():
    ... gecmis=[{"bolum": 30, "neden": "kayma", "bicim": "yalın", "hiz": None}] -> None

def test_patlama_siklik_bes_kat():
    sayim = {n: _s(artikelli=1) for n in (1, 11, 21, 31)} | {n: _s(artikelli=1) for n in range(41, 56)}
    t = an.tetik_hesapla(sayim, list(range(1, 56)), 55, [])
    assert t["neden"] == "patlama" and t["son"] >= 5 * 0.1

def test_pencere_beklemesi():  # son tetik pencerenin içinde -> None
def test_az_gecmis_tetiklemez():  # geçmiş 20 geçiş, kayma koşulları başka türlü tutuyor -> None
def test_bolum_say_uzun_kaydi_ve_cogulunu_saymaz_sifir_satir_yazmaz(): ...
    # kayıtlar Great, Great Clan; metin "The Great Clans met. Great one." -> Great: cümle başı 1
    # Great Clan sayımı 1 (çoğul kendi kaydında sayılır); hiç geçmeyen kayıt için satır yok
```

- [ ] **Adım 2: Çalıştır, başarısız olduklarını gör.**
- [ ] **Adım 3: Uygula.** `tetik_hesapla` ekteki `tetikler` döngüsünün tek bölümlük hâlidir:
  - **İndeksler** `bolumler` listesindeki sıradır, bölüm numarası değildir.
  - **Pencere** `no`'yla biten son 15 öğedir. Liste 15'ten kısaysa `None` döner.
  - **Geçmiş** pencereden önceki öğelerdir.
  - **Bilinenler:** `gecmis` satırlarından bilinen biçimler (`neden == "kayma"`), `hiz_taban` (en büyük
    `patlama` hızı) ve son tetik bölümü okunur. Son tetik pencere içindeyse `None` döner.
  - **`ilk`** sayımı sıfırdan büyük ilk bölümün indeksidir.
  - **Kayma:** pencere payı ≥ %25, geçmiş payının ≥ 4 katı (geçmiş pay en az 0,01 sayılır), biçimden ≥ 6
    geçiş, ≥ 3 bölüm, geçmişte ≥ 30 geçiş. Biçimler `BICIMLER` sırasıyla denenir.
  - **Patlama:** `bas - ilk ≥ 30`, pencerede ≥ 10 geçiş, ≥ 4 bölüm. Pencere hızı, geçmiş hızı (ilk
    bölümden pencereye kadar, bölüm başına) ile `hiz_taban`'ın büyüğünün ≥ 5 katı olmalı; taban en az
    0,02 sayılır.
  - **Sütunlar:** `bolum_say` içinde biçim adları sütunlara şöyle eşlenir: yalın → `yalin`, cümle başı →
    `cumle_basi`, küçük harf → `kucuk`. Yazım `INSERT OR REPLACE` ile yapılır.
- [ ] **Adım 4: Çalıştır.** Beklenen: hepsi geçer.
- [ ] **Adım 5: Commit.** Mesaj: "Anlam nöbeti: kullanım sayımı ve tetik hesabı".

### Görev 7: Nöbet işçisi, model bakışı ve çeviri kancası

**Dosyalar:**
- Değiştir: `app/core/anlam_nobeti.py`, `app/core/pipeline.py`
- Test: `tests/test_anlam_nobeti.py`

**Arayüzler:**
- Kullanır:
  - Görev 6'daki fonksiyonlar;
  - Görev 1'deki `kitap_bolumleri`, `cumle`;
  - Görev 2'deki `kapsanmis_mi`, `katla`.
- Üretir:
  - `NOBET_TALIMATI`: ekteki `anlam_nobeti_deneme.py` içindeki ikinci `TALIMAT`, aynen.
  - `bolum_geldi(slug: str, no: int | None, metin: str | None) -> bool`: kuyruğa alır, işçiyi başlatır.
    Kapalıysa ya da `no` veya `metin` yoksa False döner.
  - `isle(slug: str, no: int, metin: str) -> list[int]`: işçinin tek bölümlük işidir, eşzamanlı ve test
    edilebilir. Açılan `anlam_nobeti.id` listesini döner.
  - `taban_doldur(slug: str, kayit: dict, son_bolum: int) -> None`
  - `ornekle(gecisler_: list, tetik: dict, bolumler: list[int]) -> tuple[list[dict], list[dict]]`.
    Dönüş `(eski, yeni)`; öğe biçimi `{"bolum", "bicim", "metin"}`.
  - `bak(slug: str, kayit: dict, tetik: dict, metinler: dict[int, str]) -> tuple[str, dict | None]`.
    Dönüş `(durum, oneri)`.
  - `kart_satirlari(veri: dict, kayit: dict, eski: list, yeni: list, kelime: str, reddedilen: set[str])
    -> list[dict]`

- [ ] **Adım 1: Başarısız testleri yaz.** Sahte model `translate._izli_uret`'i sahteler ve çağrı sayısını
  tutar.
  - `test_kapaliyken_hicbir_sey_yapmaz`: bayrak yokken `bolum_geldi` False döner. Tablolar boştur, model
    çağrılmaz.
  - `test_saint_kaymasi_kart_acar`:
    1. 60 bölüm tohumlanır: 1–45'te "the Saint", 46–60'ta "fed them to Saint" ve "Saint was standing".
    2. "Saint → Aziz" kaydı, koşulsuz.
    3. Sahte model `{"kayitli": "unvan", "yeni": [{"ne_zaman": "gölgenin adı", "karsilik": "Saint",
       "ornek": 4}]}` döner.
    4. Bayrak açık; `isle(…, 60, metin)` bir id döner.
    5. Satırın `durum == "kart"` olur. `oneri.satirlar[1].karsilik == "Saint"`. Örnek bölümü
       pencerededir.
  - `test_kapsanmis_oneri_sessiz_kalir`: aynı kurgu, koşul "Sunny'nin gölgesi olduğunda İngilizce
    yazılır". Sonuç `durum == "sessiz"`.
  - `test_gerek_yok_denen_karsilik_yeniden_kart_olmaz`: önceki satır `karar="gerek_yok"` ve aynı
    karşılık. Sonuç `sessiz`.
  - `test_bozuk_json_hata_durumu_okumayi_dusurmez`: model "{bozuk" döner. Satır `durum == "hata"` olur,
    istisna yükselmez.
  - `test_eski_bolumun_yeniden_cevirisi_tetiklemez`: `isle(…, 60)`'tan sonra `isle(…, 50)` sayımı
    yazar, yeni satır açmaz (inceleme odağı 4).
  - `test_taban_bir_kez_doldurulur`: ilk `isle` kayıt için önbellekteki bölümleri sayar ve `-1` işaretini
    koyar. İkinci `isle` tabanı yeniden doldurmaz. Doğrulama: `kitap_bolumleri` sahte sayaçla bir kez
    çağrılır.
  - `test_cevirinin_kancasi_nobete_iletir`: `pipeline._sozluge_isle(…, chapter_no=7,
    kaynak_metin="…")` `bolum_geldi`'yi `(slug, 7, metin)` ile çağırır. `bolum_geldi` istisna
    fırlatsa da `_sozluge_isle` döner.
- [ ] **Adım 2: Çalıştır, başarısız olduklarını gör.**
- [ ] **Adım 3: Uygula.**
  - **`isle`** şu sırayla çalışır:
    1. `sayilacak_kayitlar` alınır.
    2. Tabanı olmayan her kayıt için `taban_doldur(…, no - 1)` çalışır.
    3. `bolum_say(no, metin)` bölümü sayar.
    4. Her kayıt için kaydın en büyük `anlam_nobeti.bolum`u ya da taban sonu ≥ `no` ise atlanır (eski
       bölüm).
    5. Kalan kayıtta `tetik_hesapla` çalışır. Tetik varsa satır `bekliyor` olarak yazılır, `bak`
       çağrılır, sonuç satıra işlenir.
  - **Bölüm listesi:** `chapters` tablosunda `source_text`'i olan ve ≤ `no` bölümler ile `no` birleşimi.
    Bölüm henüz önbelleğe yazılmamış olabilir; bu yüzden `metin` elden gelir.
  - **`bak`:**
    - İstem ekteki `istem`'dir; KAYITLI DİĞER ANLAMLAR satırı `glossary._anlamlar`'dan kurulur.
    - Model `api_durum.islem("sozluk_anlam_nobeti")` içinde, `oneri_zinciri()` ile, `max_tokens=600`
      çağrılır.
    - Kart varsa oneri `{"satirlar": [{"ne_zaman": veri["kayitli"], "karsilik": kayit["target"],
      "kayitli": True}, …kart satırları], "kosulsuz": not kayit["kosul"]}` olur.
  - **`kart_satirlari`:** ekteki `nobet_kart.py::kart` mantığıdır; elemeler `kapsanmis_mi` ile yapılır.
    Ek kural: `katla(karsilik)` `reddedilen` kümesindeyse satır atılır.
  - **`reddedilen`:** aynı kimliğin `karar = 'gerek_yok'` satırlarındaki önerilen karşılıklardır.
  - **İşçi:**
    - Kitap başına tek uçuşlu bir `threading.Thread` çalışır. Kuyruk `(no, metin)` öğelerinden oluşur,
      bölüm sırasıyla işlenir.
    - Kilit ve küme düzeni `sozluk_dogrulama.arka_planda_dogrula`'daki `_KILIT` / `_CALISAN`
      kalıbıyla aynıdır.
    - Her hata `logging.exception` ile yazılır; iş sıradaki bölüme geçer.
  - **Kanca:** `pipeline._sozluge_isle` içinde, varlık grafiği bloğundan sonra çalışır:
    `if kaynak_metin and chapter_no is not None:` koşulunda `try` içinde `anlam_nobeti.bolum_geldi(slug,
    chapter_no, kaynak_metin)` çağrılır. Yakalanan istisna yalnız günlüğe yazılır.
- [ ] **Adım 4: Çalıştır.** Yeni testler ve `tests/test_pipeline*.py`. Beklenen: hepsi geçer.
- [ ] **Adım 5: Commit.** Mesaj: "Anlam nöbeti: arka plan işçisi, model bakışı ve çeviri kancası".

### Görev 8: Kartların inceleme listesine girmesi, karar ucu ve İKİ ANLAM

**Dosyalar:**
- Değiştir: `app/core/anlam_nobeti.py`, `app/core/glossary.py`, `app/server.py`,
  `app/core/sozluk_dogrulama.py`.
- Test: `tests/test_anlam_nobeti.py`

**Arayüzler:**
- Kullanır: Görev 2'deki `oner`, Görev 7'deki işçi.
- Üretir:
  - `kartlar(slug: str) -> list[dict]`. Öğe biçimi: `{"id", "kimlik", "tur": "yeni_anlam" |
    "iki_anlam", "bolum", "satirlar", "gundelik", "kosulsuz"}`. Yalnız `durum = 'kart'` ve
    `karar IS NULL` satırlarını döner.
  - `ekleme_kuyruga(slug: str, source: str) -> bool`: işçi kuyruğuna `ekleme` işi koyar. İş `oner(slug,
    source, target, okunan=kaynak_cumle, son_bolum=first_chapter)` çalıştırır. Tek anlam değilse
    `neden='ekleme'`, `bolum=first_chapter`, `durum='kart'` satırı yazar.
  - `karar_ver(slug: str, id_: int, karar: str, satirlar: list[dict] | None) -> dict`. `karar`
    `"ekle"` ya da `"gerek_yok"`dur.
  - **Uç:** `POST /api/book/{slug}/glossary/anlam-karari`.
    - İstek gövdesi: `{"id": int, "karar": "ekle" | "gerek_yok", "satirlar": [{"ne_zaman",
      "karsilik"}]?}`.
    - Yanıt: `{"ok": true, "kayit": {...}}`.
  - **Neden türleri:** `yeni_anlam` (öncelik 1) ve `iki_anlam` (öncelik 2). Neden sözlüğünün ek
    alanları: `nobet_id`, `bolum`, `satirlar`, `gundelik`, `kosulsuz`.

- [ ] **Adım 1: Başarısız testleri yaz.**
  - `test_onayli_kayitta_da_kart_listede`: kayıt `inceleme='onaylandi'`, açık kart var.
    `inceleme_durumu` kaydı `yeni_anlam` nedeniyle döner.
  - `test_kart_okuma_konumuna_gelince_gorunur`: kart 60. bölümdedir.
    - Okuma konumu 55 iken `GET glossary/review` kartı içermez ve `GET glossary/uyari` saymaz.
    - Konum 60 olunca ikisi de kartı gösterir (inceleme odağı 5).
  - `test_ekle_koşulsuz_kayda_ne_zaman_ve_ek_anlam_yazar`:
    1. "Saint → Aziz", koşulsuz.
    2. Gövde: `satirlar = [{"ne_zaman": "unvan olarak", "karsilik": "Aziz"}, {"ne_zaman": "gölgenin
       adı", "karsilik": "Saint"}]`.
    3. Sonuç: `kosullar.Saint == "unvan olarak"`, ek anlam `Saint` / "gölgenin adı".
    4. Satır `karar = 'ekle'` olur. Sözlük geçmişinde iki kayıt vardır.
  - `test_ekle_kosullu_kayitta_kosulu_ezmez`: mevcut koşul aynı kalır, yalnız ek anlam eklenir.
  - `test_ekle_mevcut_ek_anlamlari_korur_ve_ayni_kokluyu_eklemez`.
  - `test_ekle_bos_ne_zaman_400`.
  - `test_gerek_yok_karari_saklar_ve_listeden_duser`.
  - `test_dogrulamadan_gecen_kayit_ekleme_kuyruguna_girer`: `kitabi_dogrula` sahtelenir ve bir "gecti"
    sonucu döner. `arka_planda_dogrula(…, bekle=0)` bittiğinde `ekleme_kuyruga` o kaynakla çağrılmıştır.
    Nöbet bayrağı kapalıyken `ekleme_kuyruga` False döner.
- [ ] **Adım 2: Çalıştır, başarısız olduklarını gör.**
- [ ] **Adım 3: Uygula.**
  - **`inceleme_durumu`:** `kartlar(book_slug)` kimlikten kaynağa eşlenir. `ekle()` onaylı kaydı
    atladığı için neden `nedenler.setdefault(kaynak, []).append(...)` ile doğrudan eklenir. `oncelik`
    sözlüğüne iki tür eklenir.
  - **Görünürlük** sunucuda uygulanır:
    - `glossary_review`, `etkin` bölümden büyük `bolum`'lu nöbet nedenlerini düşürür. Nedeni kalmayan
      kaydı listeden çıkarır.
    - `glossary/uyari` aynı süzgeci kullanır.
    - `spoiler=true` ise süzgeç uygulanmaz.
  - **`karar_ver("ekle")`:**
    1. `satirlar[0].ne_zaman` boş değilse, "her yerde" ya da "diğer durumlarda" değilse ve kaydın koşulu
       boşsa `glossary.terimi_yaz(slug, source, target, kosul=…)` ve `alan_kokeni_yaz(…, "kosul",
       okuma_konumu)` çalışır.
    2. `satirlar[1:]`, mevcut ek anlamlara eklenir; `ayni_karsilik` ile zaten olanlar atlanır.
       `glossary.anlamlari_yaz` ile yazılır.
    3. `anlamlari_yaz`'ın `ValueError`'ı uçta 400 olur.
    4. Satıra `karar` ve `zaman` yazılır.
  - **İKİ ANLAM:** `sozluk_dogrulama.arka_planda_dogrula`'daki `is_` içinde, `kitabi_dogrula`'dan sonra
    `sonuc` içindeki `"gecti"` kaynakların her biri için `anlam_nobeti.ekleme_kuyruga(book_slug,
    x["source"])` çağrılır. Çağrı `try` içindedir ve hata günlüğe yazılır.
- [ ] **Adım 4: Çalıştır.** Yeni testler, `tests/test_sozluk_surum.py` (tel tuzağı) ve
  `tests/test_sozluk_dogrulama.py`. Beklenen: hepsi geçer.
- [ ] **Adım 5: Commit.** Mesaj: "Anlam nöbeti: inceleme kartları, karar ucu ve iki anlam önerisi".

### Görev 9: İnceleme ekranında YENİ ANLAM / İKİ ANLAM kartı

**Dosyalar:**
- Değiştir: `app/web/js/sozluk-inceleme.js`, CSS, `app/web/sw.js`.
- Test: `tests/tarayici/test_sozluk_inceleme.py`

**Arayüzler:**
- Kullanır: Görev 8'deki neden alanları ve `anlam-karari` ucu.

- [ ] **Adım 1: Başarısız testleri yaz.** Kart, sunucu tarafında `anlam_nobeti` satırı tohumlanarak
  kurulur; `tests/tarayici/tohum.py`'ye `nobet_karti(...)` yardımcısı eklenir.
  - `test_yeni_anlam_karti_ekle`:
    - Kartta "YENİ ANLAM" çipi, kayıtlı satır, düzenlenebilir önerilen satır ve bölüm numaralı örnek
      vardır.
    - Önerilen karşılık "Saint"ten "Saint" olarak bırakılır, ne zaman düzeltilir, "Ekle"ye basılır.
    - Sunucuda ek anlam düzeltilmiş metinle yazılmıştır; kart listeden düşer.
  - `test_yalniz_nobet_nedeninde_dogru_reddet_yok`: kartta "Doğru" ve "Reddet" düğmesi yoktur;
    "Düzenle" vardır (inceleme odağı 1).
  - `test_iki_anlam_karti_uygula_ve_gerek_yok`: "Uygula" kayıt için bütün satırları yazar. "Gerek yok"
    kartı düşürür ve kaydı silmez.
  - `test_kosulsuz_kayitta_kayitli_satirin_ne_zamani_duzenlenir`: `kosulsuz` doğruysa 1. satırın ne
    zaman'ı bir alandır, değilse düz metindir.
  - `test_kosul_onerisi_satirinda_kitaba_bak`: `grafik_kosul_onerisi` ya da `grafik_genel_sozcuk`
    nedenli kartta "Kitaba bak" düğmesi vardır. Düğme paneli `kitabaBak: true` ile açar; panel
    `anlam-onerisi` ucunu çağırır (uç `sayfa.route` ile sahtelenir).
- [ ] **Adım 2: Çalıştır, başarısız olduklarını gör.**
- [ ] **Adım 3: Uygula.**
  - **Çip etiketleri:** `NEDEN_ETIKETI`'ne `yeni_anlam: "YENİ ANLAM"` ve `iki_anlam: "İKİ ANLAM"`
    eklenir.
  - **Kart:** `satir()` nöbet nedenini, Görev 4'teki satır biçimiyle (ne zaman → karşılık, 44 px alanlar)
    çizer. Örnek `ornekBlogu` ile gösterilir.
  - **Düğmeler:**
    - `yeni_anlam` için "Ekle", `iki_anlam` için "Uygula"; ikisinde de "Gerek yok".
    - Kaydın bütün nedenleri bu iki türdense Doğru ve Reddet çizilmez.
  - **Ağ hatası:** düğme yeniden etkinleşir ve hata kartın içinde yazılır.
  - **Önbellek:** `SHELL_CACHE` bir artırılır.
- [ ] **Adım 4: Çalıştır.** Bu dosya ve `test_sozluk_salon.py`. Beklenen: hepsi geçer.
- [ ] **Adım 5: Görsel kontrol.** 375 px'te YENİ ANLAM kartının PNG'si alınır.
- [ ] **Adım 6: Commit.** Mesaj: "İnceleme: yeni anlam ve iki anlam kartları".

---

## Bölüm C — Ölçüm ve açılış

### Görev 10: Ölçüm betikleri, belgeler ve tam test

**Dosyalar:**
- Oluştur: `scripts/anlam_onerisi_olc.py`, `scripts/anlam_nobeti_olc.py`
- Değiştir: `CLAUDE.md` (novel-cevirmen)
- Değiştir: `C:\Users\OMEREK\Desktop\PROJELER\NovelLink\context\` içindeki ilgili karar dosyası. Dosya
  `context/README.md` haritasından bulunur.

**Arayüzler:**
- Kullanır: Görev 2'deki `oner`, Görev 6–7'deki `tetik_hesapla`, `ornekle`, `bak`.

- [ ] **Adım 1: `scripts/anlam_onerisi_olc.py` yazılır.** Ekteki 15 sözcüklük set iki zamanda koşulur:
  "eklendiği an" ve "bugün". Betik kayıt yazmaz; her sonuç bir `SONUC {json}` satırıdır. Sonunda
  `DOGRU n/15` özeti basılır; doğru sayılan sonuç, kullanıcının bugünkü koşulu ya da ek anlamıyla
  örtüşen öneridir.
- [ ] **Adım 2: `scripts/anlam_nobeti_olc.py` yazılır.** Betik kayıt yazmaz.
  - **Yakalama seti:** `sozluk_gecmis`'te eklenişinden en az 50 bölüm sonra koşul ya da ek anlam
    yazılmış kayıtlar. Ekteki 22 sözcük dışarıdadır. Yazılma anının okuma konumu
    `chapters.created_at` ile bulunur, tıpkı denemedeki gibi.
  - **Senaryolar:** her kayıt "koşulsuz kayıt" olarak oynatılır. Yakalama sayılması için kart, kullanıcının
    düzelttiği bölümden önce açılmalıdır. Aynı kayıtlar "bugünkü kayıt" olarak da oynatılır; çıkan her
    kart yersiz sayılır.
  - **Çıktı:** `YAKALAMA a/b`, `YERSIZ c/d tetik`, toplam çağrı ve token.
- [ ] **Adım 3: İki betik sunucuda koşulur.** Ortam `os.environ.update` ile kurulur
  (`SOZLUK_ANLAM_NOBETI=1`). Sonuçlar yan yana HTML sayfası olarak kullanıcıya gösterilir.
  - **Eşikler:**
    - öneri en az 12/15;
    - nöbette yakalama en az %75;
    - yersiz kart, tetiklerin en çok %5'i.
  - Eşik tutmazsa bayrak açılmaz; sonuç kullanıcıya bildirilir. Bu görev o durumda burada biter.
- [ ] **Adım 3b: Çeviri ölçümü.** Queen için 2201 ve 545. bölümler, `BAŞKA ANLAM` satırıyla (Queen → Queen,
  ek anlam Kraliçe — "unvan ya da hükümdar olarak") çevrilir. Çeviri DeepSeek ve Gemma ile yapılır ve
  kaydedilmez. Beklenen sonuç, Queen v8'deki gibi 8/8 doğru yazımdır. Sonuç aynı HTML sayfasına eklenir.
- [ ] **Adım 4: Belgeler güncellenir.**
  - `CLAUDE.md`'ye "Sözlük düzenleme sistemi" altında kısa bir bölüm eklenir. Bölüm şunları anlatır:
    - ANLAMLAR eşlemesi;
    - iki yeni tablo;
    - bayrak ve açılış kuralı (ölçüm eşiği);
    - kart görünürlüğü;
    - "Kitaba bak" davranışı;
    - `_kayit_deseni` çoğul açığının yalnız nöbette kapandığı.
  - NovelLink bağlamındaki karar dosyasına onaylanan kural işlenir: "Yeni anlam önerisi okur onayı
    olmadan yazılmaz; nöbet ölçüm eşiği tutmadan açılmaz." Tarih ve kaynak yazılır.
- [ ] **Adım 5: Tam test.**
  - `../../.venv/Scripts/python.exe -m pytest tests -q -p no:warnings` ve `node --test
    "tests/js/*.test.mjs"`.
  - Beklenen: her şey geçer. Son bilinen taban 1898 passed, 1 skipped; yeni testler bunun üstüne eklenir.
  - Tarayıcı testleri de koşulur.
- [ ] **Adım 6: Commit.** Mesaj: "Anlam önerisi ve nöbeti: ölçüm betikleri ve belgeler".
- [ ] **Adım 7: Canlıya alma.** Ayrı onay gerekir: push ve dağıtım için kullanıcıya sorulur.
  - Yeniden başlatmadan önce son 15 dakikanın okuma etkinliğine bakılır.
  - `SOZLUK_ANLAM_NOBETI` ancak Adım 3'teki eşikler tuttuysa ve kullanıcı onayladıysa systemd drop-in'ine
    yazılır.

---

## Uygulayıcının kendi kararı olarak işaretlenenler

- **"Kitaba bak" ekleme anı istemini kullanır.** Bulduğu satırlar nöbetin kart kurallarından
  (`kapsanmis_mi`) geçer. Nöbet istemi ÖNCEKİ/YENİ ayrımı ister; bütün kitaba bakışta bu ayrım yoktur.
- **İKİ ANLAM ve YENİ ANLAM aynı tabloyu ve aynı karar ucunu kullanır.** Tasarım yalnız iki yeni tablo
  izin veriyor.
- **Taban, kaydın ilk görüldüğü işte bir kez doldurulur.** Böylece nöbet açıldığında da, sonradan eklenen
  kayıtta da aynı yol çalışır. Bu iş arka plan işçisinde yapılır.
