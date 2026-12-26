#!/usr/bin/env python3
"""
LEITURA DO DIARIO para os ativos que deram gatilho no semanal (scanner_semanal_rapf.py).
Nao filtra ninguem: mostra o diario de cada um e ordena por quem tem ENTRADA PELO DIDI.

  DIDI      as mesmas regras da aba do DIDI: MA3 cruzou a MA8 (ate 10 pregoes; mais de 5 = cruzamento
            antigo), Bollinger 8,2 abrindo, ADX 8 comprado e subindo, candle verde ou vermelho de alta
  FIGURAS   reversao (figuras_reversao.py) e consolidacao (scanner_consolidacao.py), so para leitura
"""
import numpy as np, pandas as pd

JANELA_HIST = 7                 # pregoes que o historico olha para tras (a rodada pode ser so no fim de semana)
RECENTE = 3                     # entrada do DIDI de ate 3 pregoes atras ainda aparece em segundo
N_GRAF, N_MAX = 110, 190        # pregoes no grafico; cresce ate N_MAX para caber a figura inteira
NOMES = {"DUPLO_FUNDO": "W (duplo fundo)", "TRES_RIOS": "3 rios", "OCO_INVERTIDO": "OCO invertido",
         "DUPLO_TOPO": "M (duplo topo)", "TRES_MONTANHAS": "3 montanhas", "OCO": "OCO",
         "BANDEIRA": "bandeira", "FLAMULA": "flâmula", "CUNHA": "cunha", "RETANGULO": "retângulo",
         "TRIANGULO_SIM": "triângulo simétrico", "TRIANGULO_ASC": "triângulo ascendente",
         "TRIANGULO_DESC": "triângulo descendente"}
GRUPO = {"entrada": 0, "recente": 1, "radar": 2, "nao": 3}


def _pivo(l, i, k=3):
    """Ultimo fundo 3x3 ja confirmado no candle i: o stop da aba do DIDI."""
    for j in range(i-k, k-1, -1):
        if l[j] == l[j-k:j+k+1].min(): return float(l[j])
    return None


def executa(n, d, aberto=False):
    """O que aconteceu com a ordem do DIDI (compra stop 1 centavo acima da maxima do candle do sinal, valida SO no candle seguinte).
    d = candles com o ultimo podendo estar aberto. ordem: aguardando | ativada | venceu | cancelada (abriu abaixo do stop).
    Se abriu acima da ordem, a compra sai na abertura e os alvos sao refeitos a partir dela."""
    i = int(d.index.get_loc(pd.Timestamp(n["data"]))) + 1
    if i >= len(d): return {**n, "ordem": "aguardando"}
    o, h = float(d["Open"].iloc[i]), float(d["High"].iloc[i]); fmt = "%Y-%m-%d %H:%M" if " " in n["data"] else "%Y-%m-%d"
    if o <= n["stop"]: return {**n, "ordem": "cancelada"}
    if h < n["entrada"]: return {**n, "ordem": "aguardando" if aberto and i == len(d)-1 else "venceu"}
    r = {**n, "ordem": "ativada", "exec_data": d.index[i].strftime(fmt), "stop_tocado": bool((d["Low"].iloc[i:] <= n["stop"]).any())}
    if o > n["entrada"]:
        q = o - n["stop"]; r.update(gap=True, entrada=round(o, 2), alvo2=round(o+2*q, 2), alvo3=round(o+3*q, 2), r_pct=round(q/o*100, 1))
    return r


def desde(s, largura):
    """Ha quantos candles, contando do ultimo (0 = nele mesmo), cada parte do DIDI esta como esta:
      didi  cima: a MM3 cruzou a MM8 para cima ha X | baixo: cruzou para baixo ha X
      bb    abrindo: a banda comecou a abrir ha X    | fechando: comecou a fechar ha X
      adx   subindo: virou para cima ha X            | caindo: virou para baixo ha X   (di = DI+ acima do DI-)"""
    def corrida(v):                                    # candles seguidos iguais ao ultimo, menos 1
        k = 0
        while k+1 < len(v) and v[-2-k] == v[-1]: k += 1
        return k
    x, w, a = s["didi3"].values, np.asarray(largura, float), s["adx"].values
    cima, abre, sobe = (x > 0)[1:], (w[1:] > w[:-1]), (a[1:] > a[:-1])
    return {"didi": {"lado": "cima" if cima[-1] else "baixo", "ha": corrida(cima)},
            "bb": {"lado": "abrindo" if abre[-1] else "fechando", "ha": corrida(abre)},
            "adx": {"lado": "subindo" if sobe[-1] else "caindo", "ha": corrida(sobe), "di": bool(s["dip"].values[-1] > s["dim"].values[-1])}}


