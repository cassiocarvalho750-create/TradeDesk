#!/usr/bin/env python3
"""
============================================================================
SCANNER DE FIGURAS BAIXISTAS — compressao para o lado VENDIDO
============================================================================
Contexto, que e o inverso dos criterios 1, 2 e 3 do TradeDesk:
  1) fechamento ABAIXO da EMA200
  2) respiro na queda: o preco voltou a encostar na EMA20 / EMA50 por cima
  3) EMA200 (e, na leitura, a MME70) CAINDO

COMO ISTO FUNCIONA, e vale ler antes de mexer: um setup de venda e o mesmo
setup de compra num grafico ESPELHADO. Espelhamos a serie por p' = 1/p
(a maxima vira minima e vice-versa) e rodamos o MESMO detector de figuras do
scanner_consolidacao.py, que ja esta validado. Nada de um segundo detector
para manter em sincronia: qualquer melhoria no detector de compra chega aqui
de graca.

No espelho, "rompeu a linha de cima" significa, na realidade, "perdeu o
suporte para baixo" — que e o gatilho da venda. Os nomes das figuras sao
invertidos na volta (um triangulo ascendente no espelho e um triangulo
DESCENDENTE no grafico real), e todos os numeros mostrados na tela sao
recalculados na serie REAL, para nao exibir preco espelhado.

Resultado medido (225 ativos, 2023-2026, _sh1 em C:\\TradeDesk):
  rompendo figura para baixo  -0,083R  (238 sinais/ano, 32% de acerto)
  controle: candle qualquer   -0,142R
  A figura bate o controle em +0,06R, a mesma ordem de grandeza do lado
  comprado. Mas o resultado absoluto e NEGATIVO: a amostra nao tem nenhum
  ano de baixa e o universo e a lista de acoes que o scanner acompanha hoje,
  ou seja, as que subiram. O teste nao sabe dizer o que o setup faz num ano
  de queda, que e quando esta aba serve.

USO:
  python scanner_consolidacao_venda.py
  python scanner_consolidacao_venda.py --market us
Gera painel_consolidacao_venda.json.
============================================================================
"""
import argparse, datetime, json
import numpy as np, pandas as pd

import scanner_consolidacao as scon

# nome da figura no espelho -> nome no grafico real
INVERTE = {"TRIANGULO_ASC": "TRIANGULO_DESC", "TRIANGULO_DESC": "TRIANGULO_ASC"}
# o que o candle de forca do espelho quer dizer na realidade
FORCA_PT = {"verde": "vermelho", "fecha no topo": "fecha na mínima",
            "acima da maxima de ontem": "abaixo da mínima de ontem",
            "volume forte": "volume forte"}


def espelha(d, K=1.0):
    """p' = K/p, com maxima e minima trocando de lugar.

    K existe so por precisao: o detector arredonda os precos que devolve em
    2 casas decimais. Com K=1 uma acao de 160 vira 0,00625 no espelho e o
    arredondamento destroi tudo. Usando K = mediana^2, a serie espelhada fica
    na mesma faixa de preco da real. Todos os limiares do detector sao
    percentuais, entao a escala nao muda nenhuma decisao dele."""
    e = pd.DataFrame(index=d.index)
    e["Open"] = K/d["Open"].astype(float)
    e["High"] = K/d["Low"].astype(float)
    e["Low"] = K/d["High"].astype(float)
    e["Close"] = K/d["Close"].astype(float)
    e["Volume"] = d["Volume"].astype(float) if "Volume" in d else 0.0
    return e.dropna()


def ema(s, n): return s.ewm(span=n, adjust=False).mean()


