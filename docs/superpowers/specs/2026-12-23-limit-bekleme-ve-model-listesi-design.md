# Limit bekleyen iş, önden çeviri, ücretsiz yedek, model listesi (2026-12-23)

Dayanak: `reports/2026-12-22-gelistirme-onerileri.md` (öneri 2, 3, 4, 5). Kullanıcı kararı (2026-12-23): limit dolunca
kalite denetimi ve paragraf onarımı ücretli modele değil ÜCRETSİZ modele geçer. Bu dosya davranış sözleşmesidir; adlar
ve kimlikler testlerle kod arasında ortaktır.

## 1. Limit hatası ayrı sınıf

- `translate.LimitDoldu(TranslateError)`, `tekrar_denebilir = False`. Zincirin SON halkası abonelik limiti yüzünden
  düştüyse `_generate_with_fallback` bunu fırlatır. İleti bugünküyle aynıdır (sağlayıcının "ne zaman açılır" metni içinde).
- Claude: bugünkü koşul (`api_error_status` 429 ya da kodsuz hatada "limit" geçmesi).
- Gemini (`agy`): `status != SUCCESS` ve hata metni kota diyorsa. Programın kendi metinleri (2026-12-23, sürüm 1.6.2):
  "You've reached your quota limit. Resets …", "You have exhausted your quota on this model.", "5-hour usage limit
  reached", "RESOURCE_EXHAUSTED", "429". "token limit reached" ve "step limit reached" kota DEĞİLDİR.
- Süre aşımı, kurulu olmayan program, kesik yanıt `TranslateError` kalır.
- Ret onarımında (`_reti_asarak_uret`) hiçbir halka çeviremedi ve son hata limitse genel ret hatası değil `LimitDoldu` çıkar.

## 2. İş durumu `paused`

- Toplu çeviri, `paste-import` ve yeniden çeviri `LimitDoldu` alınca beklemeden, yeniden denemeden `paused` olur.
  `message` hem `done/total` sayısını hem sağlayıcının metnini taşır. `done`, `translated`, `next_url`, `params` korunur.
- Yeniden çeviride limite takılan bölüm `sonuclar`a hata diye YAZILMAZ, `done` ilerlemez.
- Sunucu yeniden başlayınca `paused` iş kendiliğinden sürmez (`resume_running` yalnız `running` sürdürür).
- `get_book_job`: süren iş > `paused` ve son 24 saatin `error`u > gerisi. Her tür yine en son kaydıyla temsil edilir.
- `jobs.pause(job_id) -> bool` (okurun "Duraklat"ı): süren iş, çevrilmekte olan bölüm bitince `paused` olur; o ana dek
  `running` kalır. Model beklemesinde ya da işçi ölmüşse hemen. `paused` işte True, öteki durumlarda ve iş yoksa False.
  `stop` duraklatmadan üstündür; bölüm bitmeden gelen `resume` duraklatmayı kaldırır.
- Uç: `POST /api/bulk/{job_id}/pause` → 200 `{"ok": true}`; iş yoksa 404; süren iş değilse 409.
- Budama, kitapta türünün en son işi olan `paused` kaydı silmez.
- `jobs.resume(job_id, api_key) -> bool`: `paused` ya da `error` iş kaldığı bölümden sürer, `running` olur, True.
  Zaten süren işte True (ikinci işçi açılmaz). Aynı kitapta aynı türde BAŞKA iş sürüyorsa, iş `done`/`stopped` ise ya da
  yoksa False.
- `jobs.stop` `paused` ve `error` işi de `stopped` yapar (okur vazgeçti; kart geri gelmesin). `done` iş değişmez.
- Uç: `POST /api/bulk/{job_id}/resume` → 200 `{"ok": true}`; iş yoksa 404; sürdürülemiyorsa 409.

## 3. Ekran

- Raf rozeti: `paused` → limitte `7/20 · LİMİT`, okur duraklattıysa `7/20 · BEKLİYOR`; `data-state="paused"`. 24 saat sınırı `paused` işe uygulanmaz.
- Kitap sayfasında kart: `#isKarti` (gizliyken `hidden`), metin `#isKartiMetin`, düğmeler `#isSurdur`, `#isVazgec`.
  Görünür: kitabın işi `paused` ya da son 24 saatte `error` ise. Metin işin `message` alanıdır. `#isSurdur` yazısı kalan
  sayıyı söyler: `Kalanı sürdür (13 bölüm)`. Dokununca `resume` çağrılır ve bugünkü ilerleme penceresi açılır.
  `#isVazgec` (`Vazgeç`) `stop` çağırır ve kartı kapatır. İstek düşerse kart kalır, okura söylenir.
- Başka kitabın kartı ekranda kalmaz.
- İlerleme penceresi kapalıyken iş durursa kart, okur kitap sayfasındaysa kendiliğinden çıkar. Karttan sürdürülen
  yeniden çeviride biten bölümlerin telefondaki kopyası da yenilenir.
- `resume` isteği düşerse ya da 409 dönerse ilerleme penceresi açılmaz, kart kalır, okura söylenir.

## 4. Önden çeviri

- `POST /api/prefetch`: arka plandaki çeviri düştüyse aynı bölüm hemen yeniden BAŞLATILMAZ. Limit ve okurun iptalinde
  10 dakika, öteki hatalarda 2 dakika. Bu sürede yanıt `queued: false`. Süre dolunca yeniden başlatılabilir. Bekleme
  yalnız bellektedir; okurun bölümü açması (`GET /api/chapter`) etkilenmez.
- `okuyucu.js` yoklaması 10 dakikaya uzar: ilk aralık 5 sn, giderek açılır, en çok 30 sn. `isitVeKaydet(url, kalanDeneme)`
  çağrısı geçerli kalır. Bölüm hazır olunca telefona iner ve yoklama biter.

## 5. Ücretsiz yedek

- Kalite denetimi ya da paragraf onarımı için seçilen model ABONELİK ise yedek yalnız ücretsizdir: zincirdeki ücretli
  olmayan modeller, ardından `DEFAULT_MODELS`; tekrar yok. Abonelik modelleri ücretli sayılmaz.
- Seçim yoksa ya da seçilen model abonelik değilse zincir bugünküyle aynıdır. Cilalama değişmez (abonelikte yedeksiz).

## 6. Model listesi

- `SECILEBILIR_MODELLER`de abonelik grubu BAŞTADIR; açılır listelerde de abonelik modelleri en üsttedir.
- Vertex modelleri (Google Cloud hesabı 2026-12-11'de kapandı) `GET /api/settings/model` listelerinde görünmez. O listeyi
  kullanan bir adımda kayıtlıysa görünür kalır; kayıtlı seçim sessizce değişmez. `SECILEBILIR_ADLAR`ın içeriği aynı kalır (sırası değişebilir).
- Yeni ayar "Terim önerisi": `GET` alanı `oneri_secili`, `POST /api/settings/oneri-modeli` `{model}`; bilinmeyen ad 400,
  boş ad çeviri modeline döner. Ekranda `#oneriSecim` (öteki açılır listelerle aynı düzen), seçenekler `secenekler`.
- `#modelSecim`: üstte abonelik grubu. Seçili model bu grupta değilse en üstte "Seçili" başlığıyla durur. Kalan gruplar
  `<details id="modelDiger">` içinde, kapalı; başlığı `Diğer modeller (N)`. Bir model ekranda bir kez görünür.
