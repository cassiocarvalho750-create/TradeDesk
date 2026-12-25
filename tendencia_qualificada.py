#!/usr/bin/env python3
"""TENDENCIA QUALIFICADA — quais ativos podem ser operados (mare > onda > marola).

MENSAL (a mare: diz SE pode comprar)
  medias 9, 21 e 50 alinhadas (9 > 21 > 50) E as tres apontadas para cima.
SEMANAL (a onda: diz se a tendencia e "qualificada")
  1) topos e fundos subindo: os 2 ultimos topos e os 2 ultimos fundos
  2) medias alinhadas 9 > 21 > 50, nao precisam apontar para cima.
     Em retracao a 9 pode cruzar para baixo da 21, desde que a 21 siga acima da 50
  3) historicamente o preco respeita as medias (recua ate elas e nao perde a de 50)
DIARIO (a marola): o gatilho fica por conta de cada setup.
VENDA = espelho exato.

LIBERADO = mensal_ok E qualificada.

A mesma funcao (serie) serve ao backtest e ao scanner. So usa candle FECHADO:
a semana vale a partir do sabado e o mes a partir do dia 1o do mes seguinte.
"""
import numpy as np
import pandas as pd

MEDIAS = (9, 21, 50)
PIVO = 5               # semanas de cada lado do pivo (leitura tolerante)
TOL_TOQUE = 1.005      # encosta na media com ate 0,5% de folga
JAN_RESP = 60          # semanas olhadas para medir o respeito as medias
MIN_TOQUES = 4
TX_RESP = 0.70
MIN_SEMANAS = 70
MIN_MESES = 50         # sem 50 meses fechados nao existe media de 50 no mensal


def _ema(s, n): return s.ewm(span=n, adjust=False).mean()


def _pivos_no_tempo(h, l, k):
    """Os 2 ultimos topos e fundos CONHECIDOS em cada barra. O pivo j so aparece
    em j+k. A alternancia (topo, fundo, topo...) e resolvida barra a barra: o que
    acontece depois nunca apaga um pivo que ja era visivel."""
    n = len(h); seq = []; out = []
    for i in range(n):
        j = i - k
        if j >= k:
            novos = []
            if h[j] >= h[j-k:j+k+1].max(): novos.append("T")
            if l[j] <= l[j-k:j+k+1].min(): novos.append("F")
            for t in novos:
                if seq and seq[-1][1] == t:
                    a = seq[-1][0]
                    if (t == "T" and h[j] > h[a]) or (t == "F" and l[j] < l[a]): seq[-1] = (j, t)
                else: seq.append((j, t))
        T = [a for a, t in seq[-5:] if t == "T"][-2:]
        F = [a for a, t in seq[-5:] if t == "F"][-2:]
        out.append((T, F))
    return out


PIVO_MES = 3           # meses de cada lado do pivo mensal (so para a etiqueta)


def estrutura_mensal(d):
    """ETIQUETA, nao filtro: como estao os topos e fundos do mensal em cada mes FECHADO.
      subindo  os 2 ultimos topos e os 2 ultimos fundos sobem
      caindo   os 2 ultimos topos e os 2 ultimos fundos caem
      rompeu   sem essa ordem, mas o mes fechou acima do ultimo topo
      perdeu   sem essa ordem, e o mes fechou abaixo do ultimo fundo
      lateral  sem essa ordem, e o preco segue entre o ultimo fundo e o ultimo topo
      poucos   ainda nao ha 2 topos e 2 fundos confirmados"""
    m = d.resample("ME").agg({"High":"max","Low":"min","Close":"last"}).dropna()
    h, l, c = (m[x].values.astype(float) for x in ("High","Low","Close")); out = []
    for i, (T, F) in enumerate(_pivos_no_tempo(h, l, PIVO_MES)):
        if len(T) < 2 or len(F) < 2: out.append("poucos"); continue
        t1, t2, f1, f2 = h[T[0]], h[T[1]], l[F[0]], l[F[1]]
        if t2 > t1 and f2 > f1 and c[i] >= f2: out.append("subindo")
        elif t2 < t1 and f2 < f1 and c[i] <= t2: out.append("caindo")
        elif c[i] > t2: out.append("rompeu")
        elif c[i] < f2: out.append("perdeu")
        else: out.append("lateral")
    return pd.Series(out, index=m.index + pd.Timedelta(days=1), dtype=object)


