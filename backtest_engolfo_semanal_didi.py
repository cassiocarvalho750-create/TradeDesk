#!/usr/bin/env python3
"""
ENGOLFO DE ALTA NO SEMANAL + SETUP DO DIDI NO DIARIO

Semanal (barras W-FRI montadas a partir do diario):
  - fechamento acima da EMA40 semanal (~200 pregoes) e ela subindo vs 10 semanas
  - RETRACAO: a minima da semana encostou (ate 1.5%) na EMA10 ou EMA20 semanal
    e nao perdeu a EMA20 semanal por mais de 3%
  - veio de cima: fechamento <= 97% da maxima das ultimas 8 semanas
  - ENGOLFO DE ALTA na semana

Diario: sinal do scanner (BB abrindo + DIDI comprado + ADX comprado), via
bt_engine.compute_signals_windowed — a mesma funcao que o scanner usa.

SEM OLHAR O FUTURO: a semana do engolfo so e conhecida no fechamento de sexta.
O sinal do DIDI tem que vir DEPOIS disso, dentro de N pregoes.

Execucao (a validada da casa): entrada no fechamento do dia do DIDI, stop no
ultimo pivo 3x3 de minima, metade em 2R com o stop do resto no zero a zero,
resto no proximo open apos o 1o fechamento abaixo da EMA20, maximo 60 pregoes.
"""
import glob, os, sys, time
import numpy as np, pandas as pd
import bt_engine as bt

MAX_BARS = 60
JANELAS = (5, 10, 15)          # pregoes depois do fechamento da semana


def ema(a, n): return pd.Series(a).ewm(span=n, adjust=False).mean().values


def semanal(d):
    """Barras semanais (sexta) e a mascara de engolfo de alta na retracao."""
    w = d.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min",
                                 "Close": "last", "Volume": "sum"}).dropna(subset=["Close"])
    if len(w) < 60: return w, np.zeros(len(w), bool)
    o, h, l, c = (w[k].values.astype(float) for k in ("Open", "High", "Low", "Close"))
    e10, e20, e40 = ema(c, 10), ema(c, 20), ema(c, 40)
    n = len(c)
    sh = lambda a: np.r_[np.nan, a[:-1]]
    o1, c1 = sh(o), sh(c)
    engolfo = (c > o) & (c1 < o1) & (c >= o1) & (o <= c1)
    e40_ant = np.r_[[np.nan]*10, e40[:-10]]
    alta = (c > e40) & (e40 > e40_ant*1.001)
    tocou = ((l <= e10*1.015) | (l <= e20*1.015)) & (l >= e20*0.97)
    maxi8 = pd.Series(h).rolling(8).max().shift(1).values
    veio = c <= maxi8*0.97
    def fin(x):
        x = np.nan_to_num(x.astype(float), nan=0).astype(bool); x[:45] = False; return x
    # m = retracao semanal COM engolfo | mc = so a retracao semanal (controle)
    return w, fin(alta & tocou & veio & engolfo), fin(alta & tocou & veio)


def pivo_stop(l, i):
    j = i - 3
    while j > 3 and not (l[j] == l[j-3:j+4].min()): j -= 1
    return (min(l[j], l[i]) if j > 3 else l[i]) * 0.999


def simula(o, h, l, c, e20, i, entry, stop):
    n = len(c); r = entry - stop
    if not np.isfinite(r) or r <= 0 or r/entry < 0.005 or r/entry > 0.15: return None
    alvo = entry + 2*r; st = stop; p1 = None
    for j in range(i+1, min(i+1+MAX_BARS, n)):
        if p1 is None:
            if l[j] <= st: return -1.0
            if h[j] >= alvo: p1 = 2.0; st = entry
        else:
            if l[j] <= st: return 0.5*p1
            if c[j] < e20[j]:
                sai = o[j+1] if j+1 < n else c[j]
                return 0.5*p1 + 0.5*(sai-entry)/r
    fim = min(i+MAX_BARS, n-1); f = (c[fim]-entry)/r
    return (0.5*p1 + 0.5*f) if p1 is not None else f


def st_(v):
    if not v or len(v) < 10: return f"n={len(v) if v else 0:<5} (amostra pequena)"
    a = np.array(v)
    return f"n={len(a):>5} win {np.mean(a>0)*100:3.0f}% exp {a.mean():+.3f}R acum {a.sum():+.0f}R"


