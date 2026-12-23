from cumle import *
r=json.load(open("kollar.json",encoding="utf8"))
for x in r.values():
    for a,b in zip(x["T"],x["B"]): assert uygula(a,b,set())==b and uygula(a,b,set(range(99)))==a
ck={c["id"]:c for c in json.load(open("anahtar.json",encoding="utf8")) if c["cift"]=="BT"}
op={k["id"]:k for k in json.load(open("yargi_opus.json",encoding="utf8"))}; ne={k["id"]:k for n in(0,1) for k in js(json.load(open(f"hnc{n}.json",encoding="utf8"))["response"])["kararlar"]}
et={(c["ad"],c["i"]):[c.get(y[i][al],"=") for al in("akicilik","anlam") for y in(op,ne)] for i,c in ck.items()}
isler=[(f,ad,m,e) for f in(w1,w2) for ad in r for m,e in(("claude-sonnet-5-6",""),("claude-opus-5-6","o"))]
with ThreadPoolExecutor(6) as h: R=list(h.map(lambda t:(t[0].__name__,t[2][7:12],t[1],*t[0](t[1],r[t[1]],t[2],t[3])),isler))
for f in("w1","w2"):
    for m in("sonne","opus-"):
        s=[(ad,d) for F,M,ad,D,_ in R if (F,M)==(f,m) for d in D]; ret=[(a,d) for a,d in s if d["ret"]]
        P={(a,d["p"]) for a,d in ret}; c=Counter()
        for q in P:
            for n,v in zip(("akıcı-opus","akıcı-neon","anlam-opus","anlam-neon"),et[q]): c[n,v]+=1
        kac={q for q,v in et.items() if v[0]=="T"}
        print("==",f,m,"parça",len(s),"ret",len(ret),"paragraf",len(P),"sn",[round(z[4]["sn"]) for z in R if z[:2]==(f,m)],"| yakalanan opus-akıcılık kaybı",len(P&kac),"/",len(kac),dict(c))
        for a,d in ret: print("  ",a,d["p"],et[a,d["p"]],"|",d["eski"][-90:],"=>",d["yeni"][-90:],"|",d["neden"])
