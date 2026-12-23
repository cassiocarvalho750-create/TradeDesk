#!/usr/bin/env python3
"""
============================================================================
SCANNER DE ENTRADA — DIDI + ADX + BB (grafico diario)
============================================================================
Varre B3 + EUA e lista os ativos que disparam os 3 criterios de entrada
no ULTIMO candle disponivel.

- Se rodado apos o fechamento: o ultimo candle e o pregao fechado (CONFIRMADO).
- Se rodado durante o pregao: o ultimo candle ainda esta em formacao; o sinal
  e marcado como PROVISORIO (pode mudar ate o fechamento).

Criterios (iguais ao bt_engine):
  A) DIDI: MA3 cruzou a MA8 de baixo p/ cima (no candle ou no anterior)
  B) ADX(8,8): 1a inclinacao + DI+ > DI- + ADX >= 105% do DI-
  C) Bollinger(8,2): primeira expansao das bandas

USO:
  python scanner.py              # universo completo (B3 + EUA)
  python scanner.py --quick      # ~40 ativos (teste rapido)
  python scanner.py --market b3  # so B3
  python scanner.py --market us  # so EUA
  python scanner.py --days 3     # sinais nos ultimos 3 candles

Gera: scanner_resultado.html  e imprime no terminal.
============================================================================
"""
import argparse, datetime, time, csv, json, os
import numpy as np, pandas as pd
import bt_engine as bt
import humor_sp500 as hs  # [humor_sp500] painel injetado
import run_backtest_v2 as rb

# --- timeframes ---
# yfinance nao tem '2h' nativo: baixamos '1h' e reamostramos para 2h.
# Mapa: timeframe -> (interval_yf, period_yf, regra_resample_ou_None)
TF_CONFIG = {
    "1d":  ("1d",  "3y",   None),   # 3 anos: EMA200 exata e ~150 barras semanais p/ o engolfo semanal
    "1wk": ("1wk", "5y",   None),   # semanal nativo, 5 anos de historico
    "1h":  ("1h",  "730d", None),
    "2h":  ("1h",  "730d", "2h"),   # baixa 1h e reamostra p/ 2h
    "4h":  ("1h",  "730d", "4h"),   # baixa 1h e reamostra p/ 4h
    "15m": ("15m", "60d",  None),
    "5m":  ("5m",  "60d",  None),
}

# quantos candles recentes olhar por timeframe (o gatilho e mais raro no intraday,
# entao ampliamos a janela para nao perder sinais do pregao corrente).
TF_DAYS_BACK = {"1d": 1, "1wk": 1, "4h": 2, "2h": 2, "1h": 3, "15m": 4, "5m": 6}

# janelas de tolerancia (DIDI, ADX) em candles, por timeframe.
# Semanal usa 3/2, 4h usa 4/2; os demais herdam o padrao do diario (5/3).
TF_WINDOWS = {"1wk": (3, 2), "4h": (4, 2)}
# Janela AMPLIADA do cruzamento do DIDI (so no diario de acoes, lado compra): sinais cujo
# cruzamento ocorreu ha 6-10 pregoes saem MARCADOS (cruz_antigo), separados dos normais.
# Backtest (out/2026): no DIDI sozinho rendem igual aos frescos; na Confluencia P1, menos.
DIDI_WIN_EXT = 10

# ---- FIGURA GRAFICA rompida no candle do sinal (etiqueta INFORMATIVA no card do DIDI) ----
# Aproximacao algoritmica validada no backtest_didi_figuras.py (out/2026). Olha ate 60 pregoes para tras,
# usando so pivos de alta 3x3 ja confirmados:
#   LTB   : linha ligando um topo a um topo posterior MAIS BAIXO (bandeira, flamula, canal/cunha de baixa,
#           triangulo descendente), sem nenhuma maxima entre eles e o dia do sinal acima da linha (+0,5%).
#   HORIZ : 2+ topos dentro de 1,5% um do outro (retangulo, triangulo ascendente, topo duplo/W).
# Rompimento: o candle do sinal FECHA acima da linha e o anterior fechava abaixo; figura com 10+ pregoes.
# No backtest NAO melhorou o resultado por trade (so deixou o stop um pouco mais curto) -> so informa.
FIG_LB, FIG_MIN_DUR, FIG_TOL, FIG_TOL_H = 60, 10, 0.005, 0.015
def _piv_altos(h, K=3):
    out = []
    for k in range(K, len(h)-K):
        w = h[k-K:k+K+1]
        if h[k] == w.max() and w.argmax() == K: out.append(k)
    return np.array(out, int)
def detecta_figura(h, c, i):
    """Figura rompida no candle i: (tipo 'LTB'/'HORIZ', toques, duracao_pregoes, valor_da_linha) ou None."""
    if i < FIG_MIN_DUR + 3 or i >= len(c): return None
    P = _piv_altos(h[:i+1])
    Q = P[(P >= i-FIG_LB) & (P <= i-3)]
    best = None
    for a in range(len(Q)):
        p1 = Q[a]
        if i - p1 < FIG_MIN_DUR: break
        seg = h[p1:i]
        for b in range(a+1, len(Q)):
            p2 = Q[b]
            if p2 - p1 < 3: continue
            if h[p2] < h[p1]:
                sl = (h[p2]-h[p1])/(p2-p1); line = h[p1] + sl*(np.arange(p1, i)-p1)
                Li = h[p1] + sl*(i-p1); Li1 = h[p1] + sl*(i-1-p1)
                if np.all(seg <= line*(1+FIG_TOL)) and c[i] > Li and c[i-1] <= Li1:
                    Qi = Q[Q >= p1]; toq = int(np.sum(np.abs(h[Qi]/(h[p1]+sl*(Qi-p1))-1) <= 0.01))
                    cand = ("LTB", toq, int(i-p1), float(Li))
                    if best is None or cand[1:3] > best[1:3]: best = cand
            if abs(h[p2]/h[p1]-1) <= FIG_TOL_H:
                lv = max(h[p1], h[p2])
                if np.all(seg <= lv*(1+FIG_TOL)) and c[i] > lv and c[i-1] <= lv:
                    Qi = Q[Q >= p1]; toq = int(np.sum(np.abs(h[Qi]/lv-1) <= FIG_TOL_H))
                    cand = ("HORIZ", toq, int(i-p1), float(lv))
                    if best is None or cand[1:3] > best[1:3]: best = cand
    return best
def _piv_baixos(l, K=3):
    out = []
    for k in range(K, len(l)-K):
        w = l[k-K:k+K+1]
        if l[k] == w.min() and w.argmin() == K: out.append(k)
    return np.array(out, int)

def detecta_figura_baixa(l, c, i):
    """ESPELHO de detecta_figura para a VENDA. Figura perdida (rompida para BAIXO) no candle i:
    ('LTA' = linha de tendencia de alta ligando fundos ascendentes; 'SUPORTE' = fundos no mesmo nivel),
    toques, duracao em pregoes e valor da linha; ou None. Rompe quando o fechamento de hoje fica
    ABAIXO da linha e o de ontem estava nela ou acima."""
    if i < FIG_MIN_DUR + 3 or i >= len(c): return None
    P = _piv_baixos(l[:i+1])
    Q = P[(P >= i-FIG_LB) & (P <= i-3)]
    best = None
    for a in range(len(Q)):
        p1 = Q[a]
        if i - p1 < FIG_MIN_DUR: break
        seg = l[p1:i]
        for b in range(a+1, len(Q)):
            p2 = Q[b]
            if p2 - p1 < 3: continue
            if l[p2] > l[p1]:
                sl = (l[p2]-l[p1])/(p2-p1); line = l[p1] + sl*(np.arange(p1, i)-p1)
                Li = l[p1] + sl*(i-p1); Li1 = l[p1] + sl*(i-1-p1)
                if np.all(seg >= line*(1-FIG_TOL)) and c[i] < Li and c[i-1] >= Li1:
                    Qi = Q[Q >= p1]; toq = int(np.sum(np.abs(l[Qi]/(l[p1]+sl*(Qi-p1))-1) <= 0.01))
                    cand = ("LTA", toq, int(i-p1), float(Li))
                    if best is None or cand[1:3] > best[1:3]: best = cand
            if abs(l[p2]/l[p1]-1) <= FIG_TOL_H:
                lv = min(l[p1], l[p2])
                if np.all(seg >= lv*(1-FIG_TOL)) and c[i] < lv and c[i-1] >= lv:
                    Qi = Q[Q >= p1]; toq = int(np.sum(np.abs(l[Qi]/lv-1) <= FIG_TOL_H))
                    cand = ("SUPORTE", toq, int(i-p1), float(lv))
                    if best is None or cand[1:3] > best[1:3]: best = cand
    return best

