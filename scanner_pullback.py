#!/usr/bin/env python3
"""
============================================================================
SCANNER RETORNO A MEDIA DE UM ATIVO FORTE   (ex-"Pullback EMA20")
============================================================================
Regra REVISADA em dez/2026 a partir do backtest _rt1 / _rt2 (C:\\TradeDesk).
A versao anterior (indice acima da MM200, EMA10>EMA20>EMA50, 1o toque na EMA20,
parcial em 3R) rendia +0,43R em 22 pregoes. A regra abaixo rende +0,55R em 13.

  CONTEXTO (os criterios 1, 2 e 3 do TradeDesk)
    1) fechamento acima da EMA200
    2) a minima encostou na EMA10, EMA20 ou EMA50 (ate +0,5%) em 10 pregoes
    3) MME70 subindo mais de 0,15% em 5 pregoes
  GATILHO
    candle de forca: verde, fechando no quarto superior do candle (75% ou mais
    da amplitude) e com corpo de pelo menos 0,8 ATR
  EXECUCAO
    entrada 1 centavo acima da maxima do candle de forca, no pregao seguinte
    stop 1 centavo abaixo da minima do MESMO candle (nao da estrutura)
    saida INTEIRA no primeiro fechamento abaixo da EMA20 — sem parcial

O que o backtest mostrou e por que a regra mudou (225 ativos, 2023-2026):
  - exigir consolidacao antes do gatilho PIORA: 3 candles pequenos +0,43R,
    4 candles +0,37R, 6 candles +0,37R; so o candle de forca, +0,43R com
    quatro vezes mais sinais.
  - exigir volume baixo na consolidacao custa 40% dos sinais e nao melhora.
  - stop na minima do proprio candle, no lugar da minima da estrutura, e
    trilha pura no lugar da parcial em 2R: de +0,43R para +0,55R, e o tempo
    em posicao cai de 22 para 13 pregoes.
  - referencia honesta: um candle qualquer dentro de 1+2+3, com essa mesma
    mecanica, rende +0,63R. O que paga e o contexto mais a mecanica; o
    gatilho serve para deixar a lista do tamanho de um dia de trabalho.

Status de cada linha:
  ORDEM     -> o candle de sinal ja FECHOU; a ordem vale no proximo pregao
  FORMANDO  -> o candle de hoje ainda esta aberto e cumpre o setup ate agora

USO:
  python scanner_pullback.py            # universo completo (B3 + EUA)
  python scanner_pullback.py --quick
  python scanner_pullback.py --market us
Gera painel_pullback.json e grava historico_pullback_v2.csv (forward test).
O historico_pullback.csv antigo fica intacto: ele e o registro da regra velha.
============================================================================
"""
import argparse, csv, datetime, json, os
import numpy as np, pandas as pd

TICK = 0.01
RETR_JAN = 10          # pregoes para a retracao (criterio 2)
RETR_TOL = 1.005
INCL_LIM = 0.15        # criterio 3: MME70 em 5 pregoes
FECHA_TOPO = 0.75      # candle de forca: fechamento no quarto superior
CORPO_ATR = 0.8        # candle de forca: corpo minimo em ATR
R_MIN, R_MAX = 0.005, 0.15
INDICES = {"EUA": ("QQQ", "QQQ", True), "B3": ("^BVSP", "IBOV", False)}
DIR = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(DIR, "historico_pullback_v2.csv")


def ema(s, n): return s.ewm(span=n, adjust=False).mean()


def atr(d, n=14):
    h = d["High"].values; l = d["Low"].values; c = d["Close"].values
    tr = np.maximum(h[1:]-l[1:], np.maximum(abs(h[1:]-c[:-1]), abs(l[1:]-c[:-1])))
    return np.r_[np.nan, pd.Series(tr).ewm(alpha=1/n, adjust=False).mean().values]


