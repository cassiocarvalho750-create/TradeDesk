#!/usr/bin/env python3
"""
HISTORICO SIMULADO das entradas do DIDI no SEMANAL, nos ativos com gatilho RAPF/9.1 no MENSAL. Mesmo desenho de historico_semanal_didi.py:
  ENTRA   gatilho com o MES fechado + DIDI num candle semanal fechado dentro do prazo; compra stop 1 centavo acima da maxima dele,
          valida so na semana seguinte (se abrir acima, compra na abertura); uma posicao por ativo
  STOP    1 centavo abaixo do ultimo fundo do semanal; risco de ate 30%
  SAIDA   metade no 2:1, stop do resto na entrada, e o resto por tres saidas: 3:1 | fechamento SEMANAL abaixo da MME21 | TRIX semanal ou MME21
Compra, stop e alvos sao acompanhados nos candles diarios; as saidas por media so olham semana fechada.
TIPO regra | antecipada (DIDI com o mes ainda aberto; a coluna 'semana' diz se o MES confirmou: sim | nao)
"""
import datetime, importlib.util, os
import numpy as np, pandas as pd

DIR = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("_hist_mensal", os.path.join(DIR, "historico_semanal_didi.py")); H = importlib.util.module_from_spec(_s); _s.loader.exec_module(H)
H.ARQ = os.path.join(DIR, "historico_mensal_didi.csv"); H.R_MAX = 0.30
# teste_mensal.py e teste_mensal2.py: acerto % e ganho medio em R, uma posicao por ativo
H.BACKTEST = {"n": 113, "alvo3": [57, 0.80], "mme21": [57, 0.75], "trix21": [57, 0.68]}
H.BACKTEST_ANT = {"n": 124, "alvo3": [52, 0.55], "mme21": [52, 0.56], "trix21": [52, 0.45]}


def calcula(x, d, hoje=None):
    """Atualiza a linha x com os candles DIARIOS fechados d. Precos na escala do dia do sinal."""
    from scanner_semanal_rapf import semanal, _semana_fechada
    hoje = pd.Timestamp(hoje) if hoje is not None else pd.Timestamp(datetime.date.today())
    w = semanal(d); s = pd.Timestamp(x["data_sinal"])
    if s not in w.index: return
    j = int(w.index.get_loc(s)); pw = d.index.to_period("W-FRI"); ult = {p.end_time.normalize(): k for k, p in enumerate(pw)}        # ultimo pregao de cada semana
    o, h, l, c = (d[q].values.astype(float) for q in ("Open", "High", "Low", "Close")); dt = lambda k: d.index[k].strftime("%Y-%m-%d")
    f = float(w["Close"].iloc[j])/float(x["fechamento"]); esc = f if abs(f-1) <= 0.2 else 1.0; st = float(x["stop"])*f; ordem = float(w["High"].iloc[j]) + 0.01
    x.update({q: "" for q in H.CALC if q != "atualizado"})
    if j+1 >= len(w): x["situacao"] = "aguardando"; return
    fechou = lambda lab: lab != w.index[-1] or _semana_fechada(lab, x["market"], hoje); i = None
    for k in range(ult[w.index[j]]+1, ult[w.index[j+1]]+1):
        if o[k] <= st: x.update(situacao="cancelada", data_entrada=dt(k)); return
        if h[k] >= ordem: i = k; break
        if l[k] <= st: x.update(situacao="cancelada", data_entrada=dt(k)); return
    if i is None: x["situacao"] = "nao disparou" if fechou(w.index[j+1]) else "aguardando"; return
    e = max(ordem, o[i]); q = e - st
    if q/e > H.R_MAX: x.update(situacao="cancelada", data_entrada=dt(i)); return                  # abriu longe demais: risco acima de 30%
    sai = {"alvo3": None}
    for nome, v in H.sinais_saida(w["Close"]).items():
        if v is None: continue
        z = np.zeros(len(d), bool)
        for a, lab in enumerate(w.index):
            if v[a] and fechou(lab): z[ult[lab]] = True
        sai[nome] = z
    o = o.copy(); o[i] = e; z = H.simula(o, h, l, c, sai, i, st)
    x.update(data_entrada=dt(i), entrada=round(e/esc, 2), alvo_2r=round((e+2*q)/esc, 2), alvo_3r=round((e+3*q)/esc, 2), r_pct=round(q/e*100, 1), data_2r=dt(z["x2"]) if z["x2"] is not None else "")
    for k in H.SAIDAS:
        r, y = z[k]; x[f"r_{k}"] = round(float(r), 2); x[f"fechada_{k}"] = dt(y) if y is not None else ""; x[f"dias_{k}"] = (y if y is not None else len(d)-1) - i
    ab = [k for k in H.SAIDAS if not x[f"fechada_{k}"]]; x["situacao"] = "encerrada" if not ab else "parcial" if z["x2"] is not None else "aberta"


def confirma(L, meses, hoje=None):
    """Nas antecipadas, marca se o mes fechou com o gatilho. meses = {ticker: [fim de mes com gatilho fechado]}, so os dois ultimos."""
    from scanner_mensal_rapf import _mes_fechado
    hoje = pd.Timestamp(hoje) if hoje is not None else pd.Timestamp(datetime.date.today())
    for x in L:
        if x["tipo"] != "antecipada" or x.get("semana") or x["ticker"] not in meses: continue
        fim = pd.Timestamp(x["data_gatilho"])
        if _mes_fechado(fim - pd.Timedelta(days=fim.weekday()-4 if fim.weekday() > 4 else 0), x["market"], hoje) and (hoje - fim).days <= 58: x["semana"] = "sim" if x["data_gatilho"] in meses[x["ticker"]] else "nao"


def _baixa(tks):
    """10 anos, como no filtro: a MME21 e o TRIX do semanal precisam de historico."""
    import scanner as sc
    sc.TF_CONFIG["filtro"] = ("1d", "10y", None); return sc.fetch_batch(tks, timeframe="filtro", chunk=100)


H.calcula = calcula


def roda(sem, meses, dados=None):
    """sem = leituras de scanner_mensal_rapf.le_semanal com ticker e market."""
    # o candle semanal aberto nunca vira entrada (le_semanal so guarda semana fechada): 'aberto' aqui atrapalharia
    sem = [{**x, "aberto": False} for x in sem]; L = H._le(); cache = dict(dados or {})
    def atualiza():
        falta = sorted({x["ticker"] for x in L if H._pendente(x)} - set(cache))
        if falta and dados is None: cache.update({t: None for t in falta}); cache.update(_baixa(falta))
        H.atualiza(L, cache)
    atualiza(); n = 0
    for _ in range(12):
        k = H.registra(L, sem)
        if not k: break
        n += k; atualiza()
    confirma(L, meses); H._grava(L); print(f"  [historico mensal+didi] +{n} entradas, {sum(H._pendente(x) for x in L)} em andamento, {len(L)} no total")
    return H.para_pagina(L)
