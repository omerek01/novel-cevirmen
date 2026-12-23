"""Beş Türkçe cümle kuralı çeviri talimatında mı, cilalama turunda mı işe yarıyor? (2026-12-22)

Tek bölüm (Shadow Slave 2213), canlının çeviri modeli, kalite katmanı kapalı. Kollar:
  T0   canlının 2213 için gönderdiği istem ve aldığı ham yanıt (kayıttan; istek YOK)
  T0b  aynı istem yeniden: modelin kendi oynaması (Gemma temperature 1.0 ile çalışır)
  T1   aynı istem, talimata beş kural eklenmiş     T1b  ikinci örnek
  P0   T0'ın metnine bugünkü cilalama              P0b  ikinci örnek
  P1   T0'ın metnine cilalama + beş kural          P1b  ikinci örnek
Sunucu yalnız ham isteği atar; yanıt burada uygulamanın kendi yolundan geçer (`isle`).
Kurallar yucezerey/turkish-anti-ai-skill'den (MIT) uyarlandı.

  deney.py hazirla                       bölümü ve çeviri izini canlıdan SALT OKUNUR al
  deney.py kuru                          sahte yanıtla baştan sona koş, istekleri say
  deney.py kos --kol T0b,T1 --onayli N   gerçek istek; toplam N'yi geçemez
  deney.py olc                           sayımlar + kör karşılaştırma dosyası
  deney.py topla                         kör kararların özeti
Çıktılar roman metni içerir: ham/ git'e eklenmez.
"""
from __future__ import annotations

import argparse
import atexit
import functools
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BURASI = Path(__file__).resolve().parent
KOK = BURASI.parents[1]
HAM = BURASI / "ham"
GECICI = tempfile.mkdtemp(prefix="bes-kural-")
atexit.register(shutil.rmtree, GECICI, True)
sys.path[:0] = [str(KOK / "scripts"), str(KOK / "app")]
import anlam_kiyas as ak  # noqa: E402

# Canlının bayrakları; `kuru` talimatın canlıda gönderilenle aynı olduğunu doğrular.
os.environ.update(ak.KOLLAR["L"], CEVIRI_ISTEM_KURALLARI="1", NOVEL_DB_PATH=GECICI + "/deney.db",
                  SOZLUK_DOGRULAMA="0", CEVIRI_KALITE="0")
from core import ceviri_cilala as cc, translate as t  # noqa: E402

BOLUM = 2213
MODEL = "openrouter/google/gemma-4-31b-it"  # 2213'ü canlıda ilk çeviren model
KOLLAR = ("T0", "T0b", "T1", "T1b", "P0", "P0b", "P1", "P1b")
CIFTLER = {"T1:T0": (("T1", "T0"), ("T1b", "T0b")), "P1:P0": (("P1", "P0"), ("P1b", "P0b")),
           "T0b:T0": (("T0b", "T0"),), "P1:T0": (("P1", "T0"),)}
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=12",
       "-i", str(Path.home() / ".ssh/novellink_aws"), ak.SUNUCU]

