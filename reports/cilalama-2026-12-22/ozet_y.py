from cumle import *
from math import comb
M=json.load(open("yeni.json",encoding="utf8")); ck={c["id"]:c for c in json.load(open("yanahtar.json"))}
op={k["id"]:k for k in json.load(open("yyargi.json",encoding="utf8"))}; ne={}
for k in(0,1):
    try: ne.update({z["id"]:z for z in js(json.load(open(f"yhn{k}.json",encoding="utf8"))["response"])["kararlar"]})
    except Exception as e: print("neon",k,"yok",e)
p=lambda a,b:min(1,2*sum(comb(a+b,i) for i in range(max(a,b),a+b+1))/2**(a+b)) if a+b else 1
for ad,y in(("OPUS",op),("NEON",ne)):
    print("==",ad,len(y))
    def yaz(et,ids,a,b):
        s=[]
        for al in("akicilik","anlam"):
            v=[ck[i].get(y[i][al],"=") for i in ids]; s.append(f"{al} {v.count(a)}-{v.count(b)} (eşit {v.count('=')}, p {p(v.count(a),v.count(b)):.3f})")
        print(" ",et,len(ids),*s)
    bt=[i for i in y if ck[i]["cift"]=="BT"]; x=lambda i:(M[ck[i]["ad"]],ck[i]["i"])
    for kit in("RS","R","S"):
        q=[i for i in bt if ck[i]["ad"][0] in kit]
        yaz(kit+" B:T cilalı",q,"B","T")
        yaz(kit+" D:T eski doğrulama",[i for i in q if x(i)[0]["D"][x(i)[1]]!=x(i)[0]["T"][x(i)[1]]],"B","T")
        yaz(kit+" N:T yeni doğrulama",[i for i in q if x(i)[0]["N"][x(i)[1]]!=x(i)[0]["T"][x(i)[1]]],"B","T")
    yaz("eskinin geri aldıkları",[i for i in bt if x(i)[0]["D"][x(i)[1]]==x(i)[0]["T"][x(i)[1]]],"B","T")
    yaz("N:D doğrudan",[i for i in y if ck[i]["cift"]=="ND"],"N","D")
    yaz("N:B",[i for i in y if ck[i]["cift"]=="NB"],"N","B")
print("-- yeninin geri aldıkları")
for a,m in M.items():
    for d in m["ret"]: print(a,d["p"],[ck[i].get(y[i]["akicilik"],"=") for y in(op,ne) for i in y if ck[i]["ad"]==a and ck[i]["i"]==d["p"] and ck[i]["cift"]=="BT"],"|",d["eski"],"=>",d["yeni"],"|",d["neden"])
print("-- iki hakemin de kötü bulduğu, yeninin bıraktığı")
for i in op:
    c=ck[i]
    if c["cift"]=="BT" and i in ne and "T"==c.get(op[i]["akicilik"])==c.get(ne[i]["akicilik"]) or c["cift"]=="BT" and c.get(op[i]["anlam"])=="T": m=M[c["ad"]]; F=farklar(m["T"][c["i"]],m["B"][c["i"]]); print(c["ad"],c["i"],c.get(op[i]["akicilik"],"="),"anlam",c.get(op[i]["anlam"],"="),op[i]["neden"],"|",["".join(F[0][o[1]:o[2]])+" => "+"".join(F[1][o[3]:o[4]]) for o in F[2]])
print("#### ad farkı olan paragraflar ayrıldı")
AD=("Beast Emperor","Wind Hunter"); g=json.load(open("sozluk2.json",encoding="utf8")); print([x for x in g if x[1] in AD])
def adli(i): c=ck[i]; m=M[c["ad"]]; return any(m["B"][c["i"]].count(a)!=m["T"][c["i"]].count(a) for a in AD)
for ad,y in(("OPUS",op),("NEON",ne)):
    bt=[i for i in y if ck[i]["cift"]=="BT"]; print("==",ad,"ayrılan",sum(map(adli,bt))); q=[i for i in bt if not adli(i)]; fs=lambda i,K:M[ck[i]["ad"]][K][ck[i]["i"]]
    yaz=lambda et,ids,a,b:print(" ",et,len(ids),*[f"{al} {v.count(a)}-{v.count(b)}-{v.count('=')} p {p(v.count(a),v.count(b)):.3f}" for al in("akicilik","anlam") for v in[[ck[i].get(y[i][al],"=") for i in ids]]])
    yaz("cilalı",q,"B","T"); yaz("eski doğr.",[i for i in q if fs(i,"D")!=fs(i,"T")],"B","T"); yaz("yeni doğr.",[i for i in q if fs(i,"N")!=fs(i,"T")],"B","T")
    yaz("eskinin geri aldıkları",[i for i in q if fs(i,"D")==fs(i,"T")],"B","T"); yaz("N:D",[i for i in y if ck[i]["cift"]=="ND" and not adli(i)],"N","D")