# FORCA DA TENDENCIA LONGA (0 a 100): ordena os sinais de compra, NAO filtra.
# Regua: decis de cada medida nos sinais de RAPF e 9.1 do backtest (nov/2020 a set/2026).
REGUA_FORCA = {
    "alta12":  [-0.1315, 0.1156, 0.1826, 0.2536, 0.3213, 0.3981, 0.4921, 0.6318, 0.8351, 1.3268, 46.6758],  # alta em 12 meses
    "mensal9": [-0.0804, 0.0203, 0.0355, 0.0502, 0.0642, 0.0802, 0.0964, 0.1198, 0.1525, 0.2112, 0.7505],   # preco vs MME9 mensal
    "sem50":   [-0.0311, 0.0440, 0.0652, 0.0846, 0.1060, 0.1274, 0.1523, 0.1879, 0.2359, 0.3356, 1.2201],   # preco vs MME50 semanal
    "abertura":[0.0018, 0.0381, 0.0488, 0.0620, 0.0753, 0.0867, 0.0997, 0.1184, 0.1457, 0.1966, 0.4389],    # MME21 vs MME50 semanal
    "dia200":  [-0.0579, 0.0297, 0.0508, 0.0679, 0.0871, 0.1076, 0.1296, 0.1611, 0.2035, 0.2920, 1.1270]}   # preco vs MME200 diaria


def forca(d):
    """Nota de 0 a 100 e as 5 medidas que a formam (em %), com o candle mais recente de d.
    Desempata dentro de cada faixa do topo (topo10). Vantagem fraca: em dias com 3+ sinais o RAPF
    fez +0,24R na metade forte e +0,04R na fraca, mas isso NAO resiste ao desconto por testar 70
    medidas (teste_ordem.py) nem se repete nos ativos barrados. No 9.1 a diferenca pode ser acaso."""
    c = d["Close"]; m = c.resample("ME").last().dropna(); w = c.resample("W-FRI").last().dropna(); p = float(c.iloc[-1])
    if len(m) < 14 or len(w) < 60 or len(c) < 220: return None
    w50 = _ema(w, 50).iloc[-1]
    x = {"alta12": p/m.iloc[-13]-1, "mensal9": p/_ema(m, 9).iloc[-1]-1, "sem50": p/w50-1,
         "abertura": _ema(w, 21).iloc[-1]/w50-1, "dia200": p/_ema(c, 200).iloc[-1]-1}
    if not all(np.isfinite(v) for v in x.values()): return None
    nota = np.mean([np.interp(v, REGUA_FORCA[k], range(0, 101, 10)) for k, v in x.items()])
    return {"nota": int(round(float(nota))), **{k: round(float(v)*100, 1) for k, v in x.items()}}


FAIXAS_TOPO = (21, 63)   # pregoes: ate 1 mes, de 1 a 3 meses, mais de 3 meses


def topo10(d):
    """Ha quantos pregoes foi o topo mais alto do historico (10 anos). ORDENA, nao filtra.
    RAPF liberado, 1.963 sinais (teste_ordem2.py): ate 21 pregoes +0,01R | 22 a 63 +0,15R |
    mais de 63 +0,40R. Unica das 70 medidas que passou no desconto por tentativas (p 0,04).
    No 9.1 nenhuma passou. Cuidado: a cesta so tem empresas que existem hoje, o que favorece
    quem caiu e voltou."""
    h = d["High"].values.astype(float); p = int(np.nanargmax(h)); n = len(h) - 1 - p
    return {"pregoes": n, "data": d.index[p].strftime("%Y-%m-%d"), "faixa": sum(n > k for k in FAIXAS_TOPO),
            "dist": round((float(d["Close"].iloc[-1])/h[p] - 1)*100, 1)}


