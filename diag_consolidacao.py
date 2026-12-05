#!/usr/bin/env python3
"""
Diagnostica UM ativo no radar de CONSOLIDACAO: mostra por que ele aparece ou
nao aparece na pagina de figuras (bandeira, flamula, cunha, retangulo,
triangulo). Usa a MESMA logica do scanner_consolidacao.

USO:
  python diag_consolidacao.py ROP
  python diag_consolidacao.py PETR4.SA
  python diag_consolidacao.py ROP --dias 1     (olha o pregao anterior)
No fim mostra tambem em quais dos ultimos 15 pregoes o ativo teria aparecido.
"""
import sys
import numpy as np, pandas as pd
import scanner_consolidacao as sc


def ok(b): return "PASSOU " if b else "FALHOU "


RETRO = 15   # pregoes olhados para tras no resumo final


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    tk = (args[0] if args else "ROP").upper()
    dias = 0
    if "--dias" in sys.argv:
        k = sys.argv.index("--dias")
        if k + 1 < len(sys.argv): dias = int(sys.argv[k+1])
    import yfinance as yf
    d = yf.Ticker(tk).history(period="2y", interval="1d", auto_adjust=True)
    if d is None or d.empty:
        print(f"Sem dados para {tk}."); return
    d.columns = [c.capitalize() for c in d.columns]
    if d.index.tz is not None: d.index = d.index.tz_localize(None)
    d = d.dropna(subset=["Close"])
    n = len(d); i = n - 1 - dias
    print("=" * 66)
    print(f"  DIAGNOSTICO DE CONSOLIDACAO: {tk}  |  {n} candles"
          + (f"  |  {dias} pregao(oes) atras" if dias else ""))
    print("=" * 66)
    if i < 220:
        print(f"  FALHOU  historico curto: {n} candles (precisa de 221+ p/ a EMA200)"); return
    p = sc.prepara(d)
    c, e20, e50, e200 = p["c"], p["e20"], p["e50"], p["e200"]
    print(f"\n  ULTIMO CANDLE: {d.index[i]:%Y-%m-%d}   Close {c[i]:.2f}")
    print(f"    EMA20 {e20[i]:.2f}   EMA50 {e50[i]:.2f}   EMA200 {e200[i]:.2f}")

    # ---- 1) tendencia ----
    inc = (e200[i]/e200[i-sc.INCL_LB] - 1.0)*100.0
    a1 = c[i] > e200[i]; a2 = inc >= sc.INCL_MIN
    print("\n  [1] TENDENCIA DE ALTA")
    print(f"      {ok(a1)} fechamento acima da EMA200: {c[i]:.2f} vs {e200[i]:.2f}")
    print(f"      {ok(a2)} EMA200 subindo: {inc:+.2f}% em {sc.INCL_LB} pregoes (minimo {sc.INCL_MIN}%)")
    if not (a1 and a2):
        print("\n  VEREDITO: fora do radar — o filtro de tendencia reprovou."); return

    # ---- 2) a figura ----
    # mesma ordem do scanner: primeiro testa o rompimento com a reta ajustada ate
    # ontem e projetada para hoje; so depois a figura em andamento com o candle de hoje
    fig = None; status = None
    f2 = sc._tenta(p, i-1, i)
    if f2 is not None and c[i] > (f2["a_s"]*f2["dur"] + f2["b_s"]) and c[i-1] <= f2["sup_hoje"]:
        fig, status = f2, "ROMPEU"
    else:
        fig = sc._tenta(p, i, i); status = "EM_FORMACAO"
        if fig is not None and c[i] > fig["sup_hoje"]:
            print("\n  [2] FIGURA")
            print("      FALHOU  o preco ja saiu por cima da figura em pregoes anteriores")
            print("              (o rompimento aparece so no dia em que acontece)")
            print("\n  VEREDITO: fora do radar."); return
    print("\n  [2] FIGURA (janelas de", sc.LB_MIN, "a", sc.LB_MAX, "pregoes)")
    if fig is None:
        print("      FALHOU  nenhuma janela formou figura valida.")
        print("\n      Motivo por tamanho de janela (a primeira exigencia que falhou):")
        _porque(p, i)
        print("\n  VEREDITO: fora do radar — nao ha figura reconhecida hoje.")
        _retro(d, p, i); return

    print(f"      PASSOU  {fig['tipo']}  |  {fig['dur']} pregoes  |  status {status}")
    print(f"        altura {fig['altura']:.1f}% do preco   (maximo {sc.ALT_MAX}%)")
    print(f"        ajuste das retas {fig['ajuste']*100:.0f}%   (minimo {sc.AJUSTE_MIN*100:.0f}%)")
    print(f"        mastro (alta antes da figura) {fig['mastro']:+.1f}%")
    print(f"        contracao da amplitude {fig['contr']:.2f}   volume {fig['vol_contr']:.2f}")
    if status == "ROMPEU":
        gat = fig["a_s"]*fig["dur"] + fig["b_s"]
        print(f"        linha do topo (ajustada ate ontem) projetada para hoje: {gat:.2f}")
        print(f"        fechamento {c[i]:.2f} -> saiu {(c[i]/gat-1)*100:+.1f}% da linha")
    else:
        print(f"        linha superior hoje {fig['sup_hoje']:.2f}  |  amanha {fig['sup_amanha']:.2f}")
    print(f"        base {fig['inf_hoje']:.2f}   topo {fig['topo']:.2f}   nota {fig['nota']:.0f}")
    r = sc.avalia(d, i)
    print("\n  VEREDITO: >>> APARECE no radar de consolidacao <<<" if r else
          "\n  VEREDITO: a figura existe, mas o ativo foi reprovado na checagem final.")
    _retro(d, p, i)


