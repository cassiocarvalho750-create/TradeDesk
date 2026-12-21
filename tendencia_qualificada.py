#!/usr/bin/env python3
"""TENDENCIA QUALIFICADA — a mare do semanal (e o veto do mensal).

Tres perguntas no SEMANAL, para compra (venda = espelho exato):
  1) topos e fundos ASCENDENTES: os 2 ultimos topos sobem e os 2 ultimos fundos sobem
  2) medias ALINHADAS: MME9 > MME21 > MME50
     - em retracao vale "parcial": a 9 pode ter cruzado abaixo da 21,
       desde que a 21 siga acima da 50
  3) o preco RESPEITA as medias: nos toques historicos (minima encosta na media),
     a semana fecha acima dela na maioria das vezes

Alem disso devolve:
  media_parada : em qual media o ativo costuma se apoiar (9, 21 ou 50) —
                 quanto mais curta, mais forte a tendencia
  mensal_ok    : o MENSAL tem topos e fundos ascendentes (a escala maior manda)
"""
import numpy as np
import pandas as pd

TOL_TOQUE = 1.005      # a minima "encosta" na media com ate 0,5% de folga
JAN_RESP = 60          # semanas olhadas para medir o respeito as medias
MIN_TOQUES = 4         # abaixo disso nao da para falar em historico
TX_RESP = 0.70         # respeita em 70% dos toques
MEDIAS = (9, 21, 50)   # as medias do semanal: a 9 acima da 21 e as duas acima
                       # da 50. Sao 21 e nao 20 — periodo definido pelo usuario.
PIVO = 5               # barras de cada lado no pivo semanal. 5 = leitura tolerante:
                       # ignora os repiques pequenos e enxerga so os topos e
                       # fundos que contam. Medido melhor que 3 nos dois lados.


def _ema(s, n): return s.ewm(span=n, adjust=False).mean()


def _pivos(h, l, k=3):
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


def _tf_ascendentes(h, l, lado="compra", k=PIVO):
    """2 topos e 2 fundos seguidos na direcao da tendencia."""
    seq = _pivos(h, l, k)
    topos = [i for i, t in seq if t == "T"][-2:]
    fundos = [i for i, t in seq if t == "F"][-2:]
    if len(topos) < 2 or len(fundos) < 2: return False
    if lado == "compra":
        return bool(h[topos[1]] > h[topos[0]] and l[fundos[1]] > l[fundos[0]])
    return bool(h[topos[1]] < h[topos[0]] and l[fundos[1]] < l[fundos[0]])


def _respeito(w, e9, e20, e50, lado="compra"):
    """Um TOQUE e quando o preco vem buscar as medias (a minima encosta na de 9).
    RESPEITOU se a semana fechou sem perder a de 50 — a estrutura segue de pe.
    O recuo que vai da 9 ate a 20 ou a 50 e normal e nao conta como desrespeito:
    e isso que define a media de parada do ativo.
    Devolve (taxa, n_toques, media_de_parada)."""
    h = w["High"].values; l = w["Low"].values; c = w["Close"].values
    ini = max(1, len(c)-JAN_RESP)
    toques = 0; ok = 0; fundo = {MEDIAS[0]: 0, MEDIAS[1]: 0, MEDIAS[2]: 0}
    for i in range(ini, len(c)):
        if not (np.isfinite(e9[i]) and np.isfinite(e50[i])): continue
        if lado == "compra":
            if not (l[i] <= e9[i]*TOL_TOQUE): continue      # veio buscar as medias
            if c[i-1] <= e9[i-1]: continue                   # ja estava la dentro
            toques += 1
            if c[i] > e50[i]: ok += 1                        # nao perdeu a estrutura
            # ate onde foi buscar: a media de parada deste toque
            if l[i] <= e50[i]*TOL_TOQUE: fundo[MEDIAS[2]] += 1
            elif l[i] <= e20[i]*TOL_TOQUE: fundo[MEDIAS[1]] += 1
            else: fundo[MEDIAS[0]] += 1
        else:
            if not (h[i] >= e9[i]/TOL_TOQUE): continue
            if c[i-1] >= e9[i-1]: continue
            toques += 1
            if c[i] < e50[i]: ok += 1
            if h[i] >= e50[i]/TOL_TOQUE: fundo[MEDIAS[2]] += 1
            elif h[i] >= e20[i]/TOL_TOQUE: fundo[MEDIAS[1]] += 1
            else: fundo[MEDIAS[0]] += 1
    if toques < MIN_TOQUES: return 0.0, toques, None
    parada = max(fundo, key=lambda k: fundo[k]) if any(fundo.values()) else None
    return ok/toques, toques, parada


