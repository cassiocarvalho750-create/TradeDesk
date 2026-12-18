#!/usr/bin/env python3
"""ETIQUETAS EXTRAS DO SCANNER (dez/2026)

  1) FIGURA DE REVERSAO no diario, pelos pivos 3x3 confirmados:
     fundo  -> DUPLO_FUNDO, TRES_RIOS, OCO_INVERTIDO     (lado compra)
     topo   -> DUPLO_TOPO, TRES_MONTANHAS, OCO           (lado venda)
  2) TRIX SEMANAL (9,4): comprado ou vendido, e ha quantas semanas virou.

As duas sao INFORMATIVAS. No backtest de 14.794 sinais do DIDI, nenhuma delas
separou resultado: a figura de reversao deu +0,147R contra +0,165R do conjunto,
e o TRIX semanal comprado +0,144R. Entram no card para leitura de contexto,
nao como filtro de entrada.
"""
import numpy as np
import pandas as pd

TOL = 0.04; TOL_OMBRO = 0.06; CABECA = 0.02; MAXBARS = 90
PT = {"DUPLO_FUNDO": "Duplo fundo", "TRES_RIOS": "Três rios",
      "OCO_INVERTIDO": "OCO invertido", "DUPLO_TOPO": "Duplo topo",
      "TRES_MONTANHAS": "Três montanhas", "OCO": "OCO"}


def _pivos(h, l, k=3, desde=0):
    n = len(h); bruto = []
    for i in range(max(k, desde), n-k):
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


def figura_reversao(d, i=None, lado="compra"):
    """Figura de reversao ativa no candle i (padrao: o ultimo). dict ou None."""
    if i is None: i = len(d)-1
    if i < 60: return None
    h = d["High"].values.astype(float); l = d["Low"].values.astype(float)
    c = d["Close"].values.astype(float)
    ini_busca = max(0, i-MAXBARS-20)
    seq = [(p, t) for p, t in _pivos(h, l, 3, ini_busca) if p+3 <= i]
    if len(seq) < 3: return None
    melhor = None
    for a in range(max(0, len(seq)-7), len(seq)-2):
        (p1,t1),(p2,t2),(p3,t3) = seq[a], seq[a+1], seq[a+2]
        cands = []
        if p3-p1 <= MAXBARS:
            if lado == "compra" and (t1,t2,t3) == ("F","T","F") and _perto(l[p1], l[p3], TOL):
                cands.append(("DUPLO_FUNDO", h[p2], p1, p3+3))
            if lado == "venda" and (t1,t2,t3) == ("T","F","T") and _perto(h[p1], h[p3], TOL):
                cands.append(("DUPLO_TOPO", l[p2], p1, p3+3))
        if a+4 < len(seq):
            (p4,t4),(p5,t5) = seq[a+3], seq[a+4]
            if p5-p1 <= MAXBARS:
                if lado == "compra" and (t1,t2,t3,t4,t5) == ("F","T","F","T","F"):
                    f1,f2,f3 = l[p1], l[p3], l[p5]; pesc = max(h[p2], h[p4])
                    if _perto(f1,f2,TOL) and _perto(f2,f3,TOL) and _perto(f1,f3,TOL):
                        cands.append(("TRES_RIOS", pesc, p1, p5+3))
                    elif f2 < f1*(1-CABECA) and f2 < f3*(1-CABECA) and _perto(f1,f3,TOL_OMBRO):
                        cands.append(("OCO_INVERTIDO", pesc, p1, p5+3))
                if lado == "venda" and (t1,t2,t3,t4,t5) == ("T","F","T","F","T"):
                    c1,c2,c3 = h[p1], h[p3], h[p5]; pesc = min(l[p2], l[p4])
                    if _perto(c1,c2,TOL) and _perto(c2,c3,TOL) and _perto(c1,c3,TOL):
                        cands.append(("TRES_MONTANHAS", pesc, p1, p5+3))
                    elif c2 > c1*(1+CABECA) and c2 > c3*(1+CABECA) and _perto(c1,c3,TOL_OMBRO):
                        cands.append(("OCO", pesc, p1, p5+3))
        for tipo, pesc, pini, pfim in cands:
            if pfim > i or i - pfim > MAXBARS: continue
            if lado == "compra":
                if l[pfim:i+1].min() < l[pini:pfim].min()*0.99: continue   # perdeu o fundo
                rompeu = c[i] > pesc*1.001
                dist = (pesc/c[i]-1)*100
            else:
                if h[pfim:i+1].max() > h[pini:pfim].max()*1.01: continue
                rompeu = c[i] < pesc*0.999
                dist = (1-pesc/c[i])*100
            # rompimento ja distante nao e mais acionavel: a figura sai do card
            if rompeu and abs(dist) > 8.0: continue
            if (not rompeu) and abs(dist) > 15.0: continue
            r = dict(tipo=tipo, nome=PT[tipo], lado=lado,
                     status="ROMPEU" if rompeu else "EM_FORMACAO",
                     pescoco=round(float(pesc), 2),
                     dist_pescoco=round(float(dist), 1),
                     dur=int(pfim-pini), idade=int(i-pfim))
            if melhor is None or r["idade"] < melhor["idade"]: melhor = r
    return melhor


def trix_semanal(d, i=None, length=9, signal=4):
    """Estado do TRIX semanal na ultima semana FECHADA antes do candle i."""
    if i is None: i = len(d)-1
    dd = d.iloc[:i+1]
    if len(dd) < 120: return None
    w = dd.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min",
                                  "Close":"last"}).dropna()
    # a semana corrente pode estar incompleta: so usa as ja fechadas
    if len(w) and w.index[-1] > dd.index[-1]: w = w.iloc[:-1]
    if len(w) < 40: return None
    import bt_engine as _bt
    tr, sig = _bt.trix(w["Close"], length=length, signal=signal)
    comprado = bool(tr.iloc[-1] > sig.iloc[-1])
    serie = (tr > sig).values
    semanas = 0
    for k in range(len(serie)-1, 0, -1):
        if serie[k] != serie[k-1]: break
        semanas += 1
    return {"trix_sem": "comprado" if comprado else "vendido",
            "trix_sem_semanas": int(semanas),
            "trix_sem_valor": round(float(tr.iloc[-1]), 3)}
