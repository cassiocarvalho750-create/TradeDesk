#!/usr/bin/env python3
"""
============================================================================
SCANNER 9.1 ESTRITO
============================================================================
  ANTES DE TUDO: filtro mensal + semanal (filtro_tendencia.py)
  CONTEXTO
    1) fechamento acima da EMA200
    2) a minima encostou na EMA20 ou na EMA50 (ate +0,5%) nos ultimos 10 pregoes
    (a MME70 subindo e o candle de forca sairam do setup em 23/12/2026)
  GATILHO (9.1 estrito)
    a MME9 vinha caindo ha 3 candles e VIRA para cima no candle de sinal
  EXECUCAO
    compra stop 1 centavo acima da maxima do candle de sinal
    stop 1 centavo abaixo do ULTIMO SUPORTE (mesma regra do RAPF)
    saida INTEIRA no alvo 3:1

REGRA ATUAL (teste_91_final.py: 225 ativos, nov/2020 a set/2026, com o filtro mensal +
semanal e slippage de 0,10% por lado, 1.988 operacoes):
  3:1  32% de acerto, +0,15R   |   2:1  38% de acerto, +0,07R
  por ano no 3:1: 2021 +0,23  2022 -0,46  2023 +0,46  2024 +0,41  2025 -0,09  2026 +0,01
  1.601 desses sinais tambem sao RAPF, com a mesma entrada e o mesmo stop.
Ate 25/12/2026 o stop era a minima do candle e a saida, o fechamento abaixo da EMA20:
  +0,02R com slippage. Nos mesmos sinais com alvo 3:1 (teste_forca3.py): stop no suporte
  +0,15R x stop no candle +0,03R; a diferenca se repete nos ativos barrados pelo filtro.
  Candle de forca: com o stop no suporte a vantagem dele deixa de ser clara.

Status de cada linha:
  ORDEM     -> o candle de sinal ja FECHOU; a ordem vale no proximo pregao
               (ou hoje, se o pregao ja esta aberto)
  FORMANDO  -> o candle de hoje ainda esta aberto e cumpre o setup ate agora;
               so vira sinal se fechar assim

USO:
  python scanner_91.py              # universo completo (B3 + EUA)
  python scanner_91.py --quick      # teste rapido
  python scanner_91.py --market us
Gera painel_91.json e grava historico_91.csv (forward test).
============================================================================
"""
import argparse, csv, datetime, json, os
import numpy as np, pandas as pd

TICK = 0.01
RETR_JAN = 10          # pregoes para a retracao (criterio 2)
RETR_TOL = 1.005       # encostar = chegar a 0,5% da media
INCL_LIM = 0.15        # criterio 3: MME70 em 5 pregoes
R_MIN, R_MAX = 0.005, 0.15
# Retirados do setup em 23/12/2026, a pedido. True volta a exigir.
EXIGE_FORCA = False    # o candle que vira a MME9 tem que ser candle de forca
EXIGE_MME70 = False    # MME70 subindo mais de 0,15% em 5 pregoes
STOP_SUPORTE = True    # stop 1 centavo abaixo do ultimo suporte e alvo 3:1 (desde 25/12/2026)
DIR = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(DIR, "historico_91.csv")


def ema(s, n): return s.ewm(span=n, adjust=False).mean()


def candle_forca(d, i):
    """(ok, corpo em ATR) — a definicao do Retorno a media, sem copia-la."""
    from scanner_pullback import atr, FECHA_TOPO, CORPO_ATR
    at = atr(d.iloc[:i+1])[-1]
    o, h, l, c = (float(d[k].iloc[i]) for k in ("Open", "High", "Low", "Close"))
    if not np.isfinite(at) or at <= 0 or h <= l: return False, None
    return bool(c > o and (c-l)/(h-l) >= FECHA_TOPO and (c-o) >= CORPO_ATR*at), round((c-o)/at, 2)


