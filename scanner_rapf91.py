#!/usr/bin/env python3
"""
============================================================================
RAPF + 9.1 DIARIO NUMA LISTA SO, COM A ENTRADA DO DIDI NOS GRAFICOS DE 1 HORA E DE 4 HORAS
============================================================================
  1) DIARIO  junta painel_rapf.json e painel_91.json (mesmo ativo e mesmo candle = uma linha, com os dois setups)
  2) 1 HORA  para esses ativos: DIDI (mesmas regras da aba do DIDI), medias de 9, 21 e 50 e figuras.
             Ninguem sai da lista: quem tem entrada pelo DIDI vem primeiro.
  4 HORAS    os mesmos calculos com o candle de 4h montado do 1h a partir da abertura (EUA: 4h + 2h30). Fica em x["h4"].
             teste_tempos.py: 364 operacoes, +0,15R no 2:1 e +0,22R no 3:1; com os candles deslocados de uma hora, +0,06R e
             +0,12R. Vantagem ainda nao comprovada: os dois tempos seguem num historico simulado (historico_intradia.py).
  PRAZO      a entrada do DIDI no 1h vale do ultimo candle de 1h do dia do gatilho ate o fim do pregao seguinte
             (o mesmo desenho da aba semanal: um candle do tempo maior).
  BACKTEST   teste_1h.py, fev/2024 a dez/2026, 658 entradas: -0,05R no 3:1, contra +0,04R da entrada normal do diario
             nos mesmos gatilhos. Stop < 2%: -0,4R. O 1h serve de leitura, nao de motivo para entrar.
  COMPRA     compra stop 1 centavo acima da maxima do candle de 1h do DIDI, valida so no candle seguinte (desde 26/12/2026).
             teste_1h_maxima.py, com o stop abaixo: 483 operacoes, +0,08R no 2:1 e +0,15R no 3:1, contra +0,06R e +0,05R
             comprando na abertura seguinte (663). Diferenca nao conclusiva.
  ROMPEU     etiqueta e coluna do historico (desde 30/12/2026), NAO e filtro: o candle de 1h do DIDI fechou acima da maxima dos
             10 candles anteriores de 1h e/ou de 4h? teste_confirma4h.py, 3:1: 1h e 4h +0,25R (143), so 1h +0,08R (111),
             sem romper no 1h +0,13R (229). A diferenca pode ser acaso (-0,20R a +0,53R); os sinais novos vao dizer.
  QQQ        aviso no alto da aba (desde 31/12/2026), NAO e filtro: no dia do sinal, o QQQ fechou acima da media simples de 200
             pregoes? So acoes dos EUA, nov/2020 a set/2026, 3:1 com slippage: acima, RAPF +0,31R (1.461) e 9.1 +0,26R
             (1.469); abaixo, -0,46R (272) e -0,47R (269). Vem de poucas quedas: ajudou em 2022 e 2025, atrapalhou em
             mar-abr/2026. S&P 500 2015-2018 e 20 acoes 1994-2022: mesma direcao, ganho menor e sem seguranca. B3 nao testada.
  STOP       ultimo fundo do 1h; se ele fica a menos de 2% da entrada, passa para o stop do diario e os alvos sao
             refeitos (teste_1h_stops.py, 129 casos no RAPF: 2:1 de -0,30R para +0,10R; com 2% ou mais, tanto faz)

  python scanner_rapf91.py            usa os paineis que a rodada acabou de gerar
  python scanner_rapf91.py --rapido   so atualiza o 1h: usa a lista do diario ja publicada em docs/
Horarios em Brasilia. Gera painel_rapf91.json.
"""
import argparse, csv, datetime, importlib.util, json, os
import numpy as np, pandas as pd

