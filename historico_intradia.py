#!/usr/bin/env python3
"""
HISTORICO SIMULADO das entradas do DIDI no 1 hora e no 4 horas, para os gatilhos RAPF/9.1 do diario (dia FECHADO).
Serve para comparar os dois tempos com sinais novos. Cada tempo e contado separado.
  ENTRA   compra stop 1 centavo acima da maxima do candle do DIDI, valida so no candle seguinte do mesmo tempo (se abrir acima,
          compra na abertura). Se nao disparar, vale o proximo DIDI dentro do prazo. Uma compra por gatilho e por tempo
  STOP    1 centavo abaixo do ultimo fundo do proprio tempo; a menos de 2% da compra, o stop do diario
  SAIDA   tudo no 2:1 (alvo2) ou tudo no 3:1 (alvo3), lado a lado, acompanhadas nas barras de 1h
  ROMPEU  so no 1h: o candle do DIDI fechou acima da maxima dos 10 anteriores no 1h, no 4h ou nos dois (scanner_rapf91.rompeu).
          Serve para medir se o rompimento nos dois tempos melhora o resultado. Nao tira ninguem da lista
Resultado em R, com slippage de 0,10% por lado. Se stop e alvo caem na mesma barra, conta o stop.
"""
import csv, datetime, os
import numpy as np, pandas as pd

ARQ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "historico_intradia.csv")
TEMPOS, SAIDAS, SLIP = ("1h", "4h"), ("alvo2", "alvo3"), 0.001
R_MIN, R_MAX = 0.001, 0.15
FIXOS = ["tempo", "data_sinal", "ticker", "market", "data_gatilho", "setups", "fechamento", "maxima", "stop", "stop_de", "registrado_em", "rompeu"]
CALC = ["situacao", "data_entrada", "entrada", "alvo_2r", "alvo_3r", "r_pct"] + [f"{k}_{s}" for s in SAIDAS for k in ("r", "fechada")] + ["atualizado"]
FIM = ("cancelada", "encerrada", "nao disparou")
# teste_tempos.py: 160 ativos, fev/2024 a dez/2026
BACKTEST = {"1h": {"n": 483, "alvo2": [39, 0.08], "alvo3": [31, 0.15]}, "4h": {"n": 364, "alvo2": [41, 0.15], "alvo3": [34, 0.22]}}
# teste_confirma4h.py: as mesmas 483 entradas do 1h, separadas pelo rompimento
ROMPEU = {"dois": ("1h4h",), "so1h": ("1h",), "nao": ("4h", "nao")}
BACKTEST_ROMPEU = {"dois": {"n": 143, "alvo2": [43, 0.17], "alvo3": [35, 0.25]}, "so1h": {"n": 111, "alvo2": [39, 0.09], "alvo3": [30, 0.08]},
                   "nao": {"n": 229, "alvo2": [37, 0.03], "alvo3": [30, 0.13]}}


def _le():
    if not os.path.exists(ARQ): return []
    with open(ARQ, encoding="utf-8") as f: return list(csv.DictReader(f))


def _grava(L):
    with open(ARQ, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIXOS + CALC, extrasaction="ignore", restval=""); w.writeheader(); w.writerows(L)


def _pendente(x): return x.get("situacao") not in FIM


def registra(L, ents):
    """ents = [{ticker, market, 1h: [entradas], 4h: [entradas]}], cada lista da mais velha para a mais nova. No maximo uma por gatilho e tempo a cada volta."""
    from scanner_rapf91 import ajusta_stop
    novos = 0; agora = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    for x in ents:
        for tp in TEMPOS:
            for v in x.get(tp) or []:
                meus = [y for y in L if y["tempo"] == tp and y["ticker"] == x["ticker"] and y["data_gatilho"] == v["gatilho"]]
                if any(y.get("situacao") not in ("nao disparou", "cancelada") or y["data_sinal"] >= v["data"] for y in meus): continue
                n = ajusta_stop(v, v["stop_dia"], tp)
                if not R_MIN <= (n["entrada"]-n["stop"])/n["entrada"] <= R_MAX: continue
                L.append({"tempo": tp, "data_sinal": v["data"], "ticker": x["ticker"], "market": x["market"], "data_gatilho": v["gatilho"], "setups": "+".join(v["setups"]),
                          "fechamento": v["fech"], "maxima": v["max"], "stop": n["stop"], "stop_de": n["stop_de"], "registrado_em": agora})
                novos += 1
    return novos


def _r(px, e, st): return (px*(1-SLIP) - e*(1+SLIP)) / (e*(1+SLIP) - st*(1-SLIP))