KURAL_CEVIRI = (
    "- TÜRKÇE CÜMLE KURULUŞU (anlamı değiştirmeden, doğal durduğu yerde):\n"
    "  1) Aynı öznenin art arda eylemlerini hep 've' ile sıralama; -ıp, -ınca, -arak, -dıkça, -madan "
    "gibi eklerle bağla. Özneler farklıysa ya da olumsuzluk öteki eyleme yayılıp anlamı değiştirecekse "
    "böyle bağlama.\n"
    "  2) Yeni ya da vurgulanan bilgiyi yüklemin hemen önüne koy, bağlamdan bilineni başa al.\n"
    "  3) Bir ismin önüne ikiden fazla iç içe yan cümle yığma; cümleyi böl.\n"
    "  4) his/her/its own karşılığı gereksiz 'kendi'yi yazma; karşıtlık ya da vurgu taşıyorsa bırak.\n"
    "  5) 'What made it possible was X' ve 'It was X that...' kalıplarını '... şey X'ti' diye kopyalama; "
    "X'i yüklemin önüne al ('Bunu X mümkün kıldı').\n"
)
KURAL_CILA = (
    "- Aynı öznenin eylemlerini art arda \"ve\" ile sıralayan cümleler: -ıp, -ınca, -arak, -dıkça, -madan\n"
    "  gibi eklerle bağla. Özneler farklıysa ya da olumsuzluk öteki eyleme yayılacaksa dokunma.\n"
    "- Yeni ya da vurgulanan bilginin yüklemden uzak kaldığı cümleler: onu yüklemin hemen önüne al.\n"
    "- Bir ismin önüne ikiden fazla iç içe yan cümle yığan cümleler: cümleyi böl.\n"
    "- \"his/her/its own\" karşılığı gereksiz \"kendi\" (karşıtlık ya da vurgu taşıyorsa bırak).\n"
    "- \"... şey X'ti\" diye kopyalanmış İngilizce vurgu kalıbı: X'i yüklemin önüne al (\"Bunu X mümkün kıldı\").\n"
)
CILA_CAPASI = "- Tırnak ve kesme işaretlerinin yanlış kullanımı.\n"
CILA_TALIMATI, _cilala, _sayac = cc.TALIMAT, cc.cilala, itertools.count()

# `ak._HAZIRLA`nın ardına eklenir (aynı salt okunur bağlantı `c`): canlının gerçek çağrısı.
IZ_OKU = r'''
r = c.execute("select zaman, veri from ceviri_izleri where url like ? order by zaman desc limit 1",
              ('%' + p['kitap'] + '%chapter-' + str(p['bolumler'][0]) + '%',)).fetchone()
v = json.loads(r['veri']); q = next(q for q in v['cagrilar'] if q['asama'] == 'ceviri')
print(json.dumps({'zaman': r['zaman'], 'model': q['model'], 'sistem': q['sistem'], 'istem': q['istem'],
    'yanit': q['yanit'], 'bitis': q['finish_reason'][0],
    'ara_metin': next(a['metin'] for a in v['asamalar'] if a['asama'] == 'eski_onarimlar_sonrasi')}, ensure_ascii=True))
'''

UZAK = r'''
import contextlib, json, os, re, shutil, signal, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
p = json.loads(YUK); tmp = tempfile.mkdtemp(prefix="bes-kural-")
def kes(*a):  # `timeout` kesince beklemeden çık, geçici klasörü bırakma
    shutil.rmtree(tmp, ignore_errors=True); os._exit(124)
signal.signal(signal.SIGTERM, kes)
try:
    if p["sahte"] is None:
        from dotenv import load_dotenv
        load_dotenv("/home/OMEREK/novel-cevirmen/.env")
    os.environ["NOVEL_DB_PATH"] = tmp + "/deney.db"
    sys.path.insert(0, p["app"])
    from core import translate as t
    if p["sahte"] is not None:  # prova: aynı HTTP yolu, bu bilgisayardaki sahte uca
        os.environ["OPENROUTER_API_KEY"], t.OPENROUTER_URL = "sahte", p["sahte"]
    yerel, akis = threading.local(), t.httpx.stream
    @contextlib.contextmanager
    def izlenen(*a, **k):  # `_akisli_uret` yanıtı veren sağlayıcıyı ve tutarı atıyor
        with akis(*a, **k) as y:
            hepsi = y.iter_lines
            def satirlar():
                for s in hepsi():
                    for ad, d in (("saglayici", r'"provider":\s*"([^"]+)"'), ("dolar", r'"cost":\s*([\d.eE+-]+)')):
                        m = re.search(d, s)
                        if m: yerel.v[ad] = m[1]
                    yield s
            y.iter_lines = satirlar
            yield y
    t.httpx.stream = izlenen
    def iste(i):  # kol başına TEK HTTP isteği: tekrar ve yedek model katmanı atlanır
        s = {"kol": i["kol"]}; yerel.v = {}; bas = time.monotonic()
        try:
            r = t._akisli_uret(p["model"], i["istem"], i["sistem"], t.MAX_OUTPUT_TOKENS); u = r.usage_metadata
            s.update(yanit=r.text, bitis=r.finish_reason, giris=u and u.prompt_token_count, cikis=u and u.candidates_token_count)
        except Exception as e:
            s["hata"] = type(e).__name__ + ": " + str(e)[:200]
        return {**s, **yerel.v, "saniye": round(time.monotonic() - bas, 1)}
    with ThreadPoolExecutor(8) as ex:
        for f in as_completed([ex.submit(iste, i) for i in p["istekler"]]):
            print("@@" + json.dumps(f.result()), flush=True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
'''


