"""Kitap sayfasındaki iş kartı: limitte bekleyen ya da hata veren iş sürdürülür ya da bırakılır.

Sözleşme: docs/superpowers/specs/2026-12-23-limit-bekleme-ve-model-listesi-design.md (bölüm 3).
Raf rozetini tests/js/limit-bekleme.test.mjs tutar.
"""
from __future__ import annotations

import time
import uuid

import pytest
from playwright.sync_api import expect

import tohum
from core import jobs
from yardimci import js_bekle

# İşaretler yazı olarak görünmeli: metin sağlayıcıdan gelir.
MESAJ = "7/20 · Claude kullanım limiti doldu: <i>resets</i> 5pm"


def _is(slug, **alanlar):
    kimlik = uuid.uuid4().hex
    jobs._persist({
        "id": kimlik, "slug": slug, "start_url": tohum.bolum_url(slug, 1), "count": 20, "done": 7,
        "translated": 7, "state": "paused", "message": MESAJ, "next_url": tohum.bolum_url(slug, 8),
        "type": "bulk", "params": None, "updated_at": time.time()} | alanlar)
    return kimlik


def _raf(sayfa):
    sayfa.goto(sayfa.taban + "/")
    sayfa.wait_for_load_state("networkidle")  # raftaki rozet istekleri kitabınkine karışmasın


def _git(sayfa, slug):
    sayfa.evaluate("(slug) => import('/js/gezinme.js').then((m) => { m.navigate({ view: 'book', slug }); })", slug)


def _kitap_ac(sayfa, slug):
    """Kitabı açar, iş yanıtının işlenmesini bekler; kartı döndürür."""
    with sayfa.expect_response(f"**/api/book/{slug}/job"):
        _git(sayfa, slug)
    expect(sayfa.locator("#bookHeroInfo")).to_contain_text("bölüm çevrildi")
    sayfa.wait_for_timeout(200)  # kartın görünMEdiği de sınanıyor
    return sayfa.locator("#isKarti")


def test_kart_sebebi_ve_kalan_sayiyi_soyler(sayfa):
    tohum.kitap(slug="k")
    _is("k")
    _raf(sayfa)
    expect(_kitap_ac(sayfa, "k")).to_be_visible()
    expect(sayfa.locator("#isKartiMetin")).to_have_text(MESAJ)
    expect(sayfa.locator("#isSurdur")).to_have_text("Kalanı sürdür (13 bölüm)")
    expect(sayfa.locator("#isVazgec")).to_have_text("Vazgeç")


def test_kart_yalniz_bekleyen_ve_son_24_saatte_hata_veren_iste_gorunur(sayfa):
    gorunum = [("paused", 72, True), ("error", 1, True), ("error", 25, False), ("stopped", 0, False), ("done", 0, False)]
    for i, (durum, saat, _) in enumerate(gorunum):
        tohum.kitap(slug=f"k{i}")
        _is(f"k{i}", state=durum, updated_at=time.time() - saat * 3600)
    _raf(sayfa)
    for i, (durum, saat, gorunur) in enumerate(gorunum):
        expect(_kitap_ac(sayfa, f"k{i}"), f"{durum}, {saat} saat önce").to_be_visible(visible=gorunur)


def test_baska_kitabin_karti_ekranda_kalmaz(sayfa):
    """Kalsaydı "Sürdür" ekrandaki kitabın değil, öteki kitabın işini başlatırdı."""
    for slug in ("bekleyen", "temiz"):
        tohum.kitap(slug=slug, baslik=slug)
    _is("bekleyen")
    _raf(sayfa)
    kart = _kitap_ac(sayfa, "bekleyen")
    expect(kart).to_be_visible()

    tutulan = []
    sayfa.route("**/api/book/*/job", lambda r: tutulan.append(r))

    def gec(slug):
        with sayfa.expect_request(f"**/api/book/{slug}/job"):
            _git(sayfa, slug)
        expect(sayfa.locator("#bookTitle")).to_have_text(slug)
        expect(sayfa.locator("#bookHeroInfo")).to_contain_text("bölüm çevrildi")

    gec("temiz")
    expect(kart).to_be_hidden()  # yeni kitabın iş yanıtı daha gelmedi
    gec("bekleyen")
    gec("temiz")
    for slug in ("temiz", "bekleyen"):  # önceki kitabın yanıtı en son gelir
        with sayfa.expect_response(f"**/api/book/{slug}/job"):
            for istek in tutulan:
                if f"/{slug}/" in istek.request.url:
                    istek.continue_()
    sayfa.wait_for_timeout(200)
    expect(kart).to_be_hidden()


