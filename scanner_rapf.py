#!/usr/bin/env python3
"""
============================================================================
SCANNER RAPF — correcao no diario dentro de tendencia de alta no mensal e semanal
============================================================================
  FILTRO (filtro_tendencia.py)
    mensal com 9 > 21 > 50 apontadas para cima + semanal qualificado,
    e no semanal a ordem COMPLETA: 9 acima da 21 e a 21 acima da 50
  CONTEXTO NO DIARIO
    o preco cai e as medias de 9 e 21 estao apontadas para baixo, a 9 ha pelo menos
    2 pregoes. A media de 50 fica LIVRE: pode estar subindo ou caindo (desde 23/12/2026)
  GATILHO
    o candle que vira a media de 9 para cima. A pagina mostra quais medias viraram
    nesse candle (estavam caindo na vespera e passaram a subir)
  EXECUCAO
    compra stop 1 centavo acima da maxima do candle do gatilho, ja fechado
    stop 1 centavo abaixo do ULTIMO SUPORTE (ultimo fundo 3x3; se o preco ja
    furou esse fundo, vale a minima mais baixa desde entao)
    objetivos 2:1 e 3:1
  Nao usa MME70, candle de forca nem EMA200.

REGRA ATUAL (50 livre) com slippage de 0,10% por lado (teste_rapf_50livre.py, 1.963 operacoes):
  2:1 +0,11R (38% de acerto)   3:1 +0,20R (29%)   metade em cada +0,16R
  so com a 50 caindo na vespera (1.299): +0,14R / +0,24R | com a 50 subindo (664): +0,06R / +0,14R
  Queda minima da 9 (teste_rapf_q9.py): 1 dia +0,12/+0,21R | 2 dias +0,14/+0,24R |
  3 dias +0,13/+0,22R. Quando a 9 caiu so 1 dia: +0,01/+0,07R. Diferenca nao conclusiva.
  A 50 caindo na vespera (teste_rapf_50.py): +0,12/+0,21R, contra +0,10/+0,19R com ela livre.

Escolha do gatilho e do stop, medida antes SEM slippage e com 1 dia de queda (teste_rapf.py):
                                     n       2:1       3:1
  vira a 9, stop no suporte       1577    +0,16R    +0,26R   <- gatilho e stop adotados
  vira a 9, stop no candle        1682    +0,06R    +0,09R
  viram as 3, stop no suporte     1247    +0,18R    +0,26R
  viram as 3, stop no candle      1353    +0,12R    +0,15R
  O stop no suporte e melhor de forma consistente. Entre os gatilhos ha empate:
  ficou a 9 sozinha, que da mais sinais. O mesmo setup nos ativos BARRADOS pelo
  filtro rendeu o mesmo (+0,19R / +0,26R).

USO:  python scanner_rapf.py [--quick] [--market us|b3]
Gera painel_rapf.json e grava historico_rapf.csv (forward test).
============================================================================
"""
import argparse, csv, datetime, json, os
import numpy as np, pandas as pd

TICK = 0.01
R_MIN, R_MAX = 0.005, 0.15      # mesmo corte do backtest
PIVO = 3                        # suporte = minima mais baixa que as 3 de cada lado
EXIGE_50_CAINDO = False         # True volta a exigir a MME50 caindo na vespera
QUEDA_9 = 2                     # pregoes seguidos, no minimo, com a MME9 caindo antes do gatilho
JAN_PIVO = 80                   # ate onde procurar o suporte
N_GRAF = 70                     # candles no grafico
DIR = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(DIR, "historico_rapf.csv")


def ema(s, n): return s.ewm(span=n, adjust=False).mean().values


def suporte(l, i):
    """(preco, posicao) do ultimo suporte conhecido no candle i."""
    for j in range(i-PIVO, max(PIVO, i-JAN_PIVO), -1):
        if l[j] <= l[j-PIVO:j+PIVO+1].min():
            k = j + int(np.argmin(l[j:i+1]))
            return float(l[k]), k
    return float(l[i]), i


def sinal_em(d, i, e9, e21, e50, funil=None):
    """Avalia o candle i como gatilho. Devolve dict ou None."""
    def cnt(k):
        if funil is not None: funil[k] = funil.get(k, 0) + 1
    if i < 210 or i >= len(d): return None
    M = (e9, e21, e50)
    caia = [bool(m[i-1] <= m[i-2]) for m in M]
    if not (caia[0] and caia[1] and (caia[2] or not EXIGE_50_CAINDO)): return None
    cnt("medias_caindo")
    if not all(e9[i-k] <= e9[i-k-1] for k in range(1, QUEDA_9+1)): return None
    cnt("mme9_caindo_2d")
    if not e9[i] > e9[i-1]: return None
    cnt("mme9_virou")
    virou = [k for k, m, q in zip((9, 21, 50), M, caia) if q and m[i] > m[i-1]]   # caia na vespera e agora sobe
    viraram = len(virou)
    h = d["High"].values; l = d["Low"].values; c = d["Close"].values
    sup, k = suporte(l, i)
    entrada = round(float(h[i]) + TICK, 2); stop = round(sup - TICK, 2)
    risco = entrada - stop
    if risco <= 0 or not (R_MIN <= risco/entrada <= R_MAX): return None
    cnt("risco_na_faixa")
    m3 = (c[i]/c[i-63] - 1.0)*100
    return {"data_sinal": d.index[i].strftime("%Y-%m-%d"), "entrada": entrada, "stop": stop,
            "alvo_2r": round(entrada + 2*risco, 2), "alvo_3r": round(entrada + 3*risco, 2),
            "r_pct": round(risco/entrada*100, 2), "preco": round(float(c[i]), 2),
            "viraram": viraram, "quais": virou, "ma50": "subindo" if e50[i] > e50[i-1] else "caindo",
            "suporte_data": d.index[k].strftime("%Y-%m-%d"),
            "mom3": None if np.isnan(m3) else round(float(m3), 0)}


