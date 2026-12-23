#!/usr/bin/env python3
"""
============================================================================
SCANNER CONSOLIDACAO — radar de padroes de consolidacao em tendencia de alta
============================================================================
RADAR DE ACOMPANHAMENTO. Nao e sinal de entrada: mostra o ativo enquanto a
figura esta SE FORMANDO, para voce olhar o grafico e decidir.

Filtros de tendencia (pedidos pelo usuario):
  - fechamento ACIMA da EMA200 e EMA200 inclinada para CIMA
  - durante a consolidacao os candles voltam para perto da EMA20 e podem
    descer ate a EMA50, mas nao perdem a EMA50

Como a figura e achada: para cada tamanho de janela (7 a 30 pregoes terminando
hoje) a regressao da a INCLINACAO das maximas e das minimas, e a reta e entao
deslocada ate ENCOSTAR nos topos (linha de cima) e nos fundos (linha de baixo) —
a linha de tendencia que se desenha a mao, nao uma media que passa no meio. A janela com melhor
ajuste e mais aperto vence. A inclinacao das duas retas classifica a figura:

  FLAMULA ........ maximas caindo + minimas subindo (converge rapido, curta)
  BANDEIRA ....... maximas e minimas caindo juntas (canal inclinado p/ baixo)
  CUNHA .......... as duas caindo, mas as maximas bem mais rapido (converge)
  RETANGULO ...... maximas e minimas de lado
  TRIANGULO ASC .. maximas de lado + minimas subindo
  TRIANGULO DESC . maximas caindo + minimas de lado (o mais fraco dos quatro)

Status:
  EM FORMACAO ... o fechamento de hoje ainda esta dentro da figura
  ROMPEU ........ o fechamento de HOJE saiu acima da linha superior (ontem ainda
                  estava dentro) — aparece uma unica vez, no dia do rompimento

Etiqueta CANDLE DE FORCA: candle verde fechando no terco superior, acima da
maxima de ontem e com volume acima da media de 20 — o gatilho que voce espera.

USO:
  python scanner_consolidacao.py
  python scanner_consolidacao.py --quick
  python scanner_consolidacao.py --market us
Gera painel_consolidacao.json.
============================================================================
"""
import argparse, datetime, json
import numpy as np, pandas as pd

LB_MIN, LB_MAX = 7, 30     # tamanho da consolidacao, em pregoes
POLE_LB = 25               # pregoes antes da figura para medir o mastro (impulso)
INCL_LB = 10               # inclinacao da EMA200: hoje vs 10 pregoes atras
INCL_MIN = 0.10            # inclinacao minima da EMA200 nesses 10 pregoes (%)
ALT_MAX = 6.0              # altura maxima da figura, em % do preco (com a linha-envelope,
                           # a altura e a faixa inteira; 6% ficou melhor que 8 ou 10 no teste)
ALT_MIN = 0.8              # altura minima (abaixo disso nao e figura, e ruido)
PLANO = 0.15               # |inclinacao| <= 0.15 %/pregao conta como "de lado"
TOL_EMA20 = 1.02           # a minima da figura tem que chegar a 2% da EMA20
TOL_EMA50 = 0.985          # ... e nao perder a EMA50 por mais de 1,5%
MASTRO_MIN = 5.0           # alta minima (%) antes da figura p/ bandeira/flamula/cunha
MASTRO_MIN_OUTRAS = 3.0    # ... e para retangulo e triangulos
CONTR_MAX = 1.05           # a figura tem que ser mais apertada que os pregoes do mastro
VOL_CONTR_MAX = 1.15       # ... e com volume nao maior que o do mastro
AJUSTE_MIN = 0.62          # qualidade minima do ajuste das duas retas (0-1)
SPARK = 45                 # pregoes no mini-grafico do card


def ema(s, n): return s.ewm(span=n, adjust=False).mean()


