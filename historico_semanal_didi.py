#!/usr/bin/env python3
"""
HISTORICO REAL (forward test) das entradas do DIDI no diario, nos ativos com gatilho no semanal.
Regra combinada em dez/2026:
  ENTRA   gatilho semanal com a semana FECHADA + entrada do DIDI no diario (candle fechado); compra stop 1 centavo
          acima da maxima do candle do DIDI, valida so no pregao seguinte (se abrir acima, compra na abertura);
          uma posicao por ativo. Ate 26/12/2026 era na abertura seguinte: +0,38R em 336 operacoes, contra +0,36R em 268
  STOP    1 centavo abaixo do ultimo fundo (pivo 3x3) do diario
  SAIDA   metade no 2:1; ai o stop do resto sobe para a entrada, e o resto sai de TRES jeitos, lado a lado:
            alvo3   no 3:1
            mme21   abertura seguinte ao fechamento abaixo da MME21
            trix21  abertura seguinte ao TRIX diario (9,4) vendido OU fechamento abaixo da MME21
TIPO      regra (acima) | antecipada: DIDI com a semana ainda ABERTA e o candle semanal ja dando o gatilho. Contada a parte, com
          as mesmas saidas e uma posicao por ativo dentro do tipo; 'semana' diz se a sexta confirmou (sim | nao)
Resultado em R, com slippage de 0,10% por lado. Se stop e alvo caem no mesmo candle, conta o stop.
"""
import csv, datetime, os
import numpy as np, pandas as pd

DIR = os.path.dirname(os.path.abspath(__file__))
ARQ = os.path.join(DIR, "historico_semanal_didi.csv")
SAIDAS = ("alvo3", "mme21", "trix21")
SLIP = 0.001
R_MIN, R_MAX = 0.005, 0.20
FIXOS = ["data_sinal", "ticker", "market", "data_gatilho", "setups", "fechamento", "maxima", "stop", "figuras", "registrado_em", "tipo", "semana"]
FIM = ("cancelada", "encerrada", "nao disparou")
CALC = ["situacao", "data_entrada", "entrada", "alvo_2r", "alvo_3r", "r_pct", "data_2r"] + [f"{k}_{s}" for s in SAIDAS for k in ("r", "fechada", "dias")] + ["atualizado"]


def _r(px, e, st):
    """Resultado em R ja com slippage nas duas pontas."""
    return (px*(1-SLIP) - e*(1+SLIP)) / (e*(1+SLIP) - st*(1-SLIP))


def sinais_saida(c):
    """c = fechamentos. Devolve {saida: vetor bool de 'sai na proxima abertura'}."""
    import bt_engine as bt
    t, s = bt.trix(c); m = (c < c.ewm(span=21, adjust=False).mean()).values
    return {"alvo3": None, "mme21": m, "trix21": m | (t < s).values}


def simula(o, h, l, c, sai, i, st):
    """Entra na abertura do candle i. Devolve dict com o dia do 2:1 e, por saida, (R, indice da saida ou None se aberta)."""
    n = len(c); e = o[i]; q = e - st; a2, a3 = e + 2*q, e + 3*q; x2 = None; fim = None
    for x in range(i, n):                                   # primeira perna: 2:1 ou stop original
        if x > i and o[x] <= st: fim = (_r(o[x], e, st), x); break
        if l[x] <= st: fim = (_r(st, e, st), x); break
        if h[x] >= a2: x2 = x; r2 = _r(max(a2, o[x]) if x > i else a2, e, st); break
    if x2 is None: return {"x2": None, **{s: fim or (_r(c[-1], e, st), None) for s in SAIDAS}}
    out = {"x2": x2}
    for s in SAIDAS:
        v = sai[s]; r = None
        for x in range(x2, n):
            if x > x2:
                if v is not None and v[x-1]: r = (_r(o[x], e, st), x); break       # saida pedida no fechamento anterior
                if o[x] <= e: r = (_r(o[x], e, st), x); break
                if l[x] <= e: r = (_r(e, e, st), x); break
                if v is None and h[x] >= a3: r = (_r(max(a3, o[x]), e, st), x); break
        f = r or (_r(c[-1], e, st), None)
        out[s] = ((r2 + f[0])/2, f[1])
    return out