DIR = os.path.dirname(os.path.abspath(__file__))
BR = "America/Sao_Paulo"
FMT = "%Y-%m-%d %H:%M"
PREGAO = {"EUA": ("America/New_York", "09:30", "16:00"), "B3": (BR, "10:00", "18:00")}
ATRASO = {"EUA": 0, "B3": 15}          # minutos: o Yahoo entrega a B3 com atraso
ESC4 = 0.7                             # idem para o candle de 4h
ESC = 0.4                              # um candle de 1h anda ~0,4 do que anda um diario: tolerancias das figuras
MIN_CANDLES = 120
ROMPE_N = 10                           # candles anteriores que a etiqueta "rompeu" compara, no 1h e no 4h
STOP_MIN = 2.0                         # % da entrada: abaixo disso o stop do 1h da lugar ao do diario
RISCO_MAX = 15.0                       # % (mesmo teto do RAPF e do 9.1)
QQQ_MEDIA = 200                        # pregoes da media simples do aviso do QQQ
GRUPO = {"entrada": 0, "formando": 1, "recente": 2, "radar": 3, "nao": 4}


def mercado(tk): return "B3" if tk.endswith(".SA") else "EUA"


# ---------------------------------------------------------------- lista do diario
def junta(rapf, n91):
    """Uma linha por (ativo, candle do sinal). Entrada e stop sao os mesmos nos dois setups."""
    import scanner_rapf
    M = {}
    for nome, L in (("RAPF", rapf), ("9.1", n91)):
        for a in L or []:
            k = (a["ticker"], a["data_sinal"])
            if k in M: M[k]["setups"].append(nome); M[k].update({q: v for q, v in a.items() if q not in M[k]})
            else: M[k] = {**a, "setups": [nome]}
    for a in M.values():
        g = a.get("graf")
        if a.get("respirando") is None and g:                                # o painel do 9.1 nao traz: mesma conta do RAPF
            i = g["i"]; k = range(max(1, i-13), i+1)
            at = float(np.mean([max(g["h"][j]-g["l"][j], abs(g["h"][j]-g["c"][j-1]), abs(g["l"][j]-g["c"][j-1])) for j in k])) if i > 1 else 0
            a["respirando"] = bool(at > 0 and (g["m9"][i]-g["m50"][i])/at > -0.25)
    return sorted(M.values(), key=scanner_rapf.ordem)


def _painel(nome, rapido):
    for p in ([] if rapido else [nome]) + [os.path.join("docs", nome)]:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f: return json.load(f)
    return {}