def _retro(d, p, i):
    """Em quais dos ultimos RETRO pregoes o ativo teria aparecido no radar."""
    achou = []
    for k in range(RETRO):
        j = i - k
        if j < 221: break
        r = sc.avalia(d, j, p)
        if r: achou.append((d.index[j], r))
    print(f"\n  ULTIMOS {RETRO} PREGOES (o radar teria mostrado em):")
    if not achou:
        print("      nenhum — o ativo nao formou figura valida em nenhum deles."); return
    for dt, r in achou:
        st = "ROMPEU" if r["status"] == "ROMPEU" else "em formacao"
        print(f"      {dt:%Y-%m-%d}  {r['tipo']:<15}{st:<13}{r['dur']:>3}d  "
              f"altura {r['altura']:>4.1f}%  nota {r['nota']:>3}"
              + ("  CANDLE DE FORCA" if r["forca"] else ""))


def _porque(p, i):
    """Para cada tamanho de janela, diz qual exigencia barrou. Espelha o _tenta
    do scanner_consolidacao, INCLUSIVE a linha-envelope (dez/2026)."""
    h, l, c, v, e20, e50 = p["h"], p["l"], p["c"], p["v"], p["e20"], p["e50"]
    linhas = []
    for L in range(sc.LB_MIN, sc.LB_MAX+1):
        s = i - L + 1
        if s < sc.POLE_LB + 5: break
        hw, lw = h[s:i+1], l[s:i+1]; px = float(c[i])
        a_s, b_s, aj_s = sc._reta(hw); a_i, b_i, aj_i = sc._reta(lw)
        aj = 0.5*(aj_s + aj_i)
        x = np.arange(L, dtype=float)
        b_s = float(np.max(hw - a_s*x))      # envelope: encosta nos topos
        b_i = float(np.min(lw - a_i*x))      # envelope: encosta nos fundos
        sup = a_s*(L-1) + b_s; inf = a_i*(L-1) + b_i
        alt = (sup - inf)/px*100.0
        pmin = float(np.min(lw))
        base = float(np.min(c[s-sc.POLE_LB:s])); mastro = (float(c[s-1])/base - 1.0)*100.0 if base > 0 else 0.0
        amp_f = float(np.mean(hw - lw)); amp_a = float(np.mean(h[s-sc.POLE_LB:s] - l[s-sc.POLE_LB:s]))
        contr = amp_f/amp_a if amp_a > 0 else float("nan")
        vf = float(np.mean(v[s:i+1])); va = float(np.mean(v[s-sc.POLE_LB:s]))
        vc = vf/va if va > 0 else float("nan")
        tipo = sc._classifica(a_s/px*100.0, a_i/px*100.0, L)
        if aj < sc.AJUSTE_MIN: m = f"retas mal ajustadas ({aj*100:.0f}% < {sc.AJUSTE_MIN*100:.0f}%)"
        elif sup <= inf: m = "retas cruzadas"
        elif alt > sc.ALT_MAX: m = f"figura larga demais: {alt:.1f}% (maximo {sc.ALT_MAX}%)"
        elif alt < sc.ALT_MIN: m = f"figura estreita demais: {alt:.1f}%"
        elif pmin > float(e20[i])*sc.TOL_EMA20: m = f"nao voltou a EMA20 (minima {pmin:.2f} vs EMA20 {e20[i]:.2f})"
        elif pmin < float(np.min(e50[s:i+1]))*sc.TOL_EMA50: m = f"perdeu a EMA50 (minima {pmin:.2f})"
        elif tipo is None: m = f"inclinacoes nao formam figura (sup {a_s/px*100:+.2f}%/dia, inf {a_i/px*100:+.2f}%/dia)"
        elif mastro < (sc.MASTRO_MIN if tipo in ("BANDEIRA","FLAMULA","CUNHA") else sc.MASTRO_MIN_OUTRAS):
            m = f"{tipo}: mastro {mastro:+.1f}% fraco (minimo {sc.MASTRO_MIN if tipo in ('BANDEIRA','FLAMULA','CUNHA') else sc.MASTRO_MIN_OUTRAS}%)"
        elif np.isfinite(contr) and contr > sc.CONTR_MAX: m = f"{tipo}: sem contracao (amplitude {contr:.2f}x, maximo {sc.CONTR_MAX}x)"
        elif np.isfinite(vc) and vc > sc.VOL_CONTR_MAX: m = f"{tipo}: volume {vc:.2f}x o de antes (maximo {sc.VOL_CONTR_MAX}x)"
        else: m = f"{tipo}: VALIDA (altura {alt:.1f}%, linha de cima {sup:.2f})"
        linhas.append((L, m))
    for L, m in linhas[:14]:
        print(f"        {L:>2} pregoes: {m}")
    if len(linhas) > 14:
        print(f"        ... e mais {len(linhas)-14} janelas, todas reprovadas")


if __name__ == "__main__":
    main()