def forca(c, adx, i):
    """Os numeros da aba do DIDI, no candle i contra o anterior:
      bb   quanto a largura relativa da Bollinger 8,2 (banda de cima - de baixo) / media cresceu, em %
      adx  nivel do ADX 8 | pts  quantos pontos ele andou"""
    w = (4*c.rolling(8).std()/c.rolling(8).mean()).values; a = adx.values.astype(float)
    ok = lambda *v: all(np.isfinite(x) for x in v)
    return {"bb": round(float(w[i]/w[i-1]-1)*100, 1) if ok(w[i], w[i-1]) and w[i-1] > 0 else None,
            "adx": round(float(a[i]), 1) if ok(a[i]) else None, "pts": round(float(a[i]-a[i-1]), 1) if ok(a[i], a[i-1]) else None}


def didi(d, fmt="%Y-%m-%d", janela=JANELA_HIST):
    """Situacao do DIDI no ultimo candle + series para desenhar. Serve para qualquer tempo grafico."""
    import bt_engine as bt
    d = d.tail(600); c = d["Close"]; n = len(d)
    s = bt.compute_signals_windowed(d, didi_window=10, adx_window=3, vermelho_alta=True)
    b = {k: s[k].fillna(False).values.astype(bool) for k in ("signal_win", "radar", "didi_cross", "adx_comprado", "adx_rising_today", "bb_trigger", "candle_verde", "candle_vermelho_alta", "didi_recent", "didi_ok_hoje")}
    ha = next((k for k in range(RECENTE+1) if b["signal_win"][n-1-k]), None)
    st = "entrada" if ha == 0 else "recente" if ha is not None else "radar" if b["radar"][-1] else "nao"
    cruz = lambda i: next((k for k in range(11) if b["didi_cross"][i-k]), None)
    if st == "radar":            # mesma exigencia da aba do DIDI: cruzamento novo e preco acima da MME70 subindo
        e70 = c.ewm(span=70, adjust=False).mean().values
        if (cruz(n-1) is None or cruz(n-1) > 5) or not (c.iloc[-1] >= e70[-1] and (e70[-1]/e70[-6]-1)*100 > 0.15): st = "nao"
    i = n-1-(ha or 0); r = {"estado": st, "ha": ha, "cruz_ha": cruz(i),
         "ok": {"didi": bool(b["didi_recent"][-1] and b["didi_ok_hoje"][-1]), "adx": bool(b["adx_comprado"][-1] and b["adx_rising_today"][-1]),
                "bb": bool(b["bb_trigger"][-1]), "candle": bool(b["candle_verde"][-1] or b["candle_vermelho_alta"][-1])}}
    r["desde"] = desde(s, bt.bollinger_width(c).values)
    r["forca"] = forca(c, s["adx"], n-1)
    if ha: r["forca_ent"] = forca(c, s["adx"], i)       # entrada de candles atras: a forca que tinha naquele candle
    low, high = d["Low"].values.astype(float), d["High"].values.astype(float)
    def niveis(j):               # compra stop 1 centavo acima da maxima do candle do DIDI; stop 1 centavo abaixo do ultimo fundo
        ent = round(float(high[j]) + 0.01, 2); sup = _pivo(low, j)
        if sup is None or sup >= float(c.iloc[j]): return None
        sup = round(sup - 0.01, 2); q = ent - sup
        return {"data": d.index[j].strftime(fmt), "entrada": ent, "stop": sup, "fech": round(float(c.iloc[j]), 2), "max": round(float(high[j]), 2),
                "alvo2": round(ent+2*q, 2), "alvo3": round(ent+3*q, 2), "r_pct": round(q/ent*100, 1)}
    if ha is not None and niveis(i): r["niveis"] = niveis(i)
    # todas as entradas dos ultimos pregoes, da mais velha para a mais nova: e daqui que sai o historico
    r["_ent"] = [v for v in (niveis(j) for j in range(max(0, n-janela), n) if b["signal_win"][j]) if v]
    m = {k: bt.sma(c, k) for k in (3, 8, 20)}; sd = c.rolling(8).std()
    r["_s"] = {"m3": m[3], "m8": m[8], "m20": m[20], "bs": m[8]+2*sd, "bi": m[8]-2*sd, "dc": (m[3]/m[8]-1)*100, "dl": (m[20]/m[8]-1)*100,
               "adx": s["adx"], "dip": s["dip"], "dim": s["dim"]}
    return r