def prepara(d):
    c = d["Close"]
    return {"o": d["Open"].values.astype(float), "h": d["High"].values.astype(float),
            "l": d["Low"].values.astype(float), "c": c.values.astype(float),
            "v": d["Volume"].values.astype(float) if "Volume" in d else np.zeros(len(d)),
            "e20": ema(c, 20).values, "e50": ema(c, 50).values, "e200": ema(c, 200).values}


def _reta(y):
    """Ajusta y = a*x + b e devolve (a, b, ajuste 0-1). Ajuste = 1 - desvio medio/amplitude."""
    n = len(y); x = np.arange(n, dtype=float)
    a, b = np.polyfit(x, y, 1)
    res = y - (a*x + b)
    amp = max(float(np.ptp(y)), 1e-9)
    aj = 1.0 - float(np.mean(np.abs(res)))/amp
    return float(a), float(b), max(0.0, min(1.0, aj))


def _classifica(sl_sup, sl_inf, dur):
    """sl_* = inclinacao em % do preco por pregao."""
    sup_cai = sl_sup < -PLANO; sup_sobe = sl_sup > PLANO; sup_plano = not (sup_cai or sup_sobe)
    inf_cai = sl_inf < -PLANO; inf_sobe = sl_inf > PLANO; inf_plano = not (inf_cai or inf_sobe)
    if sup_cai and inf_sobe:
        return "FLAMULA" if dur <= 20 else "TRIANGULO_SIM"
    if sup_cai and inf_cai:
        # as duas caindo: bandeira (paralelas) ou cunha (maximas caem bem mais rapido)
        return "CUNHA" if abs(sl_sup) > 1.8*abs(sl_inf) else "BANDEIRA"
    if sup_plano and inf_plano: return "RETANGULO"
    if sup_plano and inf_sobe:  return "TRIANGULO_ASC"
    if sup_cai and inf_plano:   return "TRIANGULO_DESC"
    return None   # alargando ou ainda subindo: nao e consolidacao


