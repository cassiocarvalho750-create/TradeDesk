#!/usr/bin/env python3
"""
============================================================================
CONFLUENCIA — LADO VENDIDO (short), por estrelas
============================================================================
Mesma matriz de estrelas da Confluencia de compra, com todos os criterios
invertidos. Le os paineis que os scanners de venda ja geraram.

  1  fechamento ABAIXO da EMA200
  2  respiro na queda: a MAXIMA voltou a encostar na EMA20 ou na EMA50
     (ate 0,5% abaixo dela) em algum dos ultimos 10 pregoes
  3  MME70 CAINDO mais de 0,15% em 5 pregoes
  4  perdendo uma figura baixista hoje (painel_consolidacao_venda)
  5  setup do DIDI dando VENDA no diario (painel_us_venda / painel_b3_venda)
  6  no 4h, DIDI vendido + ADX + Bollinger abrindo
  7  figura baixista em formacao

  ★★★★ = 4+5+6   ★★★ = 4+6   ★★ = 4+5 ou 7+5+6   ★ = 7+5, 7+6 ou so o DIDI

O criterio 6 usa o MESMO checa_4h da Confluencia de compra, rodado sobre a
serie de 4h ESPELHADA (p' = K/p, maxima e minima trocadas). O que la e "DIDI
comprado com ADX subindo e BB abrindo" e, no grafico real, exatamente o setup
de venda. Assim nao existe uma segunda implementacao do DIDI para manter em
sincronia — a mesma ideia do scanner_consolidacao_venda.py.

RESSALVA MEDIDA (225 ativos, 2023-2026): no periodo testado o lado vendido foi
negativo em todos os recortes — rompimento de figura baixista deu -0,083R
contra -0,142R de entrar vendido num candle qualquer. A figura bate o controle,
mas a amostra NAO TEM nenhum ano de baixa e o universo e a lista de acoes que o
scanner acompanha hoje, ou seja, as que subiram. Trate esta aba como ferramenta
pronta para quando o mercado virar, nao como sinal validado.

USO:
  python scanner_confluencia_venda.py
  python scanner_confluencia_venda.py --sem-4h
Gera painel_confluencia_venda.json e grava historico_estrelas_venda.csv.
============================================================================
"""
import argparse, datetime, json, os
import numpy as np, pandas as pd

import scanner_confluencia as scf
from scanner_confluencia import norm, estrelas

RETR_JAN = 10
RETR_TOL = 0.995     # a maxima tem que chegar a 0,5% da media, por baixo
INCL_LIM = 0.15      # MME70 caindo mais que isso em 5 pregoes
DIR = os.path.dirname(os.path.abspath(__file__))


def _le(nome): return scf._le(nome)


def contexto_diario_venda(d):
    """Criterios 1, 2 e 3 invertidos, no ultimo candle. Devolve dict ou None."""
    if len(d) < 210: return None
    c = d["Close"]; h = d["High"]
    e20 = c.ewm(span=20, adjust=False).mean(); e50 = c.ewm(span=50, adjust=False).mean()
    e70 = c.ewm(span=70, adjust=False).mean(); e200 = c.ewm(span=200, adjust=False).mean()
    i = len(d) - 1
    c1 = bool(c.iloc[i] < e200.iloc[i])                      # abaixo da EMA200
    retr_ma = retr_dias = None                               # respiro ATE a media, por baixo
    for k in range(RETR_JAN):
        j = i - k
        if j < 1: break
        if h.iloc[j] >= e20.iloc[j]*RETR_TOL or h.iloc[j] >= e50.iloc[j]*RETR_TOL:
            retr_ma = 50 if h.iloc[j] >= e50.iloc[j]*RETR_TOL else 20
            retr_dias = k; break
    c2 = retr_ma is not None
    var70 = (e70.iloc[i]/e70.iloc[i-5] - 1.0)*100.0 if i >= 75 else np.nan
    c3 = bool(np.isfinite(var70) and var70 < -INCL_LIM)      # MME70 caindo
    r2 = lambda v: round(float(v), 2)
    return {"c1": c1, "c2": c2, "c3": c3, "data_pregao": d.index[i].strftime("%Y-%m-%d"),
            "retr_ma": retr_ma, "retr_dias": retr_dias,
            "close": r2(c.iloc[i]), "ema20": r2(e20.iloc[i]), "ema50": r2(e50.iloc[i]),
            "ema70": r2(e70.iloc[i]), "ema200": r2(e200.iloc[i]),
            "dist_ema200": round((float(c.iloc[i])/float(e200.iloc[i]) - 1)*100, 1),
            "incl_ema70": round(float(var70), 2) if np.isfinite(var70) else None,
            "o": [r2(v) for v in d["Open"].values[-45:]],
            "h": [r2(v) for v in d["High"].values[-45:]],
            "l": [r2(v) for v in d["Low"].values[-45:]],
            "c": [r2(v) for v in d["Close"].values[-45:]],
            "e20s": [r2(v) for v in e20.values[-45:]],
            "e50s": [r2(v) for v in e50.values[-45:]]}