def figuras(d, esc=1.0, co=None):
    """Figuras vivas no ultimo candle. Pontos em indice absoluto de d. esc < 1 = tolerancias menores (intradiario)."""
    import figuras_reversao as fr
    if co is None: import scanner_consolidacao as co
    n = len(d); h, l, c = (d[k].values.astype(float) for k in ("High", "Low", "Close")); z = max(0, n-260); out = []
    for lado, f in fr.ativas_hoje(h[z:], l[z:], c[z:], esc=esc).items():
        if not f: continue
        p = [q+z for q in f["piv"]]; topo0 = lado == "venda"          # venda comeca num topo, compra num fundo
        out.append({"nome": NOMES[f["tipo"]], "lado": lado, "estado": f["estado"], "ha": f.get("ha"), "tipo": "reversao",
                    "nivel": round(float(f["pescoco"]), 2), "dist": round((f["pescoco"]/c[-1]-1)*100, 1),
                    "pts": [[q, round(float((h if (k % 2 == 0) == topo0 else l)[q]), 2)] for k, q in enumerate(p)]})
    x = co.avalia(d)
    if x:
        s = n - co.SPARK + x["x_ini"]; L = len(x["linha_sup"]); romp = x["status"] == "ROMPEU"
        out.append({"nome": NOMES.get(x["tipo"], x["tipo"].lower()), "lado": "compra", "estado": "ROMPEU" if romp else "FORMANDO", "ha": 0 if romp else None,
                    "tipo": "consolidacao", "nivel": x["gatilho"], "dist": round((x["gatilho"]/c[-1]-1)*100, 1),
                    "sup": [[s, x["linha_sup"][0]], [s+L-1, x["linha_sup"][-1]]], "inf": [[s, x["linha_inf"][0]], [s+L-1, x["linha_inf"][-1]]]})
    return out