def oku(ad):
    return json.loads((HAM / ad).read_text(encoding="utf-8"))


def satirlar(ad):
    yol = HAM / ad
    return [json.loads(s) for s in yol.read_text(encoding="utf-8").splitlines() if s.strip()] if yol.exists() else []


def ekle(ad, *kayitlar):
    with open(HAM / ad, "a", encoding="utf-8") as f:
        f.writelines(json.dumps(k, ensure_ascii=False) + "\n" for k in kayitlar)


def isle(kol: str, yanit: dict | None = None) -> dict:
    """Ham yanıtı uygulamanın kendi `translate_chapter` yolundan geçirir; İSTEK ATMAZ.

    P kolunda çeviri yanıtı T0'ınkidir, `yanit` cilalama cevabıdır (None: yalnız istem yakalanır).
    Onarım turlarının açacağı ek istekler bütün kollarda engellenir ve sayılır."""
    x, canli = oku("veri.json"), oku("canli.json")
    cila = kol[0] == "P"
    os.environ["CEVIRI_CILALA"] = "1" if cila else "0"
    cc.TALIMAT = CILA_TALIMATI.replace(CILA_CAPASI, KURAL_CILA + CILA_CAPASI, 1) if kol[:2] == "P1" else CILA_TALIMATI
    k: dict = {"engellenen": 0}
    sira = [canli if cila else yanit]

    def sahte(model, user, system, max_tokens):
        if system == cc.TALIMAT:
            k["istem"], y = {"sistem": system, "istem": user}, yanit
        else:
            y = sira.pop() if sira else None
        if y is None:
            k["engellenen"] += 1
            raise t._KodluHata(404, "deney: ek istek yok")
        return t._MetinYanit(y["yanit"], y["bitis"], {})

    def izle(*a):
        k["metrik"] = _cilala(*a)
        return k["metrik"]

    t._akisli_uret, cc.cilala = sahte, izle
    r = t.translate_chapter(x["source"], "", glossary=x["glossary"], kosullar=x.get("conditions") or {},
                            models=(MODEL,), prev_context=x.get("prev_context") or "", bolum_no=BOLUM,
                            book_slug=x["book_slug"], bolum_url=f"{x['url']}#{kol}-{next(_sayac)}",
                            onceki_bolum=x.get("previous"), bellek_havuzu=[])
    return {**k, "tr": r["translation"].split("\n\n"), "en": (r["source"] or "").split("\n\n")}


@functools.cache
def istem(kol: str) -> dict:
    """Kolun modele gidecek talimatı ve istemi; ikinci örnek (`b`) aynı istemi kullanır: `istem(kol[:2])`."""
    if kol[0] == "P":
        return isle(kol)["istem"]
    c = oku("canli.json"); s = c["sistem"]
    if kol == "T1":
        s = s.replace(t._JSON_CAPASI, KURAL_CEVIRI + t._JSON_CAPASI, 1)
    return {"sistem": s, "istem": c["istem"]}


