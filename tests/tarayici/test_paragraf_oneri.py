"""Okuyucuda paragraf önerisi (Ö2/Ö4, kabul/atla) ve künyede sözlük damgası (Ö3).

Öneri ucu model çağırdığı için `page.route` ile taklit edilir; kaydetme GERÇEK uçtur
(sunucu metni değiştirir, okuyucu bölümü tazeler)."""
import json
import sqlite3

from core import db, glossary
from playwright.sync_api import expect
import tohum


def _hazirla(sayfa):
    urller = tohum.kitap(bolum_sayisi=1)
    url = urller[0]
    with sqlite3.connect(db.db_path()) as c:
        slug, tr = c.execute("SELECT book_slug, translation FROM chapters WHERE url=?",
                             (url,)).fetchone()
        c.execute(
            "UPDATE chapters SET ceviri_kalitesi=?, sozluk_damgasi=? WHERE url=?",
            (json.dumps({"durum": "supheli", "supheli": [
                {"paragraf": 0, "tur": "anlam", "aciklama": "deneme şüphesi"}]}),
             json.dumps({"Silver Tower": "Eski Kule"}), url))
    glossary.set_term(slug, "Silver Tower", "Gümüş Kule")
    return url, tr.split("\n\n")


def _oneri_taklidi(sayfa, mevcut, aday):
    def cevap(route):
        govde = json.loads(route.request.post_data)
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "sira": govde["sira"], "mevcut": mevcut[govde["sira"]], "aday": aday,
            "model": "deneme", "kalan": [], "mod": govde["mod"]}))
    sayfa.route("**/api/chapter/paragraf/oneri", cevap)


def _bolumu_ac(sayfa):
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#chapterList .chapter-row").last.click()
    expect(sayfa.locator("#readerBody p[data-idx='0']")).to_be_visible()


def test_kunyeden_onarim_onerisi_kabul_edilince_paragraf_degisir(sayfa):
    url, tr = _hazirla(sayfa)
    _oneri_taklidi(sayfa, tr, "Onarılmış deneme paragrafı.")
    _bolumu_ac(sayfa)
    kart = sayfa.locator("#readerBody .kunye").first
    expect(kart.locator("summary")).to_contain_text("1 terim bu çeviriden sonra değişti")
    kart.locator("summary").click()
    expect(kart.locator(".kunye-damga-liste li")).to_have_text(
        "Silver Tower: “Eski Kule” → “Gümüş Kule”")
    kart.get_by_role("button", name="Onarım önerisi al").click()
    panel = kart.locator(".paragraf-oneri-panel")
    expect(panel.locator(".aday p")).to_have_text("Onarılmış deneme paragrafı.")
    expect(panel.locator(".mevcut p")).to_have_text(tr[0])
    panel.get_by_role("button", name="Kabul et").click()
    expect(sayfa.locator("#readerBody p[data-idx='0']")).to_contain_text(
        "Onarılmış deneme paragrafı.")
    with sqlite3.connect(db.db_path()) as c:
        yeni = c.execute("SELECT translation FROM chapters WHERE url=?", (url,)).fetchone()[0]
    assert yeni.split("\n\n")[0] == "Onarılmış deneme paragrafı."
    assert sayfa.evaluate("document.documentElement.scrollWidth") <= 390



def test_kunyedeki_suphe_paragrafi_gosterir_ve_metne_goturur(sayfa):
    # 2026-12-14: okur önerinin hangi paragrafta olduğunu görmeden doğruluğunu anlayamıyordu.
    url, tr = _hazirla(sayfa)
    with sqlite3.connect(db.db_path()) as c:
        en = c.execute("SELECT source_text FROM chapters WHERE url=?", (url,)).fetchone()[0]
    _bolumu_ac(sayfa)
    expect(sayfa.locator("#readerBody p[data-idx='0']")).to_have_class("supheli-paragraf")
    expect(sayfa.locator("#readerBody p[data-idx='1']")).not_to_have_class("supheli-paragraf")
    kart = sayfa.locator("#readerBody .kunye").first
    kart.locator("summary").click()
    kutu = kart.locator(".suphe-paragraf")
    expect(kutu.locator(".suphe-tr")).to_have_text(tr[0])
    kutu.get_by_role("button", name="İngilizcesi").click()
    expect(kutu.locator(".suphe-en")).to_have_text(en.split("\n\n")[0].strip())
    kutu.get_by_role("button", name="Metinde göster").click()
    expect(sayfa.locator("#readerBody p[data-idx='0']")).to_have_class("supheli-paragraf suphe-flas")
    assert sayfa.evaluate("document.documentElement.scrollWidth") <= 390