def dados_grafico(d, r, e9, e21, e50):
    """Se o ativo abriu ACIMA do gatilho, a compra sai na abertura e o risco e contado dela."""
    ini = max(0, len(d) - N_GRAF); pos = lambda x: int(d.index.get_loc(pd.Timestamp(x)) - ini)
    rr = lambda v: None if not np.isfinite(v) else round(float(v), 2)
    ent = float(d["Open"].iloc[-1]) if r["execucao"] == "abriu acima" else r["entrada"]
    risco = ent - r["stop"]
    r.update(ent_graf=round(ent, 2), alvo2_graf=round(ent + 2*risco, 2), alvo3_graf=round(ent + 3*risco, 2))
    r["graf"] = {"d": [x.strftime("%Y-%m-%d") for x in d.index[ini:]],
                 **{k: [rr(v) for v in d[col].values[ini:]] for k, col in
                    (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close"))},
                 "m9": [rr(v) for v in e9[ini:]], "m20": [rr(v) for v in e21[ini:]],
                 "m50": [rr(v) for v in e50[ini:]], "i": pos(r["data_sinal"]), "s": max(0, pos(r["suporte_data"]))}


def avalia(tk, d, forming, funil=None):
    """Linhas do ativo: ORDEM (candle fechado) e/ou FORMANDO (candle de hoje)."""
    import scanner as sc
    if len(d) < 220: return []
    e9, e21, e50 = (ema(d["Close"], n) for n in (9, 21, 50))
    n = len(d); out = []
    s = sinal_em(d, n-2 if forming else n-1, e9, e21, e50, funil)
    # pregao faltando na serie: o "ultimo candle fechado" pode ser velho e a ordem ja ter vencido
    if s and tk not in sc.DIAS_FALTANDO:
        s["status"] = "ORDEM"; s["stop_tocado"] = False; s["execucao"] = "aguardando"
        s["ordem_dia"] = "hoje" if forming else "próximo pregão"
        if forming:
            o, hh, ll = (float(d[k].iloc[-1]) for k in ("Open", "High", "Low"))
            if o > s["entrada"]: s["execucao"] = "abriu acima"
            elif hh >= s["entrada"]: s["execucao"] = "ativada"
            s["stop_tocado"] = bool(s["execucao"] != "aguardando" and ll <= s["stop"])
            s["preco"] = round(float(d["Close"].iloc[-1]), 2)
        out.append(s)
    if forming:
        f = sinal_em(d, n-1, e9, e21, e50)
        if f:
            f.update(status="FORMANDO", ordem_dia="amanhã, se confirmar", execucao="—", stop_tocado=False)
            out.append(f)
    import embolado
    for r in out:
        dados_grafico(d, r, e9, e21, e50)
        r["embolado"] = embolado.nota(d, d.index.get_loc(pd.Timestamp(r["data_sinal"])))    # ordena, nao filtra
        r["embolado_nota"] = (r["embolado"] or {}).get("nota")
        # respirando: no candle do sinal a MME9 esta no maximo 0,25 ATR abaixo da MME50
        i = d.index.get_loc(pd.Timestamp(r["data_sinal"])); k = slice(i-13, i+1)
        h, l, pc = d["High"].values, d["Low"].values, d["Close"].shift().values
        at = float(np.maximum(h[k]-l[k], np.maximum(abs(h[k]-pc[k]), abs(l[k]-pc[k]))).mean())
        from scanner_91 import candle_forca
        r["corpo_atr"] = candle_forca(d, i)[1]              # etiqueta, nao filtra nem ordena
        r["respirando"] = bool(at > 0 and (e9[i]-e50[i])/at > -0.25)
    return out


def ordem(x):
    """Ordem de leitura (ninguem sai da lista), medida em teste_topo_filtro.py com 1.963 sinais:
      1) candle ja fechado antes de "formando"
      2) topo de 10 anos ha mais de 3 meses, depois de 1 a 3 meses, depois ate 1 mes
      3) fora da ultima faixa, quem esta respirando vem antes: +0,52R x +0,29R com topo antigo e
         +0,18R x +0,13R na faixa do meio (o topo e o que separa; respirar pode ser acaso)
      4) embolado no fim do grupo   5) Forca   6) menor risco
    A pagina repete esta ordem em filtro.js (porRapf): mude nos dois."""
    fx = (x.get("topo10") or {}).get("faixa", 0); emb = (x.get("embolado_nota") or 0) >= 80
    n = x.get("forca_nota")
    return (x["status"] != "ORDEM", -fx, bool(fx) and not (x.get("respirando") and not emb), emb,
            -(n if n is not None else -1), x["r_pct"])


def registrar(linhas):
    """Forward test: grava os sinais de candle FECHADO, sem duplicar (data_sinal, ticker)."""
    campos = ["data_sinal", "ticker", "market", "entrada", "stop", "alvo_2r", "alvo_3r", "r_pct",
              "viraram", "suporte_data", "mom3", "registrado_em", "forca_nota", "embolado_nota", "topo_pregoes", "corpo_atr"]
    ja = set()
    if os.path.exists(HIST):
        with open(HIST, encoding="utf-8") as f:
            for r in csv.DictReader(f): ja.add((r["data_sinal"], r["ticker"]))
    novos = [x for x in linhas if x["status"] == "ORDEM" and (x["data_sinal"], x["ticker"]) not in ja]
    import filtro_tendencia; filtro_tendencia.ajusta_cabecalho(HIST, campos)
    novo_arq = not os.path.exists(HIST)
    with open(HIST, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        if novo_arq: w.writeheader()
        agora = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        for x in novos: w.writerow({**x, "registrado_em": agora})
    print(f"  [registro RAPF] +{len(novos)} sinais em historico_rapf.csv")


def main():
    import scanner as sc, run_backtest_v2 as rb, filtro_tendencia as ft
    try: from registro_sinais import _mercado_fechado
    except Exception: _mercado_fechado = lambda m: False
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--market", choices=["b3", "us", "all"], default="all")
    ap.add_argument("--chunk", type=int, default=100)
    a = ap.parse_args()
    uni = rb.get_universe(quick=a.quick)
    if a.market == "b3": uni = [t for t in uni if t.endswith(".SA")]
    elif a.market == "us": uni = [t for t in uni if not t.endswith(".SA")]
    print(f"Scanner RAPF | {len(uni)} ativos\n")
    uni = ft.libera(uni, "compra", "rapf")   # mensal + semanal primeiro
    if ft.LIGADO["rapf"]:                     # e no semanal a ordem completa 9 > 21 > 50
        uni = [t for t in uni if (ft.estado(t, "compra") or {}).get("p2_medias") == "plena"]
    funil = {"semanal_ordenado": len(uni), "liquidos": 0}
    dados = sc.fetch_batch(uni, timeframe="1d", chunk=a.chunk)
    us, b3 = float(getattr(rb, "US_MIN_VOL_FIN_MI", 5.0)), float(getattr(rb, "B3_MIN_VOL_FIN_MI", 5.0))
    hoje = pd.Timestamp(datetime.date.today()); hits = []; erros = 0
    for tk, d in dados.items():
        try:
            if d is None or len(d) < 220 or not sc._liquidez_ok(tk, d, us, b3): continue
            funil["liquidos"] += 1
            market = "B3" if tk.endswith(".SA") else "EUA"
            forming = bool(d.index[-1].normalize() == hoje and not _mercado_fechado(market))
            for r in avalia(tk, d, forming, funil):
                st = (sc.setor_map().get(tk.replace(".SA", "").upper(), {}) or {}).get("setor_pt", "")
                r["mensal_tf"] = (ft.estado(tk, "compra") or {}).get("mensal_tf")   # etiqueta, nao filtra
                r["forca"] = (ft.estado(tk, "compra") or {}).get("forca")           # ordena, nao filtra
                r["forca_nota"] = (r["forca"] or {}).get("nota")
                r["topo10"] = (ft.estado(tk, "compra") or {}).get("topo10")         # ordena, nao filtra
                r["topo_pregoes"] = (r["topo10"] or {}).get("pregoes")
                r.update(ticker=tk, market=market, tv=sc.tv_url(tk), forming=forming, setor=st)
                hits.append(r)
        except Exception as e:
            erros += 1; print(f"  [erro] {tk}: {e}")
    if erros and erros >= max(1, funil["liquidos"]): raise RuntimeError("RAPF: todos os ativos deram erro")
    hits.sort(key=ordem)
    print(f"\n  [funil] {funil} | {len(hits)} linha(s)\n")
    for x in hits:
        print(f"  {x['ticker'].replace('.SA',''):<8}{x['status']:<10}{x['execucao']:<13}entrada {x['entrada']:>9} "
              f"stop {x['stop']:>9} 2:1 {x['alvo_2r']:>9} 3:1 {x['alvo_3r']:>9} risco {x['r_pct']:.1f}% viraram {x['viraram']}")
    payload = {"gerado": datetime.date.today().isoformat(),
               "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "funil": funil, "n": len(hits), "ativos": hits}
    with open("painel_rapf.json", "w", encoding="utf-8") as f:
        f.write(json.dumps(sc.sem_nan(payload), ensure_ascii=False))
    try: registrar(hits)
    except Exception as e: print(f"  [registro RAPF] falhou: {e}")


if __name__ == "__main__":
    main()
