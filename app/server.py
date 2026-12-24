"""novel-cevirmen backend — FastAPI.

Çalıştırma (proje kökünden):
    .venv\\Scripts\\python.exe app\\server.py
Telefondan erişim: http://<PC-LAN-IP>:8000  (aynı Wi-Fi)
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))  # 'core' paketini CWD'den bağımsız import et

import json  # noqa: E402
import time  # noqa: E402
import mimetypes  # noqa: E402
import os  # noqa: E402

# Windows'ta mimetypes kayıt defterinden okur; .webmanifest tanımsız, .svg yanlış
# kayıtlı olabilir. Yanlış Content-Type → Chrome PWA ikonunu/manifesti reddeder.
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")
# .woff2 de ayni tuzakta: yanlis Content-Type ile gelen font sessizce YOK SAYILIR
# ve yazi sistem fontuna duser — arizanin hicbir hata mesaji olmaz.
mimetypes.add_type("font/woff2", ".woff2")
# .js AÇIKÇA kaydedilir: okuyucu ES modülleriyle yükleniyor ve tarayıcı modül
# betiğini yalnız JavaScript MIME türüyle kabul eder. Windows kayıt defterinde
# `.js` bazı kurulumlarda `text/plain` görünür; o durumda uygulama HİÇ açılmaz
# ("Expected a JavaScript module script") ve hata yalnız konsolda görünür.
mimetypes.add_type("text/javascript", ".js")

from dotenv import load_dotenv  # noqa: E402
from fastapi import FastAPI, HTTPException, Query, Request, Response  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.middleware.gzip import GZipMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402

from pydantic import BaseModel, Field, model_validator  # noqa: E402

from core import api_durum, aws_kredi, cache, db, epub_export, glossary, import_book, jobs, karakter_defteri, library, media, pipeline, reading_log, settings, sozluk_dogrulama, synthetic, varlik_grafigi  # noqa: E402
from core import anlam_nobeti, anlam_onerisi, ceviri_asamalari, kalip_kurali, profil_cikarim  # noqa: E402
from core import translate as translate_mod  # noqa: E402
from core.synthetic import ImportedChapterMissing, MangaTranslating  # noqa: E402
from core.fetch import CloudflareChallenge, FetchError, refresh_clearance  # noqa: E402
from core.translate import (  # noqa: E402
    ANAHTAR_YOK_MESAJI,
    TranslateError,
    ceviri_anahtari_var_mi,
    suggest_term,
)

load_dotenv(APP_DIR.parent / ".env")  # tek kaynak: novel-cevirmen/.env
API_KEY = os.getenv("GEMINI_API_KEY")

app = FastAPI(title="novel-cevirmen")
# Sıkıştırma (2026-11-10): kitabın sözlük yanıtı 676 KB düz JSON'du; telefonda terim
# paneli onu indirirken ~7 sn bekliyordu. Akış (SSE) yanıtlarını Starlette kendisi atlar.
app.add_middleware(GZipMiddleware, minimum_size=1024)

# Eski (sadece-önbellek) kurulumlardaki kitapları paylaşılan kütüphaneye taşı.
library.backfill_from_cache()


@app.on_event("startup")
def resume_bulk_jobs() -> None:
    """Sunucu açılırken yarım kalan toplu işleri checkpoint'lerinden sürdür."""
    jobs.resume_running(API_KEY)


@app.on_event("startup")
def warm_glossary_review() -> None:
    """İnceleme listesinin ağır parçalarını arka planda önceden hesapla.

    İlk hesap e2-micro'da on saniyeleri bulur; sözlük ekranı açıldığında beklenmesin.
    Sözlük doğrulaması kapalıysa (testler) ısıtma da yapılmaz."""
    if not sozluk_dogrulama.acik_mi():
        return

    def isit():
        time.sleep(20)  # açılış (toplu işlerin sürdürülmesi) önce bitsin
        for slug in glossary.sozluklu_kitaplar():
            try:
                glossary.inceleme_listesi(slug)
            except Exception:  # noqa: BLE001 — ısıtma en iyi çabadır, sunucuyu düşürmez
                pass

    threading.Thread(target=isit, name="sozluk-inceleme-isitma", daemon=True).start()


def _pipeline_http_error(exc: BaseException) -> HTTPException:
    """Pipeline istisnasını tipli HTTP hatasına çevir (error_class ile). Frontend
    kırılgan string yerine sınıfa göre dallanır (hata kartı, 'metni yapıştır')."""
    if isinstance(exc, ImportedChapterMissing):
        return HTTPException(404, {"message": str(exc), "error_class": "ImportedChapterMissing"})
    if isinstance(exc, CloudflareChallenge):
        return HTTPException(502, {"message": str(exc), "error_class": "CloudflareChallenge"})
    if isinstance(exc, FetchError):
        from core.fetch import CF_ORIGIN_ERRORS
        ec = "OriginError" if any(f"HTTP {e}" in str(exc) for e in CF_ORIGIN_ERRORS) else "FetchError"
        return HTTPException(502, {"message": str(exc), "error_class": ec})
    if isinstance(exc, api_durum.Iptal):
        return HTTPException(409, {"message": str(exc), "error_class": "Iptal"})
    if isinstance(exc, TranslateError):
        # Ölçüt "API_KEY değişkeni dolu mu" DEĞİL: ikinci anahtar yalnız `.env`'de
        # duruyor olabilir (`GEMINI2_API_KEY`) ve onu görmeyen bir kapı, pekâlâ
        # çalışabilecek bir kurulumda 503 yerine yanıltıcı bir 500 "anahtar yok"
        # döndürürdü. Kapı tek değişkene değil anahtar HAVUZUNA bakar.
        if not ceviri_anahtari_var_mi(API_KEY):
            return HTTPException(500, ANAHTAR_YOK_MESAJI)
        return HTTPException(503, {"message": str(exc), "error_class": "TranslateError"})
    raise exc  # bilinmeyen → olduğu gibi yukarı


@app.get("/api/chapter")
def get_chapter(
    response: Response,
    url: str = Query(..., description="novelbin bölüm URL'i"),
    refresh: bool = Query(False, description="Önbelleği yok say, yeniden çevir"),
    source: bool = Query(False, description="İki-dilli: hizalı İngilizce kaynağı da getir"),
    track: bool = Query(True, description="Kitabın 'kaldığın yer' konumu bu bölüme ilerlesin mi"),
    refetch: bool = Query(False, description="Siteden yeniden indir (kaynağın kendisi bozuksa)"),
) -> dict:
    """Bölümü çek + Türkçe'ye çevir. Önbellekte varsa anında döner.

    source=1: yanıtta paragraf-hizalı İngilizce kaynak (`source`) da gelir; eski bölümde
    yoksa bir kez yeniden çevrilerek eklenir. (Sync def: Playwright thread havuzunda.)

    track=0: sonsuz okumada akışa ÖNDEN eklenen (henüz okunmamış) bölümler için —
    konumu ilerletme; konumu yalnız aktif bölümün position POST'u belirlesin.

    refetch=1: refresh yolunu SİTEDEN indirmeye zorlar. Varsayılan 0 — önbellekte
    hizalı İngilizce kaynak varsa "yeniden çevir" web'e hiç gitmez (Playwright +
    Cloudflare, deneme başına 60 sn zaman aşımı). Kullanıcı "yeniden çevir" derken
    genellikle sözlüğü/üslubu değiştirmiş oluyor; İngilizce kaynak aynı kalıyor.
    """
    try:
        with api_durum.islem("yeniden_ceviri" if refresh else "okuma", url):
            return pipeline.get_or_translate(
                url, API_KEY, refresh, want_source=source, advance_position=track,
                refetch=refetch,
            )
    except MangaTranslating as exc:
        # Manga bölümü arka planda çevriliyor → sayfa henüz hazır değil. Okuyucu
        # "çevriliyor N/total" gösterip poll eder (hata değil, 200). no-store ŞART:
        # service worker bu geçici yanıtı cache'lerse (track'i anahtardan siler)
        # poll aynı bayat "translating"e düşer, sayfa asla html'e dönmez.
        response.headers["Cache-Control"] = "no-store"
        staged = cache.get_staged(url) or {}
        return {
            "content_type": "translating",
            "title": staged.get("title") or "Sayfa",
            "chapter_no": staged.get("chapter_no"),
            "next_url": staged.get("next_url"),
            "prev_url": staged.get("prev_url"),
            "book_slug": staged.get("book_slug"),
            "book_title": staged.get("book_title") or "Manga",
            "translation": "", "source": None, "detected_names": [], "chunk_count": 1,
            "done": exc.done, "total": exc.total, "cached": False,
        }
    except (ImportedChapterMissing, CloudflareChallenge, FetchError, TranslateError, api_durum.Iptal) as exc:
        raise _pipeline_http_error(exc)


class PrefetchRequest(BaseModel):
    url: str  # arka planda ısıtılacak bölümün (genelde next_url) http(s) adresi


# Uçuştaki prefetch'ler — aynı URL için ikinci tetiği (fetch/translate masrafı) engeller.
# Single-flight pipeline'da da tekilleştirir; bu set, thread bile açmadan erken kesip
# gereksiz iş parçacığı/DB dokunuşu üretmez.
_PREFETCH_INFLIGHT: set[str] = set()
_PREFETCH_LOCK = threading.Lock()


@app.post("/api/prefetch")
def prefetch_chapter(req: PrefetchRequest) -> dict:
    """Sonraki bölümü sessizce arka planda hazırla (sonsuz okuma ısıtması).

    Okuyucu bir bölüm açınca `next_url`'i bu uçla ısıtır: kullanıcı akışın sonuna
    geldiğinde bölüm cache'te hazır olur (0 bekleme). `background=True` → çekim ve
    çeviri DÜŞÜK öncelikli (okuyucunun canlı isteği kapıda öne geçer, E-1) ve
    kitabın "kaldığın yer" konumu İLERLETİLMEZ — ısıtılan bölüm okunmuş sayılmaz.
    Yalnız http(s) ısıtılır; sentetik şemalar (`paste://`) yok sayılır. Fire-and-
    forget: uç hemen döner, iş daemon thread'de sürer; hata yutulur (okuyucu bölümü
    gerçekten açınca zaten yeniden dener). reading-log'a hiç girmez (karar #8).
    """
    url = req.url
    if not API_KEY or not url or not url.startswith(("http://", "https://")):
        return {"ok": True, "queued": False}
    if cache.get_chapter(url) is not None:
        return {"ok": True, "queued": False, "cached": True}
    with _PREFETCH_LOCK:
        if url in _PREFETCH_INFLIGHT or pipeline.isitma_bekliyor(url):
            return {"ok": True, "queued": False}
        _PREFETCH_INFLIGHT.add(url)

    def _run() -> None:
        try:
            # Elle açılan iş parçacığı bağlamı KOPYALAMAZ; amaç burada kurulur.
            with api_durum.islem("prefetch", url):
                pipeline.get_or_translate(url, API_KEY, background=True)
        except api_durum.Iptal:
            pass  # bekleme iptal anında başladı (`chapter_iptal`)
        except translate_mod.LimitDoldu:
            pipeline.isitma_beklet(url, 600)
        except Exception:  # prefetch en iyi çabadır; okuyucu bölümü açınca yeniden dener
            pipeline.isitma_beklet(url, 120)
        finally:
            with _PREFETCH_LOCK:
                _PREFETCH_INFLIGHT.discard(url)

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "queued": True}


@app.delete("/api/chapter")
def delete_chapter(url: str = Query(..., description="Silinecek bölümün URL'i")) -> dict:
    """Çevrilmiş bölümü önbellekten sil (örn. farklı siteden gelen kopya).

    Bölüm kitabın 'kaldığın yer' işaretiyse o da temizlenir. Tekrar açılırsa
    bölüm yeniden çekilip çevrilir.
    """
    existing = cache.get_chapter(url)
    deleted = cache.delete_chapter(url)
    if deleted and existing and existing.get("book_slug"):
        library.clear_position_if(existing["book_slug"], url)
    return {"ok": deleted}


@app.get("/api/books")
def list_books() -> dict:
    """Paylaşılan kütüphane: tüm cihazlarda görünen kitaplar + son okuma konumu."""
    return {"books": library.list_books()}


@app.get("/api/book/{slug}/chapters")
def book_chapters(slug: str) -> dict:
    """Bir kitabın çevrilmiş (önbellekteki) bölümlerinin listesi."""
    return {"chapters": reading_log.bolumleri_isaretle(slug, cache.list_chapters(slug))}


@app.get("/api/book/{slug}/ara")
def book_search(slug: str, q: str = "") -> dict:
    """Kitabın bütün çevrilmiş bölümlerinin metninde arama (en az 2 harf)."""
    if len(q.strip()) < 2:
        return {"sonuclar": [], "kesildi": False}
    return cache.kitapta_ara(slug, q)


class GlossaryOrnek(BaseModel):
    # Okurken eklenen terimin kökeni: geçtiği cümle + bölüm numarası. YALNIZ boşsa
    # yazılır (bkz. glossary.ornek_doldur).
    kaynak_cumle: str | None = None
    bolum: int | None = None


class RetranslateRequest(BaseModel):
    urls: list[str]  # yeniden çevrilecek, bu kitabın ÇEVRİLMİŞ bölümleri


class GlossaryAnlam(BaseModel):
    target: str
    kosul: str
    # Ek anlam bir varlığın ADI mı (grafikte ikinci düğüm + geçiş sınıflayıcısı)?
    # Prompt'a girmez; verilmezse eski davranış (yalnız koşullu karşılık).
    ad_mi: bool = False
    etiket: str | None = None
    ilk_bolum: int | None = None