def sinal_em(d, i, e9, e20, e50, e70, e200, funil=None, forca=None, mme70=None, no_suporte=None):
    """Avalia o setup com o candle i como candle de sinal. Devolve dict ou None.
    Com funil, conta quantos ativos morreram em cada etapa — e o que explica um
    dia de zero sinal sem voce precisar desconfiar do scanner."""
    def cnt(k):
        if funil is not None: funil[k] = funil.get(k, 0) + 1
    if i < 210 or i >= len(d): return None
    h = d["High"].values; l = d["Low"].values; c = d["Close"].values
    # 1) acima da EMA200
    if not (c[i] > e200[i]): return None
    cnt("c1_acima_ema200")
    # 3) MME70 subindo
    incl70 = (e70[i]/e70[i-5] - 1.0)*100.0
    if (EXIGE_MME70 if mme70 is None else mme70) and not (incl70 > INCL_LIM): return None
    # 2) retracao: a minima encostou na EMA20 ou na EMA50 nos ultimos 10 pregoes
    retr_ma = retr_dias = None
    for k in range(RETR_JAN):
        j = i - k
        if l[j] <= e20[j]*RETR_TOL: retr_ma, retr_dias = 20, k; break
        if l[j] <= e50[j]*RETR_TOL: retr_ma, retr_dias = 50, k; break
    if retr_ma is None: return None
    cnt("c2_retracao")
    # gatilho 9.1 ESTRITO: a MME9 vinha caindo ha 3 candles e vira para cima
    if not (e9[i] > e9[i-1] and e9[i-1] <= e9[i-2] and e9[i-2] <= e9[i-3] and e9[i-3] <= e9[i-4]):
        return None
    cnt("gatilho_mme9_virou")
    ok_forca, corpo_atr = candle_forca(d, i)
    if (EXIGE_FORCA if forca is None else forca) and not ok_forca: return None
    entrada = round(float(h[i]) + TICK, 2)
    # stop no ultimo suporte, com a mesma regra do RAPF; STOP_SUPORTE = False volta a minima do candle
    from scanner_rapf import suporte
    sup, ks = suporte(l, i) if (STOP_SUPORTE if no_suporte is None else no_suporte) else (float(l[i]), i)
    stop = round(sup - TICK, 2)
    risco = entrada - stop
    if risco <= 0: return None
    rp = risco/entrada
    if not (R_MIN <= rp <= R_MAX): return None          # mesmo corte do backtest
    cnt("risco_na_faixa")
    m3 = (c[i]/c[i-63] - 1.0)*100 if i >= 63 else np.nan
    return {
        "data_sinal": d.index[i].strftime("%Y-%m-%d"),
        "entrada": entrada, "stop": stop,
        "alvo_2r": round(entrada + 2*risco, 2), "alvo_3r": round(entrada + 3*risco, 2),
        "suporte_data": d.index[ks].strftime("%Y-%m-%d"),
        "r_pct": round(rp*100, 2),
        "preco": round(float(c[i]), 2),
        "mme9": round(float(e9[i]), 2), "ema20": round(float(e20[i]), 2),
        "retr_ma": retr_ma, "retr_dias": retr_dias, "corpo_atr": corpo_atr,
        "incl70": round(float(incl70), 2),
        "dist_ema200": round((float(c[i])/float(e200[i]) - 1.0)*100, 1),
        "mom3": None if np.isnan(m3) else round(float(m3), 0),
        "mom_fraco": bool(not np.isnan(m3) and m3 < 0),
    }


N_GRAF = 70            # candles no grafico do card