def sinal_em(d, i, e10, e20, e50, e70, e200, at, funil=None):
    """Avalia o candle i como candle de forca. Devolve dict ou None."""
    def cnt(k):
        if funil is not None: funil[k] = funil.get(k, 0) + 1
    if i < 210 or i >= len(d): return None
    o = d["Open"].values; h = d["High"].values; l = d["Low"].values; c = d["Close"].values
    if not np.isfinite(at[i]) or at[i] <= 0: return None
    # 1) acima da EMA200
    if not (c[i] > e200[i]): return None
    cnt("c1_acima_ema200")
    # 3) MME70 subindo
    incl70 = (e70[i]/e70[i-5] - 1.0)*100.0
    if not (incl70 > INCL_LIM): return None
    cnt("c3_mme70_subindo")
    # 2) retracao: encostou na EMA10, EMA20 ou EMA50 nos ultimos 10 pregoes
    retr_ma = retr_dias = None
    for k in range(RETR_JAN):
        j = i - k
        if l[j] <= e10[j]*RETR_TOL: retr_ma, retr_dias = 10, k; break
        if l[j] <= e20[j]*RETR_TOL: retr_ma, retr_dias = 20, k; break
        if l[j] <= e50[j]*RETR_TOL: retr_ma, retr_dias = 50, k; break
    if retr_ma is None: return None
    cnt("c2_retracao")
    # gatilho: candle de forca
    rng = h[i] - l[i]
    if rng <= 0: return None
    corpo = c[i] - o[i]
    if not (corpo > 0 and (c[i]-l[i])/rng >= FECHA_TOPO and corpo >= CORPO_ATR*at[i]):
        return None
    cnt("gatilho_candle_forca")
    # ESTRUTURA antes do gatilho (so para separar os dois grupos na tela; nao filtra).
    # Pega a maior janela K em que todos os corpos sao pequenos (ate 0,6 ATR) e o
    # corpo do candle de forca e pelo menos o dobro da media deles.
    corpos = np.abs(c - o)
    cons_n = 0; cons_vol = None
    for K in (6, 5, 4, 3):
        if i - K < 0: continue
        jan = corpos[i-K:i]
        mb = float(np.mean(jan)) if len(jan) else 0.0
        if mb <= 0: continue
        if corpo < 2.0*mb: continue
        if not bool(np.all(jan <= 0.6*at[i])): continue
        cons_n = K
        if "Volume" in d:
            vv = d["Volume"].values
            mv = float(np.mean(vv[max(0, i-20-K):i-K])) if i-K > 0 else 0.0
            cons_vol = bool(mv > 0 and float(np.mean(vv[i-K:i])) < mv)
        break
    if cons_n: cnt("com_estrutura")
    entrada = round(float(h[i]) + TICK, 2)
    stop = round(float(l[i]) - TICK, 2)
    risco = entrada - stop
    if risco <= 0: return None
    rp = risco/entrada
    if not (R_MIN <= rp <= R_MAX): return None
    cnt("risco_na_faixa")
    m3 = (c[i]/c[i-63] - 1.0)*100 if i >= 63 else np.nan
    vm = float(np.mean(d["Volume"].values[max(0, i-20):i])) if "Volume" in d else 0.0
    vol_rel = (float(d["Volume"].values[i])/vm) if vm > 0 else None
    return {
        "data_sinal": d.index[i].strftime("%Y-%m-%d"),
        "entrada": entrada, "stop": stop,
        "alvo_2r": round(entrada + 2*risco, 2),      # referencia visual, NAO e alvo de saida
        "r_pct": round(rp*100, 2),
        "preco": round(float(c[i]), 2),
        "ema20": round(float(e20[i]), 2),
        "retr_ma": retr_ma, "retr_dias": retr_dias,
        "incl70": round(float(incl70), 2),
        "dist_ema200": round((float(c[i])/float(e200[i]) - 1.0)*100, 1),
        "corpo_atr": round(float(corpo/at[i]), 2),
        "grupo": ("estrutura" if cons_n else "direto"),
        "cons_n": cons_n, "cons_vol": cons_vol,
        "fecha_topo": round(float((c[i]-l[i])/rng)*100, 0),
        "vol_rel": None if vol_rel is None else round(vol_rel, 2),
        "mom3": None if np.isnan(m3) else round(float(m3), 0),
        "mom_fraco": bool(not np.isnan(m3) and m3 < 0),
    }