# backtest da MESMA regra (teste_maxima.py: 268 operacoes, nov/2020 a set/2026): acerto % e ganho medio em R
BACKTEST = {"n": 268, "alvo3": [46, 0.41], "mme21": [46, 0.36], "trix21": [46, 0.35]}
# teste_semana_formando.py, semana ainda em formacao, 1 posicao por ativo
BACKTEST_ANT = {"n": 240, "alvo3": [41, 0.24], "mme21": [41, 0.24], "trix21": [41, 0.19]}


def _le():
    if not os.path.exists(ARQ): return []
    with open(ARQ, encoding="utf-8") as f: L = list(csv.DictReader(f))
    for x in L:                                              # linha da regra antiga (compra na abertura): recalcula com a ordem na maxima
        if not x.get("maxima"): x["situacao"] = ""
        x["tipo"] = x.get("tipo") or "regra"
    return L


def _grava(L):
    with open(ARQ, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIXOS + CALC, extrasaction="ignore", restval=""); w.writeheader(); w.writerows(L)


def _ativa(x): return x.get("situacao") not in ("cancelada", "nao disparou") and not x.get("fechada_mme21")


def registra(L, dia):
    """Acrescenta as entradas novas. So candle diario FECHADO e uma posicao por ativo em cada tipo."""
    novos = 0; agora = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    for x in dia:
        ant = x.get("entrada_ant")
        for n, tipo in [(v, "regra") for v in x.get("entradas") or []] + ([(ant, "antecipada")] if ant else []):   # da mais velha para a mais nova
            if x.get("aberto") and n["data"] == x["candle"]: continue            # pregao ainda aberto: espera o fechamento
            st = n["stop"]; r = (n["entrada"]-st)/n["entrada"]
            if not R_MIN <= r <= R_MAX: continue
            todas = [y for y in L if y["ticker"] == x["ticker"]]; meus = [y for y in todas if y["tipo"] == tipo]
            if any(y["data_sinal"] == n["data"] or _ativa(y) or (y.get("fechada_mme21") or "") > n["data"] for y in meus): continue
            igual = next((y for y in todas if y["data_sinal"] == n["data"]), None)
            if igual:                        # semana que acabou antes da sexta (feriado): o que parecia antecipado era a regra
                if tipo == "regra": igual.update(tipo="regra", semana="", data_gatilho=n["gatilho"], setups="+".join(n["setups"])); novos += 1
                continue
            L.append({"data_sinal": n["data"], "ticker": x["ticker"], "market": x["market"], "data_gatilho": n["gatilho"], "setups": "+".join(n["setups"]),
                      "fechamento": n["fech"], "maxima": n["max"], "stop": st, "figuras": "; ".join(f"{f['nome']} {f['estado'].lower()}" for f in x.get("figuras") or []), "registrado_em": agora, "tipo": tipo, "semana": ""})
            novos += 1
    return novos


def confirma(L, semanas, hoje=None):
    """Nas antecipadas, marca se a semana fechou com o gatilho. semanas = {ticker: [sextas com gatilho fechado]}, so as duas ultimas semanas."""
    from scanner_semanal_rapf import _semana_fechada
    hoje = pd.Timestamp(hoje) if hoje is not None else pd.Timestamp(datetime.date.today())
    for x in L:
        if x["tipo"] != "antecipada" or x.get("semana") or x["ticker"] not in semanas: continue
        sexta = pd.Timestamp(x["data_gatilho"])
        if _semana_fechada(sexta, x["market"], hoje) and (hoje - sexta).days <= 13: x["semana"] = "sim" if x["data_gatilho"] in semanas[x["ticker"]] else "nao"


def calcula(x, d):
    """Atualiza a linha x com os candles diarios FECHADOS d. Precos na escala do dia do sinal (dividendos nao mexem na tela)."""
    ds = pd.Timestamp(x["data_sinal"])
    if ds not in d.index: return
    k = int(d.index.get_loc(ds)); o, h, l, c = (d[q].values.astype(float) for q in ("Open", "High", "Low", "Close"))
    fator = c[k]/float(x["fechamento"]); st = float(x["stop"])*fator; i = k+1
    esc = fator if abs(fator-1) <= 0.2 else 1.0                              # diferenca grande = desdobramento: mostra o preco de hoje
    dt = lambda j: d.index[j].strftime("%Y-%m-%d"); x.update({q: "" for q in CALC if q != "atualizado"})
    if not x.get("maxima"): x["maxima"] = round(h[k]/esc, 2)
    ordem = h[k] + 0.01                                                      # compra stop, so no pregao seguinte
    if i >= len(d): x["situacao"] = "aguardando"; return
    if o[i] <= st: x.update(situacao="cancelada", data_entrada=dt(i)); return
    if h[i] < ordem: x["situacao"] = "nao disparou"; return
    e = max(ordem, o[i]); o = o.copy(); o[i] = e; q = e-st; z = simula(o, h, l, c, sinais_saida(d["Close"]), i, st)
    x.update(data_entrada=dt(i), entrada=round(e/esc, 2), alvo_2r=round((e+2*q)/esc, 2), alvo_3r=round((e+3*q)/esc, 2), r_pct=round(q/e*100, 1),
             data_2r=dt(z["x2"]) if z["x2"] is not None else "")
    for s in SAIDAS:
        r, j = z[s]; x[f"r_{s}"] = round(float(r), 2); x[f"fechada_{s}"] = dt(j) if j is not None else ""; x[f"dias_{s}"] = (j if j is not None else len(d)-1) - i
    ab = [s for s in SAIDAS if not x[f"fechada_{s}"]]
    x["situacao"] = "encerrada" if not ab else "parcial" if z["x2"] is not None else "aberta"