def _tenta(p, i_fim, i_hoje):
    """Melhor figura numa janela que termina em i_fim. Devolve dict ou None."""
    h, l, c, v = p["h"], p["l"], p["c"], p["v"]
    e20, e50 = p["e20"], p["e50"]
    melhor = None
    for L in range(LB_MIN, LB_MAX+1):
        s = i_fim - L + 1
        if s < POLE_LB + 5: break
        hw, lw = h[s:i_fim+1], l[s:i_fim+1]
        px = float(c[i_fim])
        a_s, b_s, aj_s = _reta(hw)
        a_i, b_i, aj_i = _reta(lw)
        ajuste = 0.5*(aj_s + aj_i)
        if ajuste < AJUSTE_MIN: continue
        # ENVELOPE (dez/2026): a regressao da a INCLINACAO, mas a reta passa no meio
        # das maximas — e nao e isso que se desenha num grafico. Deslocamos a reta de
        # cima ate encostar nas maximas e a de baixo ate encostar nas minimas, que e a
        # linha de tendencia de verdade. Sem isso, um topo destacado (o inicio de um
        # triangulo, por exemplo) ficava "acima da propria linha" e matava a figura.
        x = np.arange(L, dtype=float)
        b_s = float(np.max(hw - a_s*x))
        b_i = float(np.min(lw - a_i*x))
        sup_f = a_s*(L-1) + b_s; inf_f = a_i*(L-1) + b_i      # valor das retas no ultimo candle
        if sup_f <= inf_f: continue
        altura = (sup_f - inf_f)/px*100.0
        if not (ALT_MIN <= altura <= ALT_MAX): continue
        # localizacao: voltou para a EMA20 e nao perdeu a EMA50
        pmin = float(np.min(lw))
        if pmin > float(e20[i_fim])*TOL_EMA20: continue
        if pmin < float(np.min(e50[s:i_fim+1]))*TOL_EMA50: continue
        tipo = _classifica(a_s/px*100.0, a_i/px*100.0, L)
        if tipo is None: continue
        # mastro: alta nos pregoes anteriores a figura
        base = float(np.min(c[s-POLE_LB:s])) if s-POLE_LB >= 0 else np.nan
        mastro = (float(c[s-1])/base - 1.0)*100.0 if base and np.isfinite(base) and base > 0 else 0.0
        alta_min = MASTRO_MIN if tipo in ("BANDEIRA", "FLAMULA", "CUNHA") else MASTRO_MIN_OUTRAS
        if mastro < alta_min: continue
        # contracao: amplitude media da figura contra a dos pregoes do mastro
        amp_fig = float(np.mean(hw - lw)); amp_ant = float(np.mean(h[s-POLE_LB:s] - l[s-POLE_LB:s]))
        contr = (amp_fig/amp_ant) if amp_ant > 0 else np.nan
        if np.isfinite(contr) and contr > CONTR_MAX: continue
        vol_fig = float(np.mean(v[s:i_fim+1])); vol_ant = float(np.mean(v[s-POLE_LB:s]))
        vol_contr = (vol_fig/vol_ant) if vol_ant > 0 else np.nan
        if np.isfinite(vol_contr) and vol_contr > VOL_CONTR_MAX: continue
        # nota (0-100): aperto, ajuste das retas, contracao de volume e duracao
        q_ap = max(0.0, min(1.0, (ALT_MAX - altura)/ALT_MAX))
        q_ct = 0.5 if not np.isfinite(contr) else max(0.0, min(1.0, 1.4 - contr))
        q_vl = 0.5 if not np.isfinite(vol_contr) else max(0.0, min(1.0, 1.4 - vol_contr))
        q_du = min(1.0, L/20.0)
        nota = 100.0*(0.30*q_ap + 0.30*ajuste + 0.15*q_ct + 0.15*q_vl + 0.10*q_du)
        cand = {"tipo": tipo, "dur": L, "ini": s, "ajuste": ajuste, "altura": altura,
                "a_s": a_s, "b_s": b_s, "a_i": a_i, "b_i": b_i,
                "sup_hoje": sup_f, "inf_hoje": inf_f,
                "sup_amanha": a_s*L + b_s, "topo": float(np.max(hw)),
                "mastro": mastro, "contr": contr, "vol_contr": vol_contr, "nota": nota}
        if melhor is None or cand["nota"] > melhor["nota"]: melhor = cand
    return melhor


def candle_forca(p, i):
    """Candle de forca compradora hoje: verde, fecha no terco superior, acima da
    maxima de ontem e com volume forte. Devolve (ok, o que tem, volume relativo).
    O volume relativo compara com a media dos 20 pregoes ANTERIORES (sem o de
    hoje, que num rompimento distorce a propria media)."""
    o, h, l, c, v = p["o"][i], p["h"][i], p["l"][i], p["c"][i], p["v"]
    rng = h - l
    vm = float(np.mean(v[max(0, i-20):i])) if i > 0 else 0.0
    vol_rel = (float(v[i])/vm) if vm > 0 else float("nan")
    if rng <= 0: return False, [], vol_rel
    tem = []
    if c > o: tem.append("verde")
    if (c - l)/rng >= 0.66: tem.append("fecha no topo")
    if c > p["h"][i-1]: tem.append("acima da maxima de ontem")
    if np.isfinite(vol_rel) and vol_rel >= 1.3: tem.append("volume forte")
    return (len(tem) >= 3), tem, vol_rel


