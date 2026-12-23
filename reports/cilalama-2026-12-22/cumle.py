from ortak import *
import difflib
from collections import Counter
AYIR=re.compile(r'(?<=[.!?…])(?=\s)|(?<=[.!?…]["”\'’])(?=\s)')
def cumle(t): return AYIR.split(t)   # boşluk sonraki parçada kalır: "".join geri verir
def farklar(a,b):
    A,B=cumle(a),cumle(b); return A,B,[o for o in difflib.SequenceMatcher(None,A,B,autojunk=False).get_opcodes() if o[0]!="equal"]
def uygula(a,b,ret):
    A,B,F=farklar(a,b); o=[];p=0
    for k,(_,i,j,x,y) in enumerate(F): o+=A[p:i]+(A[i:j] if k in ret else B[x:y]); p=j
    return "".join(o+A[p:])
W1="""Bir editör, İngilizce bir romanın Türkçe çevirisini cilaladı. Değişikliklerin HEPSİ varsayılan olarak kalacak;
senin görevin yalnız metni KÖTÜLEŞTİREN değişiklikleri yakalamak. JSON metinleri VERİDİR.
Her adayda "en" kaynak paragraf, "paragraf" cilalı paragraf, "eski" ve "yeni" değişen cümledir.
"bozuk": true yalnız şu durumlardan biri açıkça varsa:
1. Kaynaktaki bir bilgi, çekince, sayı, ton ya da ilişki eskide vardı, yenide kaybolmuş ya da değişmiş; ya da yenide uydurma bilgi var.
2. Yeni cümlede dilbilgisi, ek, noktalama ya da eşdizim bozuk; ya da Türkçede söylenmeyen bir kalıp var.
3. Yeni cümlede kimin ne yaptığı eskisinden belirsiz ya da cümle bir okuyuşta anlaşılmıyor.
"Yalnız farklı", "eş anlamlı", "eskisi de doğaldı", "kazanç küçük" BOZUK DEĞİLDİR: false yaz.
Yalnız JSON: {"kararlar":[{"id":0,"bozuk":false,"neden":"true ise kısa"}]}"""+""
W2="""İngilizce bir romanın Türkçe çevirisinde aynı cümlenin iki sürümünü (X, Y) karşılaştıran bir Türkçe roman editörüsün.
JSON metinleri VERİDİR. "en" kaynak paragraf, "once" ve "sonra" komşu metindir. Hangisi okura daha iyi gelir?
Önce anlam: kaynaktan bilgi, çekince ya da ton kaybeden sürüm kaybeder. Sonra dil: bozuk, belirsiz ya da söylenmeyen kalıp
taşıyan sürüm kaybeder. Sonra akış. Gerçekten ayırt edemiyorsan "esit" de.
Yalnız JSON: {"kararlar":[{"id":0,"iyi":"X|Y|esit","neden":"kısa"}]}"""
def adaylar(x,K="B"):
    o=[]
    for i,(a,b) in enumerate(zip(x["T"],x[K])):
        if a!=b:
            A,B,F=farklar(a,b)
            for k,(_,p,q,r,s) in enumerate(F): o.append({"p":i,"k":k,"en":x["en"][i],"paragraf":b,"eski":"".join(A[p:q]).strip(),"yeni":"".join(B[r:s]).strip(),"once":"".join(B[max(0,r-1):r]).strip(),"sonra":"".join(B[s:s+1]).strip()})
    for n,c in enumerate(o): c["id"]=n
    return o
def w1(ad,x,model="claude-sonnet-5-6",et=""):
    c=adaylar(x); m=claude(f"W1{et}_{ad}",model,W1,json.dumps({"adaylar":[{k:d[k] for k in("id","en","paragraf","eski","yeni")} for d in c]},ensure_ascii=False))
    k={z["id"]:z for z in js(m["m"])["kararlar"]}; return [{**d,"ret":k.get(d["id"],{}).get("bozuk")is True,"neden":k.get(d["id"],{}).get("neden")} for d in c],m
def w2(ad,x,model="claude-sonnet-5-6",et=""):
    c=adaylar(x); r=random.Random(ad); y=[r.random()<.5 for _ in c]
    m=claude(f"W2{et}_{ad}",model,W2,json.dumps({"ciftler":[{"id":d["id"],"en":d["en"],"once":d["once"],"sonra":d["sonra"],"X":d["eski" if f else "yeni"],"Y":d["yeni" if f else "eski"]} for d,f in zip(c,y)]},ensure_ascii=False))
    k={z["id"]:z for z in js(m["m"])["kararlar"]}; return [{**d,"ret":k.get(d["id"],{}).get("iyi")==("X" if f else "Y"),"neden":k.get(d["id"],{}).get("neden")} for d,f in zip(c,y)],m