def avalia_venda(d, i=None):
    """Roda o detector no espelho e devolve o resultado ja na leitura real."""
    if i is None: i = len(d) - 1
    if i < 230: return None
    c = d["Close"].astype(float); px = float(c.iloc[i])
    K = float(np.median(c.values[max(0, i-250):i+1]))**2        # ver espelha()
    inv = espelha(d, K)
    r = scon.avalia(inv, i)
    if not r: return None

    inv_p = lambda v: (None if v in (None, 0) else round(K/float(v), 2))
    e20 = ema(c, 20).values; e50 = ema(c, 50).values
    e70 = ema(c, 70).values; e200 = ema(c, 200).values

    # as linhas trocam de lado: a de cima do espelho e o SUPORTE no grafico real
    linha_sup = [inv_p(v) for v in (r.get("linha_inf") or [])]   # resistencia
    linha_inf = [inv_p(v) for v in (r.get("linha_sup") or [])]   # suporte (o gatilho)
    gat = inv_p(r["gatilho"])
    topo = inv_p(r["base"]); base = inv_p(r["topo"])
    altura = (abs(topo - base)/px*100.0) if (topo and base and px) else None
    if r["status"] == "ROMPEU":
        dist = (gat/px - 1.0)*100.0 if gat else None        # quanto ja caiu abaixo do suporte
    else:
        dist = (px/gat - 1.0)*100.0 if gat else None        # quanto falta cair ate o gatilho
    rr = lambda v, k=2: None if (v is None or not np.isfinite(v)) else round(float(v), k)
    m3 = ((px/float(c.iloc[i-63]) - 1.0)*100) if i >= 63 else None

    return {
        "tipo": INVERTE.get(r["tipo"], r["tipo"]), "status": r["status"],
        "dur": r["dur"], "data": r["data"], "nota": r["nota"],
        "close": rr(px), "altura": rr(altura, 1), "ajuste": r["ajuste"],
        "gatilho": gat, "dist_gatilho": rr(dist, 1),
        "topo": topo, "base": base,
        # no vendido o stop fica ACIMA: na maxima da figura
        "stop_sugerido": rr(float(np.max(d["High"].astype(float).values[max(0, i - r["dur"]):i + 1]))),
        "queda_antes": r["mastro"],          # quanto o preco caiu antes da figura, em %
        "contracao": r["contracao"], "vol_contracao": r["vol_contracao"],
        "ema20": rr(e20[i]), "ema50": rr(e50[i]), "ema200": rr(e200[i]),
        "dist_ema20": rr((px/e20[i] - 1.0)*100, 1),
        "dist_ema200": rr((px/e200[i] - 1.0)*100, 1),
        "incl_ema200": rr((e200[i]/e200[i-10] - 1.0)*100, 2),
        "incl_ema70": rr((e70[i]/e70[i-5] - 1.0)*100, 2),
        "forca": bool(r["forca"]),
        "forca_det": [FORCA_PT.get(x, x) for x in (r.get("forca_det") or [])],
        "vol_rel": r["vol_rel"], "vol_acima": r["vol_acima"],
        "mom3": None if m3 is None else round(m3),
        "x_ini": r["x_ini"], "linha_sup": linha_sup, "linha_inf": linha_inf,
        "o": [inv_p(v) for v in r["o"]], "h": [inv_p(v) for v in r["l"]],
        "l": [inv_p(v) for v in r["h"]], "c": [inv_p(v) for v in r["c"]],
        "e20s": [inv_p(v) for v in r["e20s"]], "e50s": [inv_p(v) for v in r["e50s"]],
    }


def chave(x):
    return ({"ROMPEU": 0, "EM_FORMACAO": 1}[x["status"]], 0 if x["forca"] else 1, -x["nota"])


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

    sc.TF_CONFIG["1d"] = ("1d", "2y", None)

    uni = rb.get_universe(quick=a.quick)
    if a.market == "b3": uni = [t for t in uni if t.endswith(".SA")]
    elif a.market == "us": uni = [t for t in uni if not t.endswith(".SA")]
    print(f"Scanner FIGURAS BAIXISTAS (venda) | {len(uni)} ativos\n")

    US_MIN = float(getattr(rb, "US_MIN_VOL_FIN_MI", 5.0))
    B3_MIN = float(getattr(rb, "B3_MIN_VOL_FIN_MI", 5.0))
    import filtro_tendencia as ft
    uni = ft.libera(uni, "venda", "consolidacao_venda")   # mensal + semanal primeiro
    dados = sc.fetch_batch(uni, timeframe="1d", chunk=a.chunk)
    hoje = pd.Timestamp(datetime.date.today())
    hits = []; funil = {"total": 0, "liquidos": 0, "figuras": 0}
    for tk, d in dados.items():
        if d is None: continue
        d = d.dropna(subset=["Close"])
        if len(d) < 230: continue
        if (d[["Open", "High", "Low", "Close"]] <= 0).any().any(): continue
        funil["total"] += 1
        try:
            if not sc._liquidez_ok(tk, d, US_MIN, B3_MIN): continue
            funil["liquidos"] += 1
            r = avalia_venda(d)
            if not r: continue
            market = "B3" if tk.endswith(".SA") else "EUA"
            r.update(ticker=tk, market=market, tv=sc.tv_url(tk),
                     forming=bool(d.index[-1].normalize() == hoje and not _mercado_fechado(market)))
            funil["figuras"] += 1
            hits.append(r)
        except Exception as e:
            print(f"  [erro] {tk}: {e}")

    hits.sort(key=chave)
    print(f"\n  [funil] {funil}\n")
    for x in hits:
        st = "PERDEU O SUPORTE" if x["status"] == "ROMPEU" else "em formacao"
        print(f"  {x['ticker'].replace('.SA',''):<10}{x['tipo']:<16}{st:<18}{x['dur']:>3}d  "
              f"altura {x['altura']:>5}%  gatilho {x['gatilho']:>9} ({x['dist_gatilho']:+.1f}%)  "
              f"nota {x['nota']:>3}{'  FORCA' if x['forca'] else ''}")

    payload = {"gerado": datetime.date.today().isoformat(),
               "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "lado": "venda", "funil": funil, "n": len(hits), "ativos": hits}
    open("painel_consolidacao_venda.json", "w", encoding="utf-8").write(json.dumps(sc.sem_nan(payload), ensure_ascii=False))
    print("  JSON: painel_consolidacao_venda.json")


if __name__ == "__main__":
    main()
