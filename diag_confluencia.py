#!/usr/bin/env python3
"""
Diagnostica UM ativo na CONFLUENCIA: mostra, criterio por criterio e com os
numeros, por que ele entrou ou nao entrou, e com quantas estrelas. Usa a MESMA
logica do scanner_confluencia.

USO:
  python diag_confluencia.py VTRS
  python diag_confluencia.py PETR4.SA
  python diag_confluencia.py EW --sem-4h     (pula o download do 4h)
"""
import sys, os, json
import numpy as np, pandas as pd
import scanner as sc
import scanner_confluencia as scf

DIR = os.path.dirname(os.path.abspath(__file__))


def ok(b): return "PASSOU " if b else "FALHOU "


def painel(nome, tk):
    for p in (os.path.join(DIR, nome), os.path.join(DIR, "docs", nome)):
        try:
            with open(p, encoding="utf-8") as f:
                for a in (json.load(f) or {}).get("ativos", []) or []:
                    if scf.norm(a.get("ticker")) == tk: return a, os.path.basename(os.path.dirname(p)) or "raiz"
        except Exception:
            continue
    return None, None


def main():
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    tk_in = (args[0] if args else "VTRS").upper()
    tk = scf.norm(tk_in)
    print("=" * 70)
    print(f"  DIAGNOSTICO DA CONFLUENCIA: {tk_in}")
    print("=" * 70)

    # ---- de onde ele vem ----
    dd, _ = painel("painel_us.json", tk)
    if dd is None: dd, _ = painel("painel_b3.json", tk)
    fg, _ = painel("painel_consolidacao.json", tk)
    qq, _ = painel("painel_qulla.json", tk)
    print("\n  CANDIDATO?  (entra na Confluencia quem tem DIDI ou figura)")
    print(f"    {'SIM' if dd else 'nao'}  painel do DIDI" + (f"  (nota {dd.get('quality')}, DIDI ha {dd.get('didi_ago')}d, ADX ha {dd.get('adx_ago')}d)" if dd else ""))
    print(f"    {'SIM' if fg else 'nao'}  painel de consolidacao" + (f"  ({fg.get('tipo')}, {fg.get('dur')} pregoes, {fg.get('status')})" if fg else ""))
    print(f"    {'SIM' if qq else 'nao'}  Qullamaggie (so etiqueta)")
    if not dd and not fg:
        print("\n  VEREDITO: nem o DIDI nem o radar de figuras pegaram este ativo hoje.")
        print("            Rode diagnostico.py e diag_consolidacao.py para ver por que."); return

    # ---- contexto diario (1, 2 e 3) ----
    import yfinance as yf
    tkc = (dd or fg).get("ticker") or tk_in
    d = yf.Ticker(tkc).history(period="3y", interval="1d", auto_adjust=True)
    if d is None or d.empty:
        print(f"\n  SEM DADOS do Yahoo para {tkc} — era isso que derrubava o ativo."); return
    d.columns = [c.capitalize() for c in d.columns]
    if d.index.tz is not None: d.index = d.index.tz_localize(None)
    d = d.dropna(subset=["Close"])
    print(f"\n  CONTEXTO DIARIO  ({len(d)} candles, ultimo {d.index[-1]:%Y-%m-%d})")
    if len(d) < 210:
        print(f"    FALHOU  historico curto: {len(d)} candles (precisa de 210)"); return
    r = scf.contexto_diario(d)
    print(f"    [1] {ok(r['c1'])} fechamento {r['close']} contra EMA200 {r['ema200']}  ({r['dist_ema200']:+.1f}%)")
    if r["c2"]:
        print(f"    [2] {ok(True)} a minima encostou na EMA{r['retr_ma']} ha {r['retr_dias']} pregao(oes)")
    else:
        c = d["Close"]; l = d["Low"]
        e20 = c.ewm(span=20, adjust=False).mean(); e50 = c.ewm(span=50, adjust=False).mean()
        i = len(d) - 1
        m20 = min((float(l.iloc[i-k]/e20.iloc[i-k]-1)*100) for k in range(scf.RETR_JAN))
        m50 = min((float(l.iloc[i-k]/e50.iloc[i-k]-1)*100) for k in range(scf.RETR_JAN))
        print(f"    [2] {ok(False)} nenhuma minima dos ultimos {scf.RETR_JAN} pregoes encostou na EMA20 nem na EMA50")
        print(f"            a mais funda ficou {m20:+.1f}% da EMA20 e {m50:+.1f}% da EMA50 (precisa chegar a +0.5%)")
        print(f"            EMA20 hoje {r['ema20']} · EMA50 hoje {r['ema50']} · fechamento {r['close']}")
    print(f"    [3] {ok(r['c3'])} MME70 {r['incl_ema70']:+.2f}% em 5 pregoes (minimo +{scf.INCL_LIM}%)")
    if not (r["c1"] and r["c2"] and r["c3"]):
        print("\n  VEREDITO: fora da Confluencia — 1, 2 e 3 sao obrigatorios."); return

    # ---- 4h ----
    c6 = False
    if "--sem-4h" in sys.argv:
        print("\n  4h: pulado (--sem-4h)")
    else:
        sc.TF_CONFIG["4h"] = ("1h", "180d", "4h")
        d4 = sc.fetch_intraday_ok(tkc, timeframe="4h")
        h = scf.checa_4h(d4)
        print(f"\n  CRITERIO 6 — 4h  ({0 if d4 is None else len(d4)} candles)")
        if not h:
            print("    FALHOU  sem dado de 4h suficiente (o criterio nem chegou a ser avaliado)")
        else:
            c6 = h["ok"]
            print(f"    {ok(h['didi'])} setup do DIDI no 4h (cruzou em ate 5 candles e segue acima)")
            print(f"    {ok(h['adx_comp'])} ADX comprado (DI+ acima do DI- e ADX >= DI-)   nivel {h['nivel_adx']}")
            print(f"    {ok(h['adx_sobe'])} ADX subindo contra 3 candles atras")
            print(f"    {ok(h['bb'])} Bollinger abriu em algum dos ultimos 3 candles")
            print(f"    => criterio 6: {ok(c6)} (ultimo candle {h['data']})")

    rompe = bool(fg and fg.get("status") == "ROMPEU")
    forma = bool(fg and fg.get("status") == "EM_FORMACAO")
    n, combo = scf.estrelas(rompe, forma, dd is not None, c6)
    print("\n  " + "="*66)
    print(f"  VEREDITO: {'★'*n if n else 'fora da lista'}  {('(criterios '+combo+')') if n else ''}")
    print("  " + "="*66)


if __name__ == "__main__":
    main()