class GlossaryTerm(BaseModel):
    source: str
    target: str | None = None
    ornek: GlossaryOrnek | None = None
    # KOSUL: karsiligin hangi baglamda gecerli oldugunu anlatan serbest metin.
    # None = ALAN GONDERILMEDI (mevcut kosul KORUNUR); "" = temizle. Ayrim
    # sart: okuyucunun cevrimdisi kuyrugu yalniz {source,target} gonderiyor ve
    # None'i "sil" diye okumak, sıradan bir karsilik duzeltmesinin kurali
    # sessizce yok etmesi demekti.
    kosul: str | None = None
    # ÇAKIŞMA TABANI: istemcinin düzenlemeye başlarken gördüğü kayıt sürümü
    # (0 = "kayıt yok sanıyorum"). Uyuşmazsa 409 + güncel kayıt döner; öteki
    # cihazın düzeltmesi sessizce ezilmez. None = denetleme yok (eski istemci,
    # hızlı ekleme formu — orada üzerine yazmak bilinçli davranıştır).
    taban_surum: int | None = None
    # TÜR (kisi/yer/orgut/rutbe/yetenek/nesne/diger): yalnız saklama ve süzme,
    # prompt'a girmez. None = dokunma.
    tur: str | None = None
    # EK ANLAMLAR koşulla aynı işlemde yazılır. None = dokunma. `onceki_anlamlar`: okurun
    # düzenlemeye başlarken gördüğü liste; sunucudaki farklıysa 409.
    anlamlar: list[GlossaryAnlam] | None = None
    onceki_anlamlar: list[dict] | None = None
    # İSTEK NUMARASI: aynı istek ikinci kez gelirse yeniden yazılmaz. `yerine`: okurun yanıtını almadığı ve
    # yerine bunu koyduğu istekler (`glossary._yerine_gec`).
    istek: str | None = None
    yerine: list[str] | None = None


class GlossaryGeriAl(BaseModel):
    source: str
    istek: str | None = None  # geri alınan silmenin numarası
    kayit: dict | None = None  # numarasız silmede silinen kayıt (`glossary.silmeyi_geri_al`)


class GlossaryYazim(BaseModel):
    source: str
    yazim: str
    taban_surum: int | None = None


class GlossaryKaynak(BaseModel):
    source: str
    yeni: str
    taban_surum: int | None = None


class GlossaryAnlamlar(BaseModel):
    source: str
    anlamlar: list[GlossaryAnlam]
    taban_surum: int | None = None
    # Panelin Kaydet anında gördüğü ek anlamlar: sunucudaki liste o arada değiştiyse (başka cihaz)
    # yazılmaz. Sürüm tek başına yetmiyor: ana kayıt aynen yazılınca panel taze sürümü alıyordu.
    onceki: list[dict] | None = None


class GlossaryKarar(BaseModel):
    source: str
    karar: str  # onayla | reddet
    taban_surum: int | None = None
    celiski: str | None = None  # onayla: kartta görünen ad çelişkisinin anahtarı


class ProfilKarar(BaseModel):
    alan: str
    karar: str  # onayla | reddet | duzelt
    deger: dict | list | str | None = None


class ProfilOner(BaseModel):
    on_tarama: bool = False


class TakmaAdKarari(BaseModel):
    asil_kimlik: str
    takma_kimlik: str
    karar: str  # ayni | ayri


class GlossaryYasak(BaseModel):
    source: str
    yasaklar: list[str]
    taban_surum: int | None = None


class GlossaryTanim(BaseModel):
    source: str
    tanim: str | None = None
    tur: str | None = None


class GlossaryPolitika(BaseModel):
    # {tür: "ingilizce" | "turkce" | null}; null/"" o türün politikasını kaldırır.
    politikalar: dict[str, str | None]


class GlossaryDogrula(BaseModel):
    # "yeni": hiç doğrulanmamış otomatik kayıtlar · "hepsi": sözlüğün tamamı.
    kapsam: str = "yeni"


class GlossaryImportRequest(BaseModel):
    # İKİ biçim kabul edilir. `kayitlar`: tam kayıtlı yedek (koşul + köken, biçim
    # sürümü 2). `terms`: eski biçim (yalnız kaynak -> karşılık) — elde eski yedek
    # dosyaları var ve önbellekteki eski okuyucu yalnız bunu gönderir.
    terms: dict[str, str] | None = None
    kayitlar: list | None = None
    # "dosya" = dosyadaki alanlar kayıtlı terimin üzerine yazılır;
    # "mevcut" = yalnız eksikler eklenir (kullanıcı kaydı korunur).
    strateji: str = "mevcut"


class AnlamOnerisiIstegi(BaseModel):
    source: str
    target: str | None = None  # yeni terimde okurun yazdığı ya da önerilen karşılık
    paragraf: str | None = None  # okurken eklendiği İngilizce paragraf
    kosul: str | None = None  # verilirse kitaba bakılmaz, bu koşul anlam satırlarına bölünür


class GlossarySuggestRequest(BaseModel):
    source: str
    context: str | None = None  # terimin geçtiği cümle: kişi mi yer mi, bağlam belirler


class MergeRequest(BaseModel):
    target: str


class PositionRequest(BaseModel):
    url: str
    ratio: float
    # Konum bir ÜÇLÜ: (url, ad, numara). Ad/numara OPSİYONEL — önbellekteki eski
    # bir app.js yalnız (url, ratio) gönderir ve 422 ile reddedilmemeli; sunucu o
    # durumda bayat adı temizler (bkz. library.set_position).
    title: str | None = None
    chapter_no: int | None = None


class BulkRequest(BaseModel):
    start_url: str
    count: int = 10


class ReadingLogRequest(BaseModel):
    day: str  # istemcinin YEREL günü (YYYY-MM-DD) — "bugün" UTC'ye kaymasın
    slug: str
    url: str
    ts: float | None = None  # okunduğu an (çevrimdışı okuma sonradan gönderilir)


class ReadingWaitRequest(BaseModel):
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    slug: str = Field(min_length=1, max_length=2000)
    url: str = Field(min_length=1, max_length=2000)
    ms: int = Field(ge=0, le=86_400_000)


class ReadingSpeedRequest(BaseModel):
    """Bir bölüm okuma oturumu (hızlı okuma planı §1). `gecerli` istemcinin ön kararı;
    sunucu sınırları yeniden denetler."""
    oturum_id: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    slug: str = Field(min_length=1, max_length=2000)
    url: str = Field(min_length=1, max_length=2000)
    mode: str = Field(pattern=r"^(serbest|tempo)$")
    chars: int = Field(ge=0, le=2_000_000)
    words: int = Field(ge=0)
    active_ms: int = Field(ge=0, le=86_400_000)
    gecerli: bool
    obek: int = Field(0, ge=0, le=6)  # öbek boyu (sözcük); 0 = öbeksiz, kişisel hıza yalnız 0 girer

    @model_validator(mode="after")
    def _sozcuk_harften_cok_olamaz(self):
        if self.words > self.chars:
            raise ValueError("words chars'tan büyük olamaz")
        return self


class StatusRequest(BaseModel):
    status: str  # okunuyor | beklemede | bitti


class CeviriModeliRequest(BaseModel):
    model: str


class PasteImportRequest(BaseModel):
    title: str  # bölüm başlığı
    text: str  # yapıştırılan İngilizce ham metin
    book_title: str | None = None  # yeni kitap adı (slug verilmediyse)
    slug: str | None = None  # mevcut paste-kitabına bölüm ekleme
    chapter_no: int | None = None  # elle geçersiz kılma (varsayılan: max+1)


class PasteUrlImportRequest(BaseModel):
    url: str  # takılan bölümün GERÇEK http(s) adresi
    slug: str  # ait olduğu (web) kitabın slug'ı
    text: str  # yapıştırılan İngilizce ham metin
    title: str | None = None  # bölüm başlığı (yoksa "Bölüm N")
    chapter_no: int | None = None


class FetchNextRequest(BaseModel):
    url: str  # bu kitaba sonraki bölüm olarak çekilecek web adresi
    chapter_no: int | None = None


class RefreshNavRequest(BaseModel):
    url: str  # gezinmesi (next/prev) web'den tazelenecek bölüm


@app.post("/api/book/{slug}/merge-into")
def merge_book(slug: str, req: MergeRequest) -> dict:
    """`slug` kitabını `target` kitabıyla birleştir (aynı kitap, farklı slug)."""
    try:
        canonical = library.merge_books(slug, req.target)
    except ValueError as exc:  # E-8: sentetik kitap birleştirilemez
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "canonical": canonical}


@app.delete("/api/book/{slug}")
def remove_book(slug: str) -> dict:
    """Kitabı + tüm bölümlerini/sözlüğünü kalıcı sil (boş/mükerrer kitap temizliği)."""
    # Rafta kendi satırı olan adres çözülmez: "Web'den devam" onu asıl kitabın takma adı yapmış olabilir ve
    # kopya yerine asıl kitap silinirdi.
    ok = library.delete_book(slug if library.get_book(slug) else library.resolve_slug(slug))
    if not ok:
        raise HTTPException(status_code=404, detail="Kitap bulunamadı.")
    return {"ok": True}


MAX_UPLOAD = 50 * 1024 * 1024  # 50MB yükleme sınırı (plan / D-B8)


async def _read_upload(request: Request) -> bytes:
    """Yükleme gövdesini oku + boyut sınırını uygula (dosya adı asla path'e geçmez)."""
    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="Boş dosya.")
    if len(body) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="Dosya 50MB sınırını aşıyor.")
    return body


@app.get("/media/{rel:path}")
def serve_media(rel: str) -> FileResponse:
    """İçe aktarılan kitapların medyası (render'lı sayfa PNG'leri, EPUB resimleri).
    Yalnız media kökü altındaki dosyalar (path traversal reddedilir). API'den SONRA,
    `/` catch-all'dan ÖNCE tanımlı (E-6)."""
    p = media.resolve(rel)
    if p is None:
        raise HTTPException(status_code=404, detail="Bulunamadı.")
    return FileResponse(str(p))


@app.post("/api/import/epub")
async def import_epub_endpoint(request: Request, filename: str = Query("")) -> dict:
    """EPUB dosyasını (ham gövde) sahneli kitaba çevir. Çeviri YAPMAZ — bölümler
    okununca ya da TOPLU ÇEVİR ile çevrilir (kota kapısı). Döner: {slug, title,
    chapter_count, first_url}. Ağır parse thread havuzunda (event loop bloklanmaz)."""
    body = await _read_upload(request)
    try:
        return await run_in_threadpool(import_book.import_epub, body, filename)
    except import_book.BookImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/import/pdf")
async def import_pdf_endpoint(
    request: Request,
    filename: str = Query(""),
    pages_per_chapter: int = Query(10, ge=1, le=200),
) -> dict:
    """PDF dosyasını sahneli kitaba çevir (N sayfa = 1 bölüm). Çeviri YAPMAZ."""
    body = await _read_upload(request)
    try:
        return await run_in_threadpool(
            import_book.import_pdf, body, pages_per_chapter, filename
        )
    except import_book.BookImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class MangaUrlRequest(BaseModel):
    url: str  # manga bölüm URL'si (asurascans vb.)


@app.post("/api/import/manga-url")
def import_manga_url_endpoint(req: MangaUrlRequest) -> dict:
    """Manga bölümünü WEB'den çek (URL) → sayfaları sahnele. Sync def: Playwright thread
    havuzunda. Döner: {slug, title, chapter_count, first_url}."""
    try:
        return import_book.import_manga_url(req.url)
    except (CloudflareChallenge, FetchError) as exc:
        raise _pipeline_http_error(exc)
    except import_book.BookImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class MangaContinueRequest(BaseModel):
    slug: str  # devam ettirilecek manga kitabının slug'ı


@app.post("/api/manga/continue")
def manga_continue(req: MangaContinueRequest) -> dict:
    """Manga bölümü bitince SONRAKİ bölümü site'den çek + zincire ekle (sonsuz devam).

    Kitapta saklı manga_next_url'i çeker, sayfaları dilimleyip mevcut kitaba ekler,
    kaynak/sonraki URL'i günceller, batch çeviriyi başlatır. Novel sonsuz okumanın manga
    karşılığı. Sync def: Playwright threadpool'da. Döner: {available, first_url, added,
    has_next}. available False → devam yok (son bölüm / manga değil / next yok)."""
    from core import manga_batch, manga_fetch

    slug = library.resolve_slug(req.slug)
    book = library.get_book(slug)
    if not book or not slug.startswith("manga-"):
        return {"available": False, "reason": "not_manga"}
    nxt = book.get("manga_next_url")
    if not nxt:
        return {"available": False, "reason": "no_next"}
    try:
        r = manga_fetch.fetch_manga_chapter(nxt)
    except (CloudflareChallenge, FetchError) as exc:
        raise _pipeline_http_error(exc)
    res = import_book.append_manga_chapter(slug, book["title"], r.get("images") or [])
    if not res.get("added"):
        return {"available": False, "reason": "empty"}  # boş çekim → retryable, next korunur
    library.set_manga_source(slug, nxt, r.get("next_url"))
    if API_KEY:
        manga_batch.ensure_started(slug, API_KEY)
    return {
        "available": True,
        "first_url": res.get("first_url"),
        "added": res.get("added", 0),
        "has_next": bool(r.get("next_url")),
    }


@app.post("/api/import/manga")
async def import_manga_endpoint(request: Request, filename: str = Query("")) -> dict:
    """Manga'yı (CBZ/ZIP ya da tek görsel, ham gövde) sahneli kitaba çevir. Çeviri
    YAPMAZ — sayfa okununca Gemini-vision ile balonlar çevrilir. Döner: {slug, title,
    chapter_count, first_url}."""
    body = await _read_upload(request)
    try:
        return await run_in_threadpool(import_book.import_manga, body, filename)
    except import_book.BookImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/import/paste")
