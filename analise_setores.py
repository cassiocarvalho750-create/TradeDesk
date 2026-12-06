#!/usr/bin/env python3
"""
FORCA SETORIAL — quais setores estao disparando junto, e em que ponto do ciclo

A cada rodada do scanner, agrupa os sinais do dia por setor e por industria.
Quando 2 ou mais ativos do mesmo grupo dao entrada no mesmo pregao, o grupo
entra na analise: o termometro e o ETF do setor (XLV, XLRE, SMH...), medido no
diario, no semanal e no mensal.

O que a analise responde:
  - o setor esta forte tambem nos tempos maiores, ou so no diario?
  - o ciclo esta COMECANDO (medias virando no mensal, poucos meses acima da
    EMA20 mensal) ou ja vem de longe?
  - ha quanto tempo esse setor vem aparecendo nos scans? (le o historico de
    sinais — e a resposta para "se eu tivesse percebido antes")

Nao entra aqui, de proposito: a surpresa nos resultados trimestrais. O dado do
Yahoo e instavel e merece um teste proprio antes de virar criterio.

USO:
  python analise_setores.py              # usa os paineis publicados
  python analise_setores.py --min 2      # minimo de ativos no grupo (padrao 2)
"""
import argparse, csv, datetime, json, os

import numpy as np
import pandas as pd

DIR = os.path.dirname(os.path.abspath(__file__))
SAIDA = os.path.join(DIR, "painel_setores_forca.json")
HIST = os.path.join(DIR, "historico_sinais_didi.csv")
PAINEIS_DIA = [("painel_us.json", "EUA"), ("painel_b3.json", "B3")]
PAINEIS_SEM = [("painel_us_1wk.json", "EUA"), ("painel_b3_1wk.json", "B3")]


def _json(nome):
    for p in (os.path.join(DIR, nome), os.path.join(DIR, "docs", nome)):
        try:
            with open(p, encoding="utf-8") as f: return json.load(f)
        except Exception:
            continue
    return None


def ema(s, n): return s.ewm(span=n, adjust=False).mean()


def metricas(c, curta=20, longa=50):
    """Leitura de tendencia de uma serie de fechamentos (ja no timeframe certo)."""
    if c is None or len(c) < longa + 5: return None
    ec, el = ema(c, curta), ema(c, longa)
    px = float(c.iloc[-1])
    acima_c = px > float(ec.iloc[-1]); acima_l = px > float(el.iloc[-1])
    incl = (float(ec.iloc[-1])/float(ec.iloc[-4]) - 1.0)*100.0 if len(c) >= 4 else 0.0
    def streak(cond):
        n = 0
        for v in reversed(list(cond.values)):
            if bool(v): n += 1
            else: break
        return n
    return {"close": round(px, 2),
            "ema_curta": round(float(ec.iloc[-1]), 2), "ema_longa": round(float(el.iloc[-1]), 2),
            "acima_curta": bool(acima_c), "acima_longa": bool(acima_l),
            "incl_curta": round(incl, 2),
            "barras_acima_curta": streak(c > ec), "barras_acima_longa": streak(c > el),
            "alta": bool(acima_c and acima_l and incl > 0)}


def cruz_mensal(c, curta=10, longa=20, limite=18):
    """Ha quantos meses a EMA10 mensal cruzou para cima da EMA20 mensal.
    None quando nao esta acima ou quando o cruzamento e antigo demais (mais de
    18 meses ja nao e noticia, e virada de ciclo)."""
    if c is None or len(c) < longa + 6: return None
    ec, el = ema(c, curta).values, ema(c, longa).values
    if not (ec[-1] > el[-1]): return None
    for k in range(1, min(limite, len(ec)-1)):
        if ec[-1-k] <= el[-1-k]: return k
    return None


def fase_do_ciclo(m, cruz):
    """Classifica o ciclo a partir do mensal."""
    if m is None: return "sem dado"
    if not m["acima_curta"]: return "fraco"
    meses = m["barras_acima_curta"]
    if meses <= 4 or (cruz is not None and cruz <= 4): return "iniciando"
    if meses <= 15: return "em andamento"
    return "maduro"


def semanal_de(d):
    """Fechamentos semanais (sexta) a partir do diario."""
    if d is None or d.empty: return None
    w = d.resample("W-FRI").agg({"Close": "last"}).dropna()
    return w["Close"] if len(w) else None


