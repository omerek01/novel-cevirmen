import json,re,subprocess,sys,time,pathlib,random
from concurrent.futures import ThreadPoolExecutor
S=pathlib.Path(__file__).parent
sys.path.insert(0,r"C:\Users\OMEREK\Desktop\Calismalarim\novel-cevirmen\.worktrees\roman-baglam\app")
def claude(ad,model,sistem,user):
    c=S/f"y_{ad}.json"
    if c.exists(): return json.loads(c.read_text(encoding="utf8"))
    sf=S/f"s_{ad}.txt"; sf.write_text(sistem,encoding="utf8"); t=time.time()
    r=subprocess.run(["claude.cmd","-p","--model",model,"--effort","medium","--system-prompt-file",str(sf),"--tools","","--safe-mode","--strict-mcp-config","--no-session-persistence","--output-format","json"],input=user,capture_output=True,text=True,encoding="utf8",cwd=S/"bos",timeout=400)
    j=json.loads(r.stdout); assert not j.get("is_error") and j.get("stop_reason") in("end_turn","stop_sequence"),(j.get("stop_reason"),str(j.get("result"))[:200])
    o={"m":j["result"],"sn":round(time.time()-t,1),"cik":j["usage"]["output_tokens"],"maliyet":j.get("total_cost_usd")}
    c.write_text(json.dumps(o,ensure_ascii=False),encoding="utf8"); return o
def js(m):
    m=re.sub(r"^```(?:json)?\s*|\s*```$","",m.strip()); i=m.find("{"); return json.loads(m[i:m.rfind("}")+1])
def parcala(ceviri): 
    p=re.split(r"\[\[\d+\]\]\s*",ceviri)[1:]; return [x.strip() for x in p]
def metinler():
    v=json.load(open(S/"canli.json",encoding="utf8")); d={}
    def al(no,m):
        for r in v:
            a=r["veri"]["asamalar"]
            if r["url"].endswith(no) and len(a[0]["metin"])>5 and any(c.get("asama")=="ceviri" and m in c["model"] for c in r["veri"]["cagrilar"]): return r["veri"]
    def ter(istem): return sorted({x.group(1).strip() for x in re.finditer(r"^[^\n>]{2,60} -> ([^\[\n]+)",istem,re.M)})
    for ad,no,m in(("O18","2218","opus"),("O19","2219","opus"),("G17","2217","gemma")):
        j=al(no,m); d[ad]={"en":[x.strip() for x in j["kaynak"].split("\n\n")],"tr":j["asamalar"][-1]["metin"],"ter":ter(j["cagrilar"][0]["istem"])}
    for no in("2218","2219"):
        f=S/f"neon_{no}.json"
        if f.exists():
            k=d["O"+no[2:]]; d["N"+no[2:]]={**k,"tr":parcala(js(json.load(open(f,encoding="utf8"))["response"])["translation"])}
    for a,x in d.items(): assert len(x["en"])==len(x["tr"]),(a,len(x["en"]),len(x["tr"]))
    return d
