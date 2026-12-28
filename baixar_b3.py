#!/usr/bin/env python3
"""Baixa TODO o historico diario das acoes da B3 para prices_b3/ (backtest da venda).
Alem do universo do scanner, tenta papeis que cairam muito ou sairam da bolsa: sem eles o teste so veria quem sobreviveu.
O Yahoo nao tem todos; os que faltarem sao ignorados. Roda em .github/workflows/baixar_b3.yml, que guarda no ramo dados-b3."""
import os, time
import pandas as pd, yfinance as yf
import run_backtest_v2 as rb

EXTRA = """OIBR3 OIBR4 AMER3 LAME4 LAME3 BTOW3 BHIA3 VIIA3 VVAR3 LIGT3 GFSA3 RSID3 PDGR3 TCSA3 HBOR3 VIVR3 JFEN3 CIEL3 MMXM3 OGXP3 OGSA3 ENAT3 DMMO3
LUPA3 INEP4 INEP3 TELB4 TELB3 SLED4 SLED3 FHER3 PMAM3 ETER3 TCNO4 AZEV4 AZEV3 SHOW3 IFCM3 ESPA3 PETZ3 AMAR3 LLIS3 CCRO3 ELET3 ELET6 EMBR3 BRFS3 MRFG3 NTCO3
SOMA3 ARZZ3 GUAR3 TRPL4 ALSO3 BRML3 BRPR3 SULA11 LCAM3 GNDI3 HGTX3 CESP6 TIET11 GEPA4 LIQO3 CTAX3 SMLS3 MPLU3 QGEP3 RLOG3 CCPR3 BRIN3 LINX3 VIVT4 TIMP3 KROT3
ESTC3 FIBR3 SUZB5 KLBN3 BVMF3 CTIP3 PDGR3 RDNI3 EVEN3 MRVE3 ROMI3 SHUL4 TASA4 TASA3 FRTA3 BOBR4 BEES3 SEQL3 MBLY3 ESPA3 WEST3 ALLD3 DOTZ3 CLSA3 INFR3 NGRD3
TRAD3 MLAS3 KRSA3 AERI3 AMBP3 ZAMP3 BKBR3 MEAL3 IMCH3 TECN3 VSTE3 CSED3 ANIM3 CEDO4 POSI3 PTBL3 PFRM3 BPHA3 TPIS3 LOGN3 SQIA3 HAGA4 MNPR3 BAHI3 MWET4 RCSL4 RCSL3
JOPA4 TXRX4 GPCP3 DTCY3 RPAD5 SGPS3 MTIG4 UCAS3 CGRA4 ALPK3 PRNR3 HBTS5 WHRL4 UNIP5 BRKM3 GRND3 COCE5 CLSC4 CEBR6 EMAE4 LPSB3 AVLL3 CALI3 VCRA3""".split()

os.makedirs("prices_b3", exist_ok=True)
tks = [t for t in rb.get_universe(quick=False) if t.endswith(".SA")]
tks = list(dict.fromkeys(["^BVSP"] + tks + [t + ".SA" for t in EXTRA])); ok = 0
print(f"{len(tks)} codigos para tentar")
for k in range(0, len(tks), 25):
    part = tks[k:k+25]; df = None
    for tenta in range(3):
        try: df = yf.download(part, period="max", interval="1d", auto_adjust=True, group_by="ticker", threads=True, progress=False)
        except Exception as ex: print("  erro:", ex)
        if df is not None and not df.empty: break
        time.sleep(5)
    if df is None or df.empty: continue
    for t in part:
        try: d = (df[t] if isinstance(df.columns, pd.MultiIndex) else df).dropna(subset=["Close"])
        except KeyError: continue
        if len(d) < 400: continue
        if getattr(d.index, "tz", None) is not None: d.index = d.index.tz_localize(None)
        d = d[["Open", "High", "Low", "Close", "Volume"]].copy(); d.columns = [c.lower() for c in d.columns]; d.index.name = "date"
        d.to_csv(f"prices_b3/{t.lower().replace('^', '')}.csv", float_format="%.6g"); ok += 1
    print(f"  {min(k+25, len(tks))}/{len(tks)} vistos, {ok} salvos"); time.sleep(1)
print(f"Pronto: {len(os.listdir('prices_b3'))} arquivos em prices_b3")
