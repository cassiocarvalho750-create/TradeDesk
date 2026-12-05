#!/usr/bin/env python3
"""
Qual padrao de candle marca melhor o FUNDO de uma retracao em tendencia de alta,
e onde fica o stop. Testa sobre prices_todos/ (mesma cesta dos outros estudos).

CONTEXTO (igual para todos os padroes):
  - fechamento acima da EMA200 e EMA200 subindo (>=0.1% em 10 pregoes)
  - EMA20 acima da EMA50 (estrutura de alta)
  - RETRACAO: a minima do dia encostou (ate 0.5% acima) em uma das medias 10/20/50
    e nao perdeu a EMA50 por mais de 2%
  - veio de cima: o fechamento esta pelo menos 2% abaixo da maxima dos 10 pregoes
  - e so a PRIMEIRA retracao em 5 pregoes (nao conta o mesmo pullback varias vezes)

ENTRADA: fechamento do candle do padrao (igual aos outros setups da casa).
SAIDA (padrao da casa): metade em 2R com o stop do resto no zero a zero,
  resto no proximo open depois do 1o fechamento abaixo da EMA20; maximo 60 pregoes.

MEDIDAS:
  acertou_fundo = a minima do candio do sinal NAO foi perdida nos 20 pregoes seguintes
  exp           = expectancia em R   |   win = % de trades positivos
  MAE           = quanto o preco anda contra, em R, antes de funcionar (mediana)
"""
import glob, os, sys, time
import numpy as np, pandas as pd

ATR_N = 14
MAX_BARS = 60
FUNDO_JAN = 20


def ema(a, n):
    return pd.Series(a).ewm(span=n, adjust=False).mean().values


def prep(d):
    o, h, l, c = (d[k].values.astype(float) for k in ("Open", "High", "Low", "Close"))
    v = d["Volume"].values.astype(float) if "Volume" in d else np.zeros(len(c))
    e10, e20, e50, e200 = (ema(c, n) for n in (10, 20, 50, 200))
    pc = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.c_[h - l, np.abs(h - pc), np.abs(l - pc)], axis=1)
    atr = pd.Series(tr).rolling(ATR_N).mean().values
    # pivos 3x3 de minima
    piv = np.zeros(len(c), bool)
    for k in range(3, len(c) - 3):
        if l[k] == l[k-3:k+4].min(): piv[k] = True
    return dict(o=o, h=h, l=l, c=c, v=v, e10=e10, e20=e20, e50=e50, e200=e200, atr=atr, piv=piv)


def contexto(p):
    """Mascara booleana: candle i esta numa retracao valida em tendencia de alta."""
    o, h, l, c = p["o"], p["h"], p["l"], p["c"]
    e10, e20, e50, e200 = p["e10"], p["e20"], p["e50"], p["e200"]
    n = len(c)
    alta = (c > e200) & (e200 > np.r_[[np.nan]*10, e200[:-10]] * 1.001) & (e20 > e50)
    toca10 = l <= e10 * 1.005
    toca20 = l <= e20 * 1.005
    toca50 = l <= e50 * 1.005
    tocou = (toca10 | toca20 | toca50) & (l >= e50 * 0.98)
    maxi10 = pd.Series(h).rolling(10).max().shift(1).values
    veio_de_cima = c <= maxi10 * 0.98
    m = alta & tocou & veio_de_cima
    m[:220] = False
    # so a primeira retracao em 5 pregoes
    out = np.zeros(n, bool); ult = -99
    for i in np.flatnonzero(m):
        if i - ult >= 5: out[i] = True; ult = i
    # qual media foi tocada (a mais profunda)
    qual = np.where(toca50, 50, np.where(toca20, 20, 10))
    return out, qual


def padroes(p):
    """Dicionario nome -> mascara booleana do padrao no candle i."""
    o, h, l, c = p["o"], p["h"], p["l"], p["c"]
    n = len(c)
    sh = lambda a: np.r_[np.nan, a[:-1]]
    o1, h1, l1, c1 = sh(o), sh(h), sh(l), sh(c)
    c2 = np.r_[np.nan, np.nan, c[:-2]]; o2 = np.r_[np.nan, np.nan, o[:-2]]
    h2 = np.r_[np.nan, np.nan, h[:-2]]
    rng = np.maximum(h - l, 1e-9); corpo = np.abs(c - o)
    somb_inf = np.minimum(o, c) - l
    somb_sup = h - np.maximum(o, c)
    verde = c > o; verm = c < o
    pos = (c - l) / rng                      # 1 = fecha na maxima

    P = {}
    P["MARTELO"]        = (somb_inf >= 2*corpo) & (somb_sup <= corpo) & (pos >= 0.6) & (corpo > 0)
    P["ENGOLFO"]        = verde & (c1 < o1) & (c >= o1) & (o <= c1)
    P["PIERCING"]       = (c1 < o1) & (o < c1) & (c > (o1 + c1)/2) & (c < o1)
    P["FURA_FUNDO"]     = (l < l1) & (c > c1) & verde          # fura a minima de ontem e fecha acima
    P["FECHA_MAX_ONT"]  = c > h1                               # fecha acima da maxima de ontem
    P["INSIDE_BAR"]     = (h <= h1) & (l >= l1)
    P["DOJI"]           = (corpo <= 0.10*rng)
    P["1o_VERDE"]       = verde & (c1 < o1) & (c2 < o2)        # 1o verde apos 2 vermelhos
    P["FECHA_TERCO"]    = verde & (pos >= 0.66)
    P["TRES_BARRAS"]    = c > np.maximum(h1, h2)
    P["QUALQUER"]       = np.ones(n, bool)                     # controle: so o contexto
    for k in P: P[k] = np.nan_to_num(P[k].astype(float), nan=0).astype(bool)
    return P