def import_paste(req: PasteImportRequest) -> dict:
    """Yapıştırılan İngilizce metni sahneli bölüm olarak ekle + çeviri işini başlat.

    Bölüm `paste://` şemasıyla zincire eklenir (E-23, atomik); ham metin
    raw_source'ta kalıcıdır (E-18). Çeviri paste-import işi olarak arka planda
    koşar — rozet/ilerleme/checkpoint bulk ile aynıdır."""
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Yapıştırılan metin boş.")
    title = (req.title or "").strip()
    if req.slug:
        slug = req.slug
        if not synthetic.is_synthetic_slug(slug):
            raise HTTPException(
                status_code=400, detail="Yalnız içe aktarılan kitaba bölüm eklenebilir."
            )
        book = library.get_book(slug)
        if book is None:
            raise HTTPException(status_code=404, detail="Kitap bulunamadı.")
        book_title = book["title"]
    else:
        book_title = (req.book_title or title or "İçe Aktarılan").strip()
        # "Aynı isim = aynı kitap": aynı başlık zaten içe aktarılmışsa YENİ bir
        # -2 kitabı açma, mevcut paste-kitabına bölüm ekle (mükerrer raf kaydını
        # önler — kullanıcı başlığı tekrar yazınca doğal davranış budur). Başlık
        # ilk kezse tahsis et (boş/simge başlık paste-<rastgele> alır, çakışmaz).
        base = synthetic.slugify_title(book_title)
        slug = base if library.get_book(base) is not None else synthetic.allocate_slug(book_title)
    ch = synthetic.append_chapter(
        slug, book_title, title or f"Bölüm", text, req.chapter_no
    )
    # Kitap rafta görünsün; okuma konumu İLERLETİLMEZ (arka plan kuralı).
    library.upsert_book(
        slug, book_title, ch["url"], title, ch["chapter_no"], update_position=False
    )
    job_id = jobs.start_bulk(slug, ch["url"], 1, API_KEY, job_type="paste-import")
    return {
        "ok": True, "slug": slug, "url": ch["url"],
        "chapter_no": ch["chapter_no"], "job_id": job_id,
    }


@app.post("/api/import/paste-url")
def import_paste_url(req: PasteUrlImportRequest) -> dict:
    """Takılan bir web bölümünün metnini GERÇEK URL'sine yapıştır (site engelli/çevrimdışı).

    Bölüm o http URL'nin altına sahnelenir (raw_source E-18); kitap web-yerli kalır
    (`paste://` üretilmez, merge sorunu yok). Çeviri paste-import işi olarak arka
    planda koşar. Pipeline raw_source-öncelikli routing ile web'e inmeden çevirir."""
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Yapıştırılan metin boş.")
    url = (req.url or "").strip()
    if not url.startswith(("http://", "https://")) or synthetic.is_synthetic_url(url):
        raise HTTPException(status_code=400, detail="Geçerli bir web (http) adresi gerekli.")
    slug = library.resolve_slug(req.slug)
    if synthetic.is_synthetic_slug(slug):
        raise HTTPException(
            status_code=400,
            detail="Sentetik kitaba web bölümü doldurulamaz; METİN sekmesini kullanın.",
        )
    book = library.get_book(slug)
    if book is None:
        raise HTTPException(status_code=404, detail="Kitap bulunamadı.")
    title = (req.title or "").strip()
    ch = synthetic.stage_url_chapter(
        slug, book["title"], title or "Bölüm", text, url, req.chapter_no
    )
    # Konum İLERLETİLMEZ (arka plan kuralı); kitap zaten rafta.
    library.upsert_book(
        slug, book["title"], ch["url"], title, ch["chapter_no"], update_position=False
    )
    job_id = jobs.start_bulk(slug, ch["url"], 1, API_KEY, job_type="paste-import")
    return {
        "ok": True, "slug": slug, "url": ch["url"],
        "chapter_no": ch["chapter_no"], "job_id": job_id,
    }


@app.post("/api/book/{slug}/fetch-next")
def fetch_next(slug: str, req: FetchNextRequest) -> dict:
    """Verilen web URL'sini bu kitaba 'sonraki bölüm' olarak çek+çevir+bağla (B).

    Paste ya da web kitabında "web'den devam": sayfanın gerçek next'i korunur, sonraki
    bölümler siteden gelmeye devam eder. Çekme senkron (Playwright thread havuzunda);
    hata tipli döner → hata kartı 'metni yapıştır' önerebilir."""
    url = (req.url or "").strip()
    if not url.startswith(("http://", "https://")) or synthetic.is_synthetic_url(url):
        raise HTTPException(status_code=400, detail="Geçerli bir web (http) adresi gerekli.")
    canon = library.resolve_slug(slug)
    if library.get_book(canon) is None:
        raise HTTPException(status_code=404, detail="Kitap bulunamadı.")
    try:
        with api_durum.islem("webden_ekle", url):
            payload = pipeline.fetch_into_book(url, canon, API_KEY, req.chapter_no)
    except (CloudflareChallenge, FetchError, TranslateError) as exc:
        raise _pipeline_http_error(exc)
    return {"ok": True, "slug": canon, "url": url, "chapter_no": payload["chapter_no"]}


@app.post("/api/chapter/refresh-nav")
def refresh_nav(req: RefreshNavRequest) -> dict:
    """Bölümün gezinmesini (next/prev) web'den tazele (E-3, çeviri yakmaz).

    "Sonrakini web'den getir": yapıştırılan/eski bir bölümün sayfasını çekip next'ini
    öğrenir, cache'i günceller → okuyucu web'den devam edebilir. Site engelliyse tipli
    hata. Sentetik URL için fetch'e inmez, sahneli nav'ı döndürür."""
    url = (req.url or "").strip()
    try:
        nav = pipeline.refresh_metadata(url)
    except (CloudflareChallenge, FetchError) as exc:
        raise _pipeline_http_error(exc)
    return {"ok": True, **nav}


@app.post("/api/reading-log")
def post_reading_log(req: ReadingLogRequest) -> dict:
    """Okuyucuda başarıyla render edilen bölümü günlüğe yaz (best-effort).

    İstemci olayıdır: SW cache-first GET'i sunucuya ulaştırmadığı için sunucu-yanı
    loglama mümkün değil. Günde bölüm başına bir satır (UNIQUE ile tekil)."""
    logged = reading_log.log_read(req.day, library.resolve_slug(req.slug), req.url, req.ts)
    return {"ok": logged}


@app.get("/api/reading-log")
def get_reading_log(atla: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)) -> dict:
    """Okuma geçmişi: hangi bölüm ne zaman okundu, yeniden eskiye."""
    return reading_log.gecmis(atla, limit)


@app.post("/api/reading-wait")
def post_reading_wait(req: ReadingWaitRequest) -> dict:
    """Bölüm açılırken beklenen süre (best-effort)."""
    return {"ok": reading_log.log_wait(req.day, library.resolve_slug(req.slug), req.url, req.ms)}


@app.post("/api/reading-speed")
def post_reading_speed(req: ReadingSpeedRequest) -> dict:
    """Okuma hızı oturumu (best-effort). Aynı `oturum_id` tekrar gelince satır güncellenir."""
    sonuc = reading_log.log_speed(req.oturum_id, req.day, library.resolve_slug(req.slug), req.url,
                                  req.mode, req.chars, req.words, req.active_ms, req.gecerli,
                                  req.obek)
    return {"ok": sonuc is not None, "gecerli": bool(sonuc and sonuc["gecerli"])}


@app.get("/api/reading-speed/stats")
def get_reading_speed_stats(day: str = Query(..., description="İstemcinin yerel günü (YYYY-MM-DD)")) -> dict:
    """Kişisel okuma hızı, başlangıç çizgisi, değişim, son 30 gün, bugünkü dakika, bölüm bekleme süresi."""
    return {**reading_log.speed_stats(day), "bekleme": reading_log.bekleme_ozeti(day)}


@app.get("/api/stats")
def get_stats(day: str = Query(..., description="İstemcinin yerel günü (YYYY-MM-DD)")) -> dict:
    """Okuma istatistiği: bugün / toplam benzersiz bölüm (raf altı satır)."""
    return reading_log.stats(day)


@app.post("/api/book/{slug}/status")
def set_book_status(slug: str, req: StatusRequest) -> dict:
    """Kitabın yaşam durumu (okunuyor/beklemede/bitti) — raf filtresi bunu okur."""
    if req.status not in library.BOOK_STATUSES:
        raise HTTPException(status_code=400, detail="Geçersiz durum.")
    ok = library.set_status(library.resolve_slug(slug), req.status)
    if not ok:
        raise HTTPException(status_code=404, detail="Kitap bulunamadı.")
    return {"ok": True, "status": req.status}


@app.post("/api/book/{slug}/position")
def set_position(slug: str, req: PositionRequest) -> dict:
    """Okuma konumunu kaydet (cihazlar arası paylaşılır): url + oran + ad/numara.

    Ad ve numara URL ile BİRLİKTE gelir; ayrı yazılırlarsa kütüphane fişi okunan
    bölümden geride bir numara gösterir (bkz. library.set_position).
    """
    library.set_position(slug, req.url, req.ratio, req.title, req.chapter_no)
    return {"ok": True}


@app.post("/api/book/{slug}/bulk")
def start_bulk(slug: str, req: BulkRequest) -> dict:
    """Arka plan toplu çeviri başlat (sekme kapansa da sürer). İş kimliği döner."""
    count = max(1, min(500, req.count))
    job_id = jobs.start_bulk(slug, req.start_url, count, API_KEY)
    return {"job_id": job_id}


@app.get("/api/bulk/{job_id}")
def bulk_status(job_id: str) -> dict:
    """Toplu çeviri işinin durumu (polling)."""
    status = jobs.get_status(job_id)
    if status is None:
        raise HTTPException(status_code=404, detail="İş bulunamadı.")
    return status


@app.post("/api/bulk/{job_id}/stop")
def bulk_stop(job_id: str) -> dict:
    """Çalışan toplu çeviri işini durdur."""
    return {"ok": jobs.stop(job_id)}


@app.post("/api/bulk/{job_id}/pause")
def bulk_pause(job_id: str) -> dict:
    """Süren işi, çevrilmekte olan bölüm bitince duraklat."""
    if jobs.get_status(job_id) is None:
        raise HTTPException(status_code=404, detail="İş bulunamadı.")
    if not jobs.pause(job_id):
        raise HTTPException(status_code=409, detail="İş duraklatılamıyor.")
    return {"ok": True}


@app.post("/api/bulk/{job_id}/resume")
def bulk_resume(job_id: str) -> dict:
    """Duraklatılan, limitte bekleyen ya da hata veren işi kaldığı yerden sürdür."""
    if jobs.get_status(job_id) is None:
        raise HTTPException(status_code=404, detail="İş bulunamadı.")
    if not jobs.resume(job_id, API_KEY):
        raise HTTPException(status_code=409, detail="İş sürdürülemiyor.")
    return {"ok": True}


@app.get("/api/book/{slug}/job")
def book_job(slug: str) -> dict:
    """Kitabın çalışan veya en son tamamlanan toplu işini keşfet."""
    return {"job": jobs.get_book_job(slug)}


@app.post("/api/clearance/refresh")
def clearance_refresh() -> dict:
    """Cloudflare tarayıcı oturumunu sunucuyu yeniden başlatmadan tazele."""
    try:
        return refresh_clearance()
    except FetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


def _okuma_konumu(slug: str) -> int:
    """Kitabın kayıtlı okuma konumu (bölüm no); yoksa 0 — grafik ucuyla aynı kural."""
    return (library.get_book(library.resolve_slug(slug)) or {}).get("chapter_no") or 0


def _okur_bolumu(slug: str, konum: int | None, spoiler: bool) -> int | None:
    """SPOILER süzgecinin etkin bölümü: `spoiler` -> None (süzgeç yok); açık `konum`;
    yoksa kitabın okuma konumu."""
    if spoiler:
        return None
    return konum if konum is not None else _okuma_konumu(slug)


def _gorunur_terimler(slug: str, spoiler: bool) -> dict:
    """Yazma uçlarının yanıtındaki `terms`/`kosullar` — GET ile AYNI süzgeç. Arayüz bu
    yanıtla listesini tazeliyor (`sozluk.js`); süzülmeseydi bir düzenlemeden sonra
    gizli kayıtlar ekrana geri gelirdi."""
    g = glossary.gorunur_sozluk(slug, _okur_bolumu(slug, None, spoiler))
    return {"terms": g["terms"], "kosullar": g["kosullar"]}


