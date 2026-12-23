#!/usr/bin/env python3
"""
============================================================================
SCANNER CONFLUENCIA — ordem de prioridade definida pelo usuario (dez/2026)
============================================================================
Le os paineis que os outros scanners acabaram de gerar (DIDI diario, figuras
de consolidacao, Qullamaggie), baixa o diario SO dos candidatos para checar o
contexto, e roda o 4h SO nos que passaram — por isso e rapido.

CRITERIOS
  1  fechamento acima da EMA200 no diario
  2  retracao: a minima encostou (ate 0,5%) na EMA20 ou na EMA50 em algum dos
     ultimos 10 pregoes
  3  MME70 inclinada para cima (mesma regra do card do DIDI: +0,15% em 5 candles)
  4  rompendo uma figura de consolidacao (status ROMPEU no radar de figuras)
  5  setup DIDI de compra no diario (BB abrindo + DIDI comprado + ADX comprado)
  6  no 4h: setup do DIDI (cruzamento na janela de 5 candles e MM3 ainda acima
     da MM8) + ADX comprado e subindo contra 3 candles + Bollinger que abriu em
     algum dos ultimos 3 candles. Avaliado no candle de 4h em formacao.
  7  figura de consolidacao em andamento (status EM_FORMACAO)

ESTRELAS (1, 2 e 3 sao obrigatorios em todas)
  ★★★★  4 + 5 + 6          rompendo a figura, DIDI no diario e 4h confirmando
  ★★★   4 + 6              rompendo a figura e 4h, sem o DIDI
  ★★    4 + 5   (sem o 6)  rompendo a figura e DIDI, 4h nao confirma
        7 + 5 + 6          figura em andamento, DIDI e 4h
  ★     7 + 5              figura em andamento e DIDI
        7 + 6              figura em andamento e 4h, sem DIDI
        5 (sem figura)     so o DIDI, marcado como "sem figura"

O Qullamaggie nao conta mais para as estrelas; vira apenas etiqueta.
Gera painel_confluencia.json.
============================================================================
"""
import argparse, datetime, json, os
import numpy as np, pandas as pd

RETR_JAN = 10      # pregoes para a retracao (criterio 2)
RETR_TOL = 1.005   # a minima tem que chegar a 0,5% da media
INCL_LIM = 0.15    # inclinacao da MME70 em 5 candles (igual ao card do DIDI)


def _le(nome):
    """Painel da raiz (recem gerado) ou de docs/ como reserva."""
    dr = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(dr, nome), os.path.join(dr, "docs", nome)):
        try:
            with open(p, encoding="utf-8") as f:
                return (json.load(f) or {}).get("ativos", []) or []
        except Exception:
            continue
    return []


def norm(tk): return (tk or "").replace(".SA", "").upper()


def contexto_diario(d):
    """Criterios 1, 2 e 3 no ultimo candle. Devolve dict ou None."""
    c = d["Close"]; l = d["Low"]
    if len(d) < 210: return None
    e20 = c.ewm(span=20, adjust=False).mean()
    e50 = c.ewm(span=50, adjust=False).mean()
    e70 = c.ewm(span=70, adjust=False).mean()
    e200 = c.ewm(span=200, adjust=False).mean()
    i = len(d) - 1
    c1 = bool(c.iloc[i] > e200.iloc[i])
    # criterio 2: encostou na EMA20 ou EMA50 nos ultimos RETR_JAN pregoes
    retr_ma = None; retr_dias = None
    for k in range(RETR_JAN):
        j = i - k
        if j < 1: break
        if l.iloc[j] <= e20.iloc[j]*RETR_TOL or l.iloc[j] <= e50.iloc[j]*RETR_TOL:
            retr_ma = 50 if l.iloc[j] <= e50.iloc[j]*RETR_TOL else 20
            retr_dias = k; break
    c2 = retr_ma is not None
    var70 = (e70.iloc[i]/e70.iloc[i-5] - 1.0)*100.0 if i >= 75 else np.nan
    c3 = bool(np.isfinite(var70) and var70 > INCL_LIM)
    return {"c1": c1, "c2": c2, "c3": c3, "data_pregao": d.index[i].strftime("%Y-%m-%d"),
            "retr_ma": retr_ma, "retr_dias": retr_dias,
            "close": round(float(c.iloc[i]), 2),
            "ema20": round(float(e20.iloc[i]), 2), "ema50": round(float(e50.iloc[i]), 2),
            "ema70": round(float(e70.iloc[i]), 2), "ema200": round(float(e200.iloc[i]), 2),
            "dist_ema200": round((float(c.iloc[i])/float(e200.iloc[i]) - 1)*100, 1),
            "incl_ema70": round(float(var70), 2) if np.isfinite(var70) else None,
            "o": [round(float(v), 2) for v in d["Open"].values[-45:]],
            "h": [round(float(v), 2) for v in d["High"].values[-45:]],
            "l": [round(float(v), 2) for v in d["Low"].values[-45:]],
            "c": [round(float(v), 2) for v in d["Close"].values[-45:]],
            "e20s": [round(float(v), 2) for v in e20.values[-45:]],
            "e50s": [round(float(v), 2) for v in e50.values[-45:]]}