def stops(p, i):
    """Variantes de stop para o candle i."""
    l, c, atr, piv = p["l"], p["c"], p["atr"], p["piv"]
    s = {}
    s["minima_do_sinal"] = l[i] * 0.999
    s["fundo_3_candles"] = min(l[i], l[i-1], l[i-2]) * 0.999
    j = i - 3
    while j > 3 and not piv[j]: j -= 1
    s["ultimo_pivo"] = (min(l[j], l[i]) * 0.999) if j > 3 else l[i]*0.999
    s["1_ATR"]  = c[i] - 1.0*atr[i] if np.isfinite(atr[i]) else np.nan
    s["15_ATR"] = c[i] - 1.5*atr[i] if np.isfinite(atr[i]) else np.nan
    s["abaixo_EMA50"] = p["e50"][i] * 0.99
    return s


def simula(p, i, entry, stop):
    """Metade em 2R (stop do resto no zero a zero), resto pela EMA20. Devolve (R, MAE_em_R)."""
    o, h, l, c, e20 = p["o"], p["h"], p["l"], p["c"], p["e20"]
    n = len(c); r = entry - stop
    if not np.isfinite(r) or r <= 0 or r/entry < 0.005 or r/entry > 0.15: return None
    alvo = entry + 2*r; st = stop; p1 = None; mae = 0.0
    for j in range(i+1, min(i+1+MAX_BARS, n)):
        mae = max(mae, (entry - l[j]) / r)
        if p1 is None:
            if l[j] <= st: return (-1.0, mae)
            if h[j] >= alvo: p1 = 2.0; st = entry
        else:
            if l[j] <= st: return (0.5*p1 + 0.5*0.0, mae)
            if c[j] < e20[j]:
                sai = o[j+1] if j+1 < n else c[j]
                return (0.5*p1 + 0.5*(sai - entry)/r, mae)
    fim = min(i+MAX_BARS, n-1); f = (c[fim]-entry)/r
    return ((0.5*p1 + 0.5*f) if p1 is not None else f, mae)


def st(rs):
    if not rs: return "n=0"
    a = np.array(rs)
    return f"n={len(a):>5} win {np.mean(a>0)*100:3.0f}% exp {a.mean():+.3f}R"


