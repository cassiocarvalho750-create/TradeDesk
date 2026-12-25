#!/usr/bin/env python3
"""FICHA DO ATIVO: um .txt por ativo liberado, com mensal, semanal e diario em numeros.
E o que o botao "Analisar com Claude" manda o Claude ler. Gravada em ativos/ (fora do Git);
o workflow copia para docs/ativos/, que vai para o site."""
import os
import numpy as np, pandas as pd
import tendencia_qualificada as tq

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ativos")
N_MES, N_SEM, N_DIA = 48, 60, 70
AG = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}


def nome(tk): return tk.replace(".SA", "").replace("=", "_").replace("/", "_")


def _n(v): return "-" if v is None or not np.isfinite(v) else (f"{v:.2f}" if abs(v) >= 1 else f"{v:.4f}")


def _vol(v): return f"{v/1e6:.2f}M" if np.isfinite(v) and v > 0 else "-"


def _tabela(x, n, medias, fmt):
    e = {k: x["Close"].ewm(span=k, adjust=False).mean() for k in medias}
    out = ["data;abertura;maxima;minima;fechamento;volume;" + ";".join(f"mme{k}" for k in medias)]
    for i in range(max(0, len(x)-n), len(x)):
        r = x.iloc[i]
        out.append(";".join([x.index[i].strftime(fmt), *(_n(float(r[k])) for k in ("Open", "High", "Low", "Close")),
                             _vol(float(r["Volume"])), *(_n(float(e[k].iloc[i])) if i+1 >= min(k, 50) else "-" for k in medias)]))
    return out


def _pivos(x, k, fmt):
    """Os ultimos 4 topos e 4 fundos confirmados (k barras de cada lado)."""
    h, l = x["High"].values.astype(float), x["Low"].values.astype(float); T, F = [], []
    for j in range(k, len(x)-k):
        if h[j] >= h[j-k:j+k+1].max(): T.append(f"{x.index[j].strftime(fmt)} {_n(h[j])}")
        if l[j] <= l[j-k:j+k+1].min(): F.append(f"{x.index[j].strftime(fmt)} {_n(l[j])}")
    return f"topos: {' | '.join(T[-4:]) or '-'}\nfundos: {' | '.join(F[-4:]) or '-'}"


def texto(tk, d, e, mercado):
    d = d[[c for c in AG if c in d.columns]].astype(float).copy()
    if "Volume" not in d: d["Volume"] = np.nan
    s = d.resample("W-FRI").agg(AG).dropna(subset=["Close"]); m = d.resample("ME").agg(AG).dropna(subset=["Close"])
    c = d["Close"]; p = float(c.iloc[-1]); h = d["High"].values; t = tq.topo10(d); f = tq.forca(d)
    pc = c.shift(); tr = np.maximum(d["High"]-d["Low"], np.maximum((d["High"]-pc).abs(), (d["Low"]-pc).abs()))
    var = lambda k: "-" if len(c) <= k else f"{(p/float(c.iloc[-1-k])-1)*100:+.1f}%"
    lib = [l for l in ("compra", "venda") if e[l]["liberado"]]
    x = e[lib[0]] if lib else e["compra"]
    L = [f"FICHA DO ATIVO {nome(tk)} | mercado: {mercado} | ultimo candle: {d.index[-1]:%Y-%m-%d}",
         "Precos ajustados por desdobramentos e dividendos. O ultimo candle de cada tabela pode estar em formacao.", "",
         "== RESUMO",
         f"preco: {_n(p)} | variacao: 1 mes {var(21)}, 3 meses {var(63)}, 6 meses {var(126)}, 12 meses {var(252)}",
         f"topo mais alto do historico (ate 10 anos): {_n(float(np.nanmax(h)))} em {t['data']}, ha {t['pregoes']} pregoes; preco {t['dist']}% em relacao a ele",
         f"ATR de 14 dias: {_n(float(tr.tail(14).mean()))} ({float(tr.tail(14).mean())/p*100:.1f}% do preco) | volume medio de 20 dias: {_vol(float(d['Volume'].tail(20).mean()))}",
         f"filtro de tendencia liberou para: {' e '.join(lib) or 'nenhum lado'} | semanal com medias em ordem: {x['p2_medias']} | respeito as medias no semanal: {x['respeito_pct']}% de {x['respeito_toques']} toques | estrutura do mensal: {x.get('mensal_tf')}"]
    if f: L.append(f"forca da tendencia longa (0 a 100): {f['nota']}")
    L += ["", "== MENSAL", _pivos(m, 3, "%Y-%m"), *_tabela(m, N_MES, (9, 21, 50), "%Y-%m"),
          "", "== SEMANAL (data = sexta-feira da semana)", _pivos(s, 5, "%Y-%m-%d"), *_tabela(s, N_SEM, (9, 21, 50), "%Y-%m-%d"),
          "", "== DIARIO", _pivos(d.tail(250), 3, "%Y-%m-%d"), *_tabela(d, N_DIA, (9, 21, 50, 200), "%Y-%m-%d")]
    return "\n".join(L) + "\n"


def grava(tk, d, e, mercado):
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, nome(tk) + ".txt"), "w", encoding="utf-8", newline="\n") as f: f.write(texto(tk, d, e, mercado))