def sinais_de_hoje(mapa):
    """Sinais do pregao, por ticker, com o setor e a industria do mapa."""
    tk_map = mapa.get("tickers", {})
    saida = {}; sem_mapa = []
    for nome, _mk in PAINEIS_DIA:
        d = _json(nome)
        if not d: continue
        for a in (d.get("ativos") or []):
            tk = (a.get("ticker") or "").upper().replace(".SA", "")
            if not tk or tk in saida: continue
            if a.get("atrasado") or a.get("radar"): continue   # so gatilho fresco
            info = tk_map.get(tk)
            if not info: sem_mapa.append(tk); continue
            saida[tk] = {"ticker": tk, "market": a.get("market") or "EUA",
                         "quality": a.get("quality"), "tv": a.get("tv"),
                         "ctx123": bool(a.get("ctx123")), "forca_dia": bool(a.get("forca_dia")),
                         "setor": info.get("setor_pt") or info.get("setor") or "",
                         "industria": info.get("industria") or "",
                         "etf_setor": info.get("etf_setor") or "",
                         "etf_industria": info.get("etf_industria")}
    return saida, sem_mapa


def tickers_do_semanal():
    """Tickers que tambem deram entrada no semanal (reforca muito o grupo)."""
    out = set()
    for nome, _ in PAINEIS_SEM:
        d = _json(nome)
        for a in ((d or {}).get("ativos") or []):
            tk = (a.get("ticker") or "").upper().replace(".SA", "")
            if tk and not a.get("atrasado"): out.add(tk)
    return out


