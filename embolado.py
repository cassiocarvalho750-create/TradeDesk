"""EMBOLADO: o diario andou de lado, cruzando as medias, ou so respirou dentro da tendencia?

Nota de 0 (limpo) a 100 (embolado) nos 40 pregoes ate o candle do sinal. Media de 4 postos,
cada um comparado com os sinais de RAPF e 9.1 do backtest (nov/2020 a set/2026):
  leque     distancia media entre as MME 9, 21 e 50, em ATR (juntas = embolado)
  corta50   % dos candles que atravessam a MME50
  vezes50   quantas vezes o fechamento trocou de lado da MME50
  cruz9x21  quantas vezes a 9 cruzou a 21
Uma correcao limpa abre o leque, toca a 50 uma ou duas vezes e segue: nota baixa.

NAO E FILTRO (teste_embolado_ponta.py). Com nota 80 ou mais, contra o resto:
  RAPF +0,16R x +0,16R (307 sinais) | 9.1 -0,03R x +0,12R (287 sinais, pode ser acaso)
Por isso os cards com nota 80 ou mais vao para o fim da lista e ninguem sai dela."""
import numpy as np

LIMITE = 80            # a partir daqui o card ganha a etiqueta e vai para o fim
R_LEQUE = [0.174, 0.508, 0.617, 0.718, 0.803, 0.878, 0.964, 1.047, 1.124, 1.202, 1.284, 1.368, 1.473, 1.59, 1.712, 1.839, 1.99, 2.208, 2.504, 2.92, 4.785]
R_CORTA = [5.0, 12.8, 18.7, 25.6, 33.2, 41.0, 48.7, 55.9, 62.8, 69.1, 74.5, 79.4, 84.2, 88.2, 91.0, 93.1, 94.8, 96.2, 97.2, 98.2, 98.8, 99.2, 99.4, 99.7, 99.9, 99.9, 99.9, 100.0, 100.0, 100.0]   # indice = numero de candles, de 0 a 29
R_VEZES = [7.1, 19.5, 32.1, 45.7, 58.3, 68.7, 77.2, 84.3, 89.7, 93.9, 96.3, 97.7, 98.5, 99.1, 99.5, 99.8, 99.9, 100.0, 100.0, 100.0, 100.0]
R_CRUZ = [5.6, 30.6, 60.3, 79.8, 92.0, 96.5, 98.7, 99.5, 99.8, 99.9, 100.0]

def ema(x,n):
    a=2/(n+1); r=np.empty(len(x)); r[0]=x[0]
    for k in range(1,len(x)): r[k]=a*x[k]+(1-a)*r[k-1]
    return r
def medidas(o,h,l,c,e9,e21,e50,n=40):
    """arrays terminando no candle do sinal (inclusive); precisa de pelo menos n+16"""
    pc=np.r_[c[0],c[:-1]]; tr=np.maximum(h-l,np.maximum(abs(h-pc),abs(l-pc))); at=tr[-14:].mean(); M={}
    dc=np.diff(c)
    for k in(20,40,60):
        if len(c)>k: M[f"efic{k}"]=abs(c[-1]-c[-1-k])/max(abs(dc[-k:]).sum(),1e-9)      # 1=linha reta, 0=ida e volta
    s=np.sign(c-e21); s[s==0]=1; M["cruza21"]=int((s[-n:]!=s[-n-1:-1]).sum())            # fechamento cruzou a 21
    s=np.sign(c-e50); s[s==0]=1; M["cruza50"]=int((s[-n:]!=s[-n-1:-1]).sum())
    g=np.sign(np.diff(e9)); M["vira9"]=int((g[-n:]!=g[-n-1:-1]).sum())                     # a 9 mudou de direcao
    q=np.sign(e9-e21); M["cruza9x21"]=int((q[-n:]!=q[-n-1:-1]).sum())
    M["incl50"]=(e50[-1]-e50[-1-n])/at/n*10                                               # ATR a cada 10 pregoes
    M["incl21"]=(e21[-1]-e21[-1-20])/at/2
    F=np.vstack([e9,e21,e50]); leq=(F.max(0)-F.min(0)); M["leque"]=leq[-1]/at; M["leque_med"]=leq[-n:].mean()/at
    M["dentro"]=float(((l[-n:]<=e50[-n:])&(h[-n:]>=e50[-n:])).mean())                     # % de candles atravessando a 50
    H,L=h[-n:].max(),l[-n:].min(); M["chop"]=100*np.log10(tr[-n:].sum()/(H-L))/np.log10(n) # Choppiness Index
    p=len(h)-60+int(np.argmax(h[-60:])) if len(h)>=60 else int(np.argmax(h)); M["dias_topo"]=len(h)-1-p
    i0=max(0,p-40); M["perna_atr"]=(h[p]-l[i0:p+1].min())/at
    ant=h[max(0,p-60):max(1,p-10)]; M["avanco"]=(h[p]-ant.max())/at if len(ant) else np.nan   # quanto o ultimo topo passou o anterior
    return M


def nota(d, i):
    """Nota e as 4 medidas no candle i de d (diario com Open, High, Low, Close). None sem historico."""
    if i < 200: return None
    o, h, l, c = (d[k].values[:i+1].astype(float) for k in ("Open", "High", "Low", "Close"))
    e = [ema(c, k)[-130:] for k in (9, 21, 50)]
    m = medidas(o[-130:], h[-130:], l[-130:], c[-130:], *e)
    if not np.isfinite(m["leque_med"]): return None
    pos = lambda t, v: t[min(int(v), len(t)-1)]
    n = (100 - np.interp(m["leque_med"], R_LEQUE, np.linspace(0, 100, 21)) + pos(R_CORTA, round(m["dentro"]*40))
         + pos(R_VEZES, m["cruza50"]) + pos(R_CRUZ, m["cruza9x21"]))/4
    return {"nota": int(round(float(n))), "leque": round(float(m["leque_med"]), 1), "corta50": int(round(m["dentro"]*100)),
            "vezes50": m["cruza50"], "cruz9x21": m["cruza9x21"]}