def checa_4h_venda(d4):
    """Criterio 6 no lado vendido: o MESMO checa_4h da compra, sobre a serie
    de 4h espelhada."""
    if d4 is None or len(d4) < 80: return None
    d4 = d4.dropna(subset=["Close"])
    if len(d4) < 80 or (d4[["Open", "High", "Low", "Close"]] <= 0).any().any(): return None
    K = float(np.median(d4["Close"].astype(float).values))**2
    inv = pd.DataFrame(index=d4.index)
    inv["Open"] = K/d4["Open"].astype(float); inv["High"] = K/d4["Low"].astype(float)
    inv["Low"] = K/d4["High"].astype(float); inv["Close"] = K/d4["Close"].astype(float)
    inv["Volume"] = d4["Volume"].astype(float) if "Volume" in d4 else 0.0
    return scf.checa_4h(inv.dropna())


def main():
    import scanner as sc
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunk", type=int, default=60)
    ap.add_argument("--sem-4h", action="store_true")
    a = ap.parse_args()

    didi_ats = {norm(x["ticker"]): x for x in (_le("painel_us_venda.json") + _le("painel_b3_venda.json"))}
    figs = {norm(x["ticker"]): x for x in _le("painel_consolidacao_venda.json")}
    print(f"Confluencia VENDA | DIDI venda: {len(didi_ats)} | figuras baixistas: {len(figs)}")

    cheio = {}
    for fonte in (didi_ats, figs):
        for k, x in fonte.items():
            t = x.get("ticker") or k
            # o painel do DIDI grava a B3 sem o .SA: sem isto o Yahoo nao acha o ativo
            if x.get("market") == "B3" and not t.endswith(".SA"): t += ".SA"
            cheio.setdefault(k, t)
    cand = sorted(set(didi_ats) | set(figs))
    # mensal + semanal primeiro (os paineis de origem ja vem filtrados; aqui e a garantia)
    import filtro_tendencia as ft
    _lib = set(ft.libera([cheio[k] for k in cand], "venda", "confluencia_venda"))
    cand = [k for k in cand if cheio[k] in _lib]
    if not cand:
        print("  nenhum candidato liberado hoje: o painel sai vazio")   # grava vazio, senao a pagina repete ontem
    print(f"  candidatos: {len(cand)} — baixando o diario")

    diario = sc.fetch_batch([cheio[k] for k in cand], timeframe="1d", chunk=a.chunk)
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
        r = contexto_diario_venda(d.dropna(subset=["Close"]))
        if r: ctx[k] = r
        else: sem_dado.append(k)
    passou123 = [k for k in cand if ctx.get(k) and ctx[k]["c1"] and ctx[k]["c2"] and ctx[k]["c3"]]
    reprov = [k for k in cand if ctx.get(k) and k not in passou123]
    print(f"  passaram nos criterios 1+2+3 invertidos: {len(passou123)} | reprovados: {len(reprov)}"
          + (f" | SEM DADO: {len(sem_dado)}" if sem_dado else ""))
    if reprov:
        pc = {c: sum(1 for k in reprov if not ctx[k][c]) for c in ("c1", "c2", "c3")}
        print(f"    quem reprovou: {pc['c1']} acima da EMA200, {pc['c2']} sem respiro as medias, "
              f"{pc['c3']} MME70 nao caindo")

    h4 = {}
    if passou123 and not a.sem_4h:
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
            r = checa_4h_venda(d4s.get(cheio[k]))
            if r: h4[k] = r
        print(f"  com dado de 4h: {len(h4)}/{len(passou123)} | confirmaram: "
              f"{sum(1 for v in h4.values() if v.get('ok'))}")

    hits = []
    for k in passou123:
        f = figs.get(k); dd = didi_ats.get(k)
        rompe = bool(f and f.get("status") == "ROMPEU")
        forma = bool(f and f.get("status") == "EM_FORMACAO")
        tem_didi = dd is not None
        c6 = bool(h4.get(k, {}).get("ok"))
        n, combo = estrelas(rompe, forma, tem_didi, c6)
        if n == 0: continue
        x = dict(ctx[k])
        x.update(
            ticker=cheio[k], market=("B3" if cheio[k].endswith(".SA") else "EUA"),
            tv=sc.tv_url(cheio[k]), estrelas=n, combo=combo, lado="venda",
            tem_didi=tem_didi, rompe=rompe, forma=forma, c6=c6,
            didi_nota=(dd.get("quality") if dd else None),
            didi_ago=(dd.get("didi_ago") if dd else None),
            didi_atrasado=bool(dd and not (dd.get("confluencia") or dd.get("bb_primeira")
                                           or dd.get("adx_ago") == 0)),
            didi_cruz_antigo=bool(dd and dd.get("cruz_antigo")),
            bb_fraca=bool(dd and dd.get("bb_abre_pct") is not None and dd.get("bb_abre_pct") < 5),
            candle_verde=bool(dd and not dd.get("candle_vermelho", True)),
            entrada=(dd.get("close") if dd else x.get("close")),
            stop=(dd.get("stop") if dd else (f.get("stop_sugerido") if f else None)),
            fig_tipo=(f.get("tipo") if f else None), fig_dur=(f.get("dur") if f else None),
            fig_nota=(f.get("nota") if f else None), fig_gatilho=(f.get("gatilho") if f else None),
            fig_stop=(f.get("stop_sugerido") if f else None), fig_forca=bool(f and f.get("forca")),
            fig_vol=(f.get("vol_rel") if f else None),
            queda_antes=(f.get("queda_antes") if f else None),
            h4det=h4.get(k),
        )
        # diagnostico do mensal + semanal para o selo do card
        x["tq"] = ft.estado(cheio[k], "venda")
        # etiquetas informativas (dez/2026): figura de reversao de TOPO e TRIX semanal
        if dd and dd.get("trix_sem"):
            x["fig_rev"] = dd.get("fig_rev"); x["trix_sem"] = dd.get("trix_sem")
            x["trix_sem_semanas"] = dd.get("trix_sem_semanas")
        else:
            try:
                import tags_extra as _tg
                _d = diario.get(cheio[k])
                if _d is not None and len(_d) > 150:
                    _f = _tg.figura_reversao(_d, None, "venda")
                    x["fig_rev"] = ({kk: _f[kk] for kk in
                                     ("tipo","nome","status","pescoco","dist_pescoco","dur")}
                                    if _f else None)
                    _t = _tg.trix_semanal(_d)
                    if _t:
                        x["trix_sem"] = _t["trix_sem"]
                        x["trix_sem_semanas"] = _t["trix_sem_semanas"]
            except Exception:
                pass
        if f and f.get("linha_sup"):
            for campo in ("o", "h", "l", "c", "e20s", "e50s", "linha_sup", "linha_inf", "x_ini"):
                if f.get(campo) is not None: x[campo] = f[campo]
        hits.append(x)

    nota = lambda x: (x["didi_nota"] if x["didi_nota"] is not None else (x["fig_nota"] or 0))
    # Tendencia Qualificada do semanal: dentro de cada faixa de estrelas, os
    # qualificados vem primeiro (mensal acompanhando na frente). E so ordem.
    def tq_prio(x):
        q = x.get("tq")
        if not q: return 2
        if not q.get("qualificada"): return 1
        return -1 if q.get("mensal_ok") is True else 0
    hits.sort(key=lambda x: (-x["estrelas"], tq_prio(x),
                             1 if (x["bb_fraca"] or x["candle_verde"]) else 0,
                             -int(nota(x) // 5), -nota(x)))
    for x in hits:
        print(f"  {'★'*x['estrelas']:<5} {x['ticker'].replace('.SA',''):<10}{x['combo']:<16}"
              f"{(x['fig_tipo'] or '—'):<16}{'DIDI' if x['tem_didi'] else '    '}  "
              f"{'4h' if x['c6'] else '  '}  nota {nota(x):.0f}")

    try:
        import registro_estrelas as reg
        reg.CSV_PATH = os.path.join(DIR, "historico_estrelas_venda.csv")
        reg.registrar(hits)
    except Exception as e:
        print(f"  [registro Estrelas venda] falhou: {e}")

    payload = {"gerado": datetime.date.today().isoformat(),
               "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "lado": "venda", "n": len(hits),
               "funil": {"candidatos": len(cand), "ctx_123": len(passou123),
                         "sem_dado_diario": len(sem_dado), "com_dado_4h": len(h4),
                         "com_4h": sum(1 for v in h4.values() if v.get("ok")),
                         "sem_dado_4h": len(passou123) - len(h4),
                         "estrelas": {n: sum(1 for x in hits if x["estrelas"] == n) for n in (4, 3, 2, 1)}},
               "ativos": hits}
    open("painel_confluencia_venda.json", "w", encoding="utf-8").write(json.dumps(sc.sem_nan(payload), ensure_ascii=False))
    print(f"\n  {len(hits)} ativo(s) | JSON: painel_confluencia_venda.json")


if __name__ == "__main__":
    main()