def avalia(d, i=None, pre=None):
    n = len(d)
    if i is None: i = n - 1
    if i < 220: return None
    p = pre or prepara(d)
    c, e20, e50, e200 = p["c"], p["e20"], p["e50"], p["e200"]
    if not np.isfinite(e200[i]) or not np.isfinite(e200[i-INCL_LB]): return None
    inc200 = (e200[i]/e200[i-INCL_LB] - 1.0)*100.0
    if not (c[i] > e200[i] and inc200 >= INCL_MIN): return None

    # ROMPIMENTO PRIMEIRO (dez/2026). A reta de cima encosta na maxima mais alta da
    # janela. Se o candle de hoje entrar no ajuste e for ele quem faz essa maxima, a
    # linha e redesenhada por cima do proprio rompimento e o gatilho vira a maxima de
    # hoje — o rompimento nunca aparecia. Entao a figura e ajustada ate ONTEM e a reta
    # projetada para hoje; so se o fechamento nao atravessar essa reta e que a figura
    # e refeita com o candle de hoje dentro, como figura em andamento.
    fig = None; status = None
    fig2 = _tenta(p, i-1, i)
    # ROMPEU = o rompimento foi HOJE: ontem o fechamento ainda estava dentro da figura
    if (fig2 is not None and c[i] > (fig2["a_s"]*fig2["dur"] + fig2["b_s"])
            and c[i-1] <= fig2["sup_hoje"]):
        fig = fig2; status = "ROMPEU"
    else:
        fig = _tenta(p, i, i)
        if fig is not None and c[i] <= fig["sup_hoje"]:
            status = "EM_FORMACAO"
        elif fig is not None:
            return None                  # ja havia rompido antes de hoje
    if fig is None or status is None: return None
    if c[i] < fig["inf_hoje"]*0.985: return None      # perdeu a base da figura

    forca, det, vol_rel = candle_forca(p, i)
    px = float(c[i])
    # EM FORMACAO: gatilho = linha superior no proximo pregao (onde o rompimento acontece).
    # ROMPEU: gatilho = valor da linha que o fechamento de hoje atravessou.
    gat = float(fig["sup_amanha"]) if status == "EM_FORMACAO" else float(fig["a_s"]*fig["dur"] + fig["b_s"])
    dist = ((px/gat - 1.0)*100.0) if status == "ROMPEU" else ((gat/px - 1.0)*100.0)
    s, L = fig["ini"], fig["dur"]
    ini = max(0, i - SPARK + 1)
    rr = lambda v, k=2: None if (v is None or not np.isfinite(v)) else round(float(v), k)
    x_ini = (s - ini)   # posicao do inicio da figura dentro do mini-grafico
    return {
        "tipo": fig["tipo"], "status": status, "dur": L,
        "data": d.index[i].strftime("%Y-%m-%d"),
        "close": rr(px), "nota": round(fig["nota"]),
        "altura": rr(fig["altura"], 1), "ajuste": rr(fig["ajuste"]*100, 0),
        "gatilho": rr(gat), "dist_gatilho": rr(dist, 1),
        "topo": rr(fig["topo"]), "base": rr(fig["inf_hoje"]),
        "stop_sugerido": rr(min(float(np.min(p["l"][s:i+1])), fig["inf_hoje"])),
        "mastro": rr(fig["mastro"], 1), "contracao": rr(fig["contr"]),
        "vol_contracao": rr(fig["vol_contr"]),
        "ema20": rr(e20[i]), "ema50": rr(e50[i]), "ema200": rr(e200[i]),
        "dist_ema20": rr((px/e20[i] - 1.0)*100, 1),
        "dist_ema200": rr((px/e200[i] - 1.0)*100, 1),
        "incl_ema200": rr(inc200, 2),
        "forca": bool(forca), "forca_det": det,
        "vol_rel": rr(vol_rel), "vol_acima": bool(np.isfinite(vol_rel) and vol_rel >= 1.0),
        "mom3": None if i < 63 else round((px/float(c[i-63]) - 1.0)*100),
        "x_ini": int(x_ini),
        "linha_sup": [rr(fig["a_s"]*k + fig["b_s"]) for k in range(L)],
        "linha_inf": [rr(fig["a_i"]*k + fig["b_i"]) for k in range(L)],
        "o": [rr(v) for v in p["o"][ini:i+1]], "h": [rr(v) for v in p["h"][ini:i+1]],
        "l": [rr(v) for v in p["l"][ini:i+1]], "c": [rr(v) for v in p["c"][ini:i+1]],
        "e20s": [rr(v) for v in p["e20"][ini:i+1]], "e50s": [rr(v) for v in p["e50"][ini:i+1]],
    }


