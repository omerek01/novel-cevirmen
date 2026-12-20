# Kaydedilmiş model yanıtlarından kartları son kurallarla yeniden hesaplar (model çağrısı yok).
import json, sys
sys.path.insert(0, r"C:/Users/OMEREK/Desktop/PROJELER/gstack/novel-cevirmen/.worktrees/roman-baglam")
from app.core import turkce_eslesme

def katla(s):
    return s.replace("İ", "i").replace("I", "ı").casefold()

def kart(veri, kayit, eski, yeni, kelime):
    hedefler = [kayit["target"]] + [t for t, _ in kayit["ek"]]
    satirlar = []
    for d in veri.get("yeni") or []:
        no, kars = d.get("ornek"), (d.get("karsilik") or "").strip()
        if not kars or not isinstance(no, int) or not len(eski) < no <= len(eski) + len(yeni):
            continue
        o = yeni[no - len(eski) - 1]
        if any(turkce_eslesme.ayni_karsilik(kars, h) for h in hedefler):
            continue                                   # aynı kök: aynı anlam
        if katla(kars) in katla(kayit["kosul"]) or (kars == kelime and "ingilizce" in katla(kayit["kosul"])):
            continue                                   # eski serbest koşul bunu zaten söylüyor
        if kars == kelime and o["sinif"] == "artikelli":
            continue                                   # lakap ölçütü: artikelli geçiş lakap değildir
        if any(katla(kars) == katla(s["karsilik"]) for s in satirlar):
            continue
        satirlar.append(dict(ne_zaman=d.get("ne_zaman"), karsilik=kars, ornek=o))
    return satirlar

out = []
for l in open("anlam_nobeti_deneme2.out", encoding="utf-8"):
    if l.startswith("SONUC "):
        r = json.loads(l[6:])
        if "hata" not in r["yanit"]:
            r["kart"] = kart(r["yanit"], dict(target=r["target"], kosul=r["kosul"], ek=r["ek"]), r["eski"], r["yeni"], r["kelime"])
        out.append(r)
json.dump(out, open("anlam_nobeti_sonuc.json", "w", encoding="utf-8"), ensure_ascii=False)
for r in sorted(out, key=lambda r: (r["senaryo"], r["kelime"], r["tetik"]["bolum"])):
    if r["kart"]:
        print(f'{r["senaryo"][:8]} {r["kelime"]:10} {r["tetik"]["bolum"]:>5}: ' + " | ".join(f'{s["ne_zaman"]} → {s["karsilik"]} (b{s["ornek"]["bolum"]} {s["ornek"]["sinif"]})' for s in r["kart"]))
b = [r for r in out if r["senaryo"].startswith("bugünkü")]
print("bugünkü:", len(b), "tetik,", sum(1 for r in b if r["kart"]), "kart,", sum(1 for r in b if r["kart"] is None), "hata | koşulsuz:", sum(1 for r in out if r["senaryo"].startswith("koşulsuz")), "tetik")