def indice_ok(serie_idx, data):
    if serie_idx is None or len(serie_idx) < 200: return None
    mm = serie_idx.rolling(200).mean()
    s = serie_idx.loc[:pd.Timestamp(data)]
    if s.empty or np.isnan(mm.loc[s.index[-1]]): return None
    return bool(s.iloc[-1] > mm.loc[s.index[-1]])


def avalia(tk, d, market, idx_close, forming, funil=None):
    def conta(k):
        if funil is not None: funil[k] = funil.get(k, 0) + 1
    if len(d) < 220: conta("hist_curto"); return []
    c = d["Close"]
    e10 = ema(c, 10).values; e20 = ema(c, 20).values; e50 = ema(c, 50).values
    e70 = ema(c, 70).values; e200 = ema(c, 200).values; at = atr(d)
    n = len(d); out = []
    i_fech = n-2 if forming else n-1
    s = sinal_em(d, i_fech, e10, e20, e50, e70, e200, at, funil)
    # Com pregao faltando na serie, o "ultimo candle fechado" pode ser de dias atras e a ordem
    # ja ter vencido (HEI, 23/12/2026). Nesse caso nao ha ordem.
    import scanner as _sc
    if s and tk not in _sc.DIAS_FALTANDO:
        s["status"] = "ORDEM"
        if forming:
            o = float(d["Open"].iloc[-1]); hh = float(d["High"].iloc[-1]); ll = float(d["Low"].iloc[-1])
            s["ordem_dia"] = "hoje"
            if o > s["entrada"]: s["execucao"] = "abriu acima"
            elif hh >= s["entrada"]: s["execucao"] = "ativada"
            else: s["execucao"] = "aguardando"
            s["stop_tocado"] = bool(s["execucao"] != "aguardando" and ll <= s["stop"])
            s["preco"] = round(float(c.iloc[-1]), 2)
        else:
            s["ordem_dia"] = "próximo pregão"; s["execucao"] = "aguardando"; s["stop_tocado"] = False
        out.append(s)
    if forming:
        f = sinal_em(d, n-1, e10, e20, e50, e70, e200, at)
        if f:
            f["status"] = "FORMANDO"; f["ordem_dia"] = "amanhã, se confirmar"
            f["execucao"] = "—"; f["stop_tocado"] = False
            out.append(f)
    for r in out:
        r["mercado_ok"] = indice_ok(idx_close, r["data_sinal"])   # informativo: nao filtra
        r["indice"] = INDICES[market][1]
    if out: conta("sinais")
    return out