ORDEM_ST = {"ROMPEU": 0, "EM_FORMACAO": 1}


def chave(x):
    # rompendo hoje primeiro; depois candle de forca; depois a nota
    return (ORDEM_ST[x["status"]], 0 if x["forca"] else 1, -x["nota"])


def main():
    import scanner as sc
    import run_backtest_v2 as rb
    try:
        from registro_sinais import _mercado_fechado
    except Exception:
        _mercado_fechado = lambda m: False

    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--market", choices=["b3", "us", "all"], default="all")
    ap.add_argument("--chunk", type=int, default=100)
    a = ap.parse_args()

    sc.TF_CONFIG["1d"] = ("1d", "2y", None)   # 2 anos: EMA200 bem assentada

    uni = rb.get_universe(quick=a.quick)
    if a.market == "b3": uni = [t for t in uni if t.endswith(".SA")]
    elif a.market == "us": uni = [t for t in uni if not t.endswith(".SA")]
    print(f"Scanner CONSOLIDACAO | {len(uni)} ativos\n")

    US_MIN = float(getattr(rb, "US_MIN_VOL_FIN_MI", 5.0)); B3_MIN = float(getattr(rb, "B3_MIN_VOL_FIN_MI", 5.0))
    import filtro_tendencia as ft
    uni = ft.libera(uni, "compra", "consolidacao")   # mensal + semanal primeiro
    dados = sc.fetch_batch(uni, timeframe="1d", chunk=a.chunk)
    hoje = pd.Timestamp(datetime.date.today())
    hits = []; funil = {"total": 0, "liquidos": 0, "figuras": 0}
    for tk, d in dados.items():
        d = d.dropna(subset=["Close"])
        if d is None or len(d) < 230: continue
        funil["total"] += 1
        try:
            if not sc._liquidez_ok(tk, d, US_MIN, B3_MIN): continue
            funil["liquidos"] += 1
            r = avalia(d)
            if not r: continue
            market = "B3" if tk.endswith(".SA") else "EUA"
            r.update(ticker=tk, market=market, tv=sc.tv_url(tk),
                     forming=bool(d.index[-1].normalize() == hoje and not _mercado_fechado(market)))
            funil["figuras"] += 1
            hits.append(r)
        except Exception as e:
            print(f"  [erro] {tk}: {e}")

    hits.sort(key=chave)
    print(f"\n  [funil] {funil}\n")
    for x in hits:
        st = "ROMPEU HOJE" if x["status"] == "ROMPEU" else "em formacao"
        print(f"  {x['ticker'].replace('.SA',''):<10}{x['tipo']:<16}{st:<13}{x['dur']:>3}d  "
              f"altura {x['altura']:>5}%  gatilho {x['gatilho']:>9} ({x['dist_gatilho']:+.1f}%)  "
              f"nota {x['nota']:>3}{'  FORCA' if x['forca'] else ''}")

    payload = {"gerado": datetime.date.today().isoformat(),
               "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "params": {"lb_min": LB_MIN, "lb_max": LB_MAX, "alt_max": ALT_MAX,
                          "plano": PLANO, "mastro_min": MASTRO_MIN, "ajuste_min": AJUSTE_MIN},
               "funil": funil, "n": len(hits), "ativos": hits}
    open("painel_consolidacao.json", "w", encoding="utf-8").write(json.dumps(sc.sem_nan(payload), ensure_ascii=False))
    print("  JSON: painel_consolidacao.json")


if __name__ == "__main__":
    main()
