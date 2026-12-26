#!/usr/bin/env python3
"""DETECTOR DE FIGURAS DE REVERSAO por pivos (fractal 3x3 confirmado).

FUNDO (para compra):
  W / duplo fundo .... F1 T1 F2, os dois fundos no mesmo nivel (ate TOL)
  tres rios .......... F1 T1 F2 T2 F3, os tres fundos no mesmo nivel
  OCO invertido ...... F1 T1 F2 T2 F3, com F2 (cabeca) mais baixa que os ombros,
                       e os ombros parecidos entre si
TOPO (para venda): o espelho exato de cada uma.

Pescoco = a maior maxima dos topos interiores (fundo) / a menor minima dos
fundos interiores (topo). A figura vale enquanto o preco nao atravessou o
pescoco; o gatilho e a travessia.

Um pivo so entra quando esta CONFIRMADO: os 3 candles da direita ja fecharam.
Nada aqui olha o futuro.
"""
import numpy as np

TOL = 0.04          # dois fundos/topos "no mesmo nivel": ate 4% de diferenca
TOL_OMBRO = 0.06    # ombros parecidos entre si
CABECA = 0.02       # a cabeca tem de passar 2% alem dos ombros
MAXBARS = 90        # a figura inteira cabe em ate 90 pregoes


def pivos(h, l, k=3):
    """Pivos confirmados, em ordem, alternando topo/fundo. Devolve [(i,'T'|'F')]."""
    n = len(h); bruto = []
    for i in range(k, n-k):
        if h[i] >= np.max(h[i-k:i+k+1]): bruto.append((i, "T"))
        if l[i] <= np.min(l[i-k:i+k+1]): bruto.append((i, "F"))
    seq = []
    for i, t in bruto:
        if seq and seq[-1][1] == t:
            j = seq[-1][0]
            if (t == "T" and h[i] > h[j]) or (t == "F" and l[i] < l[j]): seq[-1] = (i, t)
        else: seq.append((i, t))
    return seq


def _perto(a, b, tol): return abs(a-b)/max(a, b, 1e-9) <= tol


def _achadas(h, l, k=3, esc=1.0):
    """Todas as figuras formadas pelos pivos: {'tipo','lado','pescoco','ini','fim','piv'}.
    'fim' = quando o ultimo pivo confirmou; 'piv' = barras dos pivos, para desenhar.
    esc = escala das tolerancias: 1 no diario; no grafico de 1h o preco anda bem menos por candle."""
    TOL, TOL_OMBRO, CABECA = (globals()[x]*esc for x in ("TOL", "TOL_OMBRO", "CABECA"))
    seq = pivos(h, l, k)
    achadas = []
    for a in range(len(seq)-2):
        # --- padroes de 3 pivos: duplo fundo / duplo topo ---
        (p1,t1),(p2,t2),(p3,t3) = seq[a], seq[a+1], seq[a+2]
        if p3-p1 <= MAXBARS:
            if (t1,t2,t3) == ("F","T","F") and _perto(l[p1], l[p3], TOL):
                achadas.append(dict(tipo="DUPLO_FUNDO", lado="compra",
                                    pescoco=h[p2], ini=p1, fim=p3+k, piv=[p1, p2, p3]))
            if (t1,t2,t3) == ("T","F","T") and _perto(h[p1], h[p3], TOL):
                achadas.append(dict(tipo="DUPLO_TOPO", lado="venda",
                                    pescoco=l[p2], ini=p1, fim=p3+k, piv=[p1, p2, p3]))
        # --- padroes de 5 pivos: triplo e ombro-cabeca-ombro ---
        if a+4 < len(seq):
            (p4,t4),(p5,t5) = seq[a+3], seq[a+4]
            if p5-p1 <= MAXBARS:
                if (t1,t2,t3,t4,t5) == ("F","T","F","T","F"):
                    f1,f2,f3 = l[p1], l[p3], l[p5]
                    pesc = max(h[p2], h[p4])
                    if _perto(f1,f2,TOL) and _perto(f2,f3,TOL) and _perto(f1,f3,TOL):
                        achadas.append(dict(tipo="TRES_RIOS", lado="compra",
                                            pescoco=pesc, ini=p1, fim=p5+k, piv=[p1, p2, p3, p4, p5]))
                    elif (f2 < f1*(1-CABECA) and f2 < f3*(1-CABECA)
                          and _perto(f1,f3,TOL_OMBRO)):
                        achadas.append(dict(tipo="OCO_INVERTIDO", lado="compra",
                                            pescoco=pesc, ini=p1, fim=p5+k, piv=[p1, p2, p3, p4, p5]))
                if (t1,t2,t3,t4,t5) == ("T","F","T","F","T"):
                    c1,c2,c3 = h[p1], h[p3], h[p5]
                    pesc = min(l[p2], l[p4])
                    if _perto(c1,c2,TOL) and _perto(c2,c3,TOL) and _perto(c1,c3,TOL):
                        achadas.append(dict(tipo="TRES_MONTANHAS", lado="venda",
                                            pescoco=pesc, ini=p1, fim=p5+k, piv=[p1, p2, p3, p4, p5]))
                    elif (c2 > c1*(1+CABECA) and c2 > c3*(1+CABECA)
                          and _perto(c1,c3,TOL_OMBRO)):
                        achadas.append(dict(tipo="OCO", lado="venda",
                                            pescoco=pesc, ini=p1, fim=p5+k, piv=[p1, p2, p3, p4, p5]))
    return achadas


