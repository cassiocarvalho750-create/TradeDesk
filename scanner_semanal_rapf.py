#!/usr/bin/env python3
"""
============================================================================
SCANNER SEMANAL — RAPF e 9.1 no grafico SEMANAL, na mesma lista
============================================================================
  FILTRO (mensal, o mesmo dos outros setups: filtro_tendencia.py)
    medias 9 > 21 > 50 e as tres apontadas para cima. O semanal NAO passa pelo filtro
    de tendencia qualificada: aqui ele e o grafico do gatilho.
  SEMANAL
    exigido: MME50 inclinada para cima no candle do gatilho
    aceito:  MME9 abaixo da 21 ou da 50, e MME21 abaixo da 50
    melhor:  9 > 21 > 50 (so vem primeiro na lista)
  GATILHO (basta um)
    RAPF  as medias de 9 e 21 caiam, a 9 ha 2 semanas ou mais, e a 9 vira para cima
    9.1   fechamento acima da MME200, minima encostou na MME20 ou na MME50 nas ultimas
          10 semanas, a 9 caia ha 3 semanas e vira para cima
  EXECUCAO (igual para os dois)
    compra stop 1 centavo acima da maxima do candle semanal do gatilho, na semana seguinte
    stop 1 centavo abaixo do ultimo suporte do semanal | alvos 2:1 e 3:1
"""
import argparse, csv, datetime, json, os
import numpy as np, pandas as pd

TICK = 0.01
R_MIN, R_MAX = 0.005, 0.30      # no semanal o stop fica bem mais longe que no diario
QUEDA_9 = 2
MIN_SEM = 210                   # a MME200 precisa de historico
N_GRAF = 70
DIR = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(DIR, "historico_semanal_rapf.csv")


def ema(s, n): return s.ewm(span=n, adjust=False).mean().values


def semanal(d):
    """Candles semanais (rotulo = sexta-feira) a partir do diario."""
    ag = {"Open": "first", "High": "max", "Low": "min", "Close": "last"}
    if "Volume" in d: ag["Volume"] = "sum"
    return d.resample("W-FRI").agg(ag).dropna(subset=["Close"])


def medias(w): return {k: ema(w["Close"], k) for k in (9, 20, 21, 50, 200)}


def sinal_em(w, i, e):
    """Avalia o candle semanal i como gatilho. Devolve dict ou None."""
    from scanner_rapf import suporte
    if i < MIN_SEM or i >= len(w): return None
    e9, e20, e21, e50, e200 = (e[k] for k in (9, 20, 21, 50, 200))
    if not e9[i] > e9[i-1] or not e50[i] > e50[i-1]: return None
    h, l, c = (w[k].values.astype(float) for k in ("High", "Low", "Close"))
    cai = lambda n: all(e9[i-k] <= e9[i-k-1] for k in range(1, n+1))
    rapf = cai(QUEDA_9) and e21[i-1] <= e21[i-2]
    k = slice(i-9, i+1)
    s91 = cai(3) and c[i] > e200[i] and bool(((l[k] <= e20[k]*1.005) | (l[k] <= e50[k]*1.005)).any())
    if not (rapf or s91): return None
    sup, j = suporte(l, i)
    ent, stp = round(h[i] + TICK, 2), round(sup - TICK, 2); r = ent - stp
    if r <= 0 or not R_MIN <= r/ent <= R_MAX: return None
    emp = 2 if e9[i] > e21[i] > e50[i] else 1 if e21[i] > e50[i] else 0
    return {"data_sinal": w.index[i].strftime("%Y-%m-%d"), "setups": (["RAPF"] if rapf else []) + (["9.1"] if s91 else []),
            "entrada": ent, "stop": stp, "alvo_2r": round(ent + 2*r, 2), "alvo_3r": round(ent + 3*r, 2),
            "r_pct": round(r/ent*100, 2), "preco": round(float(c[i]), 2), "empilhadas": emp,
            "suporte_data": w.index[j].strftime("%Y-%m-%d")}


def _semana_fechada(rotulo, mercado, hoje):
    """A semana fecha na sexta depois do pregao (no sabado ja esta fechada)."""
    if hoje.date() > rotulo.date(): return True
    if hoje.date() < rotulo.date(): return False
    try:
        from registro_sinais import _mercado_fechado
        return bool(_mercado_fechado(mercado))
    except Exception: return False