def test_surdur_kalan_bolumleri_bitirir(sayfa):
    urller = tohum.kitap(slug="k", bolum_sayisi=3)  # kalan bölümler önbellekte: model gerekmez
    kimlik = _is("k", count=3, done=1, translated=1, next_url=urller[1])
    _raf(sayfa)
    kart = _kitap_ac(sayfa, "k")
    expect(kart).to_be_visible()
    sayfa.locator("#isSurdur").click()
    expect(sayfa.locator("#bulkProgress")).to_be_visible()
    s = js_bekle(sayfa, f"""async () => {{ const s = await (await fetch('/api/bulk/{kimlik}')).json();
        return s.state !== 'paused' && s.state !== 'running' && s; }}""")
    assert (s["state"], s["done"]) == ("done", 3)
    expect(sayfa.locator("#bulkPause")).to_be_disabled()
    expect(sayfa.locator("#bulkProgress")).to_be_hidden(timeout=8000)  # biten işin penceresi kendiliğinden kapanır
    expect(kart).to_be_hidden()


def test_vazgecilen_hatali_isin_karti_geri_gelmez(sayfa):
    tohum.kitap(slug="k")
    kimlik = _is("k", state="error")
    _raf(sayfa)
    kart = _kitap_ac(sayfa, "k")
    expect(kart).to_be_visible()
    sayfa.locator("#isVazgec").click()
    expect(kart).to_be_hidden()
    js_bekle(sayfa, f"async () => (await (await fetch('/api/bulk/{kimlik}')).json()).state === 'stopped'")
    _raf(sayfa)
    expect(_kitap_ac(sayfa, "k")).to_be_hidden()


@pytest.mark.parametrize("dugme", ["#isSurdur", "#isVazgec"])
@pytest.mark.parametrize("ariza", ["baglanti", "502"])
def test_istek_duserse_kart_kalir_okura_soylenir(sayfa, dugme, ariza):
    """`fetch` 502'de hata fırlatmaz: denetlenmezse iş sürmüş ya da bırakılmış gibi görünür."""
    tohum.kitap(slug="k")
    _is("k")
    _raf(sayfa)
    kart = _kitap_ac(sayfa, "k")
    expect(kart).to_be_visible()
    uyarilar = []
    sayfa.on("dialog", lambda d: (uyarilar.append(d.message), d.dismiss()))
    sayfa.route("**/api/bulk/**", lambda r: r.abort() if ariza == "baglanti" else r.fulfill(status=502, body=""))

    def satirlar():
        return set(sayfa.evaluate("document.body.innerText").splitlines())

    once = satirlar()
    sayfa.locator(dugme).click()
    son = time.monotonic() + 5
    while True:  # nerede söylendiği serbest: bildirim, uyarı ya da kart; düğmenin kendi yazısı sayılmaz
        soylenen = uyarilar or satirlar() - once - set(sayfa.locator("#isKarti button").all_inner_texts())
        if soylenen or time.monotonic() > son:
            break
        sayfa.wait_for_timeout(50)
    assert soylenen, "istek düştü, okura söylenmedi"
    expect(sayfa.locator("#bulkProgress")).to_be_hidden()
    expect(kart).to_be_visible()
    expect(sayfa.locator("#isSurdur")).to_have_text("Kalanı sürdür (13 bölüm)")
    expect(sayfa.locator(dugme)).to_be_enabled()  # yeniden denenebilsin


