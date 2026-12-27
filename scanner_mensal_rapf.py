#!/usr/bin/env python3
"""
============================================================================
SCANNER MENSAL — RAPF e 9.1 no grafico MENSAL, com a entrada do DIDI no SEMANAL
============================================================================
  MENSAL (o grafico do gatilho; nao ha tempo maior para filtrar)
    exigido: MME50 inclinada para cima no candle do gatilho
    melhor:  9 > 21 > 50 (so vem primeiro na lista)
  GATILHO (basta um)
    RAPF  as medias de 9 e 21 caiam, a 9 ha 2 meses ou mais, e a 9 vira para cima
    9.1   fechamento acima da MME50, minima encostou na MME20 ou na MME50 nos ultimos 10 meses,
          a 9 caia ha 3 meses e vira para cima. (Nos outros graficos o 9.1 pede a MME200; 200 meses sao
          quase 17 anos, mais que o historico da maioria: aqui vale a MME50.)
  ENTRADA pelo DIDI no SEMANAL, nos mesmos ativos
    prazo   da semana que fecha com o mes do gatilho (ou logo depois) ate o fim do mes seguinte
    compra  stop 1 centavo acima da maxima do candle semanal do DIDI, valida so na semana seguinte
    stop    1 centavo abaixo do ultimo fundo (3x3) do semanal; risco de ate 30%
  BACKTEST teste_mensal.py, 225 ativos, abr/2021 a ago/2026, uma posicao por ativo, slippage 0,10% por lado:
    113 operacoes, 57% de acerto, metade no 2:1 e o resto no 3:1 +0,80R | MME21 semanal +0,75R | TRIX/MME21 +0,68R.
    DIDI semanal com a MME50 mensal subindo e SEM gatilho no mensal: +0,50R (528). Diferenca nao comprovada.
"""
import argparse, datetime, json
import numpy as np, pandas as pd
from scanner_semanal_rapf import ema, medias, semanal, _semana_fechada, ordem, TICK

R_MIN, R_MAX = 0.005, 30.0      # R_MAX em %: limite do risco da entrada pelo DIDI no semanal
MIN_MES = 54                    # a MME50 precisa de historico
N_GRAF = 70
ESC = 1.8                       # um candle semanal anda ~2x o que anda um diario: tolerancias das figuras
SEMANAS = 7                     # semanas que o historico olha para tras


def mensal(d):
    """Candles mensais (rotulo = ultimo dia do mes) a partir do diario."""
    ag = {"Open": "first", "High": "max", "Low": "min", "Close": "last"}
    if "Volume" in d: ag["Volume"] = "sum"
    return d.resample("ME").agg(ag).dropna(subset=["Close"])


def _mes_fechado(ultimo, mercado, hoje):
    """O mes do candle 'ultimo' ja fechou? No fim de semana depois do ultimo dia util, ja."""
    ultimo = pd.Timestamp(ultimo)
    if (hoje.year, hoje.month) != (ultimo.year, ultimo.month): return hoje > ultimo
    fim = hoje + pd.offsets.MonthEnd(0)
    if len(pd.bdate_range(hoje + pd.Timedelta(days=1), fim)): return False      # ainda ha dia util no mes
    if hoje.weekday() >= 5: return True
    try:
        from registro_sinais import _mercado_fechado
        return bool(_mercado_fechado(mercado))
    except Exception: return False