def main():
    arqs = sorted(glob.glob("prices_todos/*.csv"))
    ini = sys.argv[1] if len(sys.argv) > 1 else "2015-01-01"
    fase = sys.argv[2] if len(sys.argv) > 2 else "1"
    dados = []
    for f in arqs:
        d = pd.read_csv(f, parse_dates=["date"]).set_index("date")
        d.columns = [x.capitalize() for x in d.columns]
        d = d[d.index >= ini]
        if len(d) < 400: continue
        dados.append((os.path.basename(f)[:-4].upper(), d))
    print(f"cesta: {len(dados)} ativos desde {ini}", flush=True)

    res = {}; fundo = {}; folgas = {}; maes = {}; porma = {}
    t0 = time.time()
    for tk, d in dados:
        p = prep(d); ctx, qual = contexto(p); P = padroes(p)
        l = p["l"]; n = len(l)
        idx = np.flatnonzero(ctx)
        for i in idx:
            if i + FUNDO_JAN + 2 >= n: continue
            e = p["c"][i]; s = stops(p, i)["minima_do_sinal"]
            r = simula(p, i, e, s)
            if r is None: continue
            fut = l[i+1:i+1+FUNDO_JAN].min()
            acertou = bool(fut >= l[i])
            folga = bool(fut >= l[i] - 0.3*p["atr"][i]) if np.isfinite(p["atr"][i]) else acertou
            for nome, m in P.items():
                if not m[i]: continue
                res.setdefault(nome, []).append(r[0])
                if r[0] > 0: maes.setdefault(nome, []).append(r[1])   # MAE so dos trades que deram certo
                fundo.setdefault(nome, []).append(acertou)
                folgas.setdefault(nome, []).append(folga)
                if nome == "QUALQUER":
                    porma.setdefault(int(qual[i]), []).append((r[0], acertou))
    print(f"  ({time.time()-t0:.0f}s)\n")

    print("PADRAO            fundo exato | fundo +-0.3ATR | resultado (stop na minima do sinal) | MAE dos ganhadores")
    ordem = sorted(res, key=lambda k: -np.mean(fundo[k]))
    for k in ordem:
        a = np.array(res[k]); fd = np.mean(fundo[k])*100; fg = np.mean(folgas[k])*100
        mm = np.median(maes[k]) if maes.get(k) else float("nan")
        if len(a) < 40: continue
        print(f"  {k:<16} {fd:5.1f}%      | {fg:5.1f}%        | {st(res[k])} | mediana {mm:.2f}R  p80 {np.percentile(maes[k],80):.2f}R")

    print("\nPor media tocada (sem filtro de padrao):")
    for ma in sorted(porma):
        v = porma[ma]; a = np.array([x[0] for x in v]); fd = np.mean([x[1] for x in v])*100
        print(f"  EMA{ma:<4} n={len(a):>5} acertou o fundo {fd:4.1f}%  win {np.mean(a>0)*100:3.0f}%  exp {a.mean():+.3f}R")

    if fase != "2": return
    print("\n" + "="*70)
    print("ONDE FICA O STOP (nos 3 padroes com melhor acerto de fundo)")
    melhores = [k for k in ordem if len(res.get(k, [])) >= 150][:3] + ["QUALQUER"]
    out = {}
    for tk, d in dados:
        p = prep(d); ctx, _ = contexto(p); P = padroes(p); n = len(p["c"])
        for i in np.flatnonzero(ctx):
            if i + 2 >= n: continue
            sv = stops(p, i)
            for nome in melhores:
                if not P[nome][i]: continue
                for sn, s in sv.items():
                    r = simula(p, i, p["c"][i], s)
                    if r is None: continue
                    out.setdefault((nome, sn), []).append(r[0])
    for nome in melhores:
        print(f"\n  {nome}")
        for sn in ("minima_do_sinal","fundo_3_candles","ultimo_pivo","1_ATR","15_ATR","abaixo_EMA50"):
            v = out.get((nome, sn))
            if v and len(v) >= 40:
                a = np.array(v)
                print(f"    {sn:<18} {st(v)}  perdedores {np.mean(a<=-0.99)*100:3.0f}%")




def fase3():
    """Entrar no FECHAMENTO do candle de reversao x esperar o ROMPIMENTO da maxima dele."""
    import glob
    arqs = sorted(glob.glob("prices_todos/*.csv"))
    dados = []
    for f in arqs:
        d = pd.read_csv(f, parse_dates=["date"]).set_index("date")
        d.columns = [x.capitalize() for x in d.columns]
        d = d[d.index >= "2015-01-01"]
        if len(d) >= 400: dados.append(d)
    alvo = ["ENGOLFO", "MARTELO", "FURA_FUNDO", "1o_VERDE", "FECHA_TERCO", "QUALQUER"]
    A = {}; B = {}; C = {}
    for d in dados:
        p = prep(d); ctx, _ = contexto(p); P = padroes(p)
        o, h, l, c, atr = p["o"], p["h"], p["l"], p["c"], p["atr"]; n = len(c)
        for i in np.flatnonzero(ctx):
            if i + 3 >= n: continue
            for nome in alvo:
                if not P[nome][i]: continue
                # A: entrada no fechamento, stop 1.5 ATR
                r = simula(p, i, c[i], c[i] - 1.5*atr[i])
                if r: A.setdefault(nome, []).append(r[0])
                # B: buy stop na maxima do candle, valido so no dia seguinte
                gat = h[i] * 1.001
                if h[i+1] >= gat:
                    ent = max(gat, o[i+1])
                    r = simula(p, i+1, ent, min(l[i], l[i+1])*0.999)
                    if r: B.setdefault(nome, []).append(r[0])
                    r = simula(p, i+1, ent, ent - 1.5*atr[i+1])
                    if r: C.setdefault(nome, []).append(r[0])
    print("\n" + "="*70)
    print("ENTRADA NO FECHAMENTO x ESPERAR O ROMPIMENTO DA MAXIMA DO CANDLE")
    print(f"  {'padrao':<14}{'fecha. stop 1.5ATR':<26}{'rompe. stop no fundo':<26}{'rompe. stop 1.5ATR'}")
    for nome in alvo:
        f = lambda v: st(v) if v and len(v) >= 40 else "n<40"
        print(f"  {nome:<14}{f(A.get(nome)):<26}{f(B.get(nome)):<26}{f(C.get(nome))}")
    if B.get("QUALQUER") and A.get("QUALQUER"):
        print(f"\n  aproveitamento do rompimento: {len(B['QUALQUER'])/max(len(A['QUALQUER']),1)*100:.0f}% dos sinais romperam a maxima no dia seguinte")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[2] == "3": fase3()
    else: main()
