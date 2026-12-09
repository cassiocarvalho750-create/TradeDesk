#!/usr/bin/env python3
"""
Forward test dos sinais REAIS registrados pelos scanners. Le os historicos
gravados dia a dia (sinais gerados AO VIVO, sem olhar o futuro), baixa o preco
de cada ativo A PARTIR da data do sinal e simula o trade:
  entrada no fechamento do dia do sinal (preco gravado), stop gravado,
  metade em 2R (stop do resto vai para o zero a zero), resto ate 3R,
  no maximo 60 pregoes; o que sobrar sai no fechamento.

Quebra o resultado por categoria para mostrar quais situacoes valem mais.

USO:
  python backtest_sinais_reais.py didi
  python backtest_sinais_reais.py insidebar
  python backtest_sinais_reais.py confluencia
  python backtest_sinais_reais.py pullback
  python backtest_sinais_reais.py estrelas      (a Confluencia por estrelas)
  python backtest_sinais_reais.py 91            (9.1 estrito dentro de 1+2+3)
  python backtest_sinais_reais.py retorno       (Retorno a media de um ativo forte)

Os dois ultimos usam a execucao propria deles: ordem start acima da maxima do
candle de sinal, valida so no pregao seguinte, e saida INTEIRA no primeiro
fechamento abaixo da EMA20. Os outros usam a execucao da casa (metade em 2R).
Opcoes:
  --max-hold N    pregoes maximos no trade (padrao 60)
  --desde AAAA-MM-DD   so sinais a partir desta data
  --sem-abertos   ignora sinais recentes demais para terem concluido

Precisa de internet (baixa pelo Yahoo via yfinance).
"""
import sys, os, csv, time
from collections import defaultdict

# historico e categorias de cada sistema
# (arquivo, categorias, execucao)  execucao: "casa" = metade em 2R e resto ate 3R
#                                   "trilha" = ordem start + saida inteira na EMA20
FONTES = {
    "didi":        ("historico_sinais_didi.csv",      ["tipo", "mme70", "tipo+mme70"], "casa"),
    "insidebar":   ("historico_sinais_insidebar.csv", ["grupo"], "casa"),
    "confluencia": ("historico_confluencia.csv",      ["prioridade", "faixa_mom", "didi_tipo"], "casa"),
    "pullback":    ("historico_pullback.csv",         ["setup"], "casa"),
    "estrelas":    ("historico_estrelas.csv",         ["estrelas", "combo", "c6_4h",
                                                       "fig_tipo", "estrelas+c6_4h"], "casa"),
    "91":          ("historico_91.csv",               ["retr_ma", "market"], "trilha"),
    "retorno":     ("historico_pullback_v2.csv",      ["grupo", "cons_n", "retr_ma"], "trilha"),
}


def _prep(d):
    if d is None or len(d) == 0:
        return None
    d = d.copy()
    d.columns = [str(c).capitalize() for c in d.columns]
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_localize(None)
    d = d.dropna(subset=[c for c in ("Open", "High", "Low", "Close") if c in d.columns], how="all")
    return d if len(d) else None


def baixa_lote(tickers, desde, chunk=100, pausa=0.6):
    """Baixa varios tickers de uma vez (rapido). Devolve (dict, lista_de_falhas)."""
    import pandas as pd, yfinance as yf
    out = {}; falhas = []
    n = len(tickers)
    for i in range(0, n, chunk):
        parte = tickers[i:i+chunk]
        print(f"  baixando {i+1}-{min(i+chunk, n)}/{n}...", flush=True)
        df = None; err = None
        for tentativa in range(3):
            try:
                df = yf.download(parte, start=desde, interval="1d", auto_adjust=True,
                                 group_by="ticker", threads=True, progress=False)
                if df is not None and not df.empty:
                    break
            except Exception as e:
                err = e; df = None
            time.sleep(pausa * (tentativa + 1))
        if df is None or df.empty:
            motivo = f"download falhou ({err})" if err else "sem dados no Yahoo"
            falhas += [(t, motivo) for t in parte]
            continue
        if not isinstance(df.columns, pd.MultiIndex):
            d = _prep(df)
            if d is None: falhas.append((parte[0], "sem dados no Yahoo"))
            else: out[parte[0]] = d
        else:
            nivel0 = set(df.columns.get_level_values(0))
            for t in parte:
                if t not in nivel0:
                    falhas.append((t, "sem dados no Yahoo")); continue
                d = _prep(df[t])
                if d is None: falhas.append((t, "sem dados no Yahoo"))
                else: out[t] = d
        time.sleep(pausa)
    return out, falhas


