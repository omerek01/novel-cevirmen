"""Kalite şüphesi telefonda yalnız metinde işaretlenir; künye metinleri HTML olarak çalışmaz."""
import json
import re
import sqlite3

from core import cache, db
from playwright.sync_api import expect
import tohum


def test_kalite_suphesi_kunyede_gosterilmez_yalniz_metinde_isaretlenir(sayfa):
    # 2026-12-19, kullanıcı isteği: şüphe okura gösterilmez; okur gerekirse paragrafı kendisi yeniden çevirir.
    urller = tohum.kitap(bolum_sayisi=1)
    rapor = {"durum": "supheli", "denetlenen": 4, "onarilan": [], "supheli": [{"paragraf": 0, "tur": "dilbilgisi",
              "aciklama": "<script>hata</script> Cümle kuruluşu şüpheli.", "guven": .88}]}
    satir = cache.get_chapter(urller[0])
    # Kalite satırı künyenin süre bölümünde: süre kaydı olan (bugünkü) bölüm gibi kurulur.
    satir.update({"ceviri_kalitesi": rapor, "sure_dokumu": {
        "toplam_sn": 95.0, "asamalar": [{"ad": "ceviri", "etiket": "Çeviri", "sn": 95.0}], "modeller": []}})
    cache.save_chapter(urller[0], satir)
    sayfa.set_viewport_size({"width": 375, "height": 812})
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#chapterList .chapter-row").last.click()
    p = sayfa.locator("#readerBody p[data-idx='0']")
    expect(p).to_have_class("supheli-paragraf")
    expect(p).to_have_css("border-left-style", "dotted")
    expect(sayfa.locator("#readerBody p[data-idx='1']")).not_to_have_class("supheli-paragraf")
    kart = sayfa.locator("#readerBody .kunye").first
    expect(kart).not_to_have_class(re.compile("kunye-uyarili"))
    expect(kart.locator("summary")).not_to_contain_text("şüphe")
    kart.locator("summary").click()
    expect(kart).to_contain_text("Şüphelendiği 1 paragraf noktalı çizgiyle işaretli")
    expect(kart).not_to_contain_text("Cümle kuruluşu")
    for ad in ("Onarım önerisi al", "Yanlış alarm"):
        expect(kart.get_by_role("button", name=ad)).to_have_count(0)
    expect(kart.locator("script")).to_have_count(0)


def test_denetlenemeyen_bolum_okunur_ve_kunyede_soylenir(sayfa):
    urller = tohum.kitap(bolum_sayisi=1)
    rapor = {"surum": 2, "durum": "denetlenemedi", "neden": "<b>Kalite kontrolüne erişilemedi.</b>",
             "supheli": [], "onarilan": []}
    with sqlite3.connect(db.db_path()) as c:
        c.execute("UPDATE chapters SET ceviri_kalitesi=? WHERE url=?", (json.dumps(rapor), urller[0]))
    sayfa.set_viewport_size({"width": 375, "height": 812})
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#chapterList .chapter-row").last.click()
    kart = sayfa.locator("#readerBody .kunye").first
    expect(kart.locator("summary")).to_contain_text("kalite denetimi tamamlanamadı")
    kart.locator("summary").click()
    expect(kart).to_contain_text("kalite denetimi yapılamadı")
    expect(kart.locator("b")).to_have_count(0)
    assert sayfa.evaluate("document.documentElement.scrollWidth") <= 375