def avalia(d, lado="compra"):
    """d = diario. Devolve o diagnostico do semanal + mensal, ou None."""
    w = d.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min",
                                 "Close":"last"}).dropna()
    if len(w) < 70: return None
    c = w["Close"]
    e9, e20, e50 = (_ema(c, n).values for n in MEDIAS)
    h = w["High"].values; l = w["Low"].values
    i = len(c)-1

    p1 = _tf_ascendentes(h, l, lado, PIVO)

    if lado == "compra":
        plena = bool(e9[i] > e20[i] > e50[i])
        parcial = bool(e20[i] > e50[i] and e9[i] <= e20[i])
    else:
        plena = bool(e9[i] < e20[i] < e50[i])
        parcial = bool(e20[i] < e50[i] and e9[i] >= e20[i])
    p2 = plena or parcial

    taxa, ntoques, parada = _respeito(w, e9, e20, e50, lado)
    p3 = bool(taxa >= TX_RESP and ntoques >= MIN_TOQUES)

    # mensal: topos e fundos ascendentes (a escala maior manda na menor)
    m = d.resample("ME").agg({"Open":"first","High":"max","Low":"min",
                              "Close":"last"}).dropna()
    mensal_ok = None
    if len(m) >= 20:
        mensal_ok = _tf_ascendentes(m["High"].values, m["Low"].values, lado, 3)

    return {
        "qualificada": bool(p1 and p2 and p3),
        "p1_topos_fundos": bool(p1),
        "p2_medias": ("plena" if plena else ("retracao" if parcial else "nao")),
        "p3_respeita": bool(p3),
        "respeito_pct": round(taxa*100),
        "respeito_toques": int(ntoques),
        "media_parada": parada,
        "mensal_ok": mensal_ok,
    }