def sinal_em(m, i, e):
    """Avalia o candle mensal i como gatilho. Devolve dict ou None."""
    from scanner_rapf import suporte
    if i < MIN_MES or i >= len(m): return None
    e9, e20, e21, e50 = (e[k] for k in (9, 20, 21, 50))
    if not e9[i] > e9[i-1] or not e50[i] > e50[i-1]: return None
    h, l, c = (m[k].values.astype(float) for k in ("High", "Low", "Close"))
    cai = lambda n: all(e9[i-k] <= e9[i-k-1] for k in range(1, n+1))
    rapf = cai(2) and e21[i-1] <= e21[i-2]; k = slice(i-9, i+1)
    s91 = cai(3) and c[i] > e50[i] and bool(((l[k] <= e20[k]*1.005) | (l[k] <= e50[k]*1.005)).any())
    if not (rapf or s91): return None
    sup, j = suporte(l, i); ent, stp = round(h[i] + TICK, 2), round(sup - TICK, 2); r = ent - stp
    if r <= 0 or r/ent < R_MIN: return None
    emp = 2 if e9[i] > e21[i] > e50[i] else 1 if e21[i] > e50[i] else 0
    return {"data_sinal": m.index[i].strftime("%Y-%m-%d"), "setups": (["RAPF"] if rapf else []) + (["9.1"] if s91 else []),
            "entrada": ent, "stop": stp, "alvo_2r": round(ent + 2*r, 2), "alvo_3r": round(ent + 3*r, 2), "r_pct": round(r/ent*100, 2),
            "preco": round(float(c[i]), 2), "empilhadas": emp, "suporte_data": m.index[j].strftime("%Y-%m-%d")}