def anteriores(ja, dias=6):
    """Gatilhos dos ultimos dias que ja sairam da lista: a entrada do DIDI pode ter saido no pregao seguinte a eles."""
    corte = (datetime.date.today() - datetime.timedelta(days=dias)).isoformat(); M = {}
    for nome, arq in (("RAPF", "historico_rapf.csv"), ("9.1", "historico_91.csv")):
        if not os.path.exists(arq): continue
        with open(arq, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                k = (r["ticker"], r["data_sinal"])
                if r["data_sinal"] < corte or k in ja: continue
                if k in M: M[k]["setups"].append(nome)
                else: M[k] = {"ticker": r["ticker"], "data_sinal": r["data_sinal"], "setups": [nome], "status": "ANTERIOR",
                              "entrada": float(r["entrada"]), "stop": float(r["stop"])}
    return sorted(M.values(), key=lambda x: x["data_sinal"], reverse=True)


# ---------------------------------------------------------------- aviso do QQQ
def aviso_qqq(lista, agora):
    """QQQ contra a media simples de 200 pregoes. Devolve o quadro do aviso e marca cada sinal dos EUA com a situacao no dia
    do sinal (qqq_ok). Nao tira nem reordena ninguem. Sem dado novo, repete o ultimo publicado com a marca "velho"."""
    import scanner as sc
    try: c = sc.fetch_batch(["QQQ"], timeframe="1d", chunk=1)["QQQ"]["Close"].dropna()
    except Exception as ex: print(f"  [QQQ] sem dado: {ex}"); c = pd.Series(dtype=float)
    if len(c) < QQQ_MEDIA: q = _painel("painel_rapf91.json", True).get("qqq"); return {**q, "velho": True} if q else None
    m = c.rolling(QQQ_MEDIA).mean(); ok = (c > m)[m.notna()]
    for a in lista:
        v = ok.loc[:a["data_sinal"]] if mercado(a["ticker"]) == "EUA" else ok.iloc[:0]
        if len(v): a["qqq_ok"] = bool(v.iloc[-1])
    f, x, dia = float(c.iloc[-1]), float(m.iloc[-1]), c.index[-1]
    q = {"ok": bool(f > x), "preco": round(f, 2), "media": round(x, 2), "dif": round((f/x - 1)*100, 1), "data": dia.strftime("%Y-%m-%d"), "aberto": not _pregao_encerrado("QQQ", dia, agora)}
    print(f"  [QQQ] {q['preco']} x media de {QQQ_MEDIA} {q['media']} ({q['dif']:+.1f}%) em {q['data']}: {'acima' if q['ok'] else 'ABAIXO'}"); return q


# ---------------------------------------------------------------- candles de 1 hora
def prepara(h, tk):
    """Barras de 1h do Yahoo -> so horario de pregao, indice em Brasilia sem fuso. Coluna 'Fim' = hora em que o candle fecha."""
    if h is None or len(h) == 0: return None
    h = h.copy(); h.columns = [str(c).capitalize() for c in h.columns]
    h = h.dropna(subset=["Open", "High", "Low", "Close"])
    if len(h) == 0: return None
    fuso, ab, fe = PREGAO[mercado(tk)]
    ix = (h.index if h.index.tz is not None else h.index.tz_localize("UTC")).tz_convert(fuso)
    h.index = ix; h = h[(ix.strftime("%H:%M") >= ab) & (ix.strftime("%H:%M") < fe)]
    if len(h) == 0: return None
    H, M = map(int, fe.split(":")); fecha = h.index.normalize() + pd.Timedelta(hours=H, minutes=M)
    h["Fim"] = [min(x + pd.Timedelta(hours=1), y).tz_convert(BR).tz_localize(None) for x, y in zip(h.index, fecha)]
    h.index = h.index.tz_convert(BR).tz_localize(None)
    return h[~h.index.duplicated(keep="last")].sort_index()


def baixa(tickers, period="6mo", chunk=60):
    import yfinance as yf
    out = {}
    for k in range(0, len(tickers), chunk):
        part = tickers[k:k+chunk]; print(f"  1h: baixando {k+1}-{k+len(part)}/{len(tickers)}")
        for _ in range(3):
            try: df = yf.download(part, period=period, interval="1h", auto_adjust=True, group_by="ticker", threads=True, progress=False)
            except Exception as ex: print(f"  [1h] {ex}"); df = None
            if df is not None and not df.empty: break
        if df is None or df.empty: continue
        if not isinstance(df.columns, pd.MultiIndex): out[part[0]] = df
        else:
            tem = set(df.columns.get_level_values(0)); out.update({t: df[t] for t in part if t in tem})
    return {t: q for t, q in ((t, prepara(d, t)) for t, d in out.items()) if q is not None}


# ---------------------------------------------------------------- leitura do 1h
_CO = {}
def _consolidacao(esc=ESC):
    """Copia do detector de consolidacao com as medidas em % reduzidas para o grafico de 1h (ou de 4h)."""
    if esc not in _CO:
        s = importlib.util.spec_from_file_location(f"consolidacao_{int(esc*10)}", os.path.join(DIR, "scanner_consolidacao.py"))
        m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
        for k in ("INCL_MIN", "ALT_MAX", "ALT_MIN", "PLANO", "MASTRO_MIN", "MASTRO_MIN_OUTRAS"): setattr(m, k, getattr(m, k)*esc)
        for k in ("TOL_EMA20", "TOL_EMA50"): setattr(m, k, 1 + (getattr(m, k)-1)*esc)
        _CO[esc] = m
    return _CO[esc]


def agrupa(d, tk, horas=4):
    """Candles de 1h -> candles de 'horas', contadas da abertura do pregao. Fim = hora em que o candle grande fecha.
    Colunas k0 e k1: primeira e ultima barra de 1h de cada um."""
    fuso, ab, fe = PREGAO[mercado(tk)]; H = lambda s: pd.Timedelta(hours=int(s[:2]), minutes=int(s[3:]))
    loc = d.index.tz_localize(BR).tz_convert(fuso); dia = loc.normalize().tz_localize(None); n = ((loc.tz_localize(None) - dia - H(ab)) // pd.Timedelta(hours=horas)).astype(int)
    ini = dia + H(ab) + pd.to_timedelta(n*horas, unit="h"); fim = pd.DatetimeIndex([min(a + pd.Timedelta(hours=horas), b + H(fe)) for a, b in zip(ini, dia)])
    br = lambda x: x.tz_localize(fuso).tz_convert(BR).tz_localize(None)
    q = d.assign(_i=br(ini), Fim=br(fim), k0=range(len(d)), k1=range(len(d)))
    r = q.groupby("_i").agg(Open=("Open", "first"), High=("High", "max"), Low=("Low", "min"), Close=("Close", "last"), Volume=("Volume", "sum"), Fim=("Fim", "last"), k0=("k0", "first"), k1=("k1", "last"))
    r.index.name = None; return r


def rompeu(d, tk, data):
    """O candle de 1h 'data' fechou acima da maxima dos ROMPE_N candles anteriores? "1h4h", "1h", "4h" ou "nao" ("" se faltam candles).
    No 4h compara so com candles de 4h ja fechados: o que esta em formacao nessa hora fica de fora."""
    t = pd.Timestamp(data)
    if t not in d.index: return ""
    j = int(d.index.get_loc(t)); h = d["High"].values; q = agrupa(d.iloc[max(0, j-150):j+1], tk)["High"].values[:-1]
    if j < ROMPE_N or len(q) < ROMPE_N: return ""
    c = float(d["Close"].values[j]); return ("1h" if c > h[j-ROMPE_N:j].max() else "") + ("4h" if c > q[-ROMPE_N:].max() else "") or "nao"


def fim_do_prazo(d, dia):
    """(inicio, fim) do prazo do gatilho diario 'dia'. fim = None enquanto o pregao seguinte nao apareceu nos dados."""
    dias = d.index.normalize(); g = pd.Timestamp(dia); no = d.index[dias == g]; dep = sorted(set(dias[dias > g]))
    if len(no) == 0: return None
    return no[-1], (d.index[dias == dep[0]][-1] if dep else None)


def execucao(a, d, agora):
    """O que aconteceu com a ordem do DIARIO (compra stop) no pregao seguinte ao sinal, pelas barras de 1h."""
    dias = d.index.normalize(); dep = sorted(set(dias[dias > pd.Timestamp(a["data_sinal"])]))
    if not dep: return {"ordem_dia": "próximo pregão", "execucao": "aguardando", "stop_tocado": False}
    p = d[dias == dep[0]]; acabou = len(dep) > 1 or _pregao_encerrado(a["ticker"], dep[0], agora)
    ex = "abriu acima" if p["Open"].iloc[0] > a["entrada"] else "ativada" if p["High"].max() >= a["entrada"] else "aguardando"
    k = 0 if ex == "abriu acima" else int(np.argmax(p["High"].values >= a["entrada"])) if ex == "ativada" else len(p)
    st = bool(ex != "aguardando" and p["Low"].values[k:].min() <= a["stop"])
    return {"ordem_dia": ("de " + dep[0].strftime("%d/%m")) if acabou else "hoje", "execucao": "venceu" if acabou and ex == "aguardando" else ex, "stop_tocado": st}


def _fechamento(tk, dia):
    """Hora de Brasilia em que o pregao 'dia' termina."""
    fuso, _, fe = PREGAO[mercado(tk)]
    return pd.Timestamp(f"{pd.Timestamp(dia).date()} {fe}", tz=fuso).tz_convert(BR).tz_localize(None)


def _pregao_encerrado(tk, dia, agora): return agora >= _fechamento(tk, dia)


def le_1h(tk, d, gatilhos, agora, esc=ESC, janela=24):
    """DIDI, medias e figuras do 1h (ou do 4h, com d vindo de agrupa). janela = candles que o historico olha para tras. gatilhos = linhas do diario com candle FECHADO, a mais nova primeiro."""
    import diario_semanal as ds
    ab = d["Fim"].values[-1] + np.timedelta64(ATRASO[mercado(tk)], "m") > np.datetime64(agora)      # o ultimo candle ainda esta aberto?
    F = d.drop(columns="Fim"); C = F.iloc[:-1] if ab else F
    if len(C) < MIN_CANDLES: return None
    r = ds.didi(C, FMT, janela); S = r.pop("_s"); ent = r.pop("_ent")
    if ab:
        x = ds.didi(F, FMT); S = x.pop("_s"); x.pop("_ent")
        if x["estado"] == "entrada" and r["estado"] != "entrada": x["estado"] = "formando"; r = x      # o candle aberto ja cumpre tudo
    F = F.tail(900); fg = ds.figuras(F, esc=esc, co=_consolidacao(esc))
    r["graf"] = ds.monta(F, S, fg, FMT)
    prazos = [(g, fim_do_prazo(d, g["data_sinal"])) for g in gatilhos]
    def dono(v):
        t = pd.Timestamp(v["data"])
        for g, p in prazos:
            if p and p[0] <= t and (p[1] is None or t <= p[1]): return g
    g = dono(r["niveis"]) if r.get("niveis") else None
    r.update(figuras=fg, preco=round(float(F["Close"].iloc[-1]), 2), candle=F.index[-1].strftime(FMT), aberto=bool(ab), vale=bool(g),
             gatilho=g["data_sinal"] if g else None, setups_gatilho=g["setups"] if g else [],
             entradas=[{**v, "gatilho": q["data_sinal"], "setups": q["setups"], "stop_dia": q["stop"]} for v in ent if (q := dono(v))])      # so candle fechado
    return r


def ajusta_stop(n, stop_dia, tempo="1h"):
    """Stop do 1h (ou do 4h) perto demais (< STOP_MIN) -> stop do diario, com os alvos recalculados. Guarda o do 1h em stop_1h."""
    n = {**n, "stop_de": tempo}; ent = n["entrada"]
    if n["r_pct"] >= STOP_MIN or not stop_dia or stop_dia >= n["stop"]: return n
    q = ent - stop_dia; rp = q/ent*100
    if rp > RISCO_MAX: return n
    return {**n, "stop_de": "diario", "stop_1h": n["stop"], "r_pct_1h": n["r_pct"], "stop": round(stop_dia, 2),
            "alvo2": round(ent + 2*q, 2), "alvo3": round(ent + 3*q, 2), "r_pct": round(rp, 1)}


def ordem(x):
    """O melhor dos dois tempos: grupo, estado do DIDI, ha quantos candles, condicoes prontas."""
    import diario_semanal as ds
    k = lambda y: (ds.grupo(y), GRUPO[y["estado"]], y["ha"] or 0, -sum(y["ok"].values()))
    return min(k(y) for y in (x, x.get("h4")) if y)


def monta_hora(lista, ant, dados, agora, ents=None):
    import scanner as sc, diario_semanal as ds
    hora, visto = [], set()
    for a in lista + ant:
        t = a["ticker"]; d = dados.get(t)
        if t in visto or d is None: continue
        meus = [x for x in lista + ant if x["ticker"] == t]
        try: r = le_1h(t, d, [x for x in meus if x["status"] in ("ORDEM", "ANTERIOR")], agora)
        except Exception as ex: print(f"  [1h] {t}: {ex}"); continue
        if r is None: continue
        visto.add(t)
        try: d4 = agrupa(d, t); h4 = le_1h(t, d4, [x for x in meus if x["status"] in ("ORDEM", "ANTERIOR")], agora, esc=ESC4, janela=12)
        except Exception as ex: print(f"  [4h] {t}: {ex}"); h4 = None
        if ents is not None: ents.append({"ticker": t, "market": mercado(t), "1h": r["entradas"], "4h": h4["entradas"] if h4 else []})
        r.pop("entradas")
        if h4: h4.pop("entradas"); h4["tempo"] = "4h"; r["h4"] = h4
        if a["status"] == "ANTERIOR" and not (r["vale"] or h4 and h4["vale"]): continue              # gatilho velho sem entrada do DIDI no prazo
        if r.get("niveis"): r["niveis"] = {**ds.executa(ajusta_stop(r["niveis"], a["stop"]), d, r["aberto"]), "rompeu": rompeu(d, t, r["niveis"]["data"])}
        if h4 and h4.get("niveis"): h4["niveis"] = ds.executa(ajusta_stop(h4["niveis"], a["stop"], "4h"), d4, h4["aberto"])
        # DIDI num candle de 1h fechado, com o candle do DIARIO ainda em formacao e ja dando o gatilho (teste_dia_formando.py)
        for y in (r, h4):
            if y: y["antecipada"] = bool(y.get("niveis") and not y["vale"] and y["estado"] != "formando" and a["status"] == "FORMANDO" and y["niveis"]["data"][:10] == a["data_sinal"])
        hora.append({**r, "ticker": t, "market": mercado(t), "tv": sc.tv_url(t) + "&interval=60", "setups": a["setups"], "status_diario": a["status"],
                     "data_diario": a["data_sinal"], "entrada_diario": a["entrada"], "stop_diario": a["stop"], **{k: v for k, v in execucao(a, d, agora).items() if a["status"] != "FORMANDO"}})
    for x in hora: x["grupo"] = ordem(x)[0]
    return sorted(hora, key=ordem)


def main():
    import scanner as sc
    ap = argparse.ArgumentParser(); ap.add_argument("--rapido", action="store_true"); a = ap.parse_args()
    pr, p9 = _painel("painel_rapf.json", a.rapido), _painel("painel_91.json", a.rapido)
    lista = junta(pr.get("ativos"), p9.get("ativos")); ant = anteriores({(x["ticker"], x["data_sinal"]) for x in lista})
    agora = pd.Timestamp.now(tz=BR).tz_localize(None)
    tks = list(dict.fromkeys(x["ticker"] for x in lista + ant)); print(f"RAPF + 9.1 | {len(lista)} no diario, {len(ant)} gatilhos anteriores")
    dados = baixa(tks) if tks else {}
    ents = []; hora = monta_hora(lista, ant, dados, agora, ents)
    try: import historico_intradia as hi; hist = hi.roda(ents, dados, agora)          # simulacao das entradas nos dois tempos
    except Exception as ex: print(f"  [historico intradia] falhou: {ex}"); hist = None
    for x in lista:                                                            # a ordem do diario acompanha o dia
        d = dados.get(x["ticker"])
        if d is not None and x["status"] == "ORDEM": x.update(execucao(x, d, agora))
    try: qqq = aviso_qqq(lista, agora)
    except Exception as ex: print(f"  [QQQ] falhou: {ex}"); qqq = None
    datas = sorted(p["gerado_utc"] for p in (pr, p9) if p.get("gerado_utc"))
    # a lista do diario ficou velha? = algum pregao terminou depois que ela foi feita
    velha = False
    if datas and dados:
        feita = pd.Timestamp(datas[0].replace(" UTC", ""), tz="UTC").tz_convert(BR).tz_localize(None)
        velha = any(feita < _fechamento(t, d.index[-1]) <= agora for t, d in dados.items())
    for x in hora: print(f"  {x['ticker'].replace('.SA',''):<8}{x['estado']:<10}{'vale' if x['vale'] else '-':<6}{x['status_diario']:<10}{'+'.join(x['setups']):<10}" + ", ".join(f["nome"] for f in x["figuras"]))
    # mensal e semanal para o relatorio: do filtro de hoje ou, na atualizacao rapida, do painel ja publicado
    rel = dict(_painel("painel_rapf91.json", True).get("graf_rel") or {})
    if not a.rapido:
        try:
            import filtro_tendencia as ft
            rel.update({t: e["graf_rel"] for t, e in ft._le()["estados"].items() if e.get("graf_rel")})
        except Exception as ex: print(f"  [relatorio] {ex}")
    p = {"graf_rel": {t: rel[t] for t in dict.fromkeys(x["ticker"] for x in lista + hora) if t in rel}, "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "diario_utc": datas[0] if datas else None, "diario_velho": velha, "qqq": qqq,
         "funil_rapf": pr.get("funil"), "funil_91": p9.get("funil"), "n": len(lista), "sem_1h": sorted(t for t in {x["ticker"] for x in lista} if t not in {y["ticker"] for y in hora}),
         "ativos": lista, "hora": hora, "historico": hist}
    with open("painel_rapf91.json", "w", encoding="utf-8") as f: f.write(json.dumps(sc.sem_nan(p), ensure_ascii=False))
    print(f"  painel_rapf91.json: {len(lista)} no diario, {sum(x['estado'] in ('entrada','formando') for x in hora)} com entrada do DIDI no 1h, {sum((x.get('h4') or {}).get('estado') in ('entrada','formando') for x in hora)} no 4h")


if __name__ == "__main__":
    main()