def avalia(d, mercado, hoje=None):
    """(MME50 semanal subindo?, linhas ORDEM/FORMANDO). d = candles DIARIOS com historico longo."""
    hoje = pd.Timestamp(hoje) if hoje is not None else pd.Timestamp(datetime.date.today())
    w = semanal(d); n = len(w)
    if n < MIN_SEM + 2 or (hoje - d.index[-1]).days > 7: return False, []
    e = medias(w); fechada = _semana_fechada(w.index[-1], mercado, hoje); out = []
    i = n-1 if fechada else n-2                      # ultima semana fechada
    s = sinal_em(w, i, e)
    if s:
        s.update(status="ORDEM", ordem_dia="próxima semana" if fechada else "esta semana", execucao="aguardando", stop_tocado=False)
        if not fechada:
            o, h, l = (float(w[k].iloc[-1]) for k in ("Open", "High", "Low"))
            s["execucao"] = "abriu acima" if o > s["entrada"] else "ativada" if h >= s["entrada"] else "aguardando"
            s["stop_tocado"] = bool(s["execucao"] != "aguardando" and l <= s["stop"]); s["preco"] = round(float(w["Close"].iloc[-1]), 2)
        out.append(s)
    if not fechada:
        f = sinal_em(w, n-1, e)
        if f:
            f.update(status="FORMANDO", ordem_dia="na próxima semana, se confirmar", execucao="—", stop_tocado=False); out.append(f)
    ini = max(0, n-N_GRAF); rr = lambda v: None if not np.isfinite(v) else round(float(v), 2)
    for r in out:
        ent = float(w["Open"].iloc[-1]) if r["execucao"] == "abriu acima" else r["entrada"]; risco = ent - r["stop"]
        r.update(ent_graf=round(ent, 2), alvo2_graf=round(ent+2*risco, 2), alvo3_graf=round(ent+3*risco, 2))
        pos = lambda x: max(0, int(w.index.get_loc(pd.Timestamp(x)) - ini))
        r["graf"] = {"d": [x.strftime("%Y-%m-%d") for x in w.index[ini:]],
                     **{k: [rr(v) for v in w[c].values[ini:]] for k, c in (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close"))},
                     "m9": [rr(v) for v in e[9][ini:]], "m20": [rr(v) for v in e[21][ini:]], "m50": [rr(v) for v in e[50][ini:]],
                     "i": pos(r["data_sinal"]), "s": pos(r["suporte_data"])}
    return bool(e[50][i] > e[50][i-1]), out


def anterior(d, mercado, hoje=None):
    """Gatilho da PENULTIMA semana fechada (dict ou None). A entrada do DIDI vale na semana seguinte ao gatilho;
    sem isto, a que sai no ultimo pregao sumia da lista assim que a semana fechava."""
    hoje = pd.Timestamp(hoje) if hoje is not None else pd.Timestamp(datetime.date.today())
    w = semanal(d); n = len(w)
    if n < MIN_SEM + 3 or (hoje - d.index[-1]).days > 7: return None
    s = sinal_em(w, n-2 if _semana_fechada(w.index[-1], mercado, hoje) else n-3, medias(w))
    return {k: s[k] for k in ("data_sinal", "setups")} if s else None


def ordem(x):
    """Ordem de leitura; ninguem sai da lista. Medias empilhadas primeiro (a pedido; no backtest
    +0,55R x +0,25R, diferenca nao conclusiva), depois quem deu os dois setups, depois o menor risco."""
    return (x["status"] != "ORDEM", -x["empilhadas"], -len(x["setups"]), x["r_pct"])


def registrar(linhas):
    """Forward test: so candle semanal FECHADO, sem duplicar (data_sinal, ticker)."""
    campos = ["data_sinal", "ticker", "market", "setups", "entrada", "stop", "alvo_2r", "alvo_3r", "r_pct", "empilhadas",
              "suporte_data", "registrado_em"]
    ja = set(); novo = not os.path.exists(HIST)
    if not novo:
        with open(HIST, encoding="utf-8") as f: ja = {(r["data_sinal"], r["ticker"]) for r in csv.DictReader(f)}
    L = [x for x in linhas if x["status"] == "ORDEM" and (x["data_sinal"], x["ticker"]) not in ja]
    if L or novo:
        with open(HIST, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
            if novo: w.writeheader()
            t = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            for x in L: w.writerow({**x, "setups": "+".join(x["setups"]), "registrado_em": t})
    print(f"  [registro semanal] +{len(L)} sinais em historico_semanal_rapf.csv")


def main():
    import scanner as sc, run_backtest_v2 as rb, filtro_tendencia as ft
    ap = argparse.ArgumentParser(); ap.add_argument("--quick", action="store_true"); a = ap.parse_args()
    uni = rb.get_universe(quick=a.quick); est = ft.garante(uni)["estados"]     # os sinais ja saem do filtro, com 10 anos de dados
    ok = [t for t in uni if t in est and est[t]["liq"] and est[t]["compra"]["mensal_ok"]]
    funil = {"analisados": sum(1 for t in uni if t in est and est[t]["liq"]), "mensal_ok": len(ok),
             "mme50_subindo": sum(1 for t in ok if est[t].get("sem50"))}
    hits = []
    for t in ok:
        for r in est[t].get("semanal_rapf") or []:
            st = (sc.setor_map().get(t.replace(".SA", "").upper(), {}) or {}).get("setor_pt", "")
            hits.append({**r, "ticker": t, "market": est[t]["mercado"], "tv": sc.tv_url(t) + "&interval=W", "setor": st,
                         "mensal_tf": est[t]["compra"].get("mensal_tf"), "liberado": est[t]["compra"]["liberado"]})
    hits.sort(key=ordem); funil["sinais"] = len(hits)
    print(f"\n  [semanal RAPF + 9.1] {funil}")
    for x in hits: print(f"  {x['ticker'].replace('.SA',''):<8}{x['status']:<10}{'+'.join(x['setups']):<10}entrada {x['entrada']:>9} stop {x['stop']:>9} risco {x['r_pct']:.1f}% empilhadas {x['empilhadas']}")
    # o DIARIO desses mesmos ativos, com a entrada do DIDI primeiro; no empate, a ordem do semanal
    import diario_semanal as ds
    dia, visto = [], set()
    for x in hits:
        t = x["ticker"]
        if t in visto or not est[t].get("diario"): continue
        visto.add(t); dia.append({**est[t]["diario"], "ticker": t, "market": x["market"], "tv": sc.tv_url(t) + "&interval=D", "setor": x["setor"],
                                  "setups": x["setups"], "status_semanal": x["status"], "liberado": x["liberado"]})
    # gatilho da semana passada cuja entrada do DIDI saiu dentro do prazo (tipico: no ultimo pregao da semana)
    for t in ok:
        if t in visto or not est[t].get("diario"): continue
        st = (sc.setor_map().get(t.replace(".SA", "").upper(), {}) or {}).get("setor_pt", "")
        dia.append({**est[t]["diario"], "ticker": t, "market": est[t]["mercado"], "tv": sc.tv_url(t) + "&interval=D", "setor": st,
                    "setups": est[t]["semanal_ant"]["setups"], "status_semanal": "ANTERIOR", "liberado": est[t]["compra"]["liberado"]})
    reg = list(dia)                                           # o historico tambem olha as que ja passaram de 3 pregoes
    dia = [x for x in dia if x["status_semanal"] != "ANTERIOR" or x["vale"]]
    for x in dia: x["grupo"] = ds.grupo(x)
    dia.sort(key=ds.ordem)
    print("  [diario dos mesmos ativos] " + (", ".join(f"{x['ticker'].replace('.SA','')} {x['estado']}" + "".join(f" | {f['nome']}" for f in x["figuras"]) for x in dia) or "nenhum"))
    try: import historico_semanal_didi as hd; hist = hd.roda(reg, semanas={t: [r["data_sinal"] for r in e.get("semanal_rapf") or [] if r["status"] == "ORDEM"] + ([e["semanal_ant"]["data_sinal"]] if e.get("semanal_ant") else []) for t, e in est.items()})      # forward test das entradas do DIDI
    except Exception as ex: print(f"  [historico semanal+didi] falhou: {ex}"); hist = None
    p = {"gerado": datetime.date.today().isoformat(), "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
         "funil": funil, "n": len(hits), "ativos": hits, "diario": [{k: v for k, v in x.items() if k not in ("entradas", "entrada_ant")} for x in dia], "historico": hist,
         "graf_rel": {t: {k: est[t]["graf_rel"][k] for k in ("m", "w")} for t in dict.fromkeys(x["ticker"] for x in hits + dia) if est[t].get("graf_rel")}}
    with open("painel_semanal_rapf.json", "w", encoding="utf-8") as f: f.write(json.dumps(sc.sem_nan(p), ensure_ascii=False))
    try: registrar(hits)
    except Exception as ex: print(f"  [registro semanal] falhou: {ex}")


if __name__ == "__main__":
    main()
