"""Candles e medias de 9, 21 e 50 do MENSAL, do SEMANAL e do DIARIO para o relatorio da operacao (docs/Relatorio.html)."""
import numpy as np, pandas as pd

AG = {"Open": "first", "High": "max", "Low": "min", "Close": "last"}


def _serie(x, n, fmt):
    rr = lambda v: None if not np.isfinite(v) else round(float(v), 2)
    e = {k: x["Close"].ewm(span=k, adjust=False).mean() for k in (9, 21, 50)}
    return {"d": [t.strftime(fmt) for t in x.index[-n:]], **{k: [rr(v) for v in x[c].values[-n:]] for k, c in (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close"))},
            **{f"e{k}": [rr(v) for v in s.values[-n:]] for k, s in e.items()}}


def series(d):
    """d = candles diarios com o historico inteiro (10 anos). O ultimo mes e a ultima semana podem estar abertos."""
    d = d.dropna(subset=["Close"])
    return {"m": _serie(d.resample("ME").agg(AG).dropna(), 72, "%Y-%m-01"), "w": _serie(d.resample("W-FRI").agg(AG).dropna(), 75, "%Y-%m-%d"), "d": _serie(d, 75, "%Y-%m-%d")}