def simula_trade(d, data_sinal, entry, stop, max_hold=60):
    """Do dia SEGUINTE ao sinal: metade em 2R (resto no zero a zero), resto ate 3R.
    Devolve (R, status) ou (None, motivo)."""
    import pandas as pd
    risk = entry - stop
    if risk <= 0:
        return None, "stop acima da entrada"
    idx = d.index.searchsorted(pd.Timestamp(data_sinal))
    if idx >= len(d):
        return None, "sem pregao apos o sinal"
    if len(d) - (idx + 1) < 1:
        return None, "sem pregao apos o sinal"
    a1 = entry + 2*risk; a2 = entry + 3*risk
    p1 = None; p2 = None; st = stop; fechou = False
    for j in range(idx+1, min(idx+1+max_hold, len(d))):
        lo = float(d["Low"].iloc[j]); hi = float(d["High"].iloc[j])
        if p1 is None:
            if lo <= st: p1 = -1.0; p2 = -1.0; fechou = True; break
            if hi >= a1: p1 = 2.0; st = entry
        if p1 is not None and p2 is None:
            if lo <= st: p2 = 0.0 if st == entry else -1.0; fechou = True; break
            if hi >= a2: p2 = 3.0; fechou = True; break
    ult = min(idx + max_hold, len(d) - 1)
    if p1 is None:
        c = float(d["Close"].iloc[ult]); f = (c - entry)/risk; p1 = f; p2 = f
    elif p2 is None:
        c = float(d["Close"].iloc[ult]); p2 = (c - entry)/risk
    return 0.5*p1 + 0.5*p2, ("fechado" if fechou else "aberto")


def simula_ordem_trilha(d, data_sinal, entry, stop, max_hold=60):
    """Execucao do 9.1 e do Retorno a media: ordem start acima da maxima do
    candle de sinal, valida SO no pregao seguinte; depois a posicao inteira sai
    no stop ou na abertura seguinte ao 1o fechamento abaixo da EMA20."""
    import pandas as pd
    if entry - stop <= 0: return None, "stop acima da entrada"
    idx = d.index.searchsorted(pd.Timestamp(data_sinal))
    if idx + 1 >= len(d): return None, "sem pregao apos o sinal"
    j0 = idx + 1
    o = d["Open"].values.astype(float); h = d["High"].values.astype(float)
    l = d["Low"].values.astype(float); c = d["Close"].values.astype(float)
    if h[j0] < entry: return None, "ordem nao disparou"
    px = max(entry, float(o[j0]))          # abriu acima do gatilho -> entra na abertura
    risk = px - stop
    if risk <= 0: return None, "abertura acima do alvo de risco"
    e20 = pd.Series(c).ewm(span=20, adjust=False).mean().values
    for j in range(j0, min(j0 + max_hold, len(c))):
        if l[j] <= stop:
            return (min(stop, float(o[j])) - px)/risk, "fechado"
        if j > j0 and c[j] < e20[j]:
            sai = float(o[j+1]) if j+1 < len(c) else float(c[j])
            return (sai - px)/risk, "fechado"
    u = min(j0 + max_hold, len(c)) - 1
    return (float(c[u]) - px)/risk, "aberto"


