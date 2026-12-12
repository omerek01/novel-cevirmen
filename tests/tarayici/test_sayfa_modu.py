"""Sayfa modu (2026-12-12): okuyucu akışı yana kayan, satır bölmeyen sayfalara dizilir.

Parmakla kaydırmanın sayfaya oturması burada sınanamıyor (başsız Chromium dokunuş
kaydırmasında durakları uygulamıyor); dokunuşlar, konum, kart ve yeniden dizilme sınanır."""
import re

from playwright.sync_api import expect

import tohum

AYAR = "if (!localStorage.getItem('novellink:settings')) localStorage.setItem('novellink:settings', JSON.stringify({duzen: 'sayfa'}))"


def _okuyucu(sayfa, monkeypatch, bolum_sayisi=2):
    # Kısa tohum metni tek sayfaya sığar; sayfalamayı görmek için uzatılır.
    monkeypatch.setattr(tohum, "TR", tohum.TR * 8)
    monkeypatch.setattr(tohum, "EN", tohum.EN * 8)
    tohum.kitap(bolum_sayisi=bolum_sayisi)
    sayfa.add_init_script(AYAR)
    sayfa.goto(sayfa.taban + "/")
    _bolumu_ac(sayfa)


def _bolumu_ac(sayfa):
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#chapterList .chapter-row", has_text="Chapter 1").click()
    expect(sayfa.locator("#readerView")).to_have_class(re.compile(r"\bsayfa-modu\b"))
    expect(sayfa.locator("#readerBody article.chapter p[data-idx]").first).to_be_visible()
    sayfa.evaluate("document.fonts.ready")
    # yazı tipi inince sayfalar bir sonraki karede yeniden dizilir
    sayfa.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def _cubuklari_ac(sayfa):
    bar = sayfa.locator("#readerView .reader-bar")
    if "hud-gizli" in (bar.get_attribute("class") or ""):
        sayfa.mouse.click(195, 160)  # ortaya tek dokunuş
    expect(bar).not_to_have_class(re.compile(r"\bhud-gizli\b"))


def _sayfa_no(sayfa):
    return sayfa.locator("#sayfaNo")


def _toplam(sayfa):
    m = re.fullmatch(r"(\d+) / (\d+)", _sayfa_no(sayfa).inner_text())
    assert m, _sayfa_no(sayfa).inner_text()
    return int(m.group(2))


def _hizali(sayfa):
    return sayfa.evaluate(
        "() => { const k = document.getElementById('sayfaKutusu');"
        " const W = k.getBoundingClientRect().width; return Math.abs(k.scrollLeft - Math.round(k.scrollLeft / W) * W) < 1; }"
    )


def test_bolum_sayfalara_bolunur_kenar_dokunusu_sayfa_cevirir(sayfa, monkeypatch):
    _okuyucu(sayfa, monkeypatch)
    expect(_sayfa_no(sayfa)).to_have_text(re.compile(r"^1 / \d+$"))
    n = _toplam(sayfa)
    assert n >= 3, n
    # Satır yarım kalmaz: her paragraf parçası bir sayfanın içinde başlayıp biter.
    tasan = sayfa.evaluate(
        """() => { const k = document.getElementById('sayfaKutusu'); const W = k.getBoundingClientRect().width;
           const x0 = k.getBoundingClientRect().left - k.scrollLeft; const kotu = [];
           for (const p of document.querySelectorAll('#readerBody p[data-idx]'))
             for (const r of p.getClientRects()) { const s = Math.floor((r.left - x0 + 1) / W);
               if (r.right - x0 > (s + 1) * W + 1) kotu.push(p.dataset.idx); }
           return kotu; }"""
    )
    assert tasan == []

    sayfa.mouse.click(360, 400)  # sağ kenar: ileri
    expect(_sayfa_no(sayfa)).to_have_text(f"2 / {n}")
    sayfa.mouse.click(360, 400)
    expect(_sayfa_no(sayfa)).to_have_text(f"3 / {n}")
    assert _hizali(sayfa)
    sayfa.mouse.click(30, 400)  # sol kenar: geri
    expect(_sayfa_no(sayfa)).to_have_text(f"2 / {n}")
    sayfa.keyboard.press("ArrowRight")
    expect(_sayfa_no(sayfa)).to_have_text(f"3 / {n}")

    # Sayfa çevrilince çubuklar çekilir; ortaya tek dokunuş geri getirir.
    expect(sayfa.locator("#readerView .reader-bar")).to_have_class(re.compile(r"\bhud-gizli\b"))
    sayfa.mouse.click(195, 400)
    expect(sayfa.locator("#readerView .reader-bar")).not_to_have_class(re.compile(r"\bhud-gizli\b"))
    expect(_sayfa_no(sayfa)).to_have_text(f"3 / {n}")  # orta dokunuş sayfa çevirmez