def registrar(linhas):
    campos = ["data_sinal", "ticker", "market", "entrada", "stop", "alvo_2r", "r_pct",
              "mom3", "retr_ma", "retr_dias", "corpo_atr", "vol_rel", "grupo", "cons_n",
              "cons_vol", "mercado_ok", "indice", "registrado_em"]
    ja = set()
    if os.path.exists(HIST):
        with open(HIST, encoding="utf-8") as f:
            for r in csv.DictReader(f): ja.add((r["data_sinal"], r["ticker"]))
    novos = [x for x in linhas if x["status"] == "ORDEM" and (x["data_sinal"], x["ticker"]) not in ja]
    if not novos:
        print("  [registro Retorno a media] 0 novos (ja registrados)"); return
    novo_arq = not os.path.exists(HIST)
    with open(HIST, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        if novo_arq: w.writeheader()
        agora = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        for x in novos: w.writerow({**x, "registrado_em": agora})
    print(f"  [registro Retorno a media] +{len(novos)} sinais em historico_pullback_v2.csv")


def main():
    import scanner as sc
    import run_backtest_v2 as rb
    try:
        from registro_sinais import _mercado_fechado
    except Exception:
        _mercado_fechado = lambda m: False

    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--market", choices=["b3", "us", "all"], default="all")
    ap.add_argument("--chunk", type=int, default=100)
    a = ap.parse_args()

    uni = rb.get_universe(quick=a.quick)
    if a.market == "b3": uni = [t for t in uni if t.endswith(".SA")]
    elif a.market == "us": uni = [t for t in uni if not t.endswith(".SA")]
    print(f"Scanner RETORNO A MEDIA (ativo forte) | {len(uni)} ativos\n")

    idx = sc.fetch_batch([v[0] for v in INDICES.values()], timeframe="1d", chunk=10)
    idx_close = {m: (idx[v[0]]["Close"].dropna() if v[0] in idx else None) for m, v in INDICES.items()}
    mercado = {}
    for m, (yh, nome, validado) in INDICES.items():
        s = idx_close[m]
        if s is not None and len(s) >= 200:
            mm = float(s.rolling(200).mean().iloc[-1]); fc = float(s.iloc[-1])
            mercado[m] = {"indice": nome, "ok": fc > mm, "close": round(fc, 2),
                          "mm200": round(mm, 2), "validado": validado}
        else:
            mercado[m] = {"indice": nome, "ok": None, "close": None, "mm200": None, "validado": validado}
        print(f"  [mercado] {nome}: {mercado[m]}")

    US_MIN = float(getattr(rb, "US_MIN_VOL_FIN_MI", 5.0))
    B3_MIN = float(getattr(rb, "B3_MIN_VOL_FIN_MI", 5.0))
    import filtro_tendencia as ft
    uni = ft.libera(uni, "compra", "retorno")   # mensal + semanal primeiro
    dados = sc.fetch_batch(uni, timeframe="1d", chunk=a.chunk)
    hoje = pd.Timestamp(datetime.date.today())
    hits = []; funil = {"total": 0, "liquidos": 0}
    for tk, d in dados.items():
        if d is None or len(d) < 220: continue
        funil["total"] += 1
        try:
            if not sc._liquidez_ok(tk, d, US_MIN, B3_MIN): continue
            funil["liquidos"] += 1
            market = "B3" if tk.endswith(".SA") else "EUA"
            forming = bool(d.index[-1].normalize() == hoje and not _mercado_fechado(market))
            for r in avalia(tk, d, market, idx_close[market], forming, funil):
                r.update(ticker=tk, market=market, tv=sc.tv_url(tk), forming=forming)
                hits.append(r)
        except Exception as e:
            print(f"  [erro] {tk}: {e}")

    hits.sort(key=lambda x: (x["grupo"] != "estrutura", x["status"] != "ORDEM",
                             x["mom_fraco"], -(x["mom3"] or 0)))
    print(f"\n  [funil] {funil['total']} ativos | {funil['liquidos']} liquidos | "
          f"{funil.get('c1_acima_ema200',0)} acima da EMA200 | {funil.get('c3_mme70_subindo',0)} com MME70 subindo | "
          f"{funil.get('c2_retracao',0)} em retracao (1+2+3) | {funil.get('gatilho_candle_forca',0)} com candle de forca | "
          f"{funil.get('risco_na_faixa',0)} com risco na faixa | {len(hits)} linha(s)\n")
    print("=" * 80)
    print(f"  {'ATIVO':<10}{'STATUS':<10}{'EXECUCAO':<13}{'ENTRADA':>9}{'STOP':>9}{'R%':>7}{'3M':>7}  RETRACAO        GRUPO")
    for x in hits:
        m3 = f"{x['mom3']:+.0f}%" if x["mom3"] is not None else "—"
        est = f"{x['cons_n']} candles" if x["cons_n"] else "—"
        print(f"  {x['ticker'].replace('.SA',''):<10}{x['status']:<10}{x['execucao']:<13}"
              f"{x['entrada']:>9}{x['stop']:>9}{x['r_pct']:>6.1f}%{m3:>7}  EMA{x['retr_ma']} há {x['retr_dias']}d"
              f"  estrutura {est}")
    print("=" * 80)

    payload = {"gerado": datetime.date.today().isoformat(),
               "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "mercado": mercado, "funil": funil, "n": len(hits), "ativos": hits}
    open("painel_pullback.json", "w", encoding="utf-8").write(json.dumps(sc.sem_nan(payload), ensure_ascii=False, indent=2))
    print("  JSON: painel_pullback.json")
    try:
        registrar(hits)
    except Exception as e:
        print(f"  [registro Retorno a media] falhou: {e}")


if __name__ == "__main__":
    main()