def serie(d, lado="compra"):
    """Diagnostico para todos os pregoes de d (diario). None se faltar historico."""
    sg = 1 if lado == "compra" else -1
    w = d.resample("W-FRI").agg({"High":"max","Low":"min","Close":"last"}).dropna()
    if len(w) < MIN_SEMANAS: return None
    h, l, c = (w[x].values.astype(float) for x in ("High","Low","Close"))
    e9, e21, e50 = (_ema(w["Close"], n).values for n in MEDIAS)
    nw = len(c)

    p1 = np.zeros(nw, bool)
    for i, (T, F) in enumerate(_pivos_no_tempo(h, l, PIVO)):
        if len(T) == 2 and len(F) == 2:
            p1[i] = sg*(h[T[1]]-h[T[0]]) > 0 and sg*(l[F[1]]-l[F[0]]) > 0

    base = sg*(e21-e50) > 0
    plena = base & (sg*(e9-e21) > 0)
    parcial = base & ~plena

    # toque: o preco vinha do lado certo da 9 e foi busca-la
    ext = l if sg > 0 else h
    def encosta(m): return (l <= m*TOL_TOQUE) if sg > 0 else (h >= m/TOL_TOQUE)
    antes = np.r_[False, (sg*(c-e9) > 0)[:-1]]
    toque = encosta(e9) & antes
    resp = toque & (sg*(c-e50) > 0)
    prof = np.where(encosta(e50), MEDIAS[2], np.where(encosta(e21), MEDIAS[1], MEDIAS[0]))
    nt = pd.Series(toque.astype(int)).rolling(JAN_RESP, min_periods=1).sum().values
    ok = pd.Series(resp.astype(int)).rolling(JAN_RESP, min_periods=1).sum().values
    taxa = np.where(nt >= MIN_TOQUES, ok/np.maximum(nt, 1), 0.0)
    p3 = taxa >= TX_RESP
    cont = np.vstack([pd.Series((toque & (prof == m)).astype(int)).rolling(JAN_RESP, min_periods=1).sum().values
                      for m in MEDIAS])
    parada = np.where(nt >= MIN_TOQUES, np.array(MEDIAS)[cont.argmax(axis=0)], 0)
    # onde esta apoiado AGORA: media mais funda encostada nas 2 ultimas semanas
    agora = np.where(encosta(e9), prof, 0)
    agora = np.maximum(agora, np.r_[0, agora[:-1]])

    est = pd.DataFrame({"p1_topos_fundos": p1,
        "p2_medias": np.where(plena, "plena", np.where(parcial, "retracao", "nao")),
        "p3_respeita": p3, "qualificada": p1 & base & p3,
        "respeito_pct": np.round(taxa*100).astype(int), "respeito_toques": nt.astype(int),
        "media_parada": parada, "apoio_agora": agora}, index=w.index + pd.Timedelta(days=1))

    m = d["Close"].resample("ME").last().dropna()
    em = [_ema(m, n) for n in MEDIAS]
    alin = (sg*(em[0]-em[1]) > 0) & (sg*(em[1]-em[2]) > 0)
    apont = np.logical_and.reduce([(sg*x.diff() > 0).values for x in em])
    tem = np.arange(1, len(m)+1) >= MIN_MESES
    me = pd.DataFrame({"mensal_alinhado": alin.values & tem, "mensal_apontado": apont & tem,
                       "mensal_hist": tem}, index=m.index + pd.Timedelta(days=1))

    dias = d.index.union([d.index[-1] + pd.Timedelta(days=x) for x in range(1, 5)])
    out = est.reindex(dias, method="ffill").join(me.reindex(dias, method="ffill"))
    for k in ("p1_topos_fundos","p3_respeita","qualificada","mensal_alinhado","mensal_apontado","mensal_hist"):
        out[k] = out[k].eq(True)
    out["mensal_tf"] = estrutura_mensal(d).reindex(dias, method="ffill")
    out["mensal_ok"] = out.mensal_alinhado & out.mensal_apontado
    out["liberado"] = out.mensal_ok & out.qualificada
    return out


def avalia(d, lado="compra", hoje=None):
    """Estado valido hoje (dict) ou None. hoje: data da rodada; sabado e domingo
    ja enxergam a semana que fechou na sexta."""
    s = serie(d, lado)
    if s is None: return None
    ref = pd.Timestamp(hoje) if hoje is not None else pd.Timestamp.today().normalize()
    s = s.loc[:max(ref, d.index[-1])]
    r = s.iloc[-1].to_dict()
    for k, v in r.items():
        if isinstance(v, (bool, np.bool_)): r[k] = bool(v)
        elif isinstance(v, (int, float, np.integer, np.floating)): r[k] = None if v != v else int(v)
    r["media_parada"] = r["media_parada"] or None
    r["apoio_agora"] = r["apoio_agora"] or None
    return r