def monta(d, S, F, fmt="%Y-%m-%d"):
    """Series para os dois graficos (setup do DIDI; medias de 9, 21 e 50 com figuras). Ajusta F para o inicio do grafico."""
    from scanner_semanal_rapf import ema
    n = len(d); com = [p[0] for f in F for p in f.get("pts", []) + f.get("sup", [])]
    ini = max(0, n-N_MAX, min([n-N_GRAF] + [k-4 for k in com])); c = d["Close"]
    rr = lambda v, k=2: None if not np.isfinite(v) else round(float(v), k)
    for f in F:
        for k in ("pts", "sup", "inf"):
            if k in f: f[k] = [[p-ini, v] for p, v in f[k]]
    serie = lambda s, k=2: [rr(v, k) for v in s.reindex(d.index[ini:]).values.astype(float)]
    return {"d": [x.strftime(fmt) for x in d.index[ini:]],
            **{k: serie(d[v]) for k, v in (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close"))},
            **{f"e{k}": [rr(v) for v in ema(c, k)[ini:]] for k in (9, 21, 50)},
            **{k: serie(v, 3 if k in ("dc", "dl") else 1 if k in ("adx", "dip", "dim") else 2) for k, v in S.items()}}


def antecipou(d, data, mercado, gatilhos=(), hoje=None):
    """A entrada do DIDI de 'data' saiu com a semana ainda ABERTA e o candle semanal, montado ate aquele fechamento, ja dava RAPF/9.1?
    Devolve None ou {setups, sexta, semana: aberta | sim | nao} (sim/nao = a semana fechou com ou sem o gatilho).
    BACKTEST teste_semana_formando.py: 341 compras, +0,28R, contra +0,38R com a semana fechada. 89% das semanas confirmaram
    (+0,38R); nas outras, -0,59R."""
    import scanner_semanal_rapf as W
    hoje = pd.Timestamp(hoje) if hoje is not None else pd.Timestamp.today().normalize()
    t = pd.Timestamp(data); k = int(d.index.get_loc(t)); sexta = (t + pd.Timedelta(days=(4-t.weekday()) % 7)).normalize()
    fechada = W._semana_fechada(sexta, mercado, hoje)
    if fechada and (k == len(d)-1 or d.index[k+1] > sexta): return None                  # ultimo pregao da semana: e o caso da regra
    w = W.semanal(d.iloc[:k+1]); s = W.sinal_em(w, len(w)-1, W.medias(w))
    if s is None: return None
    lab = sexta.strftime("%Y-%m-%d")
    return {"setups": s["setups"], "sexta": lab, "semana": "aberta" if not fechada else "sim" if any(g["data_sinal"] == lab for g in gatilhos) else "nao"}


def avalia(d, mercado, gatilhos=()):
    """Tudo que o card do diario precisa. d = candles diarios com historico longo.
    gatilhos = sinais semanais ja FECHADOS ({data_sinal, setups}), o mais novo primeiro."""
    d = d.dropna(subset=["Close"]); r = didi(d); S = r.pop("_s"); F = figuras(d); r["graf"] = monta(d, S, F); c = d["Close"]
    rr = lambda v, k=2: None if not np.isfinite(v) else round(float(v), k)
    # vale pela regra: entrada do DIDI entre o ultimo pregao da semana do gatilho e o fim da semana seguinte
    def dono(v):
        for g in gatilhos:
            fim = pd.Timestamp(g["data_sinal"]); ate = d.index[d.index <= fim]
            if len(ate) and ate[-1] <= pd.Timestamp(v["data"]) <= fim + pd.Timedelta(days=7): return g
    r["vale"] = bool(r.get("niveis") and dono(r["niveis"]))
    r["entradas"] = [{**v, "gatilho": g["data_sinal"], "setups": g["setups"]} for v in r.pop("_ent") if (g := dono(v))]
    r["figuras"], r["preco"], r["candle"] = F, rr(c.iloc[-1]), d.index[-1].strftime("%Y-%m-%d")
    try:
        from registro_sinais import _mercado_fechado, _agora_brt
        r["aberto"] = bool(r["candle"] == _agora_brt().strftime("%Y-%m-%d") and not _mercado_fechado(mercado))
    except Exception: r["aberto"] = False
    r["antecipada"] = antecipou(d, r["niveis"]["data"], mercado, gatilhos) if r.get("niveis") and not r["vale"] else None
    # para o historico, so a do ultimo candle: olhar para tras so acharia as semanas que confirmaram
    r["entrada_ant"] = {**r["niveis"], "gatilho": r["antecipada"]["sexta"], "setups": r["antecipada"]["setups"]} if r["antecipada"] and r["niveis"]["data"] == r["candle"] else None
    if r.get("niveis"): r["niveis"] = executa(r["niveis"], d, r["aberto"])
    return r


def grupo(x):
    """Ordem pedida em 26/12/2026 (serve para o diario e para o 1h). DIDI cruzado para cima e ADX subindo e comprado, e:
      1  a Bollinger comecou a abrir no ultimo candle
      2  a Bollinger ja vinha abrindo e o ADX virou para cima no ultimo candle
      3  todos os outros
    E ordem de leitura. No backtest (teste_semanal_grupos.py) o 1 rendeu +0,24R, o 2 +0,37R e as entradas do 3 +0,48R:
    diferencas que podem ser acaso, mas nada indica que o 1 seja melhor."""
    q = x["desde"]; bb, adx = q["bb"], q["adx"]
    if q["didi"]["lado"] != "cima" or bb["lado"] != "abrindo" or adx["lado"] != "subindo" or not x["ok"]["adx"]: return 3
    return 1 if bb["ha"] == 0 else 2 if adx["ha"] == 0 else 3


def ordem(x):
    """Grupo; dentro dele, entrada do DIDI no ultimo candle, entrada recente, radar (so falta o ADX), depois quem tem mais
    condicoes prontas. No empate vale a ordem do semanal (sort estavel)."""
    return (grupo(x), GRUPO[x["estado"]], x["ha"] or 0, -sum(x["ok"].values()))
