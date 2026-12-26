#!/usr/bin/env python3
"""Baixa ~2 anos de candles de 1 hora da cesta de backtest (os ativos de prices_todos/) para prices_1h/.
Rode no Windows, dentro de C:\\TradeDesk:   python baixar_1h.py
Precisa de: pip install yfinance pandas. Pode rodar de novo: o que ja baixou e pulado."""
import glob, os, time
import pandas as pd, yfinance as yf

os.makedirs("prices_1h", exist_ok=True)
tks = sorted(os.path.basename(f)[:-4].upper() for f in glob.glob("prices_todos/*.csv"))
falta = [t for t in tks if not os.path.exists(f"prices_1h/{t.lower()}.csv")]; ok = 0
print(f"{len(tks)} ativos na cesta, {len(falta)} para baixar")
for k in range(0, len(falta), 20):
    part = falta[k:k+20]
    df = None
    for tenta in range(3):
        try: df = yf.download(part, period="729d", interval="1h", auto_adjust=True, group_by="ticker", threads=True, progress=False)
        except Exception as ex: print("  erro:", ex)
        if df is not None and not df.empty: break
        time.sleep(5)
    if df is None or df.empty: continue
    for t in part:
        try: d = (df[t] if isinstance(df.columns, pd.MultiIndex) else df).dropna(subset=["Close"])
        except KeyError: continue
        if len(d) < 200: continue
        d.index = d.index.tz_localize("UTC") if d.index.tz is None else d.index.tz_convert("UTC")
        d.index.name = "utc"; d[["Open", "High", "Low", "Close", "Volume"]].round(4).to_csv(f"prices_1h/{t.lower()}.csv"); ok += 1
    print(f"  {min(k+20, len(falta))}/{len(falta)} vistos, {ok} salvos"); time.sleep(1)
print(f"Pronto: {len(glob.glob('prices_1h/*.csv'))} arquivos em prices_1h")