# ---------------------------------------------------------------------------
# VERSAO EM SERIE: calcula o diagnostico para TODAS as semanas de uma vez.
# Usada no backtest (avaliar semana a semana refazendo tudo e lento demais).
# Nada aqui olha o futuro: um pivo em j so entra a partir de j+3, e cada
# pregao recebe o estado da ultima semana FECHADA antes dele.
# ---------------------------------------------------------------------------
def serie(d, lado="compra"):
    w = d.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min",
                                 "Close":"last"}).dropna()
    if len(w) < 70: return None
    c = w["Close"]; h = w["High"].values; l = w["Low"].values; cv = c.values
    e9, e20, e50 = (_ema(c, n).values for n in MEDIAS)
    nw = len(cv)

    # --- pivos confirmados, acumulando ---
    seq = _pivos(h, l, PIVO)
    p1 = np.zeros(nw, bool)
    topos = []; fundos = []; ptr = 0
    for i in range(nw):
        while ptr < len(seq) and seq[ptr][0] + PIVO <= i:
            j, t = seq[ptr]
            (topos if t == "T" else fundos).append(j); ptr += 1
        if len(topos) >= 2 and len(fundos) >= 2:
            t2, t1 = topos[-1], topos[-2]; f2, f1 = fundos[-1], fundos[-2]
            p1[i] = ((h[t2] > h[t1] and l[f2] > l[f1]) if lado == "compra"
                     else (h[t2] < h[t1] and l[f2] < l[f1]))

    # --- alinhamento das medias ---
    if lado == "compra":
        plena = (e9 > e20) & (e20 > e50)
        parcial = (e20 > e50) & (e9 <= e20)
    else:
        plena = (e9 < e20) & (e20 < e50)
        parcial = (e20 < e50) & (e9 >= e20)

    # --- toques e respeito, em janela movel ---
    toque = np.zeros(nw, bool); respeitou = np.zeros(nw, bool)
    prof = np.zeros(nw, np.int16)
    for i in range(1, nw):
        if not (np.isfinite(e9[i]) and np.isfinite(e50[i])): continue
        if lado == "compra":
            if l[i] <= e9[i]*TOL_TOQUE and cv[i-1] > e9[i-1]:
                toque[i] = True; respeitou[i] = cv[i] > e50[i]
                prof[i] = MEDIAS[2] if l[i] <= e50[i]*TOL_TOQUE else (MEDIAS[1] if l[i] <= e20[i]*TOL_TOQUE else MEDIAS[0])
        else:
            if h[i] >= e9[i]/TOL_TOQUE and cv[i-1] < e9[i-1]:
                toque[i] = True; respeitou[i] = cv[i] < e50[i]
                prof[i] = MEDIAS[2] if h[i] >= e50[i]/TOL_TOQUE else (MEDIAS[1] if h[i] >= e20[i]/TOL_TOQUE else MEDIAS[0])

    p3 = np.zeros(nw, bool); taxa = np.zeros(nw); ntoq = np.zeros(nw, np.int16)
    parada = np.zeros(nw, np.int16)
    for i in range(nw):
        a = max(0, i-JAN_RESP+1)
        tq = int(toque[a:i+1].sum())
        ntoq[i] = tq
        if tq >= MIN_TOQUES:
            ok = int(respeitou[a:i+1].sum()); taxa[i] = ok/tq
            p3[i] = taxa[i] >= TX_RESP
            pr = prof[a:i+1][toque[a:i+1]]
            if len(pr): parada[i] = int(np.bincount(pr).argmax())

    est = pd.DataFrame({
        "qualificada": p1 & (plena | parcial) & p3,
        "p1_topos_fundos": p1,
        "p2_medias": np.where(plena, "plena", np.where(parcial, "retracao", "nao")),
        "p3_respeita": p3, "respeito_pct": (taxa*100).round().astype(int),
        "respeito_toques": ntoq, "media_parada": parada,
    }, index=w.index)

    # --- mensal: topos e fundos ascendentes ---
    m = d.resample("ME").agg({"High":"max","Low":"min","Close":"last"}).dropna()
    mo = pd.Series(False, index=m.index)
    if len(m) >= 20:
        sm = _pivos(m["High"].values, m["Low"].values, 3)
        tt = []; ff = []; q = 0
        for i in range(len(m)):
            while q < len(sm) and sm[q][0] + 3 <= i:
                j, t = sm[q]; (tt if t == "T" else ff).append(j); q += 1
            if len(tt) >= 2 and len(ff) >= 2:
                hm = m["High"].values; lm = m["Low"].values
                mo.iloc[i] = ((hm[tt[-1]] > hm[tt[-2]] and lm[ff[-1]] > lm[ff[-2]])
                              if lado == "compra"
                              else (hm[tt[-1]] < hm[tt[-2]] and lm[ff[-1]] < lm[ff[-2]]))
    # cada barra so vale no pregao seguinte ao seu fechamento
    est.index = est.index + pd.Timedelta(days=3)
    mo.index = mo.index + pd.Timedelta(days=1)
    out = est.reindex(d.index, method="ffill")
    out["mensal_ok"] = mo.reindex(d.index, method="ffill").fillna(False)
    return out