def ativas_hoje(h, l, c, k=3, recente=3, esc=1.0):
    """Para o ULTIMO candle: a melhor figura de compra e a melhor de venda (dict ou None), com as que
    romperam ha no maximo `recente` pregoes. Figura de 5 pivos (tres rios, OCO) ganha da de 3, que
    muitas vezes e so um pedaco dela; depois ganha a mais recente."""
    n = len(c); out = {"compra": None, "venda": None}
    for f in _achadas(h, l, k, esc):
        if n-1-f["fim"] >= MAXBARS or f["fim"] >= n: continue
        sg = 1 if f["lado"] == "compra" else -1; r = None
        for i in range(f["fim"], n):
            if sg*(c[i]-f["pescoco"]*(1+sg*0.001*esc)) > 0:
                r = dict(f, estado="ROMPEU", ha=n-1-i) if n-1-i <= recente else None; break
            if (l[i] < l[f["ini"]:f["fim"]].min()*(1-0.01*esc)) if sg > 0 else (h[i] > h[f["ini"]:f["fim"]].max()*(1+0.01*esc)): r = None; break
            r = dict(f, estado="FORMANDO", dist=sg*(f["pescoco"]/c[i]-1)*100)
        if r is None: continue
        v = out[f["lado"]]
        if v is None or (len(r["piv"]), r["fim"]) > (len(v["piv"]), v["fim"]): out[f["lado"]] = r
    return out


def figuras(h, l, c, k=3):
    """Devolve, para cada barra, a figura ativa: dict ou None (ver _achadas)."""
    n = len(c); achadas = _achadas(h, l, k)
    # mapeia: para cada barra, a figura mais recente ainda nao atravessada
    ativa = [None]*n
    for f in achadas:
        for i in range(f["fim"], min(f["fim"]+MAXBARS, n)):
            if f["lado"] == "compra":
                if c[i] > f["pescoco"]*1.001:            # ja rompeu: a figura morre depois
                    ativa[i] = dict(f, estado="ROMPEU"); break
                if l[i] < l[f["ini"]:f["fim"]].min()*0.99: break   # perdeu o fundo
                ativa[i] = dict(f, estado="FORMANDO",
                                dist=(f["pescoco"]/c[i]-1)*100)
            else:
                if c[i] < f["pescoco"]*0.999:
                    ativa[i] = dict(f, estado="ROMPEU"); break
                if h[i] > h[f["ini"]:f["fim"]].max()*1.01: break
                ativa[i] = dict(f, estado="FORMANDO",
                                dist=(1-f["pescoco"]/c[i])*100)
    return ativa
