# Bölüm çekme (`fetch.py`, Cloudflare, siteler)

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

**`app/core/fetch.py`** (en riskli parça) — bölüm çekme, **ÜÇ akış, otomatik
yedekleme**: (0) **düz HTTP** (`_fetch_via_http`, tarayıcısız) → (1) `FETCH_CDP_URL`
ayarlıysa kullanıcının elle başlattığı **gerçek Chrome**'a CDP ile bağlan (otomasyon
parmak izi yok → sert CF'i geçer) → (2) paket Chromium'u kalıcı profil + `STEALTH_JS`
ile başlatan akış. Her katman başarısızlıkta `None` döner ve bir alttakine düşülür;
hiçbiri istisna FIRLATMAZ — fırlatsa alttaki yol hiç denenmezdi. Yani CDP opsiyonel,
ayarlı olsa da telefon/normal kullanım bozulmaz.

**DÜZ HTTP BİRİNCİ YOL** (2026-09-11, ölçüldü). Cloudflare koruması freewebnovel'in
ANA SAYFASINDA var, BÖLÜM sayfalarında YOK. Ölçüm: 5 kitap x 12 bölüm (bölüm 4'ten
1880'e), hepsi HTTP 200 ve ayrıştırılan metin önbellektekiyle BİREBİR aynı. Süre
1-8 sn; aynı bölüm Playwright'la 68 sn sürüyor ve çoğu zaman challenge'a takılıyordu.
Kazanç yalnız hız değil: tarayıcısız yol bulut sunucuda Chromium'u tümden gereksiz
kılar. `FETCH_HTTP_FIRST=0` acil çıkıştır. Tarayıcı yolu SİLİNMEZ — site korumayı
bölümlere yayarsa akış kendiliğinden oraya düşer.

**TLS PARMAK İZİ: `curl_cffi` ŞART** (2026-09-11, ölçüldü). Düz HTTP yolunun
SUNUCUDA çalışmasının TEK koşulu. Ölçüm (GCP e2-micro / Ubuntu 24.04): düz `requests`
ile **403 + "just a moment"**, aynı anda ev makinesinden (Windows) aynı URL **200**.
Suçlu IP DEĞİLDİ — beş ayrı ülkeden beş residential proxy IP'si denendi, **beşi de
403** (0/5). Fark TLS katmanında: Linux OpenSSL'in ürettiği JA3 imzası CF tarafından
reddediliyor. `_http_get` içindeki `impersonate="chrome"` ile sunucudan da 200 geldi,
üstelik **proxy OLMADAN**. Parametre kaldırılırsa sunucuda çekim TÜMDEN durur;
`tests/test_fetch_duz_http.py` tel tuzağıyla tutar. Ders: "403 geldi → IP engellendi"
sezgisi bu projede yanlış çıktı, önce TLS katmanını ölç.

**PARAGRAF SIRASI KORUMASI: sırayı İŞARETTEN oku, HTML sırasından DEĞİL**
(2026-10-25, ölçüldü). freewebnovel `<p>` etiketlerini HTML'e **karışık sırada**
yazıyor; doğru sırayı her paragrafta `data-reader-order-index` ve
`style="order:N"` ile taşıyıp kapsayıcıyı (`#article[data-reader-order="pending"]`)
`display:flex; flex-direction:column` yaparak tarayıcıda düzeltiyor. İnsan doğru
sırayı görür; HTML sırasını okuyan kazıyıcı görmez. Ölçüm (shadow-slave 1134):
HTML sırası `1, 2, 42, 43, 26, …`, yani o sırayla kaydedilen bölüm okunurken
sahne ortasında başka yere atlıyordu. `_sirali_paragraflar` iki sinyalden dizer
(nitelik adı değişirse stil kalır, CSS bırakılırsa nitelik kalır); işaret HİÇ
yoksa davranış eskisiyle bayt bayt AYNIDIR, o yüzden işaretsiz siteler ve eski
sayfalar etkilenmez. Eksik indeks normaldir — site bazı yuvaları
`data-reader-order-optional` ile boş bırakıyor. **Koruma imzası varken sıra
çözülemezse `FetchError` fırlatılır**: sessizce HTML sırasına düşmek bozuk metni
kalıcı önbelleğe yazardı ve önbellek isabeti bir daha çeviri tetiklemediği için
kullanıcı o bölümü SONSUZA DEK karışık okurdu.

**Ders: paragraf İÇİ kalite ölçütleri sıra bozulmasını GÖREMEZ.** 1134'te
hizalama tuttu (45 TR = 45 EN), `uzunluk_orani` 1.0018, `glossary_leaks` ve
`ingilizce_kalinti` boş — bütün kapılar temiz geçti, çünkü hepsi tek paragrafın
içine bakıyor. Arızayı yalnız kullanıcı bildirdi. Bozulma tarihe göre temiz bir
sınır çizmiyor, bölüm bölüm dağınık (ölçülen bozuklar: 1092, 1099, 1104, 1122,
1128, 1131, 1133-1135; aralarındaki bölümler temiz). **Onarım `refresh=1&refetch=1`
ister** — `refresh` TEK BAŞINA yetmez, önbellekteki İngilizce kaynağın kendisi de
karışıktır (`_onbellek_kaynagi` onu yeniden kullanır).

Aynı önlem paragraf metnine Unicode **matematiksel alfanumerik** blokla
(U+1D400-U+1D7FF) sitenin alan adını filigran olarak gömüyor; `FILIGRAN_RE`
ayrıştırma anında süzer. Ölçüm (canlı DB): 257 bölümün İngilizce kaynağında
vardı ve 7 bölümde ÇEVİRİYE sızmıştı — model filigranı metin sanıp aktarıyor.
`tests/test_fetch_sira.py` iki yönü de (sıralama kurulur / işaretsizde değişmez)
tel tuzağıyla tutar.

Site-özel ayrıştırma kuralları `SITES` sözlüğünde (yeni site = yeni kayıt),
bilinmeyen host için `GENERIC_SITE`. Çözülen CF cookie'si `cache/.pw-profile`'da
kalıcı. **Tüm çekimler tek `_FETCH_GATE` (iki-öncelikli kapı) ile serileşir** — tek kalıcı profil eşzamanlı
açılamaz. Kapıda bekleyen okuyucu isteği (`priority="interactive"`, varsayılan) toplu
çeviri çekiminden (`priority="bulk"`, jobs → pipeline `background=True`) her zaman önce
geçer; geri-çekilme uykuları kapı DIŞINDA tutulur. Tipli hatalar:
`CloudflareChallenge`, origin 52x (`CF_ORIGIN_ERRORS`, beklemez), geçici → `_Transient`
(üstel geri-çekilmeyle yeniden dener).