def test_yeni_toplu_is_eski_isin_kartini_kapatir(sayfa):
    """Kalsaydı "Sürdür" yerini yeni işe bırakmış eski işi başlatmaya çalışırdı."""
    tohum.kitap(slug="k")
    _is("k")
    _raf(sayfa)
    kart = _kitap_ac(sayfa, "k")
    expect(kart).to_be_visible()
    sayfa.route("**/api/book/k/bulk", lambda r: r.fulfill(json={"job_id": "yeni"}))
    sayfa.route("**/api/bulk/yeni", lambda r: r.fulfill(json={"state": "running", "message": "sürüyor"}))
    sayfa.locator("#bulkBtn").click()
    sayfa.locator("#bulkStart").click()
    expect(sayfa.locator("#bulkProgressText")).to_have_text("sürüyor")
    sayfa.route("**/api/book/k/job", lambda r: r.fulfill(json={"job": {"id": "yeni", "state": "running"}}))
    with sayfa.expect_response("**/api/book/k/job"):  # kapanan pencerenin işi izlenir
        sayfa.locator("#bulkHide").click()
    expect(sayfa.locator("#bulkProgress")).to_be_hidden()
    sayfa.wait_for_timeout(200)
    expect(kart).to_be_hidden()


def _uyarilar(sayfa):
    kayit = []
    sayfa.on("dialog", lambda d: (kayit.append(d.message), d.dismiss()))
    return kayit


def _suren(sayfa, kimlik, **alanlar):
    """Test sunucusunda işçi yok: süren iş gerektiğinde yanıtı burada verilir."""
    sayfa.route(f"**/api/bulk/{kimlik}/resume", lambda r: r.fulfill(json={"ok": True}))
    sayfa.route(f"**/api/bulk/{kimlik}", lambda r: r.fulfill(
        json={"state": "running", "message": "sürüyor"} | alanlar))


def test_duraklat_karti_getirir_surdurunce_yeniden_duraklatilabilir(sayfa):
    tohum.kitap(slug="k")
    kimlik = _is("k", state="running", message="Bölüm 8 / 20 hazırlanıyor…")
    uyarilar = _uyarilar(sayfa)
    _raf(sayfa)
    _kitap_ac(sayfa, "k")
    sayfa.locator("#bulkPause").click()
    expect(sayfa.locator("#bulkProgressText")).to_have_text("Duraklatıldı, 7 / 20 bitti.")
    expect(sayfa.locator("#bulkProgress")).to_be_hidden(timeout=8000)
    expect(sayfa.locator("#isKartiMetin")).to_have_text("Duraklatıldı, 7 / 20 bitti.")
    expect(sayfa.locator("#isSurdur")).to_have_text("Kalanı sürdür (13 bölüm)")
    assert not uyarilar
    _suren(sayfa, kimlik)
    sayfa.locator("#isSurdur").click()
    expect(sayfa.locator("#bulkProgressText")).to_have_text("sürüyor")
    expect(sayfa.locator("#bulkPause")).to_be_enabled()


@pytest.mark.parametrize("kapat", ["dugme", "escape"])
def test_pencere_kapaliyken_duraklayan_isin_karti_kendiliginden_cikar(sayfa, kapat):
    tohum.kitap(slug="k")
    kimlik = _is("k", state="running", message="Bu bölüm bitince duraklatılacak…")
    _raf(sayfa)
    kart = _kitap_ac(sayfa, "k")
    with sayfa.expect_response("**/api/book/k/job"):  # iş hâlâ sürüyor
        sayfa.locator("#bulkHide").click() if kapat == "dugme" else sayfa.keyboard.press("Escape")
    expect(sayfa.locator("#bulkProgress")).to_be_hidden()
    expect(kart).to_be_hidden()
    sayfa.request.post(f"{sayfa.taban}/api/bulk/{kimlik}/pause")  # süren bölüm bitti, iş durdu
    expect(kart).to_be_visible()
    expect(sayfa.locator("#bulkProgress")).to_be_hidden()