@app.get("/api/book/{slug}/glossary")
def get_book_glossary(
    slug: str,
    bolum: str | None = Query(None, description="Bu bölümün kaynağında geçen terimler de dönsün"),
    konum: int | None = Query(None, description="Okur bölümü: bundan SONRA öğrenilen bilgi dönmez"),
    spoiler: bool = Query(False, description="true: konum süzgeci uygulanmaz"),
) -> dict:
    """Sözlük: sade eşleme (`terms`) + köken bilgili satırlar (`rows`).

    `terms` GERİYE DÖNÜK uyum için duruyor — çevrimdışı kuyruğu olan okuyucu ve
    eski önbelleğe alınmış istemci onu bekliyor. `rows` köken sütunlarını taşır
    (ne zaman, hangi yoldan, hangi bölümde girdi); sözlük ekranındaki süzme ve
    künye rozetindeki düzeltme bunu kullanır.

    SPOILER (Faz 1A, 2026-10-07): okur N. bölümdeyse N'den sonra öğrenilen bilgi
    HİÇ dönmez (`glossary.gorunur_sozluk`) — kayıt, kökeni bilinmeyen/geç koşul ve
    tanım, ek anlam, uyarı çiftleri. Etkin bölüm `konum`, yoksa okuma konumu.
    """
    slug = library.resolve_slug(slug)
    etkin = _okur_bolumu(slug, konum, spoiler)
    g = glossary.gorunur_sozluk(slug, etkin)
    veri = {
        "terms": g["terms"],
        "kosullar": g["kosullar"],
        "rows": g["rows"],
        # Yazım hatası olabilecek çiftler (`Orc`/`Ore`). Otomatik birleştirme YOK —
        # tek harf farkı gerçek bir anlam farkı olabilir; karar kullanıcınındır.
        "warnings": g["warnings"],
        # Kitabın sözlük sürümü: bölüm künyesindeki `sozluk_surumu` ile kıyaslanır.
        "surum": glossary.kitap_surumu(slug),
        # Alternatif yazımlar + ek anlamlar (yalnız eki olan kayıtlar).
        "ekler": g["ekler"],
        # Yasak karşılıklar ve kategori politikası (`sozluk_kapi`).
        "yasaklar": g["yasaklar"],
        "politikalar": glossary.politikalar(slug),
        # Tür listesi: hazır türler + bu kitaba özel türler (panel ve süzgeç buradan çizer).
        "turler": glossary.turler(slug),
        "spoiler_suzgeci": {"bolum": etkin, "gizlenen_kayit": g["gizlenen_kayit"]},
    }
    if bolum is not None:
        # "Bu bölümde geçenler" süzgeci. null = bölümün kaynağı yok (bilinmiyor).
        kaynak = cache.bolum_kaynagi(bolum)
        veri["bolumde"] = (
            None if kaynak is None
            else translate_mod.metinde_gecen_terimler(veri["terms"], kaynak)
        )
    return veri


def _surum_cakismasi(exc: glossary.SurumCakismasi) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "message": (
                "Bu terim başka bir cihazda değişti"
                if exc.guncel else "Bu terim başka bir cihazda silindi"
            ),
            "error_class": "SurumCakismasi",
            "guncel": exc.guncel,
        },
    )


