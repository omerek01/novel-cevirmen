from cumle import *
from kollar import DOGRULA,TALIMAT,coz,SON
H=re.search(r'H="""(.*?)"""',open("hakem.py",encoding="utf8").read(),re.S).group(1)
j=json.load(open("kitap2.json",encoding="utf8")); g=json.load(open("sozluk2.json",encoding="utf8")); M={}
for c in j["ch"]:
    ad=("R" if c["book_slug"][2]=="n" else "S")+str(c["chapter_no"])
    if ad in("R17","R18","R19","S1878","S1880"):
        en,tr=[[p.strip() for p in c[k].split("\n\n")] for k in("source_text","translation")]
        M[ad]={"en":en,"T":tr,"ter":sorted({(t or s).strip() for b,s,t in g if b==c["book_slug"] and re.search(r"\b"+re.escape(s)+r"\b",c["source_text"])})}
def isle(ad):
    x=M[ad]; u=json.dumps({"korunacak_terimler":x["ter"],"paragraflar":[{"n":i,"en":e,"tr":t} for i,(e,t) in enumerate(zip(x["en"],x["T"]))]},ensure_ascii=False)
    b=claude("yB_"+ad,SON,TALIMAT,u); x["B"]=coz(b["m"],x["T"]); ix=[i for i in range(len(x["T"])) if x["B"][i]!=x["T"][i]]
    with ThreadPoolExecutor(2) as h:
        fv=h.submit(claude,"yVB_"+ad,SON,DOGRULA,json.dumps({"adaylar":[{"id":i,"en":x["en"][i],"eski":x["T"][i],"yeni":x["B"][i]} for i in ix]},ensure_ascii=False)); fw=h.submit(w2,ad,x,SON,"y")
        ok={k["id"] for k in js(fv.result()["m"])["kararlar"] if k["kabul"] is True}; d,m=fw.result()
    x["D"]=[b_ if i in ok else t for i,(t,b_) in enumerate(zip(x["T"],x["B"]))]
    x["N"]=[uygula(t,b_,{q["k"] for q in d if q["p"]==i and q["ret"]}) for i,(t,b_) in enumerate(zip(x["T"],x["B"]))]
    x["ret"]=[q for q in d if q["ret"]]
    f=lambda a,b:sum(p!=q for p,q in zip(x[a],x[b])); print(ad,"par",len(x["T"]),"cilalı",f("B","T"),"eski doğrulama sonrası",f("D","T"),"yeni sonrası",f("N","T"),"parça",len(d),"geri",len(x["ret"]),"sn",b["sn"],fv.result()["sn"],m["sn"],"tok",m["cik"],flush=True)
if __name__=="__main__":
    with ThreadPoolExecutor(5) as h: list(h.map(isle,M))
    json.dump(M,open("yeni.json","w",encoding="utf8"),ensure_ascii=False)
    ck=[];rnd=random.Random(21)
    for ad,x in M.items():
        for a,b in("BT","ND","NB"):
            for i in range(len(x["T"])):
                if x[a][i]!=x[b][i] and not(a+b=="NB" and x["N"][i]==x["T"][i]):
                    p,q=(a,b) if rnd.random()<.5 else (b,a); ck.append({"ad":ad,"i":i,"cift":a+b,"X":p,"Y":q})
    rnd.shuffle(ck)
    for n,c in enumerate(ck): c["id"]=n
    json.dump(ck,open("yanahtar.json","w"))
    f=lambda l:json.dumps({"ciftler":[{"id":c["id"],"en":M[c["ad"]]["en"][c["i"]],"X":M[c["ad"]][c["X"]][c["i"]],"Y":M[c["ad"]][c["Y"]][c["i"]]} for c in l]},ensure_ascii=False)
    for k in(0,1): open(f"yn{k}.txt","w",encoding="utf8",newline="").write(H+"\n\n"+f(ck[k::2]))
    print("çift",len(ck),Counter(c["cift"] for c in ck),flush=True)
    with ThreadPoolExecutor(5) as h: l=list(h.map(lambda k:claude(f"yH{k}","claude-opus-5-6",H,f(ck[k::5])),range(5)))
    json.dump([y for o in l for y in js(o["m"])["kararlar"]],open("yyargi.json","w",encoding="utf8"),ensure_ascii=False)
