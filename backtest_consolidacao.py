import glob, os, sys, collections, warnings
warnings.filterwarnings("ignore")
import pandas as pd, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scanner_consolidacao as sc
NA=int(sys.argv[1]) if len(sys.argv)>1 else 40
ND=int(sys.argv[2]) if len(sys.argv)>2 else 120
FASE=sys.argv[3] if len(sys.argv)>3 else "1"

dfs=[]
for f in sorted(glob.glob("prices_todos/*.csv")):
    d=pd.read_csv(f,parse_dates=["date"]).set_index("date"); d.columns=[c.capitalize() for c in d.columns]
    if len(d)<600: continue
    dfs.append((os.path.basename(f)[:-4].upper(), d, sc.prepara(d)))
    if len(dfs)>=NA: break
print("ativos", len(dfs))

# 1) quantas figuras por dia (ultimos 250 pregoes)
cnt=collections.Counter(); por_dia=collections.Counter()
ex=[]
for tk,d,pre in dfs:
    n=len(d)
    for i in range(n-ND, n):
        r=sc.avalia(d,i,pre)
        if r:
            cnt[(r["tipo"],r["status"])]+=1; por_dia[d.index[i].date()]+=1
            if i>=n-2: ex.append((str(d.index[i].date()),tk,r["tipo"],r["status"],r["dur"],r["altura"],r["dist_gatilho"],r["nota"],r["forca"]))
print(f"\npor tipo ({ND} pregoes):")
for k,v in sorted(cnt.items()): print("  ",k,v, "por dia %.2f"%(v/ND))
print("media de ativos por dia: %.1f"%(sum(por_dia.values())/max(len(por_dia),1)))
print("\nexemplos dos ultimos 2 pregoes:"); [print("  ",e) for e in ex[:12]]

# 2) e se eu comprar o rompimento? stop no fundo da figura, alvo 3R, metade em 2R
def simula(p, i, entry, stop, maxb=60):
    h,l,c=p["h"],p["l"],p["c"]; r=entry-stop
    if r<=0 or r/entry<0.005: return None
    a1,a2=entry+2*r, entry+3*r; p1=p2=None; st=stop
    for j in range(i+1, min(i+1+maxb, len(c))):
        if p1 is None:
            if l[j]<=st: p1=p2=-1.0; break
            if h[j]>=a1: p1=2.0; st=entry
        if p1 is not None and p2 is None:
            if l[j]<=st: p2=0.0 if st==entry else -1.0; break
            if h[j]>=a2: p2=3.0; break
    ult=min(i+maxb, len(c)-1)
    if p1 is None: f=(c[ult]-entry)/r; p1=p2=f
    elif p2 is None: p2=(c[ult]-entry)/r
    return 0.5*p1+0.5*p2
if FASE!='2': sys.exit()
for ini,fim,nome in ((500,1600,"antigo"),(1600,99999,"recente")):
    res=collections.defaultdict(list); resf=collections.defaultdict(list)
    for tk,d,pre in dfs:
        n=len(d); ini2=max(250,ini); fim2=min(n-61,fim)
        for i in range(ini2, fim2):
            r=sc.avalia(d,i,pre)
            if not r or r["status"]!="ROMPEU": continue
            R=simula(pre, i, r["close"], r["stop_sugerido"])
            if R is None: continue
            res[r["tipo"]].append(R); res["TODOS"].append(R)
            if r["forca"]: resf["com forca"].append(R)
            else: resf["sem forca"].append(R)
    print(f"\ncompra no rompimento ({nome}):")
    for k in sorted(res, key=lambda x:(x!="TODOS",x)):
        v=np.array(res[k])
        if len(v)>=15: print(f"   {k:<16} n={len(v):>4} acerto {np.mean(v>0)*100:3.0f}% exp {v.mean():+.3f}R")
    for k,v in resf.items():
        v=np.array(v)
        if len(v)>=15: print(f"   {k:<16} n={len(v):>4} acerto {np.mean(v>0)*100:3.0f}% exp {v.mean():+.3f}R")