def gonder(kollar, sahte: str | None = None) -> list[dict]:
    """Kol başına tek ham istek: sunucudan gerçeğe, `sahte` (URL) verilince bu bilgisayardan ona."""
    yuk = {"model": MODEL, "sahte": sahte, "app": ak.UZAK_APP if sahte is None else str(KOK / "app"),
           "istekler": [{"kol": k, **istem(k[:2])} for k in kollar]}
    komut = ([*SSH, "cd ~/novel-cevirmen && nice -n 15 timeout 200 .venv/bin/python -"] if sahte is None
             else [sys.executable, "-"])
    r = subprocess.run(komut, input=("YUK = " + repr(json.dumps(yuk)) + "\n" + UZAK).encode(),
                       capture_output=True, timeout=260)
    if r.returncode:
        print(f"çıkış {r.returncode}:", r.stderr.decode("utf-8", "replace")[-400:])
    return [json.loads(s[2:]) for s in r.stdout.decode().splitlines() if s.startswith("@@")]


def hazirla(a):
    yuk = {"kitap": "shadow-slave", "bolumler": [BOLUM], "havuz": 0}
    betik = "YUK = " + repr(json.dumps(yuk)) + "\n" + ak._sabitle(ak._HAZIRLA + IZ_OKU)
    r = subprocess.run([*SSH, "cd ~/novel-cevirmen && timeout 60 .venv/bin/python -"], input=betik.encode(),
                       capture_output=True, timeout=90, check=True)
    HAM.mkdir(exist_ok=True)
    for ad, satir in zip(("veri.json", "canli.json"), r.stdout.decode().strip().splitlines(), strict=True):
        (HAM / ad).write_text(json.dumps(json.loads(satir), ensure_ascii=False), encoding="utf-8")
    x, c = oku("veri.json"), oku("canli.json")
    print(BOLUM, "paragraf:", x["source"].count("\n\n") + 1, "sözlük:", len(x["glossary"]), "iz modeli:", c["model"])


