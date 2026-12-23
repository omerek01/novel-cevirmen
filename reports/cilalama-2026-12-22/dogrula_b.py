from kollar import *
r=json.load(open("kollar.json",encoding="utf8"))
def f(ad):
    x=r[ad]; ix=[i for i in range(len(x["T"])) if x["B"][i]!=x["T"][i]]
    v=claude("VB_"+ad,SON,DOGRULA,json.dumps({"adaylar":[{"id":i,"en":x["en"][i],"eski":x["T"][i],"yeni":x["B"][i]} for i in ix]},ensure_ascii=False))
    return ad,{k["id"]:k["kabul"] is True for k in js(v["m"])["kararlar"]},v["sn"]
with ThreadPoolExecutor(5) as h: R=list(h.map(f,r))
K={a:k for a,k,_ in R}; print([(a,sum(k.values()),len(k),s) for a,k,s in R])
ck={c["id"]:c for c in json.load(open("anahtar.json",encoding="utf8"))}
ys={"OPUS":json.load(open("yargi_opus.json",encoding="utf8")),"NEON":[y for k in(0,1) for y in js(json.load(open(f"hnc{k}.json",encoding="utf8"))["response"])["kararlar"]]}
from collections import Counter
for had,y in ys.items():
    for d in(True,False):
        l=[k for k in y if ck[k["id"]]["cift"]=="BT" and K[ck[k["id"]]["ad"]].get(ck[k["id"]]["i"])is d]
        print(had,"doğrulayıcı","KABUL" if d else "RET",len(l),{al:dict(Counter(ck[k["id"]].get(k[al],"=") for k in l)) for al in("anlam","akicilik")})
json.dump(K,open("kabul_b.json","w"))
print("\n--- cilalamanın kaybettiği yerler (Opus hakem) + rastgele kazançlar")
n=0
for k in ys["OPUS"]:
    c=ck[k["id"]]
    if c["cift"]=="BT" and ("T" in(c.get(k["anlam"]),c.get(k["akicilik"])) or (c["ad"][0]in"ON" and n<7)):
        n+=c.get(k["akicilik"])=="B"; x=r[c["ad"]]; print(c["ad"],c["i"],"anlam",c.get(k["anlam"],"="),"akıcı",c.get(k["akicilik"],"="),"kabul",K[c["ad"]].get(c["i"]),"|",k["neden"],"\n EN",x["en"][c["i"]],"\n T:",x["T"][c["i"]],"\n B:",x["B"][c["i"]])