def main():
    t0 = time.time()
    arqs = sorted(glob.glob("prices_todos/*.csv"))
    tudo = {j: [] for j in JANELAS}; base = []; so_sem = []; ctl = []
    n_sem = 0; n_didi = 0; casados = {j: 0 for j in JANELAS}
    por_ano = {}
    for f in arqs:
        d = pd.read_csv(f, parse_dates=["date"]).set_index("date")
        d.columns = [x.capitalize() for x in d.columns]
        d = d.dropna(subset=["Close"])
        if len(d) < 600: continue
        w, msem, mctl = semanal(d)
        if not msem.any(): continue
        try:
            s = bt.compute_signals_windowed(d, didi_window=5, adx_window=3, vermelho_alta=True)
        except Exception:
            continue
        sig = s["signal_win"].values
        o, h, l, c = (s[k].values.astype(float) for k in ("Open", "High", "Low", "Close"))
        e20d = ema(c, 20)
        dts = d.index
        n_sem += int(msem.sum()); n_didi += int(sig[250:].sum())

        # baseline: todo sinal do DIDI
        idx_didi = [i for i in np.flatnonzero(sig) if i >= 250 and i + 5 < len(c)]
        ult = -99
        for i in idx_didi:
            if i - ult < 3: continue          # nao repete o mesmo sinal dias seguidos
            ult = i
            r = simula(o, h, l, c, e20d, i, c[i], pivo_stop(l, i))
            if r is not None:
                base.append(r); por_ano.setdefault(("base", dts[i].year), []).append(r)

        # semanal fechado -> procura o DIDI nos N pregoes seguintes
        # controle: retracao semanal SEM exigir o engolfo, DIDI em ate 5 pregoes
        for sd in w.index[mctl]:
            pos = dts.searchsorted(sd, side="right")
            if pos >= len(c) - 5: continue
            ach = [i for i in range(pos, min(pos+5, len(c))) if sig[i]]
            if ach:
                r = simula(o, h, l, c, e20d, ach[0], c[ach[0]], pivo_stop(l, ach[0]))
                if r is not None: ctl.append(r)

        sem_dts = w.index[msem]
        for sd in sem_dts:
            pos = dts.searchsorted(sd, side="right")        # 1o pregao APOS o fechamento da semana
            if pos >= len(c) - 5: continue
            # referencia: entrar no 1o pregao apos a semana do engolfo, sem o DIDI
            r0 = simula(o, h, l, c, e20d, pos, c[pos], pivo_stop(l, pos))
            if r0 is not None: so_sem.append(r0)
            for J in JANELAS:
                achou = [i for i in range(pos, min(pos+J, len(c))) if sig[i]]
                if not achou: continue
                i = achou[0]
                casados[J] += 1
                r = simula(o, h, l, c, e20d, i, c[i], pivo_stop(l, i))
                if r is not None:
                    tudo[J].append(r)
                    if J == 10: por_ano.setdefault(("conf", dts[i].year), []).append(r)
    print(f"  ({time.time()-t0:.0f}s)  engolfos semanais: {n_sem} | sinais do DIDI no diario: {n_didi}\n")
    print("ENGOLFO SEMANAL (fechado) + SETUP DO DIDI NO DIARIO")
    print(f"  {'so o DIDI (controle)':<34}{st_(base)}")
    print(f"  {'so o semanal (entra na 2a-feira)':<34}{st_(so_sem)}")
    for J in JANELAS:
        print(f"  {'DIDI ate '+str(J)+' pregoes depois':<34}{st_(tudo[J])}"
              f"   ({casados[J]}/{n_sem} engolfos acharam DIDI)")
    print(f"  {'retracao semanal SEM engolfo + DIDI 5d':<34}{st_(ctl)}")
    if tudo[5] and base:
        a = np.array(tudo[5]); b = np.array(base)
        se = (a.std(ddof=1)**2/len(a) + b.std(ddof=1)**2/len(b))**0.5
        print(f"\n  diferenca confluencia(5d) - so DIDI = {a.mean()-b.mean():+.3f}R  "
              f"(erro padrao {se:.3f}R -> {abs(a.mean()-b.mean())/se:.1f} desvios)")
    anos = sorted({a for (k, a) in por_ano})
    print("\n  Por ano (janela de 10 pregoes):")
    for a in anos:
        b = por_ano.get(("base", a), []); cf = por_ano.get(("conf", a), [])
        if len(cf) >= 5:
            print(f"    {a}  confluencia n={len(cf):>3} exp {np.mean(cf):+.2f}R   |  so DIDI n={len(b):>4} exp {np.mean(b):+.2f}R")


if __name__ == "__main__":
    main()