def checa_4h(d4):
    """Criterio 6: SETUP DO DIDI no grafico de 4h, no candle atual (em formacao),
    com duas folgas definidas pelo usuario (dez/2026) para o criterio nao piscar
    de candle em candle:
      DIDI  — setup completo: a MM3 cruzou a MM8 para cima nos ultimos 5 candles
              de 4h e continua acima dela, sem encolher
      ADX   — comprado (DI+ acima do DI- e ADX >= DI-) e SUBINDO contra 3 candles
              atras (em vez de so contra o candle anterior)
      BB    — a banda abriu em algum dos ultimos 3 candles (em vez de so neste)
    """
    import bt_engine as bt
    if d4 is None or len(d4) < 80: return None
    try:
        s = bt.compute_signals_windowed(d4, didi_window=5, adx_window=3)
    except Exception:
        return None
    i = len(s) - 1
    didi = bool(s["didi_recent"].iloc[i] and s["didi_ok_hoje"].iloc[i])
    adx_comp = bool(s["adx_comprado"].iloc[i])
    adx_sobe = bool(float(s["adx"].iloc[i]) > float(s["adx"].iloc[i-3])) if i >= 3 else False
    bb = bool(s["bb_trigger"].iloc[max(0, i-2):i+1].any())
    return {"ok": bool(didi and adx_comp and adx_sobe and bb),
            "didi": didi, "adx": bool(adx_comp and adx_sobe), "bb": bb,
            "adx_comp": adx_comp, "adx_sobe": adx_sobe,
            "nivel_adx": round(float(s["adx"].iloc[i]), 1),
            "data": s.index[i].strftime("%d/%m %Hh")}


def estrelas(rompe, forma, didi, h4):
    if rompe and didi and h4: return 4, "4+5+6"
    if rompe and h4:          return 3, "4+6"
    if rompe and didi:        return 2, "4+5"
    if forma and didi and h4: return 2, "7+5+6"
    if forma and didi:        return 1, "7+5"
    if forma and h4:          return 1, "7+6"
    if didi:                  return 1, "5 (sem figura)"
    return 0, ""