def avalia(d, mercado, hoje=None):
    """(MME50 mensal subindo?, linhas ORDEM/FORMANDO, gatilho do penultimo mes fechado ou None)."""
    hoje = pd.Timestamp(hoje) if hoje is not None else pd.Timestamp(datetime.date.today())
    m = mensal(d); n = len(m)
    if n < MIN_MES + 3 or (hoje - d.index[-1]).days > 7: return False, [], None
    e = medias(m); fechado = _mes_fechado(d.index[-1], mercado, hoje); out = []; i = n-1 if fechado else n-2
    s = sinal_em(m, i, e)
    if s:
        s.update(status="ORDEM", ordem_dia="próximo mês" if fechado else "este mês", execucao="aguardando", stop_tocado=False)
        if not fechado:                                   # a ordem do proprio mensal, vista nos candles diarios do mes
            p = d[d.index > m.index[i]]; ex = "abriu acima" if p["Open"].iloc[0] > s["entrada"] else "ativada" if p["High"].max() >= s["entrada"] else "aguardando"
            k = 0 if ex == "abriu acima" else int(np.argmax(p["High"].values >= s["entrada"])) if ex == "ativada" else len(p)
            s.update(execucao=ex, stop_tocado=bool(ex != "aguardando" and p["Low"].values[k:].min() <= s["stop"]), preco=round(float(d["Close"].iloc[-1]), 2))
        out.append(s)
    if not fechado:
        f = sinal_em(m, n-1, e)
        if f: f.update(status="FORMANDO", ordem_dia="no próximo mês, se confirmar", execucao="—", stop_tocado=False); out.append(f)
    ini = max(0, n-N_GRAF); rr = lambda v: None if not np.isfinite(v) else round(float(v), 2); pos = lambda x: max(0, int(m.index.get_loc(pd.Timestamp(x)) - ini))
    for r in out:
        ent = float(m["Open"].iloc[-1]) if r["execucao"] == "abriu acima" else r["entrada"]; q = ent - r["stop"]
        r.update(ent_graf=round(ent, 2), alvo2_graf=round(ent+2*q, 2), alvo3_graf=round(ent+3*q, 2))
        r["graf"] = {"d": [x.strftime("%Y-%m-%d") for x in m.index[ini:]], "mes": True,
                     **{k: [rr(v) for v in m[c].values[ini:]] for k, c in (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close"))},
                     "m9": [rr(v) for v in e[9][ini:]], "m20": [rr(v) for v in e[21][ini:]], "m50": [rr(v) for v in e[50][ini:]],
                     "i": pos(r["data_sinal"]), "s": pos(r["suporte_data"])}
    a = sinal_em(m, i-1, e)
    return bool(e[50][i] > e[50][i-1]), out, {k: a[k] for k in ("data_sinal", "setups")} if a else None


def prazo(d, gatilho, mercado, hoje):
    """(primeiro, ultimo) dia em que o candle semanal do DIDI pode fechar. ultimo = None enquanto o mes seguinte nao fechou."""
    g = pd.Timestamp(gatilho); pm = d.index.to_period("M"); no, dep = d.index[pm == g.to_period("M")], d.index[pm == g.to_period("M") + 1]
    if not len(no): return None
    fim = dep[-1] if len(dep) and (d.index[-1] > dep[-1] or _mes_fechado(dep[-1], mercado, hoje)) else None
    return no[-1], fim


def le_semanal(d, mercado, gatilhos=(), hoje=None):
    """O semanal do ativo: DIDI, medias e figuras, nos moldes do diario na aba semanal (diario_semanal.avalia).
    gatilhos = sinais mensais com o mes FECHADO ({data_sinal, setups}), o mais novo primeiro."""
    import diario_semanal as ds; from scanner_rapf91 import _consolidacao
    hoje = pd.Timestamp(hoje) if hoje is not None else pd.Timestamp(datetime.date.today())
    d = d.dropna(subset=["Close"]); w = semanal(d); ab = not _semana_fechada(w.index[-1], mercado, hoje); C = w.iloc[:-1] if ab else w
    r = ds.didi(C, janela=SEMANAS); S = r.pop("_s"); ent = r.pop("_ent")
    if ab:
        x = ds.didi(w); S = x.pop("_s"); x.pop("_ent")
        if x["estado"] == "entrada" and r["estado"] != "entrada": x["estado"] = "formando"; r = x         # a semana aberta ja cumpre tudo
    fg = ds.figuras(w, esc=ESC, co=_consolidacao(ESC)); r["graf"] = ds.monta(w, S, fg)
    ult = pd.Series(d.index, index=d.index).groupby(d.index.to_period("W-FRI")).last()                    # ultimo pregao de cada semana
    fech = lambda v: ult[pd.Timestamp(v["data"]).to_period("W-FRI")]
    P = [(g, prazo(d, g["data_sinal"], mercado, hoje)) for g in gatilhos]
    def dono(v):
        for g, p in P:
            if p and p[0] <= fech(v) and (p[1] is None or fech(v) <= p[1]): return g
    vivo = r.get("niveis") if r["estado"] != "formando" else None; g = dono(vivo) if vivo else None
    r.update(vale=bool(g and vivo["r_pct"] <= R_MAX), figuras=fg, preco=round(float(d["Close"].iloc[-1]), 2), candle=w.index[-1].strftime("%Y-%m-%d"), aberto=bool(ab),
             gatilho=g["data_sinal"] if g else None, entradas=[{**v, "gatilho": q["data_sinal"], "setups": q["setups"]} for v in ent if (q := dono(v))])
    r["antecipada"] = antecipou(d, fech(vivo), mercado, gatilhos, hoje) if vivo and not g else None
    # para o historico, so a da ultima semana fechada: olhar para tras so acharia os meses que confirmaram
    r["entrada_ant"] = {**vivo, "gatilho": r["antecipada"]["fim"], "setups": r["antecipada"]["setups"]} if r["antecipada"] and vivo["data"] == C.index[-1].strftime("%Y-%m-%d") else None
    if vivo: r["niveis"] = ds.executa(vivo, w, ab)
    return r


def antecipou(d, dia, mercado, gatilhos, hoje):
    """A entrada do DIDI fechou em 'dia' com o MES ainda aberto, e o candle mensal montado ate ali ja dava RAPF/9.1?
    None ou {setups, fim, mes: aberto | sim | nao}. BACKTEST teste_mensal2.py: 124 operacoes, 52%, +0,56R (saida pela MME21);
    86% dos meses confirmaram. Confirmou +0,66R (108); nao confirmou +0,23R (24)."""
    k = int(d.index.get_loc(dia)); fechado = _mes_fechado(dia, mercado, hoje) if k == len(d)-1 else (d.index[k+1].month != dia.month)
    if fechado: return None                                       # fechou junto com o mes: e o caso da regra
    m = mensal(d.iloc[:k+1]); s = sinal_em(m, len(m)-1, medias(m))
    if s is None: return None
    lab = (dia + pd.offsets.MonthEnd(0)).strftime("%Y-%m-%d"); mes = d.index[d.index.to_period("M") == dia.to_period("M")][-1]
    ja = d.index[-1] > mes or _mes_fechado(mes, mercado, hoje)
    return {"setups": s["setups"], "fim": lab, "mes": "aberto" if not ja else "sim" if any(g["data_sinal"] == lab for g in gatilhos) else "nao"}


def calcula(d, mercado, hoje=None):
    """O que o filtro guarda de cada ativo (10 anos de candles diarios). {} se nao ha gatilho."""
    sobe, L, ant = avalia(d, mercado, hoje); e = {"men50": sobe}
    if L or ant:
        r = le_semanal(d, mercado, [x for x in L if x["status"] == "ORDEM"] + ([ant] if ant else []), hoje)
        if not L and not r["entradas"]: return e                  # gatilho velho sem entrada do DIDI no prazo
        e.update(mensal_rapf=L, didi_semanal=r)
        if ant: e["mensal_ant"] = ant
    return e


GRUPO = {"entrada": 0, "formando": 1, "recente": 2, "radar": 3, "nao": 4}


def main():
    import scanner as sc, run_backtest_v2 as rb, filtro_tendencia as ft, diario_semanal as ds
    ap = argparse.ArgumentParser(); ap.add_argument("--quick", action="store_true"); a = ap.parse_args()
    uni = rb.get_universe(quick=a.quick); est = {t: e for t, e in ft.garante(uni)["estados"].items() if e["liq"] and "men50" in e}
    ok = [t for t in uni if t in est]; setor = lambda t: (sc.setor_map().get(t.replace(".SA", "").upper(), {}) or {}).get("setor_pt", "")
    base = lambda t, iv: {"ticker": t, "market": est[t]["mercado"], "tv": sc.tv_url(t) + "&interval=" + iv, "setor": setor(t)}
    hits = [{**r, **base(t, "M"), "mensal_tf": est[t]["compra"].get("mensal_tf")} for t in ok for r in est[t].get("mensal_rapf") or []]
    hits.sort(key=ordem); funil = {"analisados": len(ok), "mme50_subindo": sum(1 for t in ok if est[t]["men50"]), "sinais": len(hits)}
    print(f"\n  [mensal RAPF + 9.1] {funil}")
    for x in hits: print(f"  {x['ticker'].replace('.SA',''):<8}{x['status']:<10}{'+'.join(x['setups']):<10}entrada {x['entrada']:>9} stop {x['stop']:>9} risco {x['r_pct']:.1f}% empilhadas {x['empilhadas']}")
    sem, visto = [], set()
    for x in hits + [{"ticker": t, "status": "ANTERIOR", "setups": est[t]["mensal_ant"]["setups"]} for t in ok if est[t].get("mensal_ant")]:
        t = x["ticker"]
        if t in visto or not est[t].get("didi_semanal"): continue
        visto.add(t); sem.append({**est[t]["didi_semanal"], **base(t, "W"), "setups": x["setups"], "status_mensal": x["status"]})
    reg = list(sem); sem = [x for x in sem if x["status_mensal"] != "ANTERIOR" or x["vale"]]
    for x in sem: x["grupo"] = ds.grupo(x)
    sem.sort(key=lambda x: (x["grupo"], GRUPO[x["estado"]], x["ha"] or 0, -sum(x["ok"].values())))
    print("  [semanal dos mesmos ativos] " + (", ".join(f"{x['ticker'].replace('.SA','')} {x['estado']}{' (vale)' if x['vale'] else ''}" for x in sem) or "nenhum"))
    try:
        import historico_mensal_didi as hm
        hist = hm.roda(reg, {t: [r["data_sinal"] for r in e.get("mensal_rapf") or [] if r["status"] == "ORDEM"] + ([e["mensal_ant"]["data_sinal"]] if e.get("mensal_ant") else []) for t, e in est.items()})
    except Exception as ex: print(f"  [historico mensal+didi] falhou: {ex}"); hist = None
    p = {"gerado": datetime.date.today().isoformat(), "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
         "funil": funil, "n": len(hits), "ativos": hits, "semanal": [{k: v for k, v in x.items() if k not in ("entradas", "entrada_ant")} for x in sem], "historico": hist,
         "graf_rel": {t: {"m": est[t]["graf_rel"]["m"]} for t in dict.fromkeys(x["ticker"] for x in hits + sem) if est[t].get("graf_rel")}}
    with open("painel_mensal_rapf.json", "w", encoding="utf-8") as f: f.write(json.dumps(sc.sem_nan(p), ensure_ascii=False))


if __name__ == "__main__":
    main()