def _pendente(x): return x.get("situacao") not in FIM


def atualiza(L, dados=None, cache=None):
    """Baixa os candles dos ativos com operacao em andamento e recalcula. Se um ativo nao baixar, fica o que ja estava."""
    pend = [x for x in L if _pendente(x)]
    if not pend: return
    if dados is None:
        import scanner as sc; cache = {} if cache is None else cache; falta = sorted({x["ticker"] for x in pend} - set(cache))
        if falta: cache.update({t: None for t in falta}); cache.update(sc.fetch_batch(falta, timeframe="1d"))
        dados = cache
    try: from registro_sinais import _mercado_fechado, _agora_brt; hoje = _agora_brt().strftime("%Y-%m-%d")
    except Exception: _mercado_fechado, hoje = (lambda m: True), ""
    agora = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    for x in pend:
        d = dados.get(x["ticker"])
        if d is None: print(f"  [historico semanal+didi] {x['ticker']}: sem dados, mantido como estava"); continue
        d = d.dropna(subset=["Open", "High", "Low", "Close"])
        if len(d) and d.index[-1].strftime("%Y-%m-%d") == hoje and not _mercado_fechado(x["market"]): d = d.iloc[:-1]
        try: calcula(x, d); x["atualizado"] = agora
        except Exception as ex: print(f"  [historico semanal+didi] {x['ticker']}: {ex}")


def para_pagina(L):
    num = lambda v: None if v in (None, "") else float(v)
    ops = [{**{k: x.get(k) or "" for k in ("data_sinal", "ticker", "market", "data_gatilho", "setups", "figuras", "situacao", "data_entrada", "data_2r", "tipo", "semana")},
            **{k: num(x.get(k)) for k in ("fechamento", "maxima", "stop", "entrada", "alvo_2r", "alvo_3r", "r_pct")},
            "r": {s: num(x.get(f"r_{s}")) for s in SAIDAS}, "fechada": {s: x.get(f"fechada_{s}") or "" for s in SAIDAS}} for x in L]
    ops.sort(key=lambda x: (x["situacao"] in FIM, [-int(p) for p in x["data_sinal"].split("-")]))
    def resumo(ops):
      res = {}
      for s in SAIDAS:
        v = [o["r"][s] for o in ops if o["fechada"][s] and o["r"][s] is not None]
        res[s] = {"n": len(v), "acerto": round(100*sum(z > 0 for z in v)/len(v)) if v else None, "media": round(sum(v)/len(v), 2) if v else None, "soma": round(sum(v), 1)}
      return res
    regra, ant = ([o for o in ops if o["tipo"] == t] for t in ("regra", "antecipada"))
    return {"ops": regra, "resumo": resumo(regra), "backtest": BACKTEST, "ops_ant": ant, "resumo_ant": resumo(ant), "backtest_ant": BACKTEST_ANT}


def roda(dia, dados=None, semanas=None):
    L = _le(); cache = {}; atualiza(L, dados, cache); n = 0
    for _ in range(12):                         # uma ordem nova por ativo a cada volta: se ela nao disparou, a proxima entrada do DIDI vale
        k = registra(L, dia)
        if not k: break
        n += k; atualiza(L, dados, cache)
    if semanas: confirma(L, semanas)
    _grava(L); print(f"  [historico semanal+didi] +{n} entradas, {sum(_pendente(x) for x in L)} em andamento, {len(L)} no total")
    return para_pagina(L)