def historico_por_ticker():
    """{ticker: [datas]} do historico de sinais do DIDI."""
    h = {}
    if not os.path.exists(HIST): return h
    try:
        with open(HIST, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                tk = (row.get("ticker") or "").upper().replace(".SA", "")
                dt = (row.get("data") or "")[:10]
                if tk and dt: h.setdefault(tk, []).append(dt)
    except Exception:
        pass
    return h


def recorrencia(tickers, hist, hoje):
    """Quantos sinais esse grupo deu nos ultimos 7/30/90 dias e desde quando
    vem aparecendo sem sumir por mais de 30 dias."""
    datas = sorted({d for tk in tickers for d in hist.get(tk, [])})
    if not datas: return {"d7": 0, "d30": 0, "d90": 0, "desde": None, "ultimo": None,
                          "n_streak": 0, "total": 0}
    dd = [datetime.date.fromisoformat(x) for x in datas]
    jan = lambda n: sum(1 for x in dd if (hoje - x).days <= n)
    ini = dd[-1]; n = 1
    for i in range(len(dd)-1, 0, -1):
        if (dd[i] - dd[i-1]).days <= 30: ini = dd[i-1]; n += 1
        else: break
    return {"d7": jan(7), "d30": jan(30), "d90": jan(90),
            "desde": ini.isoformat(), "ultimo": dd[-1].isoformat(),
            "dias_desde": (hoje - ini).days, "n_streak": n, "total": len(dd)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min", type=int, default=2, help="minimo de ativos no grupo (padrao 2)")
    a = ap.parse_args()

    mapa = _json("setores_map.json")
    if not mapa or not mapa.get("tickers"):
        print("  [setores] setores_map.json vazio ou ausente — rode mapa_setores.py antes."); return

    hits, sem_mapa = sinais_de_hoje(mapa)
    if not hits:
        print("  [setores] nenhum sinal fresco nos paineis de hoje.")
    sem = tickers_do_semanal()

    # agrupa nos dois niveis
    # o grupo e por MERCADO tambem: o ETF americano nao e termometro de acao da
    # B3, entao os grupos da B3 ficam sem ETF em vez de usar um proxy errado
    grupos = {}
    for tk, h in hits.items():
        mk = h["market"]
        for nivel, nome, etf in (("setor", h["setor"], h["etf_setor"]),
                                 ("industria", h["industria"], h["etf_industria"] or h["etf_setor"])):
            if not nome: continue
            k = (nivel, nome, mk)
            g = grupos.setdefault(k, {"nivel": nivel, "nome": nome, "market": mk,
                                      "etf": (etf if mk != "B3" else ""), "tk": []})
            g["tk"].append(h)
    fortes = [g for g in grupos.values() if len(g["tk"]) >= a.min]
    # industria que repete exatamente os mesmos ativos do setor nao agrega nada:
    # fica so o setor, para nao duplicar o mesmo grupo na pagina
    conj_setor = {frozenset(h["ticker"] for h in g["tk"]) for g in fortes if g["nivel"] == "setor"}
    fortes = [g for g in fortes
              if g["nivel"] == "setor" or frozenset(h["ticker"] for h in g["tk"]) not in conj_setor]
    print(f"  [setores] {len(hits)} sinal(is) com setor | {len(sem_mapa)} sem mapa | "
          f"{len(fortes)} grupo(s) com {a.min}+ ativos")

    # baixa os ETFs necessarios: diario (p/ diario e semanal) e mensal
    etfs = sorted({g["etf"] for g in fortes if g["etf"]})
    dia = {}; mes = {}
    if etfs:
        import scanner as sc
        sc.TF_CONFIG["setor_d"] = ("1d", "5y", None)
        sc.TF_CONFIG["setor_m"] = ("1mo", "max", None)
        print(f"  [setores] baixando {len(etfs)} ETF(s): {', '.join(etfs)}")
        try: dia = sc.fetch_batch(etfs, timeframe="setor_d", chunk=25) or {}
        except Exception as e: print(f"  [setores] falha no diario dos ETFs: {e}")
        try: mes = sc.fetch_batch(etfs, timeframe="setor_m", chunk=25) or {}
        except Exception as e: print(f"  [setores] falha no mensal dos ETFs: {e}")

    hist = historico_por_ticker()
    todos_do_grupo = {}
    for tk, info in mapa["tickers"].items():
        mk = info.get("market") or "EUA"
        todos_do_grupo.setdefault(("setor", info.get("setor_pt") or info.get("setor") or "", mk), set()).add(tk)
        todos_do_grupo.setdefault(("industria", info.get("industria") or "", mk), set()).add(tk)

    hoje = datetime.date.today()
    saida = []
    for g in sorted(fortes, key=lambda x: (-len(x["tk"]), x["nivel"])):
        etf = g["etf"]
        dd = dia.get(etf); dm = mes.get(etf)
        m_dia = metricas(dd["Close"].astype(float)) if dd is not None and not dd.empty else None
        m_sem = metricas(semanal_de(dd)) if dd is not None and not dd.empty else None
        cm = dm["Close"].astype(float) if dm is not None and not dm.empty else None
        m_mes = metricas(cm, curta=10, longa=20) if cm is not None else None
        cruz = cruz_mensal(cm) if cm is not None else None
        rec = recorrencia(todos_do_grupo.get((g["nivel"], g["nome"], g["market"]), set()), hist, hoje)
        no_semanal = [h["ticker"] for h in g["tk"] if h["ticker"] in sem]
        saida.append({
            "nivel": g["nivel"], "nome": g["nome"], "market": g["market"], "etf": etf,
            "n_hoje": len(g["tk"]),
            "ativos": sorted(g["tk"], key=lambda h: -(h.get("quality") or 0)),
            "tambem_no_semanal": no_semanal,
            "diario": m_dia, "semanal": m_sem, "mensal": m_mes,
            "cruz_mensal": cruz, "ciclo": fase_do_ciclo(m_mes, cruz),
            "recorrencia": rec,
        })

    payload = {"gerado": hoje.isoformat(),
               "gerado_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "min_sinais": a.min, "n_sinais": len(hits), "sem_mapa": len(sem_mapa),
               "grupos": saida}
    with open(SAIDA, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    for g in saida:
        mm = g["mensal"]; ss = g["semanal"]
        print(f"    {g['n_hoje']}x {g['nome'][:34]:<34} {g['etf'] or '—':<5} "
              f"ciclo {g['ciclo']:<13} "
              f"semanal {'alta' if (ss and ss['alta']) else '—':<5} "
              f"mensal {(str(mm['barras_acima_curta'])+'m acima') if mm else '—':<10} "
              f"| {g['recorrencia']['d30']} sinais em 30d, desde {g['recorrencia']['desde']}")
    print(f"  [setores] JSON: painel_setores_forca.json ({len(saida)} grupo(s))")


if __name__ == "__main__":
    main()