@pytest.mark.parametrize("kod, pencere", [(502, "acik"), (502, "kapali"), (409, "acik")])
def test_duraklatma_istegi_duserse_okura_soylenir(sayfa, kod, pencere):
    """409 arıza değildir: iş bu arada bitmiştir, sonucu pencere gösterir."""
    tohum.kitap(slug="k")
    kimlik = _is("k", state="running", message="sürüyor")
    tutulan = []
    sayfa.route(f"**/api/bulk/{kimlik}/pause", lambda r: tutulan.append(r))
    uyarilar = _uyarilar(sayfa)
    _raf(sayfa)
    _kitap_ac(sayfa, "k")
    with sayfa.expect_request("**/pause"):
        sayfa.locator("#bulkPause").click()
    expect(sayfa.locator("#bulkPause")).to_be_disabled()
    if pencere == "kapali":
        sayfa.locator("#bulkHide").click()
        expect(sayfa.locator("#bulkProgress")).to_be_hidden()
    tutulan[0].fulfill(status=kod, body="")
    sayfa.wait_for_timeout(500)
    assert uyarilar == (["İş duraklatılamadı. Bağlantını kontrol edip tekrar dene."] if kod == 502 else [])
    if pencere == "acik":
        expect(sayfa.locator("#bulkPause")).to_be_enabled(enabled=kod == 502)


def test_baslatilamayan_isin_penceresi_kapanir(sayfa):
    tohum.kitap(slug="k")
    _raf(sayfa)
    _kitap_ac(sayfa, "k")
    sayfa.route("**/api/book/k/bulk", lambda r: r.abort())
    sayfa.locator("#bulkBtn").click()
    sayfa.locator("#bulkStart").click()
    expect(sayfa.locator("#bulkProgressText")).to_contain_text("Başlatılamadı")
    expect(sayfa.locator("#bulkStop")).to_be_disabled()
    expect(sayfa.locator("#bulkPause")).to_be_disabled()
    sayfa.locator("#bulkHide").click()
    expect(sayfa.locator("#bulkProgress")).to_be_hidden()


def test_karttan_surdurulen_yeniden_ceviri_telefondaki_kopyayi_yeniler(sayfa):
    """Pencere arka plana alınsa da: yoksa telefonda eski çeviri kalırdı."""
    urller = tohum.kitap(slug="k", bolum_sayisi=2)
    sonuclar = {urller[0]: {"durum": "tamam"}}
    kimlik = _is("k", type="retranslate", count=2, done=1, translated=1, next_url=None,
                 params={"urls": urller, "sonuclar": sonuclar})
    _raf(sayfa)
    expect(_kitap_ac(sayfa, "k")).to_be_visible()
    _suren(sayfa, kimlik, params={"sonuclar": sonuclar})
    sayfa.locator("#isSurdur").click()
    sayfa.locator("#bulkHide").click()
    _suren(sayfa, kimlik, params={"sonuclar": sonuclar | {urller[1]: {"durum": "tamam"}}})
    js_bekle(sayfa, f"""async () => {{ const c = await caches.open('novellink-data');
        return !!(await c.match('/api/chapter?' + new URLSearchParams({{ url: '{urller[1]}' }}))); }}""")


def test_arka_plana_alinan_is_donuste_pencere_acmaz_durunca_karti_cikar(sayfa):
    tohum.kitap(slug="k")
    kimlik = _is("k", state="running", message="sürüyor")
    _raf(sayfa)
    _kitap_ac(sayfa, "k")
    sayfa.locator("#bulkHide").click()
    sayfa.evaluate("import('/js/gezinme.js').then((m) => { m.navigate({ view: 'library' }); })")
    expect(sayfa.locator("#bookTitle")).to_be_hidden()
    sayfa.wait_for_timeout(3000)  # kapanışta başlayan izleme sayfadan çıkınca bitsin: dönüş yenisini başlatmalı
    kart = _kitap_ac(sayfa, "k")
    expect(sayfa.locator("#bulkProgress")).to_be_hidden()
    sayfa.request.post(f"{sayfa.taban}/api/bulk/{kimlik}/pause")
    expect(kart).to_be_visible()