@app.post("/api/book/{slug}/glossary")
def set_book_glossary(slug: str, term: GlossaryTerm, spoiler: bool = Query(False)) -> dict:
    # Karşılık + koşul TEK işlemde yazılır: iki ayrı yazım iki sürüm artışı ve
    # arada yarım bir kayıt demekti. KOŞUL yalnız ALANI GÖNDERİLDİĞİNDE yazılır —
    # okuyucunun çevrimdışı kuyruğu çoğu zaman {source, target} gönderiyor.
    slug = library.resolve_slug(slug)
    onceki = _kayit(slug, term.source)
    konum = _okuma_konumu(slug)
    try:
        yazilan = glossary.terimi_yaz(
            slug, term.source, term.target,
            kosul=glossary.KORU if term.kosul is None else term.kosul,
            taban_surum=term.taban_surum,
            tur=term.tur,
            anlamlar=None if term.anlamlar is None else [a.model_dump() for a in term.anlamlar],
            onceki_anlamlar=term.onceki_anlamlar, konum=konum, istek=term.istek, yerine=term.yerine,
        )
    except glossary.SurumCakismasi as exc:
        if exc.guncel:
            exc.guncel = glossary.gorunur_satir(exc.guncel, _okur_bolumu(slug, None, spoiler))
            if term.anlamlar is not None:
                # Okur iki listeyi yan yana görsün; "Benimkini yaz" da bunu taban alır.
                exc.guncel["anlamlar"] = _gorunur_ek(slug, exc.guncel, spoiler)
        raise _surum_cakismasi(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Karşılık değiştiyse eski bölümler de güncellensin (arka planda, ücretsiz).
    sonraki = _kayit(slug, term.source)
    if onceki and sonraki and onceki.get("target") != sonraki.get("target"):
        pipeline.yerinde_otomatik(slug, sonraki["source"])
    if term.ornek is not None:
        glossary.ornek_doldur(slug, term.source, term.ornek.kaynak_cumle, term.ornek.bolum)
    kayit = _kayit(slug, term.source)
    return {
        **_gorunur_terimler(slug, spoiler),
        "kayit": _gorunur_kayit(slug, term.source, spoiler),
        # Sonraki düzenlemenin tabanı: BU isteğin yazdığı sürüm. `kayit` yeniden okunur; araya giren öteki
        # cihazın sürümünü taşıyabilir, okur onu görmüş sayılmasın.
        "taban_surum": (yazilan or {}).get("surum"),
        **({"anlamlar": _gorunur_ek(slug, kayit, spoiler)} if kayit and term.anlamlar is not None else {}),
    }


@app.delete("/api/book/{slug}/glossary")
def delete_book_glossary(
    slug: str, source: str = Query(...), taban_surum: int | None = Query(None),
    istek: str | None = Query(None, description="Silmenin numarası: GERİ AL bununla bulur"),
    yerine: list[str] | None = Query(None, description="Yerine geçtiği istekler (`glossary._yerine_gec`)"),
    spoiler: bool = Query(False),
) -> dict:
    # `silinen` null: silinecek kayıt yoktu.
    slug = library.resolve_slug(slug)
    try:
        silinen = glossary.delete_term(slug, source, taban_surum=taban_surum, istek=istek, yerine=yerine)
    except glossary.SurumCakismasi as exc:
        exc.guncel = glossary.gorunur_satir(exc.guncel, _okur_bolumu(slug, None, spoiler))
        raise _surum_cakismasi(exc) from exc
    if silinen and istek:
        # Ekran GERİ AL beklerken bunu gösterir: GET ile aynı süzgeç. Numara göndermeyen eski istemci
        # kaydı kendisi geri yazar, ona TAM hâli gider.
        bolum = _okur_bolumu(slug, None, spoiler)
        silinen = {**glossary.gorunur_satir(silinen, bolum),
                   "anlamlar": glossary.gorunur_anlamlar(silinen["anlamlar"], bolum)}
    return {"terms": _gorunur_terimler(slug, spoiler)["terms"], "silinen": silinen}


@app.post("/api/book/{slug}/glossary/geri-al")
def undo_glossary_delete(slug: str, req: GlossaryGeriAl, spoiler: bool = Query(False)) -> dict:
    """Okurun silmesini geri al. Yanıt `POST glossary` ile aynı biçimdedir; `taban_surum` arkasından
    gelen düzenlemenin çakışma tabanıdır (null: istemcininki geçerli)."""
    canonical = library.resolve_slug(slug)
    try:
        kayit, taban = glossary.silmeyi_geri_al(canonical, req.source, req.istek, req.kayit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if kayit is None:
        raise HTTPException(status_code=404, detail="Silinen kayıt sunucuda bulunamadı.")
    return {
        **_gorunur_terimler(canonical, spoiler),
        "kayit": _gorunur_kayit(canonical, req.source, spoiler),
        "anlamlar": _gorunur_ek(canonical, kayit, spoiler),
        "taban_surum": taban,
    }


def _kayit_bulunamadi() -> HTTPException:
    return HTTPException(status_code=404, detail="Terim sözlükte yok.")


def _kayit(slug: str, source: str) -> dict | None:
    # Tek satır sorgusu: bütün sözlüğü taramak yoğun arka plan işi varken saniyeler sürüyordu.
    return glossary.kayit_bul(slug, source)


def _gorunur_kayit(slug: str, source: str, spoiler: bool) -> dict | None:
    """Yazma yanıtının kaydı, GET ile aynı süzgeçten: gizli koşul sızmasın, panel de
    koşulun gizli olduğunu (`gizli_alanlar`) bilmeye devam etsin."""
    kayit = _kayit(slug, source)
    return glossary.gorunur_satir(kayit, None if spoiler else _okuma_konumu(slug)) if kayit else None


def _gorunur_ek(slug: str, kayit: dict, spoiler: bool) -> list[dict]:
    return glossary.gorunur_anlamlar(glossary.ek_anlamlar(slug, kayit["kimlik"]),
                                     None if spoiler else _okuma_konumu(slug))


@app.post("/api/book/{slug}/glossary/kaynak")
def rename_glossary_source(slug: str, req: GlossaryKaynak) -> dict:
    """Kaydın kaynak adını değiştir (Chaos Beings -> Chaos Being); kayıt aynı kalır:
    köken cümlesi, ilk bölüm, karşılık, yazımlar ve geçmiş korunur."""
    slug = library.resolve_slug(slug)
    try:
        kayit = glossary.kaynagi_degistir(slug, req.source, req.yeni, taban_surum=req.taban_surum)
    except glossary.SurumCakismasi as exc:
        raise _surum_cakismasi(exc) from exc
    except glossary.YazimCakismasi as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if kayit is None:
        raise _kayit_bulunamadi()
    return {"kayit": _kayit(slug, kayit["source"]), "taban_surum": kayit["surum"]}


@app.post("/api/book/{slug}/glossary/yazim")
def add_glossary_spelling(slug: str, req: GlossaryYazim, spoiler: bool = Query(False)) -> dict:
    """Onaylı alternatif yazım ekle (aynı varlığın kaynak sitedeki öteki yazımı)."""
    slug = library.resolve_slug(slug)
    ayri = _kayit(slug, req.yazim)  # yazım ayrı bir kayıtsa ekleme onu siler
    try:
        yazimlar = glossary.yazim_ekle(slug, req.source, req.yazim, taban_surum=req.taban_surum)
    except glossary.SurumCakismasi as exc:
        raise _surum_cakismasi(exc) from exc
    except glossary.YazimCakismasi as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if yazimlar is None:
        raise _kayit_bulunamadi()
    kayit = _gorunur_kayit(slug, req.source, spoiler)
    silinen = ayri["source"] if ayri and kayit and ayri["kimlik"] != kayit["kimlik"] else None
    return {"yazimlar": yazimlar, "kayit": kayit, "silinen": silinen}


@app.delete("/api/book/{slug}/glossary/yazim")
def delete_glossary_spelling(
    slug: str, source: str = Query(...), yazim: str = Query(...),
    taban_surum: int | None = Query(None), spoiler: bool = Query(False),
) -> dict:
    slug = library.resolve_slug(slug)
    try:
        yazimlar = glossary.yazim_sil(slug, source, yazim, taban_surum=taban_surum)
    except glossary.SurumCakismasi as exc:
        raise _surum_cakismasi(exc) from exc
    if yazimlar is None:
        raise _kayit_bulunamadi()
    return {"yazimlar": yazimlar, "kayit": _gorunur_kayit(slug, source, spoiler)}


@app.put("/api/book/{slug}/glossary/anlamlar")
def set_glossary_senses(slug: str, req: GlossaryAnlamlar, spoiler: bool = Query(False)) -> dict:
    """Kaydın EK anlamlarını (2., 3. …) tümüyle değiştir; her birinin koşulu zorunlu.
    Panel artık `POST glossary` ile koşulla birlikte yazıyor; bu uç eski açık sekmeler için durur."""
    # Köken: koşul/tanımla AYNI kural — elle yazılan ek anlam yazanın okuma konumunu alır
    # (`_okuma_konumu`). Eksikti: `ilk_bolum` None kalınca spoiler süzgeci anlamı gizliyor,
    # kullanıcı "Sunucuya kaydedildi" görüp eklediği anlamı listede bulamıyordu.
    slug = library.resolve_slug(slug)
    konum = _okuma_konumu(slug)
    try:
        anlamlar = glossary.anlamlari_yaz(slug, req.source, [a.model_dump() for a in req.anlamlar],
                                          taban_surum=req.taban_surum, onceki=req.onceki, konum=konum)
    except glossary.SurumCakismasi as exc:
        raise _surum_cakismasi(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if anlamlar is None:
        raise _kayit_bulunamadi()
    return {"anlamlar": glossary.gorunur_anlamlar(anlamlar, None if spoiler else konum),
            "kayit": _gorunur_kayit(slug, req.source, spoiler)}


@app.get("/api/book/{slug}/glossary/uyari")
def glossary_uyari(slug: str, response: Response) -> dict:
    """Okuyucu uyarısı: elle karar bekleyen sözlük kayıtları (sayı + ilk birkaçı). Önbelleğe ALINMAZ:
    bayat bir "0" incelenmesi gereken kaydı gizlerdi."""
    response.headers["Cache-Control"] = "no-store"
    canonical = library.resolve_slug(slug)
    konum = _okuma_konumu(slug)
    liste = glossary.uyari_listesi(canonical, konum)
    # Anlam nöbeti kartları da elle karar ister; okur kartın bölümüne gelene kadar sayılmaz.
    adlar = {r.get("kimlik"): r for r in glossary.get_glossary_rows(canonical)}
    var = {x["source"] for x in liste}
    for k in anlam_nobeti.gorunur_kartlar(canonical, konum):
        r = adlar.get(k["kimlik"])
        if r and r["source"] not in var:
            var.add(r["source"])
            liste.append({"source": r["source"], "target": r.get("target"), "prompt_disi": False, "oneri": None,
                          "neden": "Kitapta yeni bir anlamda geçiyor olabilir."})
    return {"sayi": len(liste), "terimler": liste[:5]}


@app.get("/api/book/{slug}/glossary/review")
def glossary_review(
    slug: str, spoiler: bool = Query(False, description="true: okur konumu süzgeci uygulanmaz"),
) -> dict:
    """İnceleme listesi (nedenleriyle) + reddedilen adaylar.

    Beklemez: ağır parçalar eskiyse saklı sonuçla döner, `guncelleniyor` True olur ve
    tazesi arka planda hesaplanır; arayüz listeyi kısa aralıkla yeniden ister."""
    canonical = library.resolve_slug(slug)
    liste, guncelleniyor = glossary.inceleme_durumu(canonical)
    # Sözlük ucuyla AYNI spoiler süzgeci (canlı vaka 2026-12-07): önden çevrilen bölümün terimi
    # burada görünüyor, Düzenle paneli (süzülmüş sözlük) onu bulamayıp "kayıt yok" diyordu.
    etkin = _okur_bolumu(slug, None, spoiler)
    liste = [x for x in liste if not glossary.gelecekte_mi(x, etkin)]
    # Nöbet ya da çelişki kartı okurun gelmediği bölümden söz ediyorsa düşer; başka nedeni kalmayan kayıt listeden çıkar.
    if etkin is not None:
        for x in liste:
            x["nedenler"] = [n for n in x["nedenler"]
                             if n["tur"] not in _BOLUMLU_TURLER or (n.get("bolum") or 0) <= etkin]
        liste = [x for x in liste if x["nedenler"]]
    return {"liste": liste, "red": glossary.red_listesi(canonical), "guncelleniyor": guncelleniyor}


_BOLUMLU_TURLER = ("yeni_anlam", "iki_anlam", "ad_celiskisi")


class AnlamKarariIstegi(BaseModel):
    id: int
    karar: str
    satirlar: list[dict] | None = None


@app.post("/api/book/{slug}/glossary/anlam-karari")
def glossary_anlam_karari(slug: str, req: AnlamKarariIstegi) -> dict:
    """YENİ ANLAM / İKİ ANLAM kartının kararı: "ekle" satırları sözlüğe yazar, "gerek_yok" saklanır."""
    canonical = library.resolve_slug(slug)
    try:
        kayit = anlam_nobeti.karar_ver(canonical, req.id, req.karar, req.satirlar)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Kart bulunamadı.") from exc
    except glossary.SurumCakismasi as exc:
        raise _surum_cakismasi(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "kayit": kayit}


@app.post("/api/book/{slug}/glossary/review")
def glossary_review_decision(slug: str, req: GlossaryKarar) -> dict:
    """Onayla: kayıt doğru (prompt değişmez). Reddet: kayıt silinir ve aday bir daha
    otomatik eklenmez. Reddin yanıtı `silinen`i taşır (geri alma için)."""
    # Takma adla açılan kitap (`solo-leveling` -> kanonik) kaydı kanonik adla bulur;
    # okuma ucu kanoniği kullanırken karar ucu kullanmıyordu: liste görünür, karar 404.
    slug = library.resolve_slug(slug)
    if req.karar == "onayla":
        if not glossary.onayla(slug, req.source, celiski=req.celiski):
            raise _kayit_bulunamadi()
        return {"ok": True}
    if req.karar == "reddet":
        try:
            silinen = glossary.reddet(slug, req.source, taban_surum=req.taban_surum)
        except glossary.SurumCakismasi as exc:
            raise _surum_cakismasi(exc) from exc
        if silinen is None:
            raise _kayit_bulunamadi()
        return {"ok": True, "silinen": silinen}
    raise HTTPException(status_code=400, detail="karar: onayla | reddet")


@app.post("/api/book/{slug}/defter/takma-ad")
def defter_takma_ad(slug: str, req: TakmaAdKarari) -> dict:
    """Karakter defterinin takma ad önerisine karar: `ayni` bağı onaylar ve bağları asıl kişiye
    taşır; `ayri` reddeder (bir daha önerilmez). İnceleme listesi grafik imzasıyla tazelenir."""
    canonical = library.resolve_slug(slug)
    kimlikler = {r["kimlik"] for r in glossary.get_glossary_rows(canonical)}
    if req.asil_kimlik not in kimlikler or req.takma_kimlik not in kimlikler:
        raise _kayit_bulunamadi()
    try:
        karakter_defteri.takma_ad_karari(canonical, req.asil_kimlik, req.takma_kimlik, req.karar)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True}


@app.get("/api/book/{slug}/profil")
def kitap_profili_ekrani(slug: str) -> dict:
    """Kitap profili kartı: önerilen/onaylanan alanlar, kanıtları ve son çıkarım işi (plan Faz 3)."""
    return profil_cikarim.ekran(library.resolve_slug(slug))


@app.post("/api/book/{slug}/profil/karar")
def kitap_profili_karari(slug: str, req: ProfilKarar) -> dict:
    """Aday alanı onayla / reddet ya da elle düzelt."""
    canonical = library.resolve_slug(slug)
    try:
        bulundu = profil_cikarim.karar_ver(canonical, req.alan, req.karar, req.deger)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not bulundu:
        raise _kayit_bulunamadi()
    return profil_cikarim.ekran(canonical)


@app.post("/api/book/{slug}/profil/oner")
def kitap_profili_oner(slug: str, req: ProfilOner) -> dict:
    """İlk bölümlerden profil önerisini (isteğe bağlı sözlük ön taramasıyla) arka planda başlat."""
    canonical = library.resolve_slug(slug)
    return {"basladi": profil_cikarim.arka_planda(canonical, req.on_tarama), **profil_cikarim.ekran(canonical)}


@app.put("/api/book/{slug}/glossary/yasak")
def set_glossary_forbidden(slug: str, req: GlossaryYasak) -> dict:
    """Kaydın YASAK karşılıklarını tümüyle değiştir (TBX "forbidden"): prompt'a
    `[YASAK: ...]` olarak çıkar ve kapı bu karşılığı başka bir adaya da vermez."""
    slug = library.resolve_slug(slug)
    try:
        liste = glossary.yasaklari_yaz(slug, req.source, req.yasaklar, taban_surum=req.taban_surum)
    except glossary.SurumCakismasi as exc:
        raise _surum_cakismasi(exc) from exc
    if liste is None:
        raise _kayit_bulunamadi()
    return {"yasaklar": liste, "kayit": _kayit(slug, req.source)}


@app.put("/api/book/{slug}/glossary/tanim")
def set_glossary_definition(slug: str, req: GlossaryTanim) -> dict:
    """Kaydın tanımını ve türünü yaz (prompt'a girmez, sürüm artmaz)."""
    slug = library.resolve_slug(slug)
    if not glossary.tanim_yaz(slug, req.source, req.tanim, req.tur):
        raise _kayit_bulunamadi()
    if req.tanim:
        glossary.alan_kokeni_yaz(slug, req.source, "tanim", _okuma_konumu(slug))
    return {"kayit": _kayit(slug, req.source)}


@app.get("/api/book/{slug}/glossary/politika")
def get_glossary_policy(slug: str) -> dict:
    canonical = library.resolve_slug(slug)
    return {"politikalar": glossary.politikalar(canonical),
            "turler": [t["kod"] for t in glossary.turler(canonical)]}


class GlossaryTurEkle(BaseModel):
    ad: str


@app.post("/api/book/{slug}/glossary/turler")
def add_glossary_type(slug: str, req: GlossaryTurEkle) -> dict:
    """Kitaba özel terim türü ekle (yalnız bu kitabın sözlüğünde geçerli)."""
    canonical = library.resolve_slug(slug)
    try:
        kod = glossary.tur_ekle(canonical, req.ad)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"kod": kod, "turler": glossary.turler(canonical)}


class GlossaryTurAd(BaseModel):
    kod: str
    ad: str


@app.put("/api/book/{slug}/glossary/turler")
def rename_glossary_type(slug: str, req: GlossaryTurAd) -> dict:
    """Türün görünen adını değiştir (hazır türler dahil; yalnız bu kitapta)."""
    canonical = library.resolve_slug(slug)
    try:
        bulundu = glossary.tur_adlandir(canonical, req.kod, req.ad)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not bulundu:
        raise HTTPException(status_code=404, detail="Tür bulunamadı.")
    return {"turler": glossary.turler(canonical)}


@app.delete("/api/book/{slug}/glossary/turler")
def delete_glossary_type(slug: str, kod: str = Query(...)) -> dict:
    """Türü bu kitapta sil (hazır türler dahil): o türdeki kayıtların türü boşalır,
    kayıtlar silinmez."""
    canonical = library.resolve_slug(slug)
    bosalan = glossary.tur_sil(canonical, kod)
    if bosalan is None:
        raise HTTPException(status_code=404, detail="Tür bulunamadı.")
    return {"bosalan": bosalan, "turler": glossary.turler(canonical)}


@app.put("/api/book/{slug}/glossary/politika")
def set_glossary_policy(slug: str, req: GlossaryPolitika) -> dict:
    """Kategori politikası: tür düzeyinde "ingilizce"/"turkce" kuralı. Kapı ve
    inceleme listesi uymayan kayıtları gösterir; mevcut kayıtlara DOKUNMAZ."""
    try:
        return {"politikalar": glossary.politikalari_yaz(library.resolve_slug(slug), req.politikalar)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/book/{slug}/glossary/verify")
def start_glossary_verification(slug: str, req: GlossaryDogrula) -> dict:
    """Sözlüğü arka planda MODEL doğrulamasından geçir (yalnız ücretsiz zincir).

    Sonuç kayıtları değiştirmez; sorunlu bulunanlar inceleme listesine düşer.
    Bekleme yok: kullanıcı açıkça istedi, biriktirmeye gerek yok."""
    if req.kapsam not in ("yeni", "hepsi", "bekleyen", "eksik"):
        raise HTTPException(status_code=400, detail="kapsam: yeni | hepsi | bekleyen | eksik")
    canonical = library.resolve_slug(slug)
    basladi = sozluk_dogrulama.arka_planda_dogrula(canonical, req.kapsam, bekle=0)
    return {"basladi": basladi, **sozluk_dogrulama.durum(canonical)}


@app.get("/api/book/{slug}/glossary/verify")
def glossary_verification_status(slug: str) -> dict:
    return sozluk_dogrulama.durum(library.resolve_slug(slug))


class IncelemeModu(BaseModel):
    acik: bool


@app.post("/api/book/{slug}/glossary/inceleme")
def glossary_inceleme_modu(slug: str, req: IncelemeModu) -> dict:
    """İnceleme listesi açık/kapalı yoklaması: açıkken otomatik doğrulama başlamaz, bekler."""
    canonical = library.resolve_slug(slug)
    sozluk_dogrulama.inceleme_bildir(canonical, req.acik)
    return sozluk_dogrulama.durum(canonical)


class OtomatikDogrulama(BaseModel):
    acik: bool


@app.post("/api/settings/sozluk-dogrulama")
def set_otomatik_dogrulama(req: OtomatikDogrulama) -> dict:
    """Çeviri akışının kendiliğinden başlattığı sözlük doğrulamasını aç/kapa (yeniden başlatma
    gerekmez). Kapalıyken yeni otomatik terimler doğrulanmadan bekler; elle doğrulama çalışır."""
    sozluk_dogrulama.otomatigi_ayarla(req.acik)
    return {"otomatik": sozluk_dogrulama.otomatik_acik()}


@app.delete("/api/book/{slug}/glossary/verify")
def stop_glossary_verification(slug: str) -> dict:
    """Süren doğrulamayı durdur (o ana kadar alınan sonuçlar kalır)."""
    canonical = library.resolve_slug(slug)
    return {"durduruluyor": sozluk_dogrulama.durdur(canonical), **sozluk_dogrulama.durum(canonical)}


@app.get("/api/book/{slug}/graph")
def book_entity_graph(
    slug: str,
    bolum: int | None = Query(None, description="Okuma konumu: bundan SONRA kurulan bağ dönmez"),
    spoiler: bool = Query(False, description="true: konum süzgeci uygulanmaz"),
) -> dict:
    """Varlık grafiği (graphify uyumlu düğüm/kenar). SPOILER varsayılan GİZLİ:
    `bolum` verilmezse kitabın KAYITLI okuma konumu kullanılır; konum da yoksa
    yalnız `spoiler=true` ile tüm grafik döner (kullanıcı kararı 2026-10-06)."""
    canonical = library.resolve_slug(slug)
    if not spoiler and bolum is None:
        bolum = (library.get_book(canonical) or {}).get("chapter_no") or 0
    return varlik_grafigi.graph_json(canonical, None if spoiler else bolum)


def _okur_bolumu(canonical: str, bolum: int | None, spoiler: bool) -> int | None:
    """Spoiler süzgecinin bölümü: verilmezse kitabın kayıtlı okuma konumu; spoiler=true süzmez."""
    if spoiler:
        return None
    return bolum if bolum is not None else (library.get_book(canonical) or {}).get("chapter_no") or 0


@app.get("/api/book/{slug}/kisiler")
def book_people(slug: str, bolum: int | None = Query(None), spoiler: bool = Query(False)) -> dict:
    """Kişiler sekmesi (kişi fişi, 2026-12-11): kişiler onaylı adlarıyla. Okunan bölümden
    sonra geçen kişi ve adlar gizli (kullanıcı kararı)."""
    canonical = library.resolve_slug(slug)
    b = _okur_bolumu(canonical, bolum, spoiler)
    return {"bolum": b, "kisiler": varlik_grafigi.kisiler(canonical, b),
            "ad_turleri": varlik_grafigi.ad_turleri(canonical)}


@app.get("/api/book/{slug}/kisi")
def book_person(slug: str, kimlik: str = Query(...), bolum: int | None = Query(None),
                spoiler: bool = Query(False)) -> dict:
    canonical = library.resolve_slug(slug)
    b = _okur_bolumu(canonical, bolum, spoiler)
    fis = varlik_grafigi.kisi_fisi(canonical, kimlik, b)
    if fis is None:
        raise _kayit_bulunamadi()
    return {"bolum": b, **fis}


class AdBagi(BaseModel):
    kisi: str
    ad: str | None = None
    ad_kaynak: str | None = None  # sözlüğe az önce eklenen ad: kimliği istemci bilmeyebilir
    tur: str
    bolum: int | None = None
    kanit: str | None = None
    baslangic: int | None = None
    bitis: int | None = None
    donem: str | None = None


def _ad_kimligi(canonical: str, kimlik: str | None, kaynak: str | None) -> str:
    satirlar = [r for r in glossary.get_glossary_rows(canonical) if r["kimlik"]]
    if kimlik:
        bulunan = next((r["kimlik"] for r in satirlar if r["kimlik"] == kimlik), None)
    else:  # sözlük kaynağı kaydederken sadeleştirir ("Sunny's" -> "Sunny"): katlanmış eşleşme
        aranan = glossary.fold_term(glossary.normalize_source(kaynak or ""))
        bulunan = next((r["kimlik"] for r in satirlar if aranan and glossary.fold_term(r["source"]) == aranan), None)
    if bulunan is None:
        raise _kayit_bulunamadi()
    return bulunan


@app.post("/api/book/{slug}/kisi/ad")
def book_person_link_name(slug: str, req: AdBagi) -> dict:
    """Bir adı kişiye bağla ya da bağı düzenle (tür, bölüm aralığı, dönem adı). Ad sözlükte
    kendi kaydı olarak kalır; çeviri değişmez. Döner: kişinin güncel fişi."""
    canonical = library.resolve_slug(slug)
    kisi = _ad_kimligi(canonical, req.kisi, None)
    ad = _ad_kimligi(canonical, req.ad, req.ad_kaynak)
    bolum = req.bolum if req.bolum is not None else _okur_bolumu(canonical, None, False)
    try:
        varlik_grafigi.ad_bagla(canonical, kisi, ad, req.tur, bolum, (req.kanit or "").strip() or None,
                                req.baslangic, req.bitis, req.donem)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return book_person(slug, kisi, None, False)


@app.delete("/api/book/{slug}/kisi/ad")
def book_person_unlink_name(slug: str, kisi: str = Query(...), ad: str = Query(...),
                             oneriye: bool = False) -> dict:
    """Ad bağını kaldır (reddeder; model önerisi geri gelmez). Geri almak için yeniden bağla.
    `oneriye=true`: kabul edilen önerinin geri alınması, bağ yeniden öneri olur."""
    canonical = library.resolve_slug(slug)
    n = varlik_grafigi.ad_bagini_kaldir(canonical, _ad_kimligi(canonical, kisi, None),
                                        _ad_kimligi(canonical, ad, None), oneriye)
    return {"kaldirilan": n, **book_person(slug, kisi, None, False)}


@app.delete("/api/book/{slug}/glossary/red")
def glossary_unreject(slug: str, source: str = Query(...)) -> dict:
    """Reddi kaldır: aday yeniden otomatik eklenebilir."""
    return {"ok": glossary.reddi_kaldir(library.resolve_slug(slug), source)}


@app.get("/api/book/{slug}/glossary/kayitlar")
def book_glossary_records(slug: str, source: list[str] = Query(...)) -> dict:
    """Bölüm künyesindeki terimlerin sözlükteki bugünkü hâli; sözlükte olmayan null."""
    satirlar = {glossary.fold_term(r["source"]): {a: r[a] for a in ("source", "target", "surum")}
                for r in glossary.get_glossary_rows(library.resolve_slug(slug))}
    return {"kayitlar": {ad: satirlar.get(glossary.fold_term(ad)) for ad in source}}


@app.get("/api/book/{slug}/glossary/history")
def book_glossary_history(slug: str, source: str = Query(...)) -> dict:
    """Bir terimin değişiklik geçmişi (yeniden eskiye): kim, ne zaman, neyi neye."""
    return {"gecmis": glossary.gecmis(library.resolve_slug(slug), source)}


@app.post("/api/book/{slug}/glossary/suggest")
def suggest_book_glossary(slug: str, req: GlossarySuggestRequest) -> dict:
    """Okurken seçilen özel ad için karşılık öner (kaydetmez, yalnız önerir).

    Otomatik algılamayla AYNI kural: karakter adı İngilizce kalır, başka her özel ad
    Türkçe karşılığıyla girer. Kaydı kullanıcı onaylar — öneri yanlışsa sözlüğe
    yanlış bir KURAL yazılmış olurdu (model sözlüğü birebir uygular).
    """
    try:
        with api_durum.islem("sozluk_onerisi"):
            return suggest_term(req.source, req.context or "", API_KEY)
    except TranslateError as exc:
        raise _pipeline_http_error(exc) from exc


@app.post("/api/book/{slug}/glossary/anlam-onerisi")
def glossary_anlam_onerisi(slug: str, req: AnlamOnerisiIstegi) -> dict:
    """Sözcüğün kitapta Türkçesi farklı anlamlarını öner (kaydetmez). Örnekler okuma konumunu
    aşmaz. Kayıtlı sözcükte kaydın koşulu ve ek anlamlarının zaten karşıladığı satır atılır."""
    canonical = library.resolve_slug(slug)
    kayit = _kayit(canonical, req.source)
    hedef = (req.target or "").strip() or (kayit or {}).get("target")
    if not hedef:
        raise HTTPException(status_code=400, detail="Karşılık bilinmiyor: önce karşılığı yaz.")
    kaynak = kayit["source"] if kayit else req.source.strip()
    try:
        if (req.kosul or "").strip():
            return anlam_onerisi.kosulu_bol(kaynak, hedef, req.kosul.strip())
        sonuc = anlam_onerisi.oner(canonical, kaynak, hedef, okunan=req.paragraf or "",
                                   son_bolum=_okuma_konumu(canonical))  # 0 = okunmamış kitap: örnek yok
    except TranslateError as exc:
        raise _pipeline_http_error(exc) from exc
    if kayit:
        k = {"target": kayit.get("target") or "", "kosul": kayit.get("kosul") or "",
             "ek": [(a["target"], a["kosul"]) for a in glossary.ek_anlamlar(canonical, kayit['kimlik'])]}
        sonuc["satirlar"] = sonuc["satirlar"][:1] + [
            s for s in sonuc["satirlar"][1:]
            if not anlam_onerisi.kapsanmis_mi(s["karsilik"], k, kaynak, (s.get("ornek") or {}).get("bicim"))]
        sonuc["tek_anlam"] = len(sonuc["satirlar"]) == 1 and not sonuc["gundelik"]
    return sonuc


@app.get("/api/book/{slug}/glossary/export")
def export_book_glossary(slug: str) -> Response:
    """Sözlüğü JSON olarak indir (yedek + masaüstünde toplu düzenleme).

    Sözlük tek bir PC'deki tek bir SQLite dosyasında yaşıyor; yedeği yoktu ve
    telefon arayüzünde 267 satırı elden geçirmek pratik değil.
    """
    canonical = library.resolve_slug(slug)
    # TAM kayıt: koşullar ve köken olmadan boş bir veritabanına geri yüklenen
    # "yedek" sözlüğü geri getirmiyordu (bkz. glossary.disa_aktar).
    govde = json.dumps(glossary.disa_aktar(canonical), ensure_ascii=False, indent=2)
    return Response(
        content=govde,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="sozluk-{canonical}.json"'
        },
    )


@app.post("/api/book/{slug}/glossary/import")
def import_book_glossary(slug: str, req: GlossaryImportRequest) -> dict:
    """Dosyadan gelen terimleri birleştir.

    Varsayılan strateji "mevcut": kullanıcının hâlihazırdaki kaydı EZİLMEZ, yalnız
    eksikler eklenir (`merge_terms`, INSERT OR IGNORE). "dosya" stratejisi bilerek
    üzerine yazar — masaüstünde toplu düzeltme yapıp geri yüklemenin yolu budur.
    """
    canonical = library.resolve_slug(slug)
    if req.strateji not in glossary.IMPORT_STRATEJILERI:
        raise HTTPException(status_code=400, detail="Bilinmeyen strateji.")
    if req.kayitlar is not None:
        sonuc = glossary.ice_aktar(canonical, req.kayitlar, req.strateji)
        return {**sonuc, "terms": _gorunur_terimler(canonical, False)["terms"]}
    if req.terms is None:
        raise HTTPException(status_code=400, detail="Dosyada ne 'kayitlar' ne 'terms' var.")
    gelen = {k: v for k, v in req.terms.items() if (k or "").strip()}
    if req.strateji == "dosya":
        for kaynak, hedef in gelen.items():
            glossary.set_term(canonical, kaynak, hedef, "import")
        eklenen = len(gelen)
    else:
        eklenen = len(glossary.merge_terms(canonical, gelen, "import"))
    return {
        "eklenen": eklenen,
        "gelen": len(gelen),
        "terms": _gorunur_terimler(canonical, False)["terms"],
    }


@app.get("/api/book/{slug}/glossary/impact")
def book_glossary_impact(slug: str, source: str = Query(...)) -> dict:
    """Bu terim ÇEVRİLMİŞ kaç bölümde geçiyor (kaynak metne göre)?

    Sözlük ipucu "eski bölüm için Yeniden çevir" diyordu ama hangileri olduğunu
    söylemiyordu. `kapsama` alanı kaynak metni olan bölüm oranını taşır —
    kapsama düşükken "0 bölüm" yanıltıcı okunmasın.
    """
    return pipeline.terim_etkisi(library.resolve_slug(slug), source)


class YerindeRequest(BaseModel):
    source: str
    urls: list[str] | None = None
    uygula: bool = False


@app.post("/api/book/{slug}/glossary/yerinde")
def book_glossary_in_place(slug: str, req: YerindeRequest) -> dict:
    """Eski karşılığı taşıyan bölümleri YENİDEN ÇEVİRMEDEN güncelle (Ö1).

    `uygula` false: önizleme (kaç geçiş değişir, kaçı belirsiz kalır, örnek cümle).
    `uygula` true: yazar; eski metin arşive düşer, her bölüm `arsiv_id` ile geri
    alınabilir. Ücretsiz: model çağrılmaz, Türkçe ek kuralla yeniden kurulur."""
    if not req.source.strip():
        raise HTTPException(status_code=400, detail="Terim boş.")
    if req.urls is not None and len(req.urls) > 2000:
        raise HTTPException(status_code=400, detail="En çok 2000 bölüm seçilebilir.")
    return pipeline.yerinde_guncelle(
        library.resolve_slug(slug), req.source.strip(), req.urls, req.uygula)


@app.post("/api/book/{slug}/retranslate")
def start_retranslate(slug: str, req: RetranslateRequest) -> dict:
    """Seçili bölümleri arka planda yeniden çevir (sözlük düzeltmesi eski bölümlere).

    Yalnız bu kitabın ÇEVRİLMİŞ bölümleri kabul edilir: adı "yeniden çevir" olan
    bir uç, hiç çevrilmemiş bir bölümü ya da başka kitabın bölümünü sessizce
    çevirmemeli (ücretli model seçiliyken para). İlerleme `/api/bulk/{job_id}`ten
    okunur; her bölümün sonucu işin `params.sonuclar` alanındadır.
    """
    canonical = library.resolve_slug(slug)
    urls = list(dict.fromkeys(u for u in req.urls if u))
    if not urls or len(urls) > 500:
        raise HTTPException(status_code=400, detail="1-500 arası bölüm seçilmeli.")
    cevrili = {c["url"] for c in cache.list_chapters(canonical) if c["translated"]}
    yabanci = [u for u in urls if u not in cevrili]
    if yabanci:
        raise HTTPException(
            status_code=400,
            detail=f"Bu kitabın çevrilmiş bölümü olmayan {len(yabanci)} adres var.",
        )
    return {"job_id": jobs.start_retranslate(canonical, urls, API_KEY)}


class ArsivGeriRequest(BaseModel):
    url: str
    id: int


@app.get("/api/chapter/arsiv")
def chapter_archive(url: str = Query(...)) -> dict:
    """Bölümün arşivlenmiş (eski) çevirileri: model, sözlük sürümü, zaman, uyum."""
    return {"arsiv": cache.arsiv_listesi(url)}


@app.post("/api/chapter/arsiv/geri")
def chapter_archive_restore(req: ArsivGeriRequest) -> dict:
    """Arşivdeki çeviriye dön. Şu anki çeviri de arşive düşer (geri alma geri alınabilir).

    Yanıt `ceviri_zamani` taşır: okuyucu telefondaki kopyayı tazelemesi gerektiğini
    buradan bilir."""
    if not cache.arsivden_geri_yukle(req.url, req.id):
        raise HTTPException(status_code=404, detail="Arşiv kaydı bulunamadı.")
    bolum = cache.get_chapter(req.url) or {}
    return {"ok": True, "ceviri_zamani": bolum.get("ceviri_zamani")}


class ParagrafOneriRequest(BaseModel):
    url: str
    sira: int
    # "yeniden": paragraf baştan çevrilir (Ö2). "onar": kalite katmanının hedefli
    # onarımı (Ö4, künyede şüpheli işaretli paragraflar için).
    mod: str = "yeniden"


class ParagrafKaydetRequest(BaseModel):
    url: str
    sira: int
    mevcut: str
    metin: str


def _hizali_bolum(url: str) -> tuple[dict, list[str], list[str]]:
    bolum = cache.get_chapter(url)
    if bolum is None:
        raise HTTPException(status_code=404, detail="Bölüm önbellekte yok.")
    tr = (bolum.get("translation") or "").split("\n\n")
    en = (bolum.get("source") or "").split("\n\n") if bolum.get("source") else []
    if len(en) != len(tr):
        raise HTTPException(status_code=409,
                            detail="Bölüm paragraf paragraf hizalı değil; tek paragraf çevrilemez.")
    return bolum, en, tr


@app.post("/api/chapter/paragraf/oneri")
def paragraf_onerisi(req: ParagrafOneriRequest) -> dict:
    """Tek paragraf için öneri üret; KAYDETMEZ (okur kabul ederse `/kaydet`).

    Sync def: model çağrısı thread havuzunda koşar. Bölüm künyesi değişmez; öneri
    sözlüğe yeni terim yazmaz (yalnız bu paragrafın metni)."""
    if req.mod not in ("yeniden", "onar"):
        raise HTTPException(status_code=400, detail="mod 'yeniden' ya da 'onar' olmalı.")
    bolum, en, tr = _hizali_bolum(req.url)
    if not (0 <= req.sira < len(tr)):
        raise HTTPException(status_code=400, detail="Paragraf sırası geçersiz.")
    slug = library.resolve_slug(bolum["book_slug"])
    sozluk = glossary.ceviri_sozlugu(slug)
    kosullar = glossary.ceviri_kosullari(slug)
    for s in translate_mod.turkcelesmis_kosullular(sozluk, kosullar, en[req.sira], tr[req.sira]):
        del sozluk[s]
    # Kapıda TUTULAN kayıt prompt'a girmez; okur "sözlükte var, yine başka çevirdi" demesin
    # diye paragrafta geçenler söylenir (canlı vaka 1978: Pièce de Résistance → "Başyapıt").
    tum = glossary.get_glossary(slug)
    tutulan = {k: tum[k] for k in glossary.tutulan_kaynaklar(slug) if k in tum}
    bekleyen = [{"source": s, "target": tutulan[s]}
                for s in translate_mod.metinde_gecen_terimler(tutulan, en[req.sira])]
    try:
        with api_durum.islem("paragraf_" + req.mod, req.url):
            if req.mod == "onar":
                sonuc = translate_mod.paragraf_onar(en, tr, req.sira, sozluk, kosullar, API_KEY,
                                                    book_slug=slug)
                aday, model, kalan = sonuc["aday"], sonuc["model"], sonuc["kalan"]
            else:
                # Önceki iki Türkçe paragraf bağlam olur (bölüm ortasında sahne kopmasın).
                sonuc = translate_mod.translate_chapter(
                    en[req.sira], API_KEY, glossary=sozluk, kosullar=kosullar,
                    models=translate_mod.paragraf_onarim_zinciri(translate_mod.secili_zincir()),
                    prev_context="\n\n".join(tr[max(0, req.sira - 2):req.sira]),
                    bolum_no=bolum.get("chapter_no"), book_slug=slug, bolum_url=req.url,
                    hafif=True)
                aday = (sonuc.get("translation") or "").strip()
                model = sonuc.get("model")
                kalan = (sonuc.get("ceviri_kalitesi") or {}).get("supheli") or []
                if "\n\n" in aday:
                    # Model paragrafı böldü: kabul edilirse hizalama kayardı.
                    aday = " ".join(p.strip() for p in aday.split("\n\n") if p.strip())
    except (TranslateError, api_durum.Iptal) as exc:
        raise _pipeline_http_error(exc)
    return {"sira": req.sira, "mevcut": tr[req.sira], "aday": aday or None,
            "model": model, "kalan": kalan, "mod": req.mod, "slug": slug, "bekleyen": bekleyen}


@app.post("/api/chapter/paragraf/kaydet")
def paragraf_kaydet(req: ParagrafKaydetRequest) -> dict:
    """Kabul edilen öneriyi yaz. Eski çeviri arşive düşer; paragraf okurun gördüğünden
    farklıysa 409 (arada değişmiş). Yanıttaki `ceviri_zamani` telefon kopyasını tazeletir."""
    try:
        zaman = cache.paragraf_degistir(req.url, req.sira, req.mevcut, req.metin)
    except KeyError:
        raise HTTPException(status_code=404, detail="Bölüm önbellekte yok.")
    except cache.ParagrafCakismasi:
        raise HTTPException(status_code=409, detail="Paragraf bu arada değişmiş; bölümü yenileyin.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "ceviri_zamani": zaman}


class YanlisAlarmRequest(BaseModel):
    url: str
    paragraf: int
    aciklama: str


@app.post("/api/chapter/kalite/yanlis-alarm")
def kalite_yanlis_alarm(req: YanlisAlarmRequest) -> dict:
    """Okur bir kalite şüphesini hata değil saydı: künyeden düşer, kitabın geri bildirimine
    yazılır; aynı alıntı çifti sonraki denetimlerde bulgu sayılmaz (2026-12-14)."""
    bolum = cache.get_chapter(req.url)
    if bolum is None:
        raise HTTPException(status_code=404, detail="Bölüm önbellekte yok.")
    zaman, dusen, bulgu = cache.supheyi_kaldir(req.url, req.paragraf, req.aciklama)
    if dusen is None:
        raise HTTPException(status_code=409, detail="Bu şüphe artık künyede yok; bölümü yenileyin.")
    kaynak = dusen.get("kaynak") or (bulgu or {}).get("kaynak") or ""
    ceviri = dusen.get("ceviri") or (bulgu or {}).get("ceviri") or ""
    aciklama = (bulgu or {}).get("aciklama") or dusen.get("aciklama") or ""
    kalip_kurali.geri_bildirim_ekle(library.resolve_slug(bolum["book_slug"]), "yanlis_alarm",
                                    kaynak, ceviri, aciklama)
    return {"ok": True, "ceviri_zamani": zaman, "alintili": bool(kaynak and ceviri)}


class YanlisOneriRequest(BaseModel):
    url: str
    sira: int
    aday: str
    neden: str = ""


@app.post("/api/chapter/paragraf/yanlis")
def paragraf_oneri_yanlis(req: YanlisOneriRequest) -> dict:
    """Okur paragraf önerisini yanlış buldu: aynı paragrafa yeni öneride modele gösterilir,
    yazdığı neden kitabın denetim ve onarımlarına ders olarak girer (2026-12-14)."""
    bolum, en, _ = _hizali_bolum(req.url)
    if not (0 <= req.sira < len(en)) or not req.aday.strip():
        raise HTTPException(status_code=400, detail="Paragraf sırası ya da öneri geçersiz.")
    kalip_kurali.geri_bildirim_ekle(library.resolve_slug(bolum["book_slug"]), "yanlis_oneri",
                                    en[req.sira], req.aday.strip(), req.neden[:300])
    return {"ok": True}


class KuralOneriRequest(BaseModel):
    url: str
    sira: int
    eski: str
    yeni: str


# Kitapta bundan çok eski paragrafa uyan kural kendiliğinden kaydedilmez: bu kadar geniş bir kural
# büyük olasılıkla yanlış genelleme, yeni bölümlerin kalite turunda da sık sık onarım zorlardı.
OTOMATIK_KURAL_SINIRI = 30


@app.post("/api/kalip/otomatik")
def kalip_otomatik(req: KuralOneriRequest) -> dict:
    """Kabul edilen düzeltmeden kural çıkar, kitapta sına, kaydet; kural yalnız yeni çevirilerde geçer.

    2026-12-14, kullanıcı kararı: okurun onayladığı düzeltme kalıcı ilerleme olmalı; "Kural yap"
    düğmesi kısa bir bildirimde kalıyor, görülmüyordu. 2026-12-19, kullanıcı kararı: eski bölümler
    düzeltilmez (okunmuştur); geriye uygulama son 24 saatte 34 bölümde ~214K token harcamıştı.
    Geri almak: Çeviri kuralları ekranı ya da yanıttaki `id` ile DELETE."""
    bolum, en, _ = _hizali_bolum(req.url)
    if not (0 <= req.sira < len(en)):
        raise HTTPException(status_code=400, detail="Paragraf sırası geçersiz.")
    slug = library.resolve_slug(bolum["book_slug"])
    if kalip_kurali.ihlaller(en[req.sira], req.eski, kalip_kurali.kurallar(slug)):
        return {"kaydedildi": False, "neden": "bu hata için kural zaten var"}
    try:
        with api_durum.islem("kural_onerisi", req.url):
            sonuc = translate_mod.kural_oner(
                en[req.sira], req.eski, req.yeni, API_KEY,
                models=(translate_mod.onarim_yedek_modeli(), *translate_mod.secili_zincir()))
    except (TranslateError, api_durum.Iptal) as exc:
        raise _pipeline_http_error(exc)
    kural = sonuc.get("kural")
    if not kural:
        return {"kaydedildi": False, "neden": sonuc.get("neden") or "bu düzeltme genelleşmiyor"}
    derli = kalip_kurali.derle(kural)
    yerler = [(u, i) for u, en_p, tr_p in cache.hizali_bolumler(bolum["book_slug"])
              for i in range(len(en_p)) if kalip_kurali.ihlaller(en_p[i], tr_p[i], [derli])]
    if len(yerler) > OTOMATIK_KURAL_SINIRI:
        return {"kaydedildi": False, "kural": kural,
                "neden": f"kural kitapta {len(yerler)} paragrafa dokunuyor, fazla geniş"}
    kimlik = kalip_kurali.kural_kaydet(slug, kural)
    return {"kaydedildi": True, "id": kimlik, "slug": slug, "kural": kural}


@app.get("/api/book/{slug}/kurallar")
def kitap_kurallari(slug: str) -> dict:
    """Kitabın çeviri kuralları ve okur geri bildirimleri ("Çeviri kuralları" penceresi)."""
    return kalip_kurali.liste(library.resolve_slug(slug))


@app.delete("/api/book/{slug}/kurallar/{kimlik}")
def kitap_kurali_sil(slug: str, kimlik: int) -> dict:
    if not kalip_kurali.sil(library.resolve_slug(slug), kimlik):
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı ya da bu kitaba ait değil.")
    return {"ok": True}


class AsamaRequest(BaseModel):
    ad: str
    acik: bool
    # "bolum": bölüm çevirisi (varsayılan). "paragraf": okuyucunun tek paragraf önerisi;
    # yalnız cilalama ve kalite bu kipte açılabilir.
    kapsam: str = "bolum"


def _asama_yaniti() -> dict:
    return {"asamalar": ceviri_asamalari.durum(), "olcum": ceviri_asamalari.olcum()}


@app.get("/api/settings/asamalar")
def get_ceviri_asamalari() -> dict:
    """Çeviri ek aşamalarının durumu + son bölümlerdeki gerçek süreleri (API'siz)."""
    return _asama_yaniti()


@app.post("/api/settings/asamalar")
def set_ceviri_asamasi(req: AsamaRequest) -> dict:
    """Aşamayı aç/kapa. Yeniden başlatma gerekmez; yalnız yeni çevrilen bölümde (paragraf
    kapsamında bir sonraki öneride) geçerli."""
    if req.kapsam not in ("bolum", "paragraf"):
        raise HTTPException(status_code=400, detail="kapsam 'bolum' ya da 'paragraf' olmalı.")
    try:
        if req.kapsam == "paragraf":
            ceviri_asamalari.ayarla_paragraf(req.ad, req.acik)
        else:
            ceviri_asamalari.ayarla(req.ad, req.acik)
    except KeyError:
        raise HTTPException(status_code=400, detail="Bu aşama bu kapsamda açılamaz.")
    return _asama_yaniti()


@app.get("/api/settings/model")
def get_ceviri_modeli() -> dict:
    """Seçili çeviri modeli + seçenekler (etiket ve ölçüm notlarıyla).

    Seçenekleri SUNUCU veriyor, okuyucu sabit bir liste taşımıyor: iki yerde
    yazılsalardı bir model eklendiğinde okuyucu güncellenmeyi unutulabilir ve
    sunucunun tanımadığı bir ad gönderilirdi (sessizce yok sayılırdı).
    """
    def gorunen(secenekler, *anahtarlar) -> list[dict]:
        # Vertex hesabı kapalı; yalnız o listeyi kullanan adımda kayıtlıysa görünür.
        kayitli = {settings.get(a, "") for a in anahtarlar}
        return [m for m in secenekler if m["ad"] not in translate_mod.VERTEX_MODELLER or m["ad"] in kayitli]

    return {
        "secili": settings.get(translate_mod.MODEL_AYAR_ANAHTARI,
                               translate_mod.VARSAYILAN_MODEL),
        "secenekler": gorunen(translate_mod.SECILEBILIR_MODELLER,
                              translate_mod.MODEL_AYAR_ANAHTARI, translate_mod.ONERI_AYAR_ANAHTARI),
        # Boş = terim önerisini çeviri modeli yapar; seçenekler çeviri listesiyle aynı.
        "oneri_secili": settings.get(translate_mod.ONERI_AYAR_ANAHTARI, "") or "",
        # Yapılandırma GÖRÜNÜR (Faz 1I): birincil model, yedekler ve seçimle birlikte
        # ŞU AN etkin zincir. Hangi modelin çevirdiği ayrıca künyede (`chapters.model`).
        "yapilandirma": {
            "birincil": translate_mod.PRIMARY_TRANSLATION_MODEL,
            "yedekler": list(translate_mod.FALLBACK_TRANSLATION_MODELS),
            "etkin_zincir": list(translate_mod.secili_zincir()),
        },
        # Boş = denetimi çeviri modeli yapar.
        "kalite_secili": settings.get(translate_mod.KALITE_AYAR_ANAHTARI, "") or "",
        "kalite_secenekler": gorunen(
            translate_mod.kalite_secenekleri(), translate_mod.KALITE_AYAR_ANAHTARI,
            translate_mod.PARAGRAF_ONARIM_AYAR_ANAHTARI, translate_mod.CILALAMA_AYAR_ANAHTARI),
        # Paragrafı yeniden yazan model; seçenekler kalite listesiyle aynı. Boş = eski düzen.
        "onarim_secili": settings.get(translate_mod.PARAGRAF_ONARIM_AYAR_ANAHTARI, "") or "",
        # Türkçe cilalama; seçenekler kalite listesiyle aynı. Boş = çeviri modeli cilalar.
        "cilalama_secili": settings.get(translate_mod.CILALAMA_AYAR_ANAHTARI, "") or "",
        # Boş = sözlük doğrulamasını çeviri modeli yapar. Kayıtlı ad artık tanınmıyorsa
        # (model kaldırıldı) ekran bunu söyler; sessizce çeviri modeline düşüldüğü görünür.
        "dogrulama_secili": settings.get(sozluk_dogrulama.DOGRULAMA_AYAR_ANAHTARI, "") or "",
        "dogrulama_secenekler": gorunen(
            sozluk_dogrulama.dogrulama_secenekleri(), sozluk_dogrulama.DOGRULAMA_AYAR_ANAHTARI),
        # Onarılamayan şüphenin son turu ve kural önerisi; boş = varsayılan (Muse Ember).
        "yedek_secili": settings.get(translate_mod.YEDEK_AYAR_ANAHTARI, "") or "",
        "yedek_varsayilan": translate_mod.ONARIM_YEDEK_VARSAYILAN,
        "yedek_secenekler": gorunen(translate_mod.yedek_secenekleri(), translate_mod.YEDEK_AYAR_ANAHTARI),
    }


@app.post("/api/settings/model")
def set_ceviri_modeli(req: CeviriModeliRequest) -> dict:
    """Çeviri modelini seç. YALNIZ yeni çevrilen bölümlerde geçerlidir (sözlük ve
    önbellekteki bölümler yeniden çevrilmedikçe değişmez.

    Tanınmayan ad REDDEDİLİR: sessizce yok saymak, kullanıcıya "seçtim" dedirtip
    hiçbir şey değiştirmezdi. Seçim zincirin başına geçer, yerini almaz — tercih
    edilen model çeviremezse okuma alt halkalardan sürer.
    """
    if req.model not in translate_mod.SECILEBILIR_ADLAR:
        raise HTTPException(status_code=400, detail="Bilinmeyen model.")
    settings.set(translate_mod.MODEL_AYAR_ANAHTARI, req.model)
    return {"secili": req.model, "zincir": list(translate_mod.zincir_kur(req.model))}


@app.post("/api/settings/oneri-modeli")
def set_oneri_modeli(req: CeviriModeliRequest) -> dict:
    """Sözlük "Öner" modelini seç; boş ad öneriyi çeviri modeline geri verir."""
    if req.model and req.model not in translate_mod.SECILEBILIR_ADLAR:
        raise HTTPException(status_code=400, detail="Bilinmeyen öneri modeli.")
    settings.set(translate_mod.ONERI_AYAR_ANAHTARI, req.model)
    return {"oneri_secili": req.model}


@app.post("/api/settings/kalite-modeli")
def set_kalite_modeli(req: CeviriModeliRequest) -> dict:
    """Kalite denetimi modelini seç; boş ad denetimi çeviri modeline geri verir."""
    if req.model and req.model not in {m["ad"] for m in translate_mod.kalite_secenekleri()}:
        raise HTTPException(status_code=400, detail="Bilinmeyen kalite modeli.")
    settings.set(translate_mod.KALITE_AYAR_ANAHTARI, req.model)
    return {"kalite_secili": req.model}


@app.post("/api/settings/cilalama-modeli")
def set_cilalama_modeli(req: CeviriModeliRequest) -> dict:
    """Türkçe cilalama modelini seç; boş ad cilalamayı çeviri modeline geri verir."""
    if req.model and req.model not in {m["ad"] for m in translate_mod.kalite_secenekleri()}:
        raise HTTPException(status_code=400, detail="Bilinmeyen cilalama modeli.")
    settings.set(translate_mod.CILALAMA_AYAR_ANAHTARI, req.model)
    return {"cilalama_secili": req.model}


@app.post("/api/settings/onarim-modeli")
def set_onarim_modeli(req: CeviriModeliRequest) -> dict:
    """Paragrafları yeniden yazan modeli seç; boş ad eski düzene döner."""
    try:
        translate_mod.paragraf_onarim_modeli_ayarla(req.model)
    except ValueError:
        raise HTTPException(status_code=400, detail="Bilinmeyen onarım modeli.")
    return {"onarim_secili": req.model}


@app.post("/api/settings/dogrulama-modeli")
def set_dogrulama_modeli(req: CeviriModeliRequest) -> dict:
    """Sözlük doğrulama modelini seç; boş ad doğrulamayı çeviri modeline geri verir."""
    try:
        sozluk_dogrulama.dogrulama_modeli_ayarla(req.model)
    except ValueError:
        raise HTTPException(status_code=400, detail="Bilinmeyen doğrulama modeli.")
    return {"dogrulama_secili": req.model}


@app.post("/api/settings/yedek-modeli")
def set_yedek_modeli(req: CeviriModeliRequest) -> dict:
    """Onarılamayan şüphenin son turunu yapan modeli seç; boş ad varsayılana döner."""
    try:
        translate_mod.yedek_modeli_ayarla(req.model)
    except ValueError:
        raise HTTPException(status_code=400, detail="Bilinmeyen yedek model.")
    return {"yedek_secili": req.model}


@app.get("/api/settings/aws-kredi")
def get_aws_kredi(response: Response) -> dict:
    """Kalan AWS kredisi (Bedrock çevirileri ve sunucu aynı krediden harcar).

    Ayrı uç, çünkü AWS'ye gider; model seçimi beklemesin."""
    response.headers["Cache-Control"] = "no-store"
    return aws_kredi.durum()


@app.get("/api/settings/durum")
def get_durum(response: Response) -> dict:
    """Ayarlardaki durum bölümü: süren ve bekleyen işler, sunucuda saklanan verinin boyutu."""
    response.headers["Cache-Control"] = "no-store"
    adlar = {b["slug"]: b["title"] for b in library.list_books()}
    yol = db.db_path()
    dosyalar = [yol.with_name(yol.name + ek) for ek in ("", "-wal")]
    return {
        "isler": [{"kitap": adlar.get(i["slug"]) or i["slug"], "durum": i["state"], "done": i["done"],
                   "total": i["total"]} for i in jobs.bekleyenler()],
        "veritabani_bayt": sum(d.stat().st_size for d in dosyalar if d.exists()),
        "gorsel_bayt": media.toplam_bayt(),
        "bolum": cache.bolum_sayisi(),
    }


# ---------- API durum paneli (salt okunur) ----------
# Üç uç da yalnız KAYDI okur: Google'a istek atmaz, rotasyon sayacını ilerletmez,
# anahtar değeri ya da kimliği döndürmez (arayüze "Anahtar N" etiketi gider).
# `no-store` ŞART: yanıt canlı durumdur; Service Worker da bu yolları önbelleğe
# almaz (sw.js), yoksa çevrimdışıyken bayat bir "başarılı" gösterilirdi.
_API_OLAY_TURLERI = {"gecis": ("gecis", "tukendi"), "istek": ("istek", "atlama")}


def _anahtar_kimlikleri() -> list[str]:
    return [
        api_durum.anahtar_kimligi(a) for a in translate_mod.gemini_anahtarlari(API_KEY)
    ]


def _gemini_zinciri() -> tuple[tuple[str, ...], bool]:
    """Panelin gösterdiği zincir. Claude seçiliyse Gemini havuzu KULLANILMIYOR;
    kartlar yine varsayılan Gemini zincirini gösterir ve bu açıkça söylenir."""
    zincir = translate_mod.secili_zincir()
    claude_secili = bool(zincir) and translate_mod._claude_modeli(zincir[0])
    if claude_secili:
        zincir = translate_mod.DEFAULT_MODELS
    # Kartlar Gemini ANAHTAR x model tablosudur: NVIDIA halkası Gemini anahtarı
    # kullanmaz, her Gemini anahtarının altında "gözlenmedi" diye dururdu.
    return tuple(m for m in zincir if translate_mod.gemini_modeli(m)), claude_secili


@app.get("/api/settings/api-status")
def get_api_durumu(response: Response) -> dict:
    """Anahtar kartları, sayaçlar, soğumalar. Kota TÜKETMEZ."""
    response.headers["Cache-Control"] = "no-store"
    kimlikler = _anahtar_kimlikleri()
    zincir, claude_secili = _gemini_zinciri()
    tam_zincir = translate_mod.secili_zincir()
    # Vertex kartı: proje ayarlıysa ya da Vertex seçiliyse. Kayıt Vertex'i kendi
    # kimliğiyle tutar (`api_durum.VERTEX_KIMLIGI`); Gemini kartlarına karışmaz.
    vertex_modelleri = [
        m for m in translate_mod.VERTEX_MODELLER
        if translate_mod.vertex_projesi() or m in tam_zincir
    ]
    veri = api_durum.panel_verisi(
        kimlikler, zincir, translate_mod.aktif_soguma_bitisleri(kimlikler),
        vertex_modelleri=vertex_modelleri,
    )
    veri["claude_secili"] = claude_secili
    # Özet satırı FİİLEN seçili zinciri göstermeli: `tercih` Gemini havuzuna
    # süzülmüş zincirin başıdır (soğuma sayımı onu kullanır) ve Vertex seçiliyken
    # "tercih edilen: 3.6-flash" demek yanlış olurdu.
    veri["secili"] = tam_zincir[0] if tam_zincir else None
    veri["tam_zincir"] = list(tam_zincir)
    return veri


@app.get("/api/settings/api-events")
def get_api_olaylari(
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    cursor: int | None = Query(None, description="Bu olay id'sinden ESKİLER"),
    tur: str = Query("gecis", description="gecis | istek | hepsi"),
) -> dict:
    """Sayfalı olay geçmişi (en yeniden eskiye). `sonraki` = bir sonraki imleç."""
    response.headers["Cache-Control"] = "no-store"
    turler = _API_OLAY_TURLERI.get(tur)
    if tur != "hepsi" and turler is None:
        raise HTTPException(status_code=400, detail="Bilinmeyen olay türü.")
    olaylar = api_durum.son_olaylar(limit + 1, turler=turler, once=cursor)
    devam = len(olaylar) > limit
    olaylar = olaylar[:limit]
    bolumler = cache.bolum_ozetleri([o.get("url") for o in olaylar])
    return {
        "olaylar": api_durum.olaylari_disa_ver(olaylar, _anahtar_kimlikleri(), bolumler),
        "sonraki": olaylar[-1]["id"] if devam and olaylar else None,
    }


class IptalRequest(BaseModel):
    url: str


@app.post("/api/chapter/iptal")
def chapter_iptal(req: IptalRequest) -> dict:
    """Bölümü şu an çeviren işlemi iptal et (okuma, ön çeviri, yeniden çeviri, paragraf).
    Süren istek kesilemez; döndüğünde işlem durur ve sonuç KAYDEDİLMEZ. Uçuş hemen
    bırakılır: sonraki istek eskisini beklemeden yeni çeviri açar."""
    var = api_durum.iptal_et(req.url)
    pipeline.isitma_beklet(req.url, 600)
    pipeline.ucusu_birak(req.url)
    with _PREFETCH_LOCK:
        _PREFETCH_INFLIGHT.discard(req.url)
    return {"ok": True, "iptal": var}


@app.get("/api/chapter/durum")
def get_chapter_durum(response: Response, url: str = Query(..., description="Bölümün URL'i")) -> dict:
    """Bölüm şu an çevriliyorsa hangi model, hangi aşama, kaçıncı parça (okuyucunun yükleme
    ekranı için). Çevrilmiyorsa `durum: null`. Kota TÜKETMEZ, bellekten okur."""
    response.headers["Cache-Control"] = "no-store"
    canli = api_durum.canli_durum(url)
    if canli:
        canli.pop("islem", None)
        canli["gecen_sn"] = round(time.time() - canli["baslangic"])
    return {"durum": canli}


@app.get("/api/settings/api-neden")
def get_model_nedeni(
    response: Response, url: str = Query(..., description="Bölümün URL'i")
) -> dict:
    """Künye rozeti: bu bölüm NEDEN bu modelle çevrildi? Kota TÜKETMEZ."""
    response.headers["Cache-Control"] = "no-store"
    zincir = translate_mod.secili_zincir()
    return api_durum.model_nedeni(
        cache.get_chapter(url),
        zincir[0] if zincir else None,
        api_durum.bolum_gecisleri(url, limit=20),
        api_durum.kayit_baslangici(),
    )


@app.get("/api/book/{slug}/epub")
def book_epub(
    slug: str,
    start: int = Query(1, ge=1),
    count: int = Query(1000, ge=1, le=2000),
) -> Response:
    """Çevrilmiş bölümlerden ePub üret ve indir."""
    filename, data = epub_export.build_epub(slug, start=start, count=count)
    if not data:
        raise HTTPException(status_code=404, detail="Bu aralıkta çevrilmiş bölüm yok.")
    return Response(
        content=data,
        media_type="application/epub+zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# Kabuk bayatlaması koruması: statik dosyalar Cache-Control olmadan servis
# edilince tarayıcı sezgisel önbelliyor; telefon eski app.js/sw.js'i günlerce
# tutabiliyor. no-cache = her istekte ETag ile doğrula (LAN'da ucuz 304),
# sw.js dahil — SW güncellemesi de böylece asla bayat kopyaya takılmaz.
@app.middleware("http")
async def no_cache_static(request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


# PWA statik dosyaları kökten servis et (API rotalarından SONRA mount edilir).
app.mount("/", StaticFiles(directory=str(APP_DIR / "web"), html=True), name="web")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