def test_konum_oranla_kaydedilir_ve_ayni_sayfaya_donulur(sayfa, monkeypatch):
    _okuyucu(sayfa, monkeypatch)
    n = _toplam(sayfa)
    for i in range(2, 4):
        sayfa.mouse.click(360, 400)
        expect(_sayfa_no(sayfa)).to_have_text(f"{i} / {n}")
    url = tohum.bolum_url("gumus-kule", 1)
    sayfa.wait_for_function(f"(JSON.parse(localStorage.getItem('novellink:scroll')) || {{}})['{url}'] > 0")
    oran = sayfa.evaluate(f"JSON.parse(localStorage.getItem('novellink:scroll'))['{url}']")
    assert abs(oran - 2 / n) < 1e-6, oran

    sayfa.reload()
    _bolumu_ac(sayfa)
    expect(_sayfa_no(sayfa)).to_have_text(f"3 / {n}")


def test_punto_degisince_okunan_paragraf_ekranda_kalir(sayfa, monkeypatch):
    _okuyucu(sayfa, monkeypatch)
    for _ in range(3):
        sayfa.mouse.click(360, 400)
    sayfa.wait_for_timeout(600)
    ilk_gorunen = """() => { const W = innerWidth;
        const p = [...document.querySelectorAll('#readerBody p[data-idx]')].find((p) =>
          [...p.getClientRects()].some((r) => r.left >= 0 && r.left < W));
        return p ? Number(p.dataset.idx) : null; }"""
    once = sayfa.evaluate(ilk_gorunen)
    _cubuklari_ac(sayfa)
    sayfa.locator("#settingsBtn").click()
    for _ in range(4):
        sayfa.locator("#fontPlus").click()
    sayfa.keyboard.press("Escape")
    sayfa.wait_for_timeout(400)
    gorunur = sayfa.evaluate(
        f"""() => {{ const p = document.querySelector('#readerBody p[data-idx="{once}"]');
            return [...p.getClientRects()].some((r) => r.right > 0 && r.left < innerWidth); }}"""
    )
    assert gorunur, once
    assert _hizali(sayfa)


def test_paragrafa_cift_dokunus_ingilizce_kartini_acar(sayfa, monkeypatch):
    _okuyucu(sayfa, monkeypatch)
    p = sayfa.locator("#readerBody article.chapter p[data-idx]").nth(1)
    kutu = p.bounding_box()
    x, y = 195, kutu["y"] + kutu["height"] / 2
    sayfa.mouse.click(x, y)
    sayfa.mouse.click(x, y)
    expect(sayfa.locator("#paragrafKarti")).to_be_visible()
    expect(sayfa.locator("#paragrafKartiMetin")).to_have_text(tohum.EN[1])
    expect(sayfa.locator("#paragrafKartiOneri button")).to_have_count(1)
    expect(sayfa.locator("#readerBody .source-line")).to_have_count(0)  # sayfanın içine bir şey girmez
    sayfa.locator("#paragrafKartiKapat").click()
    expect(sayfa.locator("#paragrafKarti")).to_be_hidden()


def test_son_sayfadan_sonra_sonraki_bolum_yeni_sayfada_baslar(sayfa, monkeypatch):
    _okuyucu(sayfa, monkeypatch)
    n = _toplam(sayfa)
    for _ in range(n - 1):
        sayfa.keyboard.press("ArrowRight")
        sayfa.wait_for_timeout(120)
    expect(sayfa.locator("#readerBody article.chapter")).to_have_count(2)
    sayfa.keyboard.press("ArrowRight")
    expect(sayfa.locator("#readerChapter")).to_have_text("Chapter 2")
    expect(_sayfa_no(sayfa)).to_have_text(re.compile(r"^1 / \d+$"))
    assert _hizali(sayfa)


def test_kaydirma_moduna_donulunce_ayni_yerde_kalir(sayfa, monkeypatch):
    _okuyucu(sayfa, monkeypatch)
    n = _toplam(sayfa)
    for i in range(2, 4):
        sayfa.mouse.click(360, 400)
        expect(_sayfa_no(sayfa)).to_have_text(f"{i} / {n}")
    _cubuklari_ac(sayfa)
    sayfa.locator("#settingsBtn").click()
    sayfa.locator("[data-duzen='kaydir']").click()
    sayfa.keyboard.press("Escape")
    expect(sayfa.locator("#readerView")).not_to_have_class(re.compile(r"\bsayfa-modu\b"))
    assert sayfa.evaluate("window.scrollY") > 300
    assert sayfa.evaluate("JSON.parse(localStorage.getItem('novellink:settings')).duzen") == "kaydir"