def test_onay_bekleyen_terim_soylenir_ve_onaylaninca_yeniden_istenir(sayfa):
    # Tutulan kayıt prompt'a girmez (canlı vaka 1978: Pièce de Résistance → "Başyapıt");
    # öneri bunu söyler, düğme kaydı GERÇEK uçla onaylar ve öneriyi yeniden ister.
    url, tr = _hazirla(sayfa)
    with sqlite3.connect(db.db_path()) as c:
        slug = c.execute("SELECT book_slug FROM chapters WHERE url=?", (url,)).fetchone()[0]
        c.execute("UPDATE glossary SET durum='tutuldu', inceleme='bekliyor' WHERE book_slug=? AND source=?",
                  (slug, "Silver Tower"))
    istekler = []

    def cevap(route):
        govde = json.loads(route.request.post_data)
        istekler.append(govde)
        bekleyen = [] if len(istekler) > 1 else [{"source": "Silver Tower", "target": "Gümüş Kule"}]
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "sira": govde["sira"], "mevcut": tr[govde["sira"]], "aday": f"Öneri {len(istekler)}.",
            "model": "deneme", "kalan": [], "mod": govde["mod"], "slug": slug, "bekleyen": bekleyen}))
    sayfa.route("**/api/chapter/paragraf/oneri", cevap)
    _bolumu_ac(sayfa)
    sayfa.locator("#readerBody p[data-idx='1']").dblclick()
    kaynak = sayfa.locator("#readerBody .paragraf-oneri-kaynak").first
    kaynak.get_by_role("button", name="Bu paragrafı yeniden çevir").click()
    kutu = kaynak.locator(".paragraf-oneri-bekleyen")
    expect(kutu).to_contain_text("Onay bekleyen terim bu çeviriye girmedi: Silver Tower → Gümüş Kule")
    dugme = kutu.get_by_role("button", name="Onayla ve yeniden çevir")
    assert dugme.bounding_box()["height"] >= 44
    dugme.click()
    expect(kaynak.locator(".paragraf-oneri-panel .aday p")).to_have_text("Öneri 2.")
    expect(kutu).to_have_count(0)
    with sqlite3.connect(db.db_path()) as c:
        assert c.execute("SELECT durum, inceleme FROM glossary WHERE book_slug=? AND source=?",
                         (slug, "Silver Tower")).fetchone() == (None, "onaylandi")
    assert sayfa.evaluate("document.documentElement.scrollWidth") <= 390


def test_kaynak_satirindan_yeniden_ceviri_atlaninca_metin_degismez(sayfa):
    url, tr = _hazirla(sayfa)
    _oneri_taklidi(sayfa, tr, "Bambaşka bir çeviri.")
    _bolumu_ac(sayfa)
    p = sayfa.locator("#readerBody p[data-idx='1']")
    p.dblclick()
    expect(sayfa.locator("#readerBody .source-line").first).to_have_text(tohum.EN[1])
    kaynak = sayfa.locator("#readerBody .paragraf-oneri-kaynak").first
    kaynak.get_by_role("button", name="Bu paragrafı yeniden çevir").click()
    panel = kaynak.locator(".paragraf-oneri-panel")
    expect(panel.locator(".aday p")).to_have_text("Bambaşka bir çeviri.")
    expect(panel.locator(".mevcut")).to_have_count(0)  # paragraf zaten görünüyor
    panel.get_by_role("button", name="Atla").click()
    expect(panel).to_have_count(0)
    expect(p).to_have_text(tr[1])
    p.dblclick()  # ikinci çift dokunuş kaynakla birlikte öneri düğmesini de kapatır
    expect(sayfa.locator("#readerBody .paragraf-oneri-kaynak")).to_have_count(0)
    with sqlite3.connect(db.db_path()) as c:
        assert c.execute("SELECT translation FROM chapters WHERE url=?",
                         (url,)).fetchone()[0].split("\n\n")[1] == tr[1]


def test_yanlis_alarm_supheyi_kunyeden_dusurur(sayfa):
    from core import kalip_kurali
    url, _ = _hazirla(sayfa)
    _bolumu_ac(sayfa)
    kart = sayfa.locator("#readerBody .kunye").first
    kart.locator("summary").click()
    dugme = kart.get_by_role("button", name="Yanlış alarm")
    expect(dugme).to_be_visible()
    assert dugme.bounding_box()["height"] >= 44
    dugme.click()
    expect(sayfa.locator("#bildirim")).to_contain_text("Yanlış alarm kaydedildi")
    expect(sayfa.locator("#readerBody .kunye").first.get_by_role("button", name="Yanlış alarm")).to_have_count(0)
    # Düğmenin "Kaydediliyor…" olması yetmez: künye yeniden çizilmeli, şüphe metni gitmeli (2170 vakası).
    expect(sayfa.locator("#readerBody .kunye").first).not_to_contain_text("deneme şüphesi")
    with sqlite3.connect(db.db_path()) as c:
        kalite = json.loads(c.execute("SELECT ceviri_kalitesi FROM chapters WHERE url=?", (url,)).fetchone()[0])
        slug = c.execute("SELECT book_slug FROM chapters WHERE url=?", (url,)).fetchone()[0]
    assert kalite["supheli"] == [] and kalite["durum"] == "denetlendi"
    assert kalip_kurali.geri_bildirim(slug)["yanlis_alarmlar"][0]["aciklama"] == "deneme şüphesi"