def tf_windows(timeframe):
    return TF_WINDOWS.get(timeframe, (5, 3))

def default_days_back(timeframe):
    return TF_DAYS_BACK.get(timeframe, 1)

def _resample_ohlcv(d, regra):
    """Reamostra OHLCV para um timeframe maior (ex.: 1h -> 2h).
    IMPORTANTE: o resample do pandas cria uma grade continua 24h, gerando
    candles vazios fora do pregao (noite, fim de semana). Removemos esses
    candles fantasma exigindo que tenham preco real (Close nao-NaN) e que
    algum volume/negociacao tenha ocorrido — senao os indicadores sao
    calculados sobre candles inexistentes e o setup nunca dispara."""
    if d is None or d.empty:
        return d
    agg = {"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}
    cols = [c for c in agg if c in d.columns]
    r = d[cols].resample(regra, label="left", closed="left").agg({c:agg[c] for c in cols})
    # descarta candles sem preco real (buracos entre pregoes)
    if "Close" in r.columns:
        r = r[r["Close"].notna()]
    # descarta tambem candles com OHLC todo NaN por seguranca
    ohlc = [c for c in ("Open","High","Low","Close") if c in r.columns]
    if ohlc:
        r = r.dropna(subset=ohlc, how="all")
    return r

def sem_nan(x):
    """Troca NaN/infinito por None. Um unico NaN no JSON faz o navegador recusar o
    painel INTEIRO e a pagina dizer "Sem dados"."""
    if isinstance(x, dict): return {k: sem_nan(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [sem_nan(v) for v in x]
    if isinstance(x, (float, np.floating)): return float(x) if np.isfinite(x) else None
    return x

# ---- PREGAO FALTANDO ----
# O Yahoo as vezes entrega um dia SEM fechamento, ou simplesmente sem o dia. Dois estragos ja vistos:
#   22/12/2026 a noite: o ULTIMO candle veio vazio -> nenhum sinal em aba nenhuma;
#   23/12/2026: o dia 22 sumiu do MEIO da serie -> o 9.1 mostrou como "ordem de hoje" um
#   sinal do dia 21, ja vencido (HEI), e as medias foram calculadas pulando um pregao.
# Aqui cada serie e comparada com o calendario real dos ultimos 5 pregoes (tirado das barras
# de 1h de SPY e BOVA11, entao feriado nao conta como falta) e o dia que falta e refeito com
# as barras de 1h do proprio ativo.
_REFEITOS = {}          # (ticker, dia) -> candle refeito, ou None se nao deu
_CALENDARIO = {}        # "us"/"b3" -> dias de pregao, ou None se nao deu para saber
SEM_FECHAMENTO = {}     # ticker -> "refeito" | "descartado" (ficou buraco na serie)
DIAS_FALTANDO = {}      # ticker -> dias que faltaram e nao puderam ser refeitos

def _baixa_1h(tickers):
    import yfinance as yf
    try:
        df = yf.download(tickers, period="5d", interval="1h", auto_adjust=True,
                         group_by="ticker", threads=True, progress=False)
    except Exception: return {}
    if df is None or df.empty: return {}
    if not isinstance(df.columns, pd.MultiIndex): return {tickers[0]: df}
    tem = set(df.columns.get_level_values(0))
    return {t: df[t] for t in tickers if t in tem}

def _candles_de_1h(h, tk):
    """{dia: candle diario} a partir das barras de 1h (so horario de pregao)."""
    if h is None or len(h) == 0: return {}
    h = h.copy(); h.columns = [str(c).capitalize() for c in h.columns]
    h = h.dropna(subset=["Close"])
    if len(h) == 0: return {}
    ix = h.index if h.index.tz is not None else h.index.tz_localize("UTC")
    b3 = tk.endswith(".SA")
    h.index = ix.tz_convert("America/Sao_Paulo" if b3 else "America/New_York").tz_localize(None)
    if not b3: h = h.between_time("09:30", "15:59")
    return {dia: {"Open": float(g["Open"].iloc[0]), "High": float(g["High"].max()), "Low": float(g["Low"].min()),
                  "Close": float(g["Close"].iloc[-1]), "Volume": float(g["Volume"].sum())}
            for dia, g in h.groupby(h.index.normalize())}

def _calendario(bolsa):
    if bolsa not in _CALENDARIO:
        ref = "BOVA11.SA" if bolsa == "b3" else "SPY"
        dias = sorted(_candles_de_1h(_baixa_1h([ref]).get(ref), ref))
        _CALENDARIO[bolsa] = dias or None
        if not dias: print(f"  [aviso] sem o calendario de pregoes ({ref}): so da para checar candle vazio")
    return _CALENDARIO[bolsa]

def conserta_fechamento(dados, diario=True):
    """dados: {ticker: DataFrame}. Nenhum candle sem fechamento e nenhum pregao recente faltando."""
    falta = {}
    for tk in list(dados):
        d = dados[tk]
        if d is None or len(d) == 0 or "Close" not in d.columns: continue
        vazios = d["Close"].isna()
        acao = diario and not tk.startswith("^") and (tk.endswith(".SA") or not ("." in tk or "=" in tk))
        if acao:
            bons = set(d.index[~vazios].normalize()[-15:])
            cal = _calendario("b3" if tk.endswith(".SA") else "us")
            if cal is None: cal = list(d.index[-5:][vazios.values[-5:]].normalize())
            f = [x for x in cal if x not in bons and x > d.index[0]]
            if f: falta[tk] = f
        if vazios.any(): dados[tk] = d[~vazios]
    novos = [tk for tk, f in falta.items() if any((tk, x) not in _REFEITOS for x in f)]
    if novos:
        dias = sorted({x for tk in novos for x in falta[tk]})
        print(f"  [aviso] {len(novos)} ativo(s) com pregao faltando ({', '.join(x.strftime('%d/%m') for x in dias)}): refazendo com barras de 1h")
        for k in range(0, len(novos), 100):
            part = novos[k:k+100]; h = _baixa_1h(part)
            for tk in part:
                try: r = _candles_de_1h(h.get(tk), tk)
                except Exception: r = {}
                for x in falta[tk]: _REFEITOS[(tk, x)] = r.get(x)
    for tk, f in falta.items():
        d = dados[tk]; linhas = {x: _REFEITOS[(tk, x)] for x in f if _REFEITOS.get((tk, x))}
        if linhas:
            novo = pd.DataFrame.from_dict(linhas, orient="index")
            novo = novo[[k for k in novo.columns if k in d.columns]]
            dados[tk] = pd.concat([d, novo]).sort_index()
        ruins = [x for x in f if x not in linhas]
        SEM_FECHAMENTO[tk] = "descartado" if ruins else "refeito"
        if ruins: DIAS_FALTANDO[tk] = ruins
        else: DIAS_FALTANDO.pop(tk, None)
    if novos:
        ruim = sum(1 for tk in novos if SEM_FECHAMENTO[tk] == "descartado")
        print(f"  [aviso] refeitos {len(novos)-ruim} | continuam com buraco {ruim}")
    return dados


def fetch_intraday_ok(ticker, timeframe="1d"):
    """Busca dados no timeframe pedido, incluindo o candle corrente (em formacao).
    Para 2h, baixa 1h e reamostra."""
    import yfinance as yf
    interval, period, regra = TF_CONFIG.get(timeframe, TF_CONFIG["1d"])
    try:
        d = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=True)
        if d is None or d.empty: return pd.DataFrame()
        d.columns = [c.capitalize() for c in d.columns]
        if d.index.tz is not None: d.index = d.index.tz_localize(None)
        if regra: d = _resample_ohlcv(d, regra)
        return conserta_fechamento({ticker: d}, diario=(interval == "1d"))[ticker]
    except Exception:
        return pd.DataFrame()

def fetch_batch(tickers, timeframe="1d", chunk=100, pause=1.0, retries=2):
    """Baixa varios tickers de uma vez com yf.download (group_by='ticker').
    Retorna dict {ticker: DataFrame} com colunas capitalizadas, indice sem tz.
    Para 2h, baixa 1h e reamostra cada ticker."""
    import yfinance as yf
    interval, period, regra = TF_CONFIG.get(timeframe, TF_CONFIG["1d"])
    out = {}
    n = len(tickers)
    for start in range(0, n, chunk):
        part = tickers[start:start+chunk]
        print(f"  baixando {start+1}-{min(start+chunk,n)}/{n}...")
        df = None
        for attempt in range(retries+1):
            try:
                df = yf.download(part, period=period, interval=interval,
                                 auto_adjust=True, group_by="ticker",
                                 threads=True, progress=False)
                if df is not None and not df.empty:
                    break
            except Exception:
                df = None
            time.sleep(pause*(attempt+1))
        if df is None or df.empty:
            continue
        # Caso 1 ticker: colunas simples (sem MultiIndex)
        if not isinstance(df.columns, pd.MultiIndex):
            d = df.copy()
            d.columns = [str(c).capitalize() for c in d.columns]
            if getattr(d.index,"tz",None) is not None: d.index = d.index.tz_localize(None)
            d = d.dropna(how="all")
            if regra and not d.empty: d = _resample_ohlcv(d, regra)
            if not d.empty: out[part[0]] = d
        else:
            for tk in part:
                if tk not in df.columns.get_level_values(0):
                    continue
                d = df[tk].copy()
                d.columns = [str(c).capitalize() for c in d.columns]
                if getattr(d.index,"tz",None) is not None: d.index = d.index.tz_localize(None)
                d = d.dropna(how="all")
                if regra and not d.empty: d = _resample_ohlcv(d, regra)
                if not d.empty: out[tk] = d
        time.sleep(pause)
    return conserta_fechamento(out, diario=(interval == "1d"))

def market_of(tk): return "B3" if tk.endswith(".SA") else "EUA"

def tv_symbol(tk):
    """Monta o simbolo do TradingView. B3 -> BMFBOVESPA:TICKER; EUA -> so o ticker
    (o TradingView resolve a bolsa sozinho quando recebe so o simbolo na URL de busca)."""
    if tk.endswith(".SA"):
        return "BMFBOVESPA:" + tk.replace(".SA","")
    return tk

def tv_url(tk):
    return "https://www.tradingview.com/chart/?symbol=" + tv_symbol(tk)

def fmt_mktcap(v):
    """Formata market cap em B (bilhoes) ou M (milhoes)."""
    if v is None or (isinstance(v,float) and (np.isnan(v) or v<=0)): return "—"
    if v >= 1e9:  return f"{v/1e9:.1f}B"
    if v >= 1e6:  return f"{v/1e6:.0f}M"
    return f"{v:.0f}"

def enrich_fundamentals(hits):
    """Busca P/E e Market Cap SOMENTE dos ativos que deram sinal (poucos),
    para nao pesar o scan inteiro. Falhas viram '—' sem quebrar o scan."""
    import yfinance as yf
    for h in hits:
        try:
            info = yf.Ticker(h["ticker"]).info
            pe = info.get("trailingPE") or info.get("forwardPE")
            mc = info.get("marketCap")
            h["pe"] = round(float(pe),1) if pe not in (None,0) else None
            h["mktcap"] = float(mc) if mc not in (None,0) else None
        except Exception:
            h["pe"] = None; h["mktcap"] = None
        time.sleep(0.05)
    return hits


def _liquidez_ok(tk, d, min_us_mi, min_b3_mi):
    """True se o ticker passa no piso de liquidez do seu mercado.
    US: piso em milhoes de USD. B3: piso em milhoes de BRL."""
    try:
        v20 = d["Volume"].tail(20).mean()
        p20 = d["Close"].tail(20).mean()
        vfin_mi = (v20 * p20) / 1e6
        if not np.isfinite(vfin_mi):
            return False
        piso = min_b3_mi if tk.endswith(".SA") else min_us_mi
        return bool(vfin_mi >= piso)
    except Exception:
        return False

ENG_SEM_JAN = 10   # pregoes: ha quantos dias, no maximo, a semana do engolfo pode ter fechado


def engolfo_semanal(d, pos):
    """Ha quantos pregoes fechou a ultima semana com ENGOLFO DE ALTA em retracao.
    Devolve o numero de pregoes (>=1) ou None. So considera semanas JA FECHADAS
    antes do candle `pos` — nunca a semana corrente (seria olhar o futuro).

    Semanal: fechamento acima da EMA40 subindo, minima encostando na EMA10/EMA20
    semanal sem perder a EMA20 por mais de 3%, vindo de 3% abaixo da maxima de 8
    semanas, e engolfo de alta. (backtest_engolfo_semanal_didi.py)"""
    try:
        sub = d.iloc[:pos+1]
        idx = sub.index[-1]
        w = sub.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min","Close":"last"}).dropna(subset=["Close"])
        w = w[w.index < idx]                      # so semanas fechadas ANTES de hoje
        if len(w) < 60: return None   # historico semanal curto demais (download de 1 ano)
        o = w["Open"].values; h = w["High"].values; l = w["Low"].values; c = w["Close"].values
        e = lambda n: pd.Series(c).ewm(span=n, adjust=False).mean().values
        e10, e20, e40 = e(10), e(20), e(40)
        o1 = np.r_[np.nan, o[:-1]]; c1 = np.r_[np.nan, c[:-1]]
        engolfo = (c > o) & (c1 < o1) & (c >= o1) & (o <= c1)
        e40a = np.r_[[np.nan]*10, e40[:-10]]
        alta = (c > e40) & (e40 > e40a*1.001)
        tocou = ((l <= e10*1.015) | (l <= e20*1.015)) & (l >= e20*0.97)
        maxi8 = pd.Series(h).rolling(8).max().shift(1).values
        m = np.nan_to_num((alta & tocou & (c <= maxi8*0.97) & engolfo).astype(float), nan=0).astype(bool)
        if not m.any(): return None
        fim = w.index[np.flatnonzero(m)[-1]]
        dias = int((sub.index > fim).sum())
        return dias if 1 <= dias <= ENG_SEM_JAN else None
    except Exception:
        return None


try:
    import tags_extra as _tags
except Exception:
    _tags = None
import filtro_tendencia as _ft   # quais ativos podem ser operados (mensal + semanal)


def _evaluate(tk, d, days_back, today, timeframe="1d", lado="compra", didi_ext=None, vermelho_alta=False, radar=False):
    """Avalia UM ticker (DataFrame ja baixado) e retorna lista de hits.
    lado: 'compra' (padrao) usa signal_win; 'venda' usa signal_venda (espelho).
    Logica identica para download em lote e individual.
    radar=True: devolve TAMBEM os ativos do RADAR, marcados com radar=True (na venda usa
    a coluna radar_venda e exige o espelho: abaixo da MME70 com a MME70 caindo):
    DIDI cruzou para cima em ate 5 pregoes + BB abrindo hoje, mas o ADX ainda nao deu
    sinal; so os que estao ACIMA da MME70 com a MME70 inclinada para CIMA."""
    res=[]
    if d is None or len(d) < 60:
        return res
    # garante colunas necessarias
    for col in ("Open","High","Low","Close","Volume"):
        if col not in d.columns:
            return res
    didi_win, adx_win = tf_windows(timeframe)
    # janela usada na busca: a normal, ou a ampliada (didi_ext) quando pedida (so compra)
    win_busca = max(didi_win, int(didi_ext)) if (didi_ext and lado == "compra") else didi_win
    try:
        s = bt.compute_signals_windowed(d, didi_window=win_busca, adx_window=adx_win,
                                        vermelho_alta=bool(vermelho_alta and lado == "compra"))
    except Exception:
        return res
    venda = (lado == "venda")
    sig_col   = "signal_venda" if venda else "signal_win"
    didi_col  = "didi_recent_venda" if venda else "didi_recent"  # (nao usado direto abaixo)
    didi_evt  = "didi_cross" if not venda else "didi_cross"       # evento base p/ contar dias
    # intraday = timeframes menores que o diario (usam hora). Semanal e diario nao.
    intraday = timeframe in ("4h","2h","1h","15m","5m")
    last_idx = s.index[-1]
    tail = s.iloc[-days_back:]
    for idx, row in tail.iterrows():
        radar_col = "radar_venda" if venda else "radar"
        is_radar = bool(radar and (not bool(row[sig_col])) and bool(row.get(radar_col, False)))
        if bool(row[sig_col]) or is_radar:
            # intraday: "em formacao" = ultimo candle. Diario/semanal: candle corrente.
            if intraday:
                is_forming = (idx == last_idx)
            elif timeframe == "1wk":
                # semana corrente: o ultimo candle semanal (ainda em formacao ate sexta)
                is_forming = (idx == last_idx)
            else:
                is_forming = (idx.normalize() == today)
            # COMPRA: stop no ultimo pivo 3x3 (validado em backtest); VENDA: stop
            # na maxima. Objetivo 1: 2R (primeiro alvo).
            entry = row["Close"]
            pos = s.index.get_loc(idx)
            if venda:
                high = row["High"]; r = high - entry; stop_level = high
            else:
                # ultimo swing low 3x3 disponivel ate `pos`; fallback = minima do candle
                _lo = s["Low"]
                _sl = None
                for k in range(pos-3, 2, -1):
                    jl = _lo.iloc[k-3:k+4]
                    if len(jl)==7 and _lo.iloc[k]==jl.min():
                        _sl = float(_lo.iloc[k]); break
                low = _sl if _sl is not None else float(row["Low"])
                r = entry - low; stop_level = low
            r_pct = (r/entry*100) if entry>0 else 0
            alvo_2r = (entry + 2*r) if not venda else (entry - 2*r)   # primeiro objetivo 2R
            # variacao do candle de hoje (Close/Open - 1): quanto o ativo
            # valorizou no dia. Ex.: +14.69%.
            c_open = float(row["Open"])
            var_dia_pct = ((float(entry)/c_open - 1.0)*100.0) if c_open>0 else 0.0
            # MME de 70 periodos (EMA) no timeframe do scan: contexto de tendencia.
            # Calculada sobre o Close ate o candle do sinal (inclusive). Se nao ha
            # candles suficientes (< 70), fica indefinida (None).
            ema70_val = None; acima_ema70 = None
            ema70_incl = None  # "sobe" | "desce" | "lado" | None (poucos candles)
            if pos >= 69:
                ema70_ser = s["Close"].iloc[:pos+1].ewm(span=70, adjust=False).mean()
                ema70_val = float(ema70_ser.iloc[-1])
                if not np.isnan(ema70_val):
                    acima_ema70 = bool(float(entry) >= ema70_val)
                # inclinacao: variacao % da MME70 em 5 candles. Limiar +-0.15%
                # separa "horizontal" (media lenta; abaixo disso e ruido/lado)
                # de "sobe"/"desce".
                if pos >= 74:
                    ema70_ant = float(ema70_ser.iloc[-6])  # 5 candles atras
                    if ema70_ant > 0:
                        var_ema = (ema70_val/ema70_ant - 1.0)*100.0
                        LIM = 0.15
                        if var_ema > LIM:   ema70_incl = "sobe"
                        elif var_ema < -LIM: ema70_incl = "desce"
                        else:                ema70_incl = "lado"
            vol20 = s["Volume"].iloc[max(0,pos-19):pos+1].mean()
            px20  = s["Close"].iloc[max(0,pos-19):pos+1].mean()
            fin_vol = (vol20 * px20) / 1e6 if not np.isnan(vol20) else 0.0
            vol_dia_qtd = float(s["Volume"].iloc[pos])
            vol_dia_fin = (vol_dia_qtd * float(entry)) / 1e6 if not np.isnan(vol_dia_qtd) else 0.0
            didi_ago = adx_ago = None
            for k in range(0, win_busca+1):
                if pos-k < 0: break
                if venda:
                    # cruzamento de baixa: didi3 cruzou de >=0 para <0
                    evt = (s["didi3"].iloc[pos-k] < 0) and (pos-k-1>=0) and (s["didi3"].iloc[pos-k-1] >= 0)
                else:
                    evt = bool(s["didi_cross"].iloc[pos-k])
                if evt: didi_ago=k; break
            adx_evt_col = "adx_event"  # compra
            for k in range(0, adx_win+1):
                if pos-k < 0: break
                if venda:
                    # evento ADX de venda: 1a inclinacao + DI->DI+ + ADX>=105%DI+
                    ai = (s["adx"].iloc[pos-k] > s["adx"].iloc[pos-k-1]) if pos-k-1>=0 else False
                    prev_flat = (s["adx"].iloc[pos-k-1] <= s["adx"].iloc[pos-k-2]) if pos-k-2>=0 else False
                    bear = s["dim"].iloc[pos-k] > s["dip"].iloc[pos-k]
                    above = s["adx"].iloc[pos-k] >= (bt.ADX_DIM_RATIO * s["dip"].iloc[pos-k])
                    evt = ai and prev_flat and bear and above
                else:
                    evt = bool(s["adx_event"].iloc[pos-k])
                if evt: adx_ago=k; break

            # RADAR: so cruzamento dentro da janela normal e so acima da MME70 inclinada p/ cima
            adx_falta = None
            if is_radar:
                if didi_ago is None or didi_ago > didi_win: continue
                if venda:
                    # espelho: so ABAIXO da MME70 com ela inclinada para BAIXO
                    if not (acima_ema70 is False and ema70_incl == "desce"): continue
                else:
                    if not (acima_ema70 is True and ema70_incl == "sobe"): continue
                try:
                    _a1 = float(s["adx"].iloc[pos]); _a0 = float(s["adx"].iloc[pos-1])
                    _dp = float(s["dip"].iloc[pos]); _dm = float(s["dim"].iloc[pos])
                    adx_falta = []
                    if venda:
                        if not (_dm > _dp): adx_falta.append("DI- abaixo do DI+")
                        if not (_a1 >= bt.ADX_DIM_RATIO*_dp): adx_falta.append("ADX abaixo do DI+")
                    else:
                        if not (_dp > _dm): adx_falta.append("DI+ abaixo do DI-")
                        if not (_a1 >= bt.ADX_DIM_RATIO*_dm): adx_falta.append("ADX abaixo do DI-")
                    if not (_a1 > _a0): adx_falta.append("ADX caindo")
                except Exception:
                    adx_falta = None
            # ---- mensal + semanal: diagnostico do filtro de tendencia, para o selo ----
            # Vem do filtro (10 anos de historico), nunca dos 3 anos deste scanner.
            _tqd = _ft.estado(tk, lado) if timeframe == "1d" else None
            # ---- etiquetas extras: figura de reversao + TRIX semanal ----
            _fig_rev = None; _trix_sem = None; _trix_sem_n = None
            if _tags is not None and timeframe == "1d":
                try:
                    _f = _tags.figura_reversao(s, pos, lado)
                    if _f: _fig_rev = {k: _f[k] for k in
                                       ("tipo","nome","status","pescoco","dist_pescoco","dur")}
                except Exception: pass
                try:
                    _t = _tags.trix_semanal(s, pos)
                    if _t:
                        _trix_sem = _t["trix_sem"]; _trix_sem_n = _t["trix_sem_semanas"]
                except Exception: pass
            # ---- QUALIDADE: compressao do Didi + sincronia dos gatilhos ----
            # Compressao: menor distancia entre a Didi curta (3/8) e longa (20/8)
            # nos candles em torno do gatilho. Quanto menor, melhor a agulhada.
            try:
                c = s["Close"]
                ma3 = c.rolling(3).mean(); ma8 = c.rolling(8).mean(); ma20 = c.rolling(20).mean()
                didi_curta = (ma3/ma8 - 1.0)*100.0
                didi_longa = (ma20/ma8 - 1.0)*100.0
                j0 = max(0, pos-4)
                dist = (didi_curta.iloc[j0:pos+1] - didi_longa.iloc[j0:pos+1]).abs()
                min_dist = float(dist.min()) if len(dist) else np.nan
            except Exception:
                min_dist = np.nan
            # nota de compressao (0-100): dist 0 -> 100 ; dist >= 2.0% -> 0
            if np.isnan(min_dist):
                q_comp = 0.0
            else:
                q_comp = max(0.0, min(100.0, (1.0 - min_dist/2.0)*100.0))
            # nota de sincronia (0-100): premia FORTEMENTE o gatilho coincidindo
            # com DIDI e ADX no mesmo candle (dia 0/0). Curva quadratica suave
            # (expoente 1.5): perto do zero cai devagar (1 dia ainda e bom),
            # afastamentos maiores caem mais rapido. Zera no limite das janelas.
            da = didi_ago if didi_ago is not None else didi_win
            da = min(da, didi_win)   # cruzamento alem da janela normal: sincronia zerada
            # cruzamento ANTIGO: ocorreu alem da janela normal (6-10 pregoes atras no diario)
            cruz_antigo = bool(didi_ago is not None and didi_ago > didi_win)
            aa = adx_ago  if adx_ago  is not None else adx_win
            fd = (da/max(didi_win,1))**1.5
            fa = (aa/max(adx_win,1))**1.5
            q_sinc = max(0.0, 100.0 - 50.0*fd - 50.0*fa)
            # nota de FECHAMENTO (0-100): COMPRA premia fechar perto da MAXIMA
            # (forca compradora ate o fim); VENDA premia fechar perto da MINIMA
            # (forca vendedora). pos_range e a posicao do fechamento no range.
            try:
                c_hi = float(row["High"]); c_lo = float(row["Low"]); c_cl = float(entry)
                rng = c_hi - c_lo
                if rng > 0:
                    pos_range = (c_cl - c_lo) / rng   # 1=fechou na maxima, 0=na minima
                    if venda:
                        q_fech = max(0.0, min(100.0, (1.0 - pos_range)*100.0))
                        dist_max_pct = ((c_cl - c_lo)/c_cl*100.0) if c_cl > 0 else 0.0  # dist da MINIMA
                    else:
                        q_fech = max(0.0, min(100.0, pos_range*100.0))
                        dist_max_pct = ((c_hi - c_cl)/c_hi*100.0) if c_hi > 0 else 0.0  # dist da MAXIMA
                else:
                    q_fech = 100.0; dist_max_pct = 0.0
            except Exception:
                q_fech = 0.0; pos_range = np.nan; dist_max_pct = np.nan
            # nota de INCLINACAO DO ADX (0-100): variacao percentual do ADX desde
            # a virada para cima ate o candio do gatilho. Mede a ACELERACAO da
            # forca da tendencia. Lookback minimo de 3 candles (quando a virada
            # cai no mesmo candle do gatilho, nao haveria intervalo p/ medir).
            # Regua calibrada sobre a distribuicao real: +15% -> 100 ; 0% -> 50 ; -15% -> 0.
            try:
                lb = max(adx_ago if adx_ago is not None else 0, 3)
                if pos-lb >= 0:
                    a_ini = float(s["adx"].iloc[pos-lb]); a_fim = float(s["adx"].iloc[pos])
                    if a_ini > 0 and np.isfinite(a_ini) and np.isfinite(a_fim):
                        adx_var_pct = (a_fim - a_ini)/a_ini*100.0
                    else:
                        adx_var_pct = 0.0
                else:
                    adx_var_pct = 0.0
                q_incl = max(0.0, min(100.0, 50.0 + (adx_var_pct/15.0)*50.0))
            except Exception:
                adx_var_pct = np.nan; q_incl = 50.0
            # nota de ABERTURA DA BOLLINGER (0-100): quanto a largura relativa da banda (8,2)
            # cresceu do candle anterior para o candle do gatilho. 0% -> 0 ; +60% ou mais -> 100.
            try:
                _c = s["Close"]; _mid = _c.rolling(8).mean(); _sd = _c.rolling(8).std()
                _w = (4.0*_sd)/_mid
                _w1 = float(_w.iloc[pos]); _w0 = float(_w.iloc[pos-1]) if pos >= 1 else np.nan
                bb_abre_pct = (_w1/_w0 - 1.0)*100.0 if (np.isfinite(_w0) and _w0 > 0 and np.isfinite(_w1)) else np.nan
            except Exception:
                bb_abre_pct = np.nan
            q_bb = 0.0 if np.isnan(bb_abre_pct) else max(0.0, min(100.0, bb_abre_pct/60.0*100.0))
            # figura grafica rompida no candle do sinal (so diario, compra; etiqueta informativa)
            # so marca a figura se as MEDIAS estiverem alinhadas no candle do sinal:
            #  - preco, EMA10 e EMA20 acima da EMA200
            #  - EMA10 acima da EMA20 e EMA20 acima da EMA50, OU 'se alinhando': ate 0,5% abaixo
            #    da media mais longa e SUBINDO (cruzando para cima no dia)
            # engolfo de alta no SEMANAL, em retracao, nos ultimos pregoes (etiqueta)
            eng_sem = engolfo_semanal(d, pos) if ((not venda) and timeframe == "1d") else None
            figura = None; medias_alinhadas = None
            if (not venda) and timeframe == "1d":
                try:
                    _cc = s["Close"].iloc[:pos+1]
                    _es = {k: _cc.ewm(span=k, adjust=False).mean() for k in (10, 20, 50, 200)}
                    _e = {k: float(v.iloc[-1]) for k, v in _es.items()}
                    _e0 = {k: float(v.iloc[-2]) for k, v in _es.items()}
                    def _acima(a, b, tol=0.005):
                        return _e[a] > _e[b] or (_e[a] >= _e[b]*(1-tol) and _e[a] > _e0[a])
                    medias_alinhadas = bool(pos >= 199 and float(_cc.iloc[-1]) > _e[200]
                                            and _e[10] > _e[200] and _e[20] > _e[200]
                                            and _acima(10, 20) and _acima(20, 50))
                    if medias_alinhadas:
                        figura = detecta_figura(s["High"].values.astype(float), s["Close"].values.astype(float), pos)
                except Exception:
                    figura = None
            # VENDA (diario): figura perdida para baixo (LTA ou suporte). So informa e ordena a pagina.
            if venda and timeframe == "1d":
                try:
                    figura = detecta_figura_baixa(s["Low"].values.astype(float), s["Close"].values.astype(float), pos)
                except Exception:
                    figura = None
            # score final (pesos definidos pelo usuario em out/2026):
            #   25% inclinacao do ADX + 25% abertura da Bollinger + 20% fechamento
            #   + 15% sincronia + 15% compressao  (+12 de bonus se os 3 dispararem juntos)
            quality = 0.15*q_sinc + 0.15*q_comp + 0.20*q_fech + 0.25*q_incl + 0.25*q_bb
            # BONUS DE CONFLUENCIA PERFEITA: quando os TRES sinais coincidem no
            # mesmo candle (DIDI 0d + ADX 0d + BB, que e sempre 0d), o ativo ganha
            # +12 pontos e se destaca no topo do ranking. E o melhor setup na
            # pratica (todos os pilares disparando juntos).
            confluencia_perfeita = (didi_ago == 0 and adx_ago == 0)
            if confluencia_perfeita:
                quality += 12.0
            quality = round(min(100.0, quality), 1)

            # 1+2+3 + candle de forca, no timeframe do scan (so compra)
            _ctxf = contexto_forca(s, pos) if lado != "venda" else None
            res.append({
                "ticker": tk, "market": market_of(tk),
                "date": idx.date(), "forming": is_forming,
                "timeframe": timeframe,
                "candle_ts": str(idx),
                "close": round(float(entry),2), "stop": round(float(stop_level),2),
                "high": round(float(row["High"]),2),
                "r_pct": round(float(r_pct),2),
                "adx": round(float(row.get("adx",np.nan)),1),
                "didi_ago": didi_ago, "adx_ago": adx_ago,
                "vol_fin_mi": round(float(fin_vol),1),
                "vol_dia_mi": round(float(vol_dia_fin),1),
                "vol_qtd": float(vol_dia_qtd) if not np.isnan(vol_dia_qtd) else 0.0,
                "var_dia_pct": round(float(var_dia_pct),2),
                "alvo_2r": round(float(alvo_2r),2),
                "acima_ema70": acima_ema70,
                "ema70_incl": ema70_incl,
                "ema70": round(ema70_val,4) if ema70_val is not None else None,
                "didi_dist": round(min_dist,3) if not np.isnan(min_dist) else None,
                "pos_range": round(float(pos_range),3) if not (isinstance(pos_range,float) and np.isnan(pos_range)) else None,
                "dist_max_pct": round(float(dist_max_pct),2) if not (isinstance(dist_max_pct,float) and np.isnan(dist_max_pct)) else None,
                "adx_var_pct": round(float(adx_var_pct),1) if not (isinstance(adx_var_pct,float) and np.isnan(adx_var_pct)) else None,
                "confluencia": bool(confluencia_perfeita),
                "bb_primeira": bool(row.get("bb_primeira_abertura", False)),
                "cruz_antigo": cruz_antigo,
                "bb_abre_pct": round(float(bb_abre_pct),1) if not np.isnan(bb_abre_pct) else None,
                "medias_alinhadas": medias_alinhadas,
                "engolfo_sem": eng_sem,
                # etiquetas informativas (dez/2026): figura de reversao no diario
                # e TRIX semanal. Nenhuma das duas separou resultado no backtest
                # de 14.794 sinais — entram para leitura de contexto, nao como filtro.
                "tq": _tqd,
                "fig_rev": _fig_rev, "trix_sem": _trix_sem,
                "trix_sem_semanas": _trix_sem_n,
                "figura": figura[0] if figura else None,
                "figura_toques": figura[1] if figura else None,
                "figura_dur": figura[2] if figura else None,
                "figura_linha": round(figura[3], 2) if figura else None,
                # candle do gatilho VERMELHO (fechou abaixo da abertura, mas acima do fechamento anterior)
                "candle_vermelho": bool((lado == "compra") and float(row["Close"]) < float(row["Open"])),
                "lado": lado,
                "radar": is_radar,
                "adx_falta": adx_falta,
                "quality": quality,
                "pe": None, "mktcap": None,
                **({} if _ctxf is None else _ctxf),
            })
    return res


_SETMAP = None


def setor_map():
    """Mapa ticker -> setor/industria (setores_map.json, mantido por mapa_setores.py).
    Usado para marcar o setor de cada sinal no painel: e o que permite a pagina
    avisar quando varios ativos do MESMO setor estao dando entrada no mesmo dia."""
    global _SETMAP
    if _SETMAP is None:
        try:
            p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "setores_map.json")
            with open(p, encoding="utf-8") as f:
                _SETMAP = (json.load(f) or {}).get("tickers", {}) or {}
        except Exception:
            _SETMAP = {}
    return _SETMAP


def contexto_forca(sg, pos):
    """Criterios 1, 2 e 3 do TradeDesk mais o candle de forca compradora, medidos
    no proprio timeframe do scan.

      1  fechamento acima da EMA200
      2  a minima encostou na EMA20 ou na EMA50 (tolerancia 0,5%) em ate 10 candles
      3  MME70 subindo mais de 0,15% em 5 candles
      forca  pelo menos 3 de: verde, fecha no terco superior, acima da maxima
             anterior, volume >= 1,3x a media dos 20 candles anteriores

    Backtest no DIARIO (2023-2026, 225 ativos): os sinais do DIDI que cumpriam
    1+2+3, NAO tinham figura de consolidacao e vinham com candle de forca deram
    1.376 trades, 52% de acerto e +0,49R, contra +0,35R do conjunto de sinais.
    O volume nao melhorou nada neste recorte, por isso nao entra no padrao.
    """
    try:
        if pos < 210 or pos < 1: return None
        c = sg["Close"].astype(float); l = sg["Low"].astype(float)
        h = sg["High"].astype(float); o = sg["Open"].astype(float)
        v = sg["Volume"].astype(float) if "Volume" in sg else None
        ema = lambda n: c.ewm(span=n, adjust=False).mean()
        e20, e50, e70, e200 = ema(20), ema(50), ema(70), ema(200)
        c1 = bool(float(c.iloc[pos]) > float(e200.iloc[pos]))
        inc70 = (float(e70.iloc[pos])/float(e70.iloc[pos-5]) - 1.0)*100.0 if pos >= 5 else 0.0
        c3 = bool(inc70 > 0.15)
        retr_ma = retr_dias = None
        for k in range(10):
            j = pos - k
            if j < 1: break
            if float(l.iloc[j]) <= float(e20.iloc[j])*1.005: retr_ma, retr_dias = 20, k; break
            if float(l.iloc[j]) <= float(e50.iloc[j])*1.005: retr_ma, retr_dias = 50, k; break
        c2 = retr_ma is not None
        rng = float(h.iloc[pos]) - float(l.iloc[pos])
        vol_rel = None
        if v is not None:
            vm = float(v.iloc[max(0, pos-20):pos].mean())
            if vm > 0: vol_rel = float(v.iloc[pos])/vm
        tem = []
        if float(c.iloc[pos]) > float(o.iloc[pos]): tem.append("verde")
        if rng > 0 and (float(c.iloc[pos]) - float(l.iloc[pos]))/rng >= 0.66: tem.append("fecha no topo")
        if float(c.iloc[pos]) > float(h.iloc[pos-1]): tem.append("acima da maxima anterior")
        if vol_rel is not None and vol_rel >= 1.3: tem.append("volume forte")
        forca = len(tem) >= 3
        return {"c1": c1, "c2": c2, "c3": c3, "ctx123": bool(c1 and c2 and c3),
                "retr_ma": retr_ma, "retr_dias": retr_dias,
                "incl70_pct": round(inc70, 2),
                "dist_ema200_pct": round((float(c.iloc[pos])/float(e200.iloc[pos]) - 1.0)*100.0, 1),
                "forca_dia": bool(forca), "forca_det": tem,
                "vol_rel_dia": (round(vol_rel, 2) if vol_rel is not None else None)}
    except Exception:
        return None


def scan(tickers, days_back=1, batch=True, chunk=100, timeframe="1d", skip_liquidez=False, lado="compra", didi_ext=None, vermelho_alta=False, radar=False, venda_tambem=False, setup="didi"):
    """Retorna lista de sinais nos ultimos `days_back` candles do timeframe dado.

    timeframe: '1d' (diario, padrao), '2h', '1h', '15m', '5m'.
    batch=True  -> download em LOTE via yf.download (rapido; recomendado p/ universo grande).
    batch=False -> download individual via fetch_intraday_ok (lento; fallback).
    O filtro de liquidez e aplicado a AMBOS os mercados, reusando o historico
    baixado (sem requisicao extra): US >= rb.US_MIN_VOL_FIN_MI (USD),
    B3 >= rb.B3_MIN_VOL_FIN_MI (BRL).
    skip_liquidez=True -> ignora o piso de liquidez (usado no Forex, que nao tem
    volume real confiavel e e liquido por natureza).
    venda_tambem=True -> alem do `lado` pedido, avalia tambem a VENDA (espelho) nos MESMOS
    dados ja baixados (sem novo download). Os sinais de venda saem com lado="venda".
    setup -> chave em filtro_tendencia.LIGADO. No diario, cada lado so analisa os ativos
    liberados pelo mensal + semanal.
    """
    lados = [lado] + (["venda"] if (venda_tambem and lado != "venda") else [])
    pode = {l: set(_ft.libera(tickers, l, setup) if timeframe == "1d" else tickers) for l in lados}
    tickers = [t for t in tickers if any(t in pode[l] for l in lados)]
    hits=[]
    today = pd.Timestamp(datetime.date.today())
    try:
        US_MIN = float(getattr(rb, "US_MIN_VOL_FIN_MI", 5.0))
    except Exception:
        US_MIN = 5.0
    try:
        B3_MIN = float(getattr(rb, "B3_MIN_VOL_FIN_MI", 5.0))
    except Exception:
        B3_MIN = 5.0

    if batch:
        data = fetch_batch(tickers, timeframe=timeframe, chunk=chunk)
        print(f"  baixados {len(data)}/{len(tickers)} (demais falharam/sem dados e foram pulados)")
        for tk in tickers:
            d = data.get(tk)
            if d is None:
                continue
            if not skip_liquidez and not _liquidez_ok(tk, d, US_MIN, B3_MIN):
                continue
            if tk in pode[lado]: hits.extend(_evaluate(tk, d, days_back, today, timeframe=timeframe, lado=lado, didi_ext=didi_ext, vermelho_alta=vermelho_alta, radar=radar))
            if venda_tambem and lado != "venda" and tk in pode["venda"]:
                hits.extend(_evaluate(tk, d, days_back, today, timeframe=timeframe, lado="venda", radar=radar))
    else:
        for i,tk in enumerate(tickers,1):
            if i%50==1: print(f"  varrendo {i}/{len(tickers)}...")
            d = fetch_intraday_ok(tk, timeframe=timeframe)
            if len(d) < 60:
                time.sleep(0.02); continue
            if not skip_liquidez and not _liquidez_ok(tk, d, US_MIN, B3_MIN):
                time.sleep(0.01); continue
            if tk in pode[lado]: hits.extend(_evaluate(tk, d, days_back, today, timeframe=timeframe, lado=lado, didi_ext=didi_ext, vermelho_alta=vermelho_alta, radar=radar))
            if venda_tambem and lado != "venda" and tk in pode["venda"]:
                hits.extend(_evaluate(tk, d, days_back, today, timeframe=timeframe, lado="venda", radar=radar))
            time.sleep(0.03)
    return hits


def build_panel_data(hits, n_bars=40, out_path="painel_didi.json", timeframe="1d", registrar=True):
    """Para cada ativo com sinal, recalcula as series dos 3 indicadores
    (DIDI, ADX, BB) nos ultimos n_bars candles e grava um JSON que o painel
    HTML consome. Reusa fetch (individual) so para os POUCOS ativos com sinal.
    As formulas sao as mesmas do bt_engine (DIDI 3/8/20, ADX 8, BB 8,2)."""
    import json
    # horario de captura em Brasilia (UTC-3). O Actions roda em UTC, entao
    # convertemos explicitamente para nao sair 3h adiantado.
    tz_br = datetime.timezone(datetime.timedelta(hours=-3))
    captura = datetime.datetime.now(datetime.timezone.utc).astimezone(tz_br)
    captura_str = captura.strftime("%d/%m/%Y %H:%M")
    ativos = []
    intraday = timeframe in ("4h","2h","1h","15m","5m")  # semanal/diario usam data, nao hora
    for h in hits:
        tk = h["ticker"]
        d = fetch_intraday_ok(tk, timeframe=timeframe)
        if len(d) < 30:
            continue
        c = d["Close"]; hi = d["High"]; lo = d["Low"]; op = d["Open"]
        ma3, ma8, ma20 = bt.sma(c,3), bt.sma(c,8), bt.sma(c,20)
        # Didi Index: curta (MA3/MA8) e longa (MA20/MA8), centradas em 0, em %
        didi_curta = (ma3/ma8 - 1.0)*100.0
        didi_longa = (ma20/ma8 - 1.0)*100.0
        adx, dip, dim = bt.calc_adx(hi, lo, c, period=8)
        # Bollinger 8,2
        m = bt.sma(c,8); sd = c.rolling(8).std()
        bb_sup = m + 2.0*sd; bb_inf = m - 2.0*sd
        # momentum: SEMPRE medido no DIARIO (~1M/3M/6M = 21/63/126 pregoes), em qualquer
        # timeframe. Momentum e caracteristica do ativo (como no Qullamaggie): no semanal,
        # 21/63/126 candles seriam 5/15/30 meses. Fora do diario, baixa o diario so p/ isso.
        cm = c
        if timeframe != "1d":
            try:
                dd = fetch_intraday_ok(tk, timeframe="1d")
                cm = dd["Close"] if len(dd) else None
            except Exception:
                cm = None
        def _mom(n):
            if cm is None or len(cm) <= n: return None
            base = float(cm.iloc[-n-1])
            return round((float(cm.iloc[-1])/base - 1.0)*100.0, 0) if base>0 else None
        mom1, mom3, mom6 = _mom(21), _mom(63), _mom(126)
        def tail(s):
            return [None if (v is None or (isinstance(v,float) and np.isnan(v))) else round(float(v),4)
                    for v in s.tail(n_bars).tolist()]
        # rotulo do eixo: no intraday mostra data+hora; no diario so a data
        if intraday:
            dates = [x.strftime("%d/%m %H:%M") for x in c.tail(n_bars).index]
            ult_candle = c.index[-1].strftime("%d/%m %H:%M") if len(c) else None
        else:
            dates = [str(x.date()) for x in c.tail(n_bars).index]
            ult_candle = str(c.index[-1].date()) if len(c) else None
        ativos.append({
            "ticker": tk.replace(".SA",""), "market": h["market"],
            "setor": h.get("setor","") or (setor_map().get(tk.replace(".SA", "").upper(), {}) or {}).get("setor_pt", ""),
            "par": h.get("par",""),
            "classe": h.get("classe",""),
            "lado": h.get("lado","compra"),
            "close": h["close"], "stop": h["stop"], "r_pct": h["r_pct"],
            "forming": h["forming"], "date": str(h["date"]),
            "ult_candle": ult_candle, "timeframe": timeframe,
            "didi_ago": h["didi_ago"], "adx_ago": h["adx_ago"],
            "vol_fin_mi": h["vol_fin_mi"], "tv": tv_url(tk),
            "vol_qtd": h.get("vol_qtd",0), "var_dia_pct": h.get("var_dia_pct"),
            "mom1": mom1, "mom3": mom3, "mom6": mom6,
            "alvo_2r": h.get("alvo_2r"),
            "acima_ema70": h.get("acima_ema70"), "ema70": h.get("ema70"), "ema70_incl": h.get("ema70_incl"),
            "quality": h.get("quality"), "didi_dist": h.get("didi_dist"),
            "pos_range": h.get("pos_range"), "dist_max_pct": h.get("dist_max_pct"),
            "adx_var_pct": h.get("adx_var_pct"), "confluencia": h.get("confluencia", False),
            "bb_primeira": h.get("bb_primeira", False),
            "cruz_antigo": bool(h.get("cruz_antigo", False)),
            "bb_abre_pct": h.get("bb_abre_pct"),
            "medias_alinhadas": h.get("medias_alinhadas"),
            "engolfo_sem": h.get("engolfo_sem"),
            "tq": h.get("tq"),
            "fig_rev": h.get("fig_rev"), "trix_sem": h.get("trix_sem"),
            "trix_sem_semanas": h.get("trix_sem_semanas"),
            "figura": h.get("figura"), "figura_toques": h.get("figura_toques"),
            "figura_dur": h.get("figura_dur"), "figura_linha": h.get("figura_linha"),
            "candle_vermelho": bool(h.get("candle_vermelho", False)),
            "radar": bool(h.get("radar", False)), "adx_falta": h.get("adx_falta"),
            "industria": (setor_map().get(tk.replace(".SA", "").upper(), {}) or {}).get("industria", ""),
            "ctx123": h.get("ctx123"), "c1": h.get("c1"), "c2": h.get("c2"), "c3": h.get("c3"),
            "retr_ma": h.get("retr_ma"), "retr_dias": h.get("retr_dias"),
            "incl70_pct": h.get("incl70_pct"), "dist_ema200_pct": h.get("dist_ema200_pct"),
            "forca_dia": h.get("forca_dia"), "forca_det": h.get("forca_det"),
            "vol_rel_dia": h.get("vol_rel_dia"),
            "high": h.get("high"),
            "dates": dates,
            "price": tail(c),
            "o": tail(op), "h": tail(hi), "l": tail(lo),
            "ma3": tail(ma3), "ma8": tail(ma8), "ma20": tail(ma20),
            "didi_curta": tail(didi_curta), "didi_longa": tail(didi_longa),
            "adx": tail(adx), "dip": tail(dip), "dim": tail(dim),
            "bb_sup": tail(bb_sup), "bb_mid": tail(m), "bb_inf": tail(bb_inf),
        })
        time.sleep(0.05)
    # FILTRO: so entram sinais "bons". Um sinal vale a pena quando tem algum
    # GATILHO FRESCO hoje. Tres formas de ser fresco:
    #   - abertura hoje (a BB comecou a abrir hoje), OU
    #   - 3 juntos (DIDI, ADX e BB no mesmo candle), OU
    #   - ADX virou HOJE (adx_ago==0), mesmo que a BB tenha aberto ontem/anteontem.
    # A ultima captura casos como a KEY: a BB ja vinha aberta, mas o ADX deu o
    # gatilho hoje — a forca acabou de chegar, entao vale analisar.
    # Fica de fora so o REALMENTE atrasado: BB abriu antes E ADX ja tinha virado
    # antes (nenhum gatilho fresco hoje).
    def _rank(a):
        prim = bool(a.get("bb_primeira"))
        conf = bool(a.get("confluencia"))
        adx_hoje = (a.get("adx_ago") == 0)
        # prioridade: 1) 3 juntos + abertura  2) 3 juntos  3) abertura hoje
        #             4) ADX virou hoje (BB ja aberta) — gatilho fresco do ADX
        if conf and prim: return 0
        if conf:          return 1
        if prim:          return 2
        if adx_hoje:      return 3
        return 9  # atrasado: nenhum gatilho fresco hoje
    # Os ATRASADOS ficam no painel, marcados, e vao para o fim da lista: a pagina
    # DIDI os mostra nas ultimas posicoes e a Confluencia so os usa junto com o
    # Qullamaggie (P1/P2). No backtest eles renderam o mesmo que os frescos.
    for a in ativos:
        a["atrasado"] = (_rank(a) == 9)
    # ordena por grupo de prioridade e, dentro do grupo, por nota (desc)
    # cruzamento antigo (6-10 pregoes): grupo SEPARADO, depois de todos os normais
    ativos.sort(key=lambda a: (
        bool(a.get("cruz_antigo")),
        _rank(a),
        -(a.get("quality") if a.get("quality") is not None else -1)
    ))
    payload = {"gerado": str(datetime.date.today()), "captura": captura_str,
               "timeframe": timeframe, "n": len(ativos), "ativos": ativos}
    open(out_path,"w",encoding="utf-8").write(json.dumps(sem_nan(payload),ensure_ascii=False,indent=2))
    print(f"  Painel JSON: {out_path} ({len(ativos)} ativo(s))")
    # registrar sinais do dia (forward testing) — SO no diario (1d)
    if timeframe=="1d" and registrar:
        try:
            import registro_sinais
            registro_sinais.registrar_didi([a for a in ativos if not a.get("atrasado") and not a.get("cruz_antigo")])  # historico DIDI segue so com os frescos
        except Exception as e:
            print(f"  [registro DIDI] falhou: {e}")
    return out_path

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--quick",action="store_true")
    ap.add_argument("--market",choices=["b3","us","all"],default="all")
    ap.add_argument("--days",type=int,default=1,help="quantos candles olhar p/ tras")
    ap.add_argument("--out",default="scanner_resultado.html")
    ap.add_argument("--no-batch",dest="batch",action="store_false",help="download individual (lento)")
    ap.add_argument("--chunk",type=int,default=100,help="tamanho do lote no download")
    a=ap.parse_args()

    uni = rb.get_universe(quick=a.quick)
    if a.market=="b3": uni=[t for t in uni if t.endswith(".SA")]
    elif a.market=="us": uni=[t for t in uni if not t.endswith(".SA")]
    print(f"Scanner DIDI+ADX+BB | {len(uni)} ativos | ultimos {a.days} candle(s)\n")

    hits = scan(uni, a.days, batch=getattr(a,"batch",True), chunk=a.chunk)
    hits.sort(key=lambda h:(not h["forming"], h["market"], h["ticker"]))

    print("\n"+"="*60)
    if not hits:
        print("  Nenhum ativo disparou os 3 criterios no periodo.")
    else:
        print(f"  {len(hits)} sinal(is) encontrado(s):\n")
        print(f"  {'ATIVO':<12}{'MERC':<5}{'DATA':<12}{'STATUS':<12}{'PRECO':>8}{'STOP':>8}{'R%':>6}{'VOL(Mi)':>9}{'DIDI':>6}{'ADX':>6}")
        for h in hits:
            st = "EM FORMACAO" if h["forming"] else "fechado"
            da = f"-{h['didi_ago']}d" if h['didi_ago'] is not None else "?"
            aa = f"-{h['adx_ago']}d" if h['adx_ago'] is not None else "?"
            print(f"  {h['ticker']:<12}{h['market']:<5}{str(h['date']):<12}{st:<12}"
                  f"{h['close']:>8}{h['stop']:>8}{h['r_pct']:>6}{h['vol_fin_mi']:>9}{da:>6}{aa:>6}")
    print(f"\n  Relatorio: {a.out}")
    print("="*60)

    # CSV para o TradeDesk Pro
    csv_path = a.out.replace(".html", ".csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f, delimiter=";")
        wr.writerow(["Ticker","Mercado","Data","Status","Preco","Stop",
                     "R_pct","Vol_Financeiro_Mi","DIDI_dias","ADX_dias"])
        for h in hits:
            wr.writerow([h["ticker"], h["market"], h["date"],
                         "em_formacao" if h["forming"] else "fechado",
                         f"{h['close']:.2f}".replace(".",","),
                         f"{h['stop']:.2f}".replace(".",","),
                         f"{h['r_pct']:.2f}".replace(".",","),
                         f"{h['vol_fin_mi']:.1f}".replace(".",","),
                         h["didi_ago"] if h["didi_ago"] is not None else "",
                         h["adx_ago"] if h["adx_ago"] is not None else ""])
    print(f"  CSV: {csv_path}")

    # HTML
    rows=""
    for h in hits:
        forming = h["forming"]
        badge = ("<span style='background:#f9a825;color:#fff;padding:2px 8px;border-radius:10px;font-size:11px'>em formação</span>"
                 if forming else
                 "<span style='background:#2E7D4F;color:#fff;padding:2px 8px;border-radius:10px;font-size:11px'>fechado</span>")
        da = f"há {h['didi_ago']}d" if h['didi_ago'] is not None else "—"
        aa = f"há {h['adx_ago']}d" if h['adx_ago'] is not None else "—"
        rows+=(f"<tr><td style='font-weight:600'>{h['ticker'].replace('.SA','')}</td>"
               f"<td>{h['market']}</td><td>{h['date']}</td><td>{badge}</td>"
               f"<td style='text-align:right'>{h['close']}</td>"
               f"<td style='text-align:right'>{h['stop']}</td>"
               f"<td style='text-align:right'>{h['r_pct']}%</td>"
               f"<td style='text-align:right'>{h['vol_fin_mi']}</td>"
               f"<td style='text-align:right'>{da}</td>"
               f"<td style='text-align:right'>{aa}</td></tr>")
    today=datetime.date.today().strftime("%Y-%m-%d")
    n=len(hits)
    html=f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Scanner DIDI+ADX+BB</title>
    <style>body{{font-family:'Segoe UI',Arial;max-width:820px;margin:auto;padding:28px;color:#222}}
    h2{{color:#1A4731;border-bottom:3px solid #2E7D4F;padding-bottom:10px}}
    table{{width:100%;border-collapse:collapse;font-size:14px;margin-top:8px}}
    th{{background:#1A4731;color:#fff;padding:9px;text-align:right}}th:first-child,th:nth-child(2),th:nth-child(3),th:nth-child(4){{text-align:left}}
    td{{padding:8px 9px;border-bottom:1px solid #eee}} tbody tr:hover{{background:#f5f9f6}}</style></head><body>
    <h2>Scanner de entrada — DIDI + ADX + BB</h2>
    <p style="font-size:13px;color:#666">{n} sinal(is) · gerado em {today} · grafico diario.
    <b>Em formação</b> = candle de hoje ainda mexendo (pode mudar até o fechamento). <b>Fechado</b> = pregão já encerrado.</p>
    <table><thead><tr><th>Ativo</th><th>Mercado</th><th>Data</th><th>Status</th>
    <th>Preço</th><th>Stop (mín.)</th><th>R%</th><th>Vol R$Mi</th><th>DIDI</th><th>ADX</th></tr></thead><tbody>{rows}</tbody></table>
    <p style="font-size:12px;color:#888;margin-top:16px">Stop = mínima do candle de sinal. R% = distância do preço ao stop, em % (quanto menor, mais colado o stop).
    Os sinais "em formação" devem ser reconfirmados no fechamento do pregão.</p>
    <p style="font-size:11px;color:#aaa">Sinais técnicos para análise própria. Não é recomendação de investimento.</p></body></html>"""
    html = html.replace("<body>", "<body>"+hs.painel_html(), 1)  # [humor_sp500] painel injetado
    open(a.out,"w",encoding="utf-8").write(html)

if __name__=="__main__":
    main()
