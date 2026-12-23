from ortak import *
from math import comb
from collections import Counter
ck={c["id"]:c for c in json.load(open("anahtar.json",encoding="utf8"))}
op=json.load(open("yargi_opus.json",encoding="utf8")); ne=[]
for k in(0,1):
    j=json.load(open(f"hnc{k}.json",encoding="utf8")); ne+=js(j["response"])["kararlar"]
def p(a,b):
    n=a+b; return 1.0 if not n else min(1,2*sum(comb(n,i) for i in range(max(a,b),n+1))/2**n)
for had,y in(("OPUS",op),("NEON",ne)):
    y={k["id"]:k for k in y}; print("==",had,len(y))
    for cift in("BT","CT","CB"):
        for grup in("OG","O","N","G","ONG"):
            l=[k for i,k in y.items() if ck[i]["cift"]==cift and ck[i]["ad"][0] in grup]
            if not l or grup=="OG": continue
            s=[]
            for al in("anlam","akicilik"):
                c=Counter(ck[k["id"]].get(k[al],"=") for k in l); a,b=c[cift[0]],c[cift[1]]; s.append(f"{al} {a}-{b} (eşit {c['=']}, p {p(a,b):.3f})")
            kay=Counter(ck[k["id"]].get(k.get("kayip"),"") for k in l); print(cift,{"ONG":"HEPSİ"}.get(grup,grup),len(l),*s,"açık hata:",{a:b for a,b in kay.items() if a})