def test_oneri_yanlis_nedenle_kaydedilir_ve_kabul_sonrasi_kendiliginden_kural(sayfa):
    from core import kalip_kurali
    url, tr = _hazirla(sayfa)
    _oneri_taklidi(sayfa, tr, "Hatalı öneri metni burada.")
    _bolumu_ac(sayfa)
    kart = sayfa.locator("#readerBody .kunye").first
    kart.locator("summary").click()
    kart.get_by_role("button", name="Onarım önerisi al").click()
    panel = kart.locator(".paragraf-oneri-panel")
    panel.get_by_role("button", name="Öneri yanlış").click()
    panel.get_by_label("Neden yanlış? (isteğe bağlı)").fill("anlam ters dönmüş")
    panel.get_by_role("button", name="Yanlış olarak kaydet").click()
    expect(sayfa.locator("#bildirim")).to_contain_text("ders olur")
    expect(kart.locator(".paragraf-oneri-panel")).to_have_count(0)
    with sqlite3.connect(db.db_path()) as c:
        slug = c.execute("SELECT book_slug FROM chapters WHERE url=?", (url,)).fetchone()[0]
    assert kalip_kurali.geri_bildirim(slug)["dersler"] == ["anlam ters dönmüş"]

    sayfa.route("**/api/kalip/otomatik", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps({
            "kaydedildi": True, "id": 77, "slug": slug, "duzeltilecek": 2,
            "kural": {"desen": "x", "gerekli": ["y"], "yasak": [], "aciklama": "Deneme kuralı."}})))
    silinen = []
    sayfa.route("**/kurallar/77", lambda route: (silinen.append(route.request.method),
                                                route.fulfill(status=200, body="{}")))
    kart.get_by_role("button", name="Onarım önerisi al").click()
    kart.locator(".paragraf-oneri-panel").get_by_role("button", name="Kabul et").click()
    bildirim = sayfa.locator("#bildirim")
    expect(bildirim).to_contain_text("Kural eklendi: Deneme kuralı. · 2 eski yer düzeltiliyor")
    bildirim.get_by_role("button", name="GERİ AL").click()
    expect(bildirim).to_contain_text("Kural kaldırıldı.")
    assert silinen == ["DELETE"]


def test_ceviri_kurallari_ekrani_listeler_ve_iki_dokunusla_siler(sayfa):
    from core import kalip_kurali
    tohum.kitap(bolum_sayisi=1)
    slug = "gumus-kule"
    kalip_kurali.geri_bildirim_ekle(slug, "yanlis_alarm", "Anvil of Valor", "Valor'lu Anvil", "özel ad")
    kalip_kurali.geri_bildirim_ekle(slug, "yanlis_oneri", "He nodded.", "Başını salladı.", "anlam kaydı")
    sayfa.goto(sayfa.taban + "/")
    sayfa.locator("#shelves .spine[data-slug]").first.click()
    sayfa.locator("#bookMore > summary").click()
    sayfa.locator("#kurallarBtn").click()
    modal = sayfa.locator("#kurallarModal")
    expect(modal).to_be_visible()
    expect(modal.locator(".kurallar-bolum")).to_have_count(3)
    expect(modal.locator(".kurallar-bolum").nth(0).locator(".kurallar-kalem")).to_have_count(3)
    expect(modal.locator(".kurallar-etiket").first).to_have_text("Bütün kitaplarda geçerli")
    alarm = modal.locator(".kurallar-bolum").nth(1)
    expect(alarm.locator(".kurallar-kaynak")).to_have_text("Anvil of Valor")
    sil = alarm.locator(".kurallar-sil")
    sil.click()
    expect(sil).to_have_text("Emin misin? Sil")
    assert kalip_kurali.geri_bildirim(slug)["yanlis_alarmlar"]
    sil.click()
    expect(alarm.locator(".kurallar-kalem")).to_have_count(0)
    expect(alarm.locator(".kurallar-bos")).to_be_visible()
    expect(alarm.locator(".kurallar-sayi")).to_have_text("(0)")
    assert kalip_kurali.geri_bildirim(slug)["yanlis_alarmlar"] == []
    sayfa.screenshot(path=r"C:\Users\OMEREK\AppData\Local\Temp\claude\s\274263934749\scratchpad\kurallar_ekrani.png")


def test_ingilizce_eslesmesi_yoksa_sessizce_yeniden_cevrilmez_sorulur(sayfa):
    # 2167: kaynak istemek bölümü 3,5 dk yeniden çevirip okunan metni değiştiriyordu.
    url, tr = _hazirla(sayfa)
    with sqlite3.connect(db.db_path()) as c:
        c.execute("UPDATE chapters SET source_text=NULL WHERE url=?", (url,))
    yenileme = []
    sayfa.on("request", lambda r: yenileme.append(r.url) if "refresh=1" in r.url else None)
    _bolumu_ac(sayfa)
    sayfa.locator("#readerBody p[data-idx='1']").dblclick()
    expect(sayfa.locator("#readerBody .source-empty")).to_contain_text("İngilizce eşleşmesi yok")
    expect(sayfa.get_by_role("button", name="Bölümü yeniden çevir")).to_be_visible()
    expect(sayfa.locator("#readerBody p[data-idx='1']")).to_have_text(tr[1])
    assert yenileme == []
