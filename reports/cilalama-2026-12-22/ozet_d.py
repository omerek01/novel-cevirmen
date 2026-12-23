from ozet import *
K=json.load(open("kabul_b.json"))
print("#### D = B + doğrulama (reddedilen paragraf cilasız kalır)")
for had,y in(("OPUS",op),("NEON",ne)):
    for g in("O","N","G","ONG"):
        l=[k for k in y if ck[k["id"]]["cift"]=="BT" and ck[k["id"]]["ad"][0] in g]; h=[k for k in l if K[ck[k["id"]]["ad"]][str(ck[k["id"]]["i"])]]
        f=lambda L,al:"%d-%d"%(sum(ck[k["id"]].get(k[al])=="B" for k in L),sum(ck[k["id"]].get(k[al])=="T" for k in L))
        print(had,g,"| cilalı",len(l),"akıcılık",f(l,"akicilik"),"anlam",f(l,"anlam"),"| +doğrulama",len(h),"akıcılık",f(h,"akicilik"),"anlam",f(h,"anlam"))
import glob
t=lambda p:[json.load(open(f,encoding="utf8")) for f in glob.glob(p)]
for n,p in(("B","y_B_*"),("VB","y_VB_*"),("C","y_C_*"),("V","y_V_*")): L=t(p); print(n,"sn",[x["sn"] for x in L],"tok",sum(x["cik"] for x in L)//len(L))
a={(ck[k["id"]]["cift"],ck[k["id"]]["ad"],ck[k["id"]]["i"]):ck[k["id"]].get(k["akicilik"],"=") for k in op if ck[k["id"]]["cift"]!="CB"}
b={(ck[k["id"]]["cift"],ck[k["id"]]["ad"],ck[k["id"]]["i"]):ck[k["id"]].get(k["akicilik"],"=") for k in ne}
print("iki hakem akıcılıkta aynı",sum(a[k]==b[k] for k in a),"/",len(a))
print("IDS"," ".join(json.load(open(f,encoding="utf8"))["conversation_id"] for f in glob.glob("neon_*.json")+glob.glob("hnc*.json")+glob.glob("ecN*.json")))