def calcula(x, d, agora):
    """Atualiza a linha x com as barras de 1h (colunas O/H/L/C e Fim). So usa barra fechada."""
    from scanner_rapf91 import agrupa, ATRASO, mercado
    lim = np.datetime64(agora) - np.timedelta64(ATRASO[mercado(x["ticker"])], "m"); d = d[d["Fim"].values <= lim]
    g = agrupa(d, x["ticker"], 1 if x["tempo"] == "1h" else 4); t = pd.Timestamp(x["data_sinal"])
    if t not in g.index: return
    j = int(g.index.get_loc(t)); o, h, l, c = (d[k].values.astype(float) for k in ("Open", "High", "Low", "Close")); dt = lambda k: d.index[k].strftime("%Y-%m-%d %H:%M")
    f = float(g["Close"].iloc[j])/float(x["fechamento"]); esc = f if abs(f-1) <= 0.2 else 1.0; st = float(x["stop"])*f; en = float(g["High"].iloc[j]) + 0.01
    x.update({k: "" for k in CALC if k != "atualizado"})
    if j+1 >= len(g): x["situacao"] = "aguardando"; return
    a, b = int(g["k0"].iloc[j+1]), int(g["k1"].iloc[j+1]); fechou = np.datetime64(g["Fim"].iloc[j+1]) <= lim
    if o[a] <= st: x.update(situacao="cancelada", data_entrada=dt(a)); return
    q = np.flatnonzero(h[a:b+1] >= en)
    if not len(q): x["situacao"] = "nao disparou" if fechou else "aguardando"; return
    k = a + int(q[0]); e = max(en, o[k]); r = e - st
    x.update(data_entrada=dt(k), entrada=round(e/esc, 2), alvo_2r=round((e+2*r)/esc, 2), alvo_3r=round((e+3*r)/esc, 2), r_pct=round(r/e*100, 1))
    for s, m in (("alvo2", 2), ("alvo3", 3)):
        alvo = e + m*r; S, T = np.flatnonzero(l[k:] <= st), np.flatnonzero(h[k:] >= alvo); i, w = (S[0] if len(S) else 10**9), (T[0] if len(T) else 10**9)
        if i == w == 10**9: x[f"r_{s}"] = round(_r(c[-1], e, st), 2); continue
        z = k + int(min(i, w)); px = (min(st, o[z]) if z > k else st) if i <= w else (max(alvo, o[z]) if z > k else alvo)
        x[f"r_{s}"] = round(_r(px, e, st), 2); x[f"fechada_{s}"] = dt(z)
    ab = [s for s in SAIDAS if not x[f"fechada_{s}"]]; x["situacao"] = "encerrada" if not ab else "parcial" if len(ab) == 1 else "aberta"


def atualiza(L, dados, agora):
    carimbo = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    sem = lambda x: x["tempo"] == "1h" and not x.get("rompeu")          # linhas de antes da coluna: preenche uma vez
    falta = sorted({x["ticker"] for x in L if _pendente(x) or sem(x)} - set(dados))
    if falta:
        from scanner_rapf91 import baixa
        dados.update({t: None for t in falta}); dados.update(baixa(falta))
    for x in L:
        d = dados.get(x["ticker"])
        if d is None: continue
        if sem(x):
            try:
                from scanner_rapf91 import rompeu
                x["rompeu"] = rompeu(d, x["ticker"], x["data_sinal"]) or ("-" if pd.Timestamp(x["data_sinal"]) < d.index[0] else "")      # "-" = velha demais para os dados do 1h
            except Exception as ex: print(f"  [historico intradia] {x['ticker']}, rompimento: {ex}")
        if not _pendente(x): continue
        try: calcula(x, d, agora); x["atualizado"] = carimbo
        except Exception as ex: print(f"  [historico intradia] {x['ticker']}: {ex}")


def para_pagina(L):
    num = lambda v: None if v in (None, "") else float(v)
    ops = [{**{k: x.get(k) or "" for k in ("tempo", "data_sinal", "ticker", "market", "data_gatilho", "setups", "stop_de", "situacao", "data_entrada", "rompeu")},
            **{k: num(x.get(k)) for k in ("maxima", "stop", "entrada", "alvo_2r", "alvo_3r", "r_pct")},
            "r": {s: num(x.get(f"r_{s}")) for s in SAIDAS}, "fechada": {s: x.get(f"fechada_{s}") or "" for s in SAIDAS}} for x in L]
    ops.sort(key=lambda o: o["data_sinal"], reverse=True); ops.sort(key=lambda o: o["situacao"] in FIM); res = {}
    for tp in TEMPOS:
        res[tp] = {}
        for s in SAIDAS:
            v = [o["r"][s] for o in ops if o["tempo"] == tp and o["fechada"][s]]
            res[tp][s] = {"n": len(v), "acerto": round(100*sum(z > 0 for z in v)/len(v)) if v else None, "media": round(sum(v)/len(v), 2) if v else None}
    rom = {}
    for g, V in ROMPEU.items():
        rom[g] = {}
        for s in SAIDAS:
            v = [o["r"][s] for o in ops if o["tempo"] == "1h" and o["rompeu"] in V and o["fechada"][s]]
            rom[g][s] = {"n": len(v), "acerto": round(100*sum(z > 0 for z in v)/len(v)) if v else None, "media": round(sum(v)/len(v), 2) if v else None}
    vivas = [o for o in ops if o["situacao"] not in FIM]; mortas = [o for o in ops if o["situacao"] in FIM][:60]          # a pagina mostra as ultimas 60 terminadas; o CSV tem todas
    return {"ops": vivas + mortas, "total": len(ops), "resumo": res, "backtest": BACKTEST, "rompeu": rom, "backtest_rompeu": BACKTEST_ROMPEU}


def roda(ents, dados, agora):
    L = _le(); dados = dict(dados); atualiza(L, dados, agora); n = 0
    for _ in range(30):                         # se a ordem nao disparou, a proxima entrada do DIDI do mesmo gatilho vale
        k = registra(L, ents)
        if not k: break
        n += k; atualiza(L, dados, agora)
    _grava(L); print(f"  [historico intradia] +{n} entradas, {sum(_pendente(x) for x in L)} em andamento, {len(L)} no total")
    return para_pagina(L)