def main():
    import scanner as sc
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunk", type=int, default=60)
    ap.add_argument("--sem-4h", action="store_true", help="pula o criterio 6 (teste)")
    a = ap.parse_args()

    didi_ats = {norm(x["ticker"]): x for x in (_le("painel_us.json") + _le("painel_b3.json"))}
    figs     = {norm(x["ticker"]): x for x in _le("painel_consolidacao.json")}
    qulla    = {norm(x["ticker"]): x for x in _le("painel_qulla.json")}
    print(f"Confluencia | DIDI: {len(didi_ats)} | figuras: {len(figs)} | Qulla: {len(qulla)}")

    # ticker completo (com .SA quando for B3) a partir dos paineis
    cheio = {}
    for fonte in (didi_ats, figs, qulla):
        for k, x in fonte.items():
            t = x.get("ticker") or k
            # o painel do DIDI grava a B3 sem o .SA: sem isto o Yahoo nao acha o ativo
            if x.get("market") == "B3" and not t.endswith(".SA"): t += ".SA"
            cheio.setdefault(k, t)
    cand = sorted(set(didi_ats) | set(figs))
    # mensal + semanal primeiro (os paineis de origem ja vem filtrados; aqui e a garantia)
    import filtro_tendencia as ft
    _lib = set(ft.libera([cheio[k] for k in cand], "compra", "confluencia"))
    cand = [k for k in cand if cheio[k] in _lib]
    if not cand:
        print("  nenhum candidato liberado hoje: o painel sai vazio")   # grava vazio, senao a pagina repete ontem
    print(f"  candidatos: {len(cand)} — baixando o diario")

    diario = sc.fetch_batch([cheio[k] for k in cand], timeframe="1d", chunk=a.chunk)
    # o lote do Yahoo as vezes volta incompleto; sem isso o ativo sumiria da lista
    # sem reprovar em criterio nenhum. Segunda tentativa, um a um, nos que faltarem.
    faltam = [k for k in cand if diario.get(cheio[k]) is None or len(diario.get(cheio[k], [])) < 210]
    if faltam:
        print(f"  o lote nao trouxe o diario de {len(faltam)}: tentando um a um")
        for k in faltam[:150]:
            try:
                d = sc.fetch_intraday_ok(cheio[k], timeframe="1d")
                if d is not None and len(d) >= 210: diario[cheio[k]] = d
            except Exception:
                pass
    ctx = {}; sem_dado = []
    for k in cand:
        d = diario.get(cheio[k])
        if d is None or len(d) < 210: sem_dado.append(k); continue
        d = d.dropna(subset=["Close"])
        r = contexto_diario(d)
        if r: ctx[k] = r
        else: sem_dado.append(k)
    passou123 = [k for k in cand if ctx.get(k) and ctx[k]["c1"] and ctx[k]["c2"] and ctx[k]["c3"]]
    reprov = [k for k in cand if ctx.get(k) and k not in passou123]
    print(f"  passaram nos criterios 1+2+3: {len(passou123)} | reprovados: {len(reprov)}"
          + (f" | SEM DADO: {len(sem_dado)} ({', '.join(sem_dado[:8])}{'...' if len(sem_dado)>8 else ''})" if sem_dado else ""))
    if reprov:
        pc = {c: sum(1 for k in reprov if not ctx[k][c]) for c in ("c1", "c2", "c3")}
        print(f"    quem reprovou: {pc['c1']} abaixo da EMA200, {pc['c2']} sem retracao em 10 pregoes, {pc['c3']} MME70 nao subindo")

    h4 = {}
    if passou123 and not a.sem_4h:
        # o 4h vem de dados de 1h reamostrados. Com a janela padrao (730 dias) o
        # Yahoo devolve so parte dos tickers no lote e muitos ficam sem dado — o
        # que REBAIXA o ativo por um criterio que nem chegou a ser avaliado.
        # Aqui usamos 180 dias (~315 candles de 4h, de sobra para DIDI/ADX/BB),
        # lotes menores e uma segunda tentativa individual para os que faltarem.
        sc.TF_CONFIG["4h"] = ("1h", "180d", "4h")
        print(f"  baixando o 4h de {len(passou123)} ativos (180 dias de 1h)")
        d4s = sc.fetch_batch([cheio[k] for k in passou123], timeframe="4h", chunk=25)
        faltam = [k for k in passou123 if d4s.get(cheio[k]) is None or len(d4s.get(cheio[k], [])) < 80]
        if faltam:
            print(f"  o lote nao trouxe {len(faltam)}: tentando um a um")
            for k in faltam[:120]:
                try:
                    d = sc.fetch_intraday_ok(cheio[k], timeframe="4h")
                    if d is not None and len(d) >= 80: d4s[cheio[k]] = d
                except Exception:
                    pass
        for k in passou123:
            r = checa_4h(d4s.get(cheio[k]))
            if r: h4[k] = r
        print(f"  com dado de 4h: {len(h4)}/{len(passou123)} | confirmaram: {sum(1 for v in h4.values() if v.get('ok'))}")

    hits = []
    for k in passou123:
        f = figs.get(k); dd = didi_ats.get(k); q = qulla.get(k)
        rompe = bool(f and f.get("status") == "ROMPEU")
        forma = bool(f and f.get("status") == "EM_FORMACAO")
        tem_didi = dd is not None
        c6 = bool(h4.get(k, {}).get("ok"))
        n, combo = estrelas(rompe, forma, tem_didi, c6)
        # EM AVALIACAO: rompimento de figura altista com candle de forca e volume
        # entre 1,0x e 2,0x, cumprindo 1+2+3, mas SEM o DIDI. No backtest (779
        # rompimentos) este recorte deu 48% e +0,40R, acima dos grupos com DIDI.
        # Fica em medicao no historico antes de virar estrela.
        vr = (f or {}).get("vol_rel")
        aval = bool(n == 0 and rompe and not tem_didi and f
                    and f.get("tipo") != "TRIANGULO_DESC" and f.get("forca")
                    and vr is not None and 1.0 <= float(vr) < 2.0)
        if n == 0 and not aval: continue
        x = dict(ctx[k]); x.pop("o", None) if False else None
        x.update(
            ticker=cheio[k], market=("B3" if cheio[k].endswith(".SA") else "EUA"),
            tv=sc.tv_url(cheio[k]), estrelas=n, combo=(combo or "avaliacao"),
            avaliacao=aval,
            tem_didi=tem_didi, rompe=rompe, forma=forma, c6=c6,
            didi_nota=(dd.get("quality") if dd else None),
            didi_atrasado=bool(dd and not (dd.get("confluencia") or dd.get("bb_primeira") or dd.get("adx_ago") == 0)),
            didi_cruz_antigo=bool(dd and dd.get("cruz_antigo")),
            didi_ago=(dd.get("didi_ago") if dd else None),
            engolfo_sem=(dd.get("engolfo_sem") if dd else None),
            bb_fraca=bool(dd and dd.get("bb_abre_pct") is not None and dd.get("bb_abre_pct") < 5),
            candle_vermelho=bool(dd and dd.get("candle_vermelho")),
            entrada=(dd.get("close") if dd else None), stop=(dd.get("stop") if dd else None),
            fig_tipo=(f.get("tipo") if f else None), fig_dur=(f.get("dur") if f else None),
            fig_nota=(f.get("nota") if f else None), fig_gatilho=(f.get("gatilho") if f else None),
            fig_stop=(f.get("stop_sugerido") if f else None), fig_forca=bool(f and f.get("forca")),
            fig_vol=(f.get("vol_rel") if f else None),
            qulla=("rompeu" if (q and q.get("rompendo")) else ("consolidando" if q else None)),
            qulla_elite=bool(q and q.get("puro")),
            h4det=h4.get(k),
        )
        # diagnostico do mensal + semanal para o selo do card
        x["tq"] = ft.estado(cheio[k], "compra")
        # etiquetas informativas: figura de reversao e TRIX semanal (dez/2026).
        # Vem do painel do DIDI quando o ativo tem sinal; senao sao calculadas
        # aqui, sobre o mesmo diario ja baixado, para o bloco em avaliacao.
        if dd and dd.get("trix_sem"):
            x["fig_rev"] = dd.get("fig_rev"); x["trix_sem"] = dd.get("trix_sem")
            x["trix_sem_semanas"] = dd.get("trix_sem_semanas")
        else:
            try:
                import tags_extra as _tg
                _d = diario.get(cheio[k])
                if _d is not None and len(_d) > 150:
                    _f = _tg.figura_reversao(_d, None, "compra")
                    x["fig_rev"] = ({kk: _f[kk] for kk in
                                     ("tipo","nome","status","pescoco","dist_pescoco","dur")}
                                    if _f else None)
                    _t = _tg.trix_semanal(_d)
                    if _t:
                        x["trix_sem"] = _t["trix_sem"]
                        x["trix_sem_semanas"] = _t["trix_sem_semanas"]
            except Exception:
                pass
        # o mini-grafico com as linhas da figura vem do painel de consolidacao
        if f and f.get("linha_sup"):
            for campo in ("o", "h", "l", "c", "e20s", "e50s", "linha_sup", "linha_inf", "x_ini"):
                if f.get(campo) is not None: x[campo] = f[campo]
        hits.append(x)

    nota = lambda x: (x["didi_nota"] if x["didi_nota"] is not None else (x["fig_nota"] or 0))
    faixa = lambda x: int(nota(x) // 5)
    # Tendencia Qualificada do semanal: dentro de cada faixa de estrelas, os
    # qualificados vem primeiro (mensal acompanhando na frente). E so ordem.
    def tq_prio(x):
        q = x.get("tq")
        if not q: return 2
        if not q.get("qualificada"): return 1
        return -1 if q.get("mensal_ok") is True else 0
    hits.sort(key=lambda x: (-x["estrelas"], tq_prio(x),
                             1 if (x["bb_fraca"] or x["candle_vermelho"]) else 0,
                             -faixa(x),
                             0 if x["engolfo_sem"] else 1,
                             -nota(x)))
    for x in hits:
        print(f"  {'★'*x['estrelas']:<5} {x['ticker'].replace('.SA',''):<10}{x['combo']:<16}"
              f"{(x['fig_tipo'] or '—'):<15}{'DIDI' if x['tem_didi'] else '    '}  "
              f"{'4h' if x['c6'] else '  '}  nota {nota(x):.0f}")

    # forward test: grava a foto do dia (so com o pregao fechado)
    try:
        import registro_estrelas
        registro_estrelas.registrar(hits)
    except Exception as e:
        print(f"  [registro Estrelas] falhou: {e}")

    payload = {"gerado": datetime.date.today().isoformat(),
               "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "n": len(hits),
               "funil": {"candidatos": len(cand), "ctx_123": len(passou123),
                         "sem_dado_diario": len(sem_dado),
                         "com_dado_4h": len(h4),
                         "com_4h": sum(1 for v in h4.values() if v.get("ok")),
                         "sem_dado_4h": len(passou123) - len(h4),
                         "estrelas": {n: sum(1 for x in hits if x["estrelas"] == n) for n in (4, 3, 2, 1)},
                         "avaliacao": sum(1 for x in hits if x.get("avaliacao"))},
               "ativos": hits}
    open("painel_confluencia.json", "w", encoding="utf-8").write(json.dumps(sc.sem_nan(payload), ensure_ascii=False))
    print(f"\n  {len(hits)} ativo(s) | JSON: painel_confluencia.json")


if __name__ == "__main__":
    main()