def sahte_uc(yanit: str):
    """OpenRouter'ın akış biçimiyle yanıt veren yerel uç; gelen gövdeleri `alinan`a yazar."""
    alinan = []

    class Uc(BaseHTTPRequestHandler):
        def do_POST(self):
            alinan.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            orta = len(yanit) // 2
            olaylar = [{"provider": "SahteUc", "choices": [{"delta": {"content": yanit[:orta]}}]},
                       {"provider": "SahteUc", "choices": [{"delta": {"content": yanit[orta:]}, "finish_reason": "stop"}]},
                       {"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 22, "cost": 0.0033}}]
            govde = "".join(f"data: {json.dumps(o)}\n\n" for o in olaylar) + "data: [DONE]\n\n"
            self.send_response(200)
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde.encode())

        def log_message(self, *a):
            pass

    uc = ThreadingHTTPServer(("127.0.0.1", 0), Uc)
    threading.Thread(target=uc.serve_forever, daemon=True).start()
    return uc, alinan


def kuru(a):
    canli = oku("canli.json"); kollar = KOLLAR[1:]
    assert canli["model"] == MODEL and canli["bitis"] == "STOP"
    assert t.sistem_talimati() == canli["sistem"], "bayraklar canlıdakiyle aynı değil"
    t0 = isle("T0", canli)
    assert t0["tr"] == canli["ara_metin"] and len(t0["tr"]) == len(t0["en"]), "yerel yol canlının ara metnini üretmiyor"
    for taban, kural_kolu, kural in (("T0", "T1", KURAL_CEVIRI), ("P0", "P1", KURAL_CILA)):
        e, y = istem(taban), istem(kural_kolu)
        assert kural in y["sistem"] and y["sistem"].replace(kural, "", 1) == e["sistem"] and y["istem"] == e["istem"]
    # Bozuk yanıt (bir paragraf İngilizce kalmış): onarım yeni istek açamaz, metin yine döner.
    y = json.loads(canli["yanit"]); par = re.split(r"\n\n(?=\[\[\d+\]\])", y["translation"])
    par[4] = "[[5]] " + t0["en"][4]
    bozuk = isle("T0b", {"yanit": json.dumps({**y, "translation": "\n\n".join(par)}), "bitis": "STOP"})
    assert bozuk["engellenen"] >= 1 and bozuk["tr"][4] == t0["en"][4] and bozuk["tr"][5] == t0["tr"][5]
    i = next(i for i, s in enumerate(t0["tr"]) if " ve " in s); yeni = t0["tr"][i].replace(" ve ", ", ", 1)
    p1 = isle("P1", {"yanit": json.dumps({"paragraflar": [{"n": i, "tr": yeni}]}), "bitis": "STOP"})
    assert p1["tr"][i] == yeni and p1["metrik"]["degisen"] == 1
    try:
        kos(argparse.Namespace(kol="T0b", onayli=len(satirlar("istekler.jsonl"))))
        raise AssertionError("onay sınırı çalışmıyor")
    except SystemExit:
        pass
    uc, alinan = sahte_uc(canli["yanit"])
    gelen = gonder(kollar, sahte=f"http://127.0.0.1:{uc.server_port}/")
    uc.shutdown()
    assert sorted(g["kol"] for g in gelen) == sorted(kollar)
    for g in gelen:
        assert (g["yanit"], g["bitis"], g["saglayici"], g["dolar"], g["giris"], g["cikis"]) == (
            canli["yanit"], "STOP", "SahteUc", "0.0033", 11, 22), g["kol"]
    assert sorted(tuple(m["content"] for m in g["messages"]) for g in alinan) == sorted(
        (istem(k[:2])["sistem"], istem(k[:2])["istem"]) for k in kollar), "giden istem kolun istemi değil"
    assert {g["model"] for g in alinan} == {MODEL.removeprefix("openrouter/")}
    for k in kollar:
        m = istem(k[:2]); print(k, "talimat", len(m["sistem"]), "istem", len(m["istem"]), "karakter")
    print("bozuk yanıtta engellenen ek istek:", bozuk["engellenen"], "\nTOPLAM İSTEK:", len(alinan))


def kos(a):
    kollar = a.kol.split(","); var = {s["kol"] for s in satirlar("yanitlar.jsonl") if s.get("yanit")}
    if not set(kollar) <= set(KOLLAR[1:]) - var:
        raise SystemExit(f"Bilinmeyen ya da yanıtı alınmış kol: {a.kol} (alınan: {sorted(var)})")
    atilan = len(satirlar("istekler.jsonl"))
    if atilan + len(kollar) > a.onayli:
        raise SystemExit(f"Onaylanan {a.onayli} istek aşılır (atılan {atilan}, istenen {len(kollar)}).")
    ekle("istekler.jsonl", *({"kol": k} for k in kollar))  # istekten ÖNCE: yarıda kesilen iş de sayılır
    for s in gonder(kollar):
        ekle("yanitlar.jsonl", s)
        print({k: (len(v) if k == "yanit" else v) for k, v in s.items()}, flush=True)


def olc(a):
    x = oku("veri.json")
    Y = {"T0": oku("canli.json"), **{s["kol"]: s for s in satirlar("yanitlar.jsonl") if s.get("yanit")}}
    S = {k: isle(k, Y[k]) for k in KOLLAR if k in Y}
    en = S["T0"]["en"]
    # shortcut: sözcük sonuna bakan kaba sayım; kolları kıyaslamaya yeter, dil ölçümü sayılmaz.
    say = lambda d, m: len(re.findall(d, m, re.I))
    ulac = r"\b(?!(?:sahip|garip|rakip|takip|galip|olarak)\b)\w{2,}(?:[ıiuü]p|[ıiuü]nc[ae]|[ae]r[ae]k|m[ae]d[ae]n)\b"
    print("| Kol | sözcük | ve/1000 | ulaç/1000 | kendi/1000 | 'şey …ydi' | 25+ sözcüklü cümle | T0'dan farklı par. "
          "| sözlük ihlali | İngilizce kalıntı | engellenen istek | cilalama |\n|---|" + "---:|" * 10 + "---|")
    for k, s in S.items():
        assert len(s["tr"]) == len(en), f"{k}: paragraf sayısı tutmuyor"
        m = "\n\n".join(s["tr"]); w = say(r"\w+", m); mt = s.get("metrik") or {}
        print(f"| {k} | {w} | {1000 * say(r'\bve\b', m) / w:.1f} | {1000 * say(ulac, m) / w:.1f} | "
              f"{1000 * say(r'\bkendi\w*', m) / w:.1f} | {say(r'\bşey(?:i|in|ler)?\b[^.!?]{1,60}?(?:y?[dt][ıiuü]|d[ıiuü]r)\b[.!?]', m)} | "
              f"{sum(say(r'\w+', c) >= 25 for c in re.split(r'(?<=[.!?…])\s+', m))} | "
              f"{sum(ak._normal(p) != ak._normal(q) for p, q in zip(s['tr'], S['T0']['tr']))} | "
              f"{len(t.sozluk_ihlali_paragraflari(x['glossary'], s['tr'], en, x.get('conditions') or {}))} | "
              f"{len(t.ingilizce_kalinti(s['tr'], en, x['glossary']))} | {s['engellenen']} | "
              f"{mt.get('durum', '')} {mt.get('degisen', '')} {mt.get('geri_alinan', '')} |")
    rng = random.Random(BOLUM); madde = []
    for ad, ornekler in CIFTLER.items():
        for k1, k2 in ornekler:
            if k1 not in S or k2 not in S:
                continue
            for i, (p1, p2) in enumerate(zip(S[k1]["tr"], S[k2]["tr"]), 1):
                if ak._normal(p1) != ak._normal(p2):
                    ters = rng.random() < 0.5
                    madde.append(({"p": i, "X": p2 if ters else p1, "Y": p1 if ters else p2},
                                  {"cift": ad, "kollar": [k1, k2], "p": i, "birinci": "Y" if ters else "X"}))
    rng.shuffle(madde)
    yaz = lambda ad, v: (HAM / ad).write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    yaz("metinler.json", {"en": en, **{k: v["tr"] for k, v in S.items()}})
    yaz("kaynak.json", [{"p": i, "en": e} for i, e in enumerate(en, 1)])
    yaz("kor.json", [{"id": i, **m} for i, (m, _) in enumerate(madde)])
    yaz("anahtar.json", [q for _, q in madde])
    print("\nkör madde:", len(madde))


def topla(a):
    anahtar = oku("anahtar.json"); yargi = {y["id"]: y for y in oku("yargi.json")}
    if set(yargi) != set(range(len(anahtar))):
        raise SystemExit(f"Yargı maddeleri tutmuyor: {sorted(set(range(len(anahtar))) ^ set(yargi))}")
    print("| Çift (a:b) | Boyut | a kazandı | b kazandı | eşit | p |\n|---|---|---:|---:|---:|---:|")
    for cift in CIFTLER:
        for boyut in ("anlam", "akicilik"):
            k = []
            for i, q in enumerate(anahtar):
                if q["cift"] == cift:
                    v = yargi[i][boyut]; assert v in ("X", "Y", "esit"), (i, v)
                    k.append("esit" if v == "esit" else "a" if v == q["birinci"] else "b")
            print(f"| {cift} | {boyut} | {k.count('a')} | {k.count('b')} | {k.count('esit')} | "
                  f"{ak.isaret_testi(k.count('a'), k.count('b')):.3f} |")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = p.add_subparsers(dest="komut", required=True)
    for ad, f in (("hazirla", hazirla), ("kuru", kuru), ("olc", olc), ("topla", topla)):
        alt.add_parser(ad).set_defaults(f=f)
    k = alt.add_parser("kos"); k.add_argument("--kol", required=True); k.add_argument("--onayli", type=int, required=True)
    k.set_defaults(f=kos)
    a = p.parse_args(); a.f(a)