def st_(rs):
    if not rs: return (0, 0.0, 0.0, 0.0)
    n = len(rs)
    return (n, 100*sum(1 for x in rs if x > 0)/n, sum(rs)/n, sum(rs))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = [a for a in sys.argv[1:] if a.startswith("--")]
    sist = (args[0] if args else "didi").lower()
    def opt(nome, padrao=None):
        for i, a in enumerate(sys.argv):
            if a == nome and i+1 < len(sys.argv): return sys.argv[i+1]
        return padrao
    max_hold = int(opt("--max-hold", 60))
    desde_min = opt("--desde")
    so_fechados = "--sem-abertos" in opts

    if sist not in FONTES:
        print(f"Sistema '{sist}' desconhecido. Use: {', '.join(FONTES)}"); return
    arq, cats, execucao = FONTES[sist]
    if not os.path.exists(arq):
        print(f"Arquivo {arq} nao encontrado (pasta atual: {os.getcwd()})."); return
    try:
        import yfinance  # noqa: F401
    except Exception as e:
        print(f"yfinance nao esta instalado neste Python ({e}).")
        print(f"Instale com:  \"{sys.executable}\" -m pip install yfinance"); return

    linhas = []
    for r in csv.DictReader(open(arq, encoding="utf-8")):
        r["data"] = r.get("data") or r.get("data_sinal") or ""
        if r["data"]: linhas.append(r)
    if desde_min: linhas = [r for r in linhas if r["data"] >= desde_min]
    if not linhas:
        print("Nenhum sinal no periodo."); return
    print(f"Forward test — {sist.upper()} | execucao: "
          + ("ordem start + saida na EMA20" if execucao == "trilha" else "metade em 2R, resto ate 3R"))
    print(f"{len(linhas)} sinais registrados "
          f"({min(r['data'] for r in linhas)} a {max(r['data'] for r in linhas)})\n")

    yahoo = lambda r: (r["ticker"] + ".SA") if r.get("market") == "B3" else r["ticker"]
    tickers = sorted({yahoo(r) for r in linhas})
    desde = min(r["data"] for r in linhas)
    # baixa com folga para a EMA20 ja estar aquecida no primeiro sinal
    import datetime as _dt
    desde = (_dt.date.fromisoformat(desde) - _dt.timedelta(days=120)).isoformat()
    print(f"Baixando precos de {len(tickers)} ativos a partir de {desde} (pode levar alguns minutos)")
    dados, falhas = baixa_lote(tickers, desde)
    print(f"  precos obtidos: {len(dados)}/{len(tickers)}"
          + (f" | {len(falhas)} sem dados" if falhas else ""))
    if falhas:
        amostra = ", ".join(t for t, _ in falhas[:8])
        print(f"  sem preco: {amostra}{' ...' if len(falhas) > 8 else ''}  ({falhas[0][1]})")
    if not dados:
        print("\nNenhum preco baixado — sem internet, Yahoo fora do ar ou yfinance desatualizado.")
        print(f"Tente:  \"{sys.executable}\" -m pip install -U yfinance"); return

    todos = []; abertos = 0
    porcat = defaultdict(list); descartes = defaultdict(int)
    for r in linhas:
        d = dados.get(yahoo(r))
        if d is None: descartes["sem preco do ativo"] += 1; continue
        try:
            entry = float(r["entrada"]); stop = float(r["stop"])
        except Exception:
            descartes["entrada/stop invalidos"] += 1; continue
        sim = simula_ordem_trilha if execucao == "trilha" else simula_trade
        R, status = sim(d, r["data"], entry, stop, max_hold=max_hold)
        if R is None: descartes[status] += 1; continue
        if status == "aberto":
            abertos += 1
            if so_fechados: descartes["ainda aberto"] += 1; continue
        todos.append(R)
        for cat in cats:
            val = "+".join(str(r.get(p, "?")) for p in cat.split("+"))
            porcat[(cat, val)].append(R)

    N, wr, exp, acc = st_(todos)
    print(f"\nGERAL: {N} trades | acerto {wr:.0f}% | expectancia {exp:+.3f}R | acumulado {acc:+.0f}R")
    if abertos and not so_fechados:
        print(f"  ({abertos} ainda nao bateram alvo nem stop; contam pelo fechamento do ultimo dia)")
    if descartes:
        print("  descartados: " + " | ".join(f"{k}: {v}" for k, v in sorted(descartes.items())))
    if not todos:
        return
    print("\nPor categoria (efetividade de cada situacao):")
    cat_atual = None
    for (cat, val), rs in sorted(porcat.items()):
        if cat != cat_atual: print(f"\n  [{cat}]"); cat_atual = cat
        n, w, e, a = st_(rs)
        print(f"    {val:<22} {n:>4} trades | acerto {w:4.0f}% | exp {e:+.3f}R | acum {a:+.0f}R")
    print("\nAviso: amostra curta e periodo unico. Serve para comparar categorias"
          "\nentre si, nao para cravar a expectancia do sistema.")


if __name__ == "__main__":
    main()