def dados_grafico(d, r, e9, e20, e50):
    """Candles e niveis para o grafico da pagina. Se o ativo abriu ACIMA do gatilho a compra
    sai na abertura, entao o risco e os objetivos 2:1 e 3:1 sao contados dela."""
    n = len(d); ini = max(0, n - N_GRAF)
    i = d.index.get_loc(pd.Timestamp(r["data_sinal"])) if pd.Timestamp(r["data_sinal"]) in d.index else n-1
    rr = lambda v: None if not np.isfinite(v) else round(float(v), 2)
    ent = float(d["Open"].iloc[-1]) if r.get("execucao") == "abriu acima" else r["entrada"]
    risco = ent - r["stop"]
    r["ent_graf"] = round(ent, 2)
    r["alvo2_graf"] = round(ent + 2*risco, 2); r["alvo3_graf"] = round(ent + 3*risco, 2)
    r["graf"] = {"d": [x.strftime("%Y-%m-%d") for x in d.index[ini:]],
                 **{k: [rr(v) for v in d[col].values[ini:]] for k, col in
                    (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close"))},
                 "m9": [rr(v) for v in e9[ini:]], "m20": [rr(v) for v in e20[ini:]],
                 "m50": [rr(v) for v in e50[ini:]], "i": int(i - ini),
                 "s": max(0, int(d.index.get_loc(pd.Timestamp(r["suporte_data"])) - ini))}


def avalia(tk, d, forming, funil=None):
    """Linhas do ativo: ORDEM (candle fechado) e/ou FORMANDO (candle de hoje)."""
    def conta(k):
        if funil is not None: funil[k] = funil.get(k, 0) + 1
    if len(d) < 220: conta("hist_curto"); return []
    c = d["Close"]
    e9 = ema(c, 9).values; e20 = ema(c, 20).values; e50 = ema(c, 50).values
    e70 = ema(c, 70).values; e200 = ema(c, 200).values
    n = len(d); out = []
    i_fech = n-2 if forming else n-1
    s = sinal_em(d, i_fech, e9, e20, e50, e70, e200, funil)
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
        f = sinal_em(d, n-1, e9, e20, e50, e70, e200)
        if f:
            f["status"] = "FORMANDO"; f["ordem_dia"] = "amanhã, se confirmar"
            f["execucao"] = "—"; f["stop_tocado"] = False
            out.append(f)
    import embolado
    for r in out:
        dados_grafico(d, r, e9, e20, e50)
        r["embolado"] = embolado.nota(d, d.index.get_loc(pd.Timestamp(r["data_sinal"])))    # ordena, nao filtra
        r["embolado_nota"] = (r["embolado"] or {}).get("nota")
    if out: conta("sinais")
    return out


def registrar(linhas):
    """Forward test: grava os sinais de candle FECHADO, sem duplicar (data_sinal, ticker)."""
    campos = ["data_sinal", "ticker", "market", "entrada", "stop", "alvo_2r", "r_pct",
              "mom3", "retr_ma", "retr_dias", "incl70", "dist_ema200", "registrado_em", "forca_nota", "corpo_atr", "embolado_nota", "topo_pregoes", "alvo_3r", "suporte_data"]
    ja = set()
    if os.path.exists(HIST):
        with open(HIST, encoding="utf-8") as f:
            for r in csv.DictReader(f): ja.add((r["data_sinal"], r["ticker"]))
    novos = [x for x in linhas if x["status"] == "ORDEM" and (x["data_sinal"], x["ticker"]) not in ja]
    if not novos:
        print("  [registro 9.1] 0 novos (ja registrados)"); return
    import filtro_tendencia; filtro_tendencia.ajusta_cabecalho(HIST, campos)
    novo_arq = not os.path.exists(HIST)
    with open(HIST, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        if novo_arq: w.writeheader()
        agora = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        for x in novos: w.writerow({**x, "registrado_em": agora})
    print(f"  [registro 9.1] +{len(novos)} sinais em historico_91.csv")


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
    print(f"Scanner 9.1 ESTRITO | {len(uni)} ativos\n")

    US_MIN = float(getattr(rb, "US_MIN_VOL_FIN_MI", 5.0))
    B3_MIN = float(getattr(rb, "B3_MIN_VOL_FIN_MI", 5.0))
    import filtro_tendencia as ft
    uni = ft.libera(uni, "compra", "9.1")   # mensal + semanal primeiro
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
            for r in avalia(tk, d, forming, funil):
                r["mensal_tf"] = (ft.estado(tk, "compra") or {}).get("mensal_tf")   # etiqueta, nao filtra
                r["forca"] = (ft.estado(tk, "compra") or {}).get("forca")           # ordena, nao filtra
                r["forca_nota"] = (r["forca"] or {}).get("nota")
                r["topo10"] = (ft.estado(tk, "compra") or {}).get("topo10")         # ordena, nao filtra
                r["topo_pregoes"] = (r["topo10"] or {}).get("pregoes")
                r.update(ticker=tk, market=market, tv=sc.tv_url(tk), forming=forming,
                         setor=(sc.setor_map().get(tk.replace(".SA", "").upper(), {}) or {}).get("setor_pt", ""),
                         industria=(sc.setor_map().get(tk.replace(".SA", "").upper(), {}) or {}).get("industria", ""))
                hits.append(r)
        except Exception as e:
            print(f"  [erro] {tk}: {e}")

    # embolados no fim; antes deles, topo de 10 anos mais antigo e depois a Forca (ordem de leitura, ninguem sai da lista)
    hits.sort(key=lambda x: (x["status"] != "ORDEM", (x["embolado_nota"] or 0) >= 80, -(x["topo10"] or {}).get("faixa", 0), -(x["forca_nota"] if x["forca_nota"] is not None else -1), -(x["mom3"] or 0)))
    print(f"\n  [funil] {funil['total']} ativos | {funil['liquidos']} liquidos | "
          f"{funil.get('c1_acima_ema200',0)} acima da EMA200 | "
          f"{funil.get('c2_retracao',0)} em retracao | {funil.get('gatilho_mme9_virou',0)} com a MME9 virando | "
          f"{funil.get('risco_na_faixa',0)} com risco na faixa | {len(hits)} linha(s)\n")
    print("=" * 76)
    print(f"  {'ATIVO':<10}{'STATUS':<10}{'EXECUCAO':<13}{'ENTRADA':>9}{'STOP':>9}{'R%':>7}{'3M':>7}  RETRACAO")
    for x in hits:
        m3 = f"{x['mom3']:+.0f}%" if x["mom3"] is not None else "—"
        print(f"  {x['ticker'].replace('.SA',''):<10}{x['status']:<10}{x['execucao']:<13}"
              f"{x['entrada']:>9}{x['stop']:>9}{x['r_pct']:>6.1f}%{m3:>7}  EMA{x['retr_ma']} há {x['retr_dias']}d")
    print("=" * 76)

    payload = {"gerado": datetime.date.today().isoformat(),
               "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "funil": funil, "n": len(hits), "ativos": hits}
    open("painel_91.json", "w", encoding="utf-8").write(json.dumps(sc.sem_nan(payload), ensure_ascii=False, indent=2))
    print("  JSON: painel_91.json")
    try:
        registrar(hits)
    except Exception as e:
        print(f"  [registro 9.1] falhou: {e}")


if __name__ == "__main__":
    main()
