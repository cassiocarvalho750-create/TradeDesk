#!/usr/bin/env python3
"""FILTRO DE TENDENCIA — a lista de ativos que podem ser operados no DIARIO.

Vem ANTES de qualquer setup: mensal (mare) + semanal (onda). Os criterios estao em
tendencia_qualificada.py. Aqui se baixa o historico longo (10 anos: a media de 50
MESES nao cabe nos 3 anos dos scanners), guarda-se o estado de cada ativo em
filtro_tendencia.json e cada scanner so analisa o que estiver liberado no seu lado.

So age no grafico diario. Semanal, 4h e 2h nao passam por aqui.
Se o filtro nao puder ser calculado, o scanner PARA (o painel anterior fica): melhor
do que publicar ativos sem filtro como se estivessem filtrados.

    python filtro_tendencia.py            # calcula tudo e mostra a lista
    python filtro_tendencia.py --quick    # so os ~40 do teste rapido
"""
import argparse, datetime, json, os

# Desligue um setup trocando True por False: ele volta a varrer o universo inteiro.
LIGADO = {
    "didi": True,               # DIDI compra e venda + radar (EUA e B3)
    "etf": True,
    "forex": True,              # pares e commodities
    "9.1": True,
    "rapf": True,               # RAPF: correcao no diario com o semanal ainda em ordem
    "retorno": True,            # Retorno a media
    "qulla": True,
    "consolidacao": True,       # figuras altistas
    "consolidacao_venda": True, # figuras baixistas
    "compressao": True,
    "insidebar": True,
    "confluencia": True,
    "confluencia_venda": True,
}

DIR = os.path.dirname(os.path.abspath(__file__))
ARQ = os.path.join(DIR, "filtro_tendencia.json")
ANOS = "10y"
LADOS = ("compra", "venda")
_MEM = None
VERSAO = 13              # muda quando o estado ganha campo novo: o arquivo do dia e recalculado


def _hoje(): return datetime.date.today().isoformat()


def _le():
    """O arquivo do dia (ou vazio). De outro dia nao serve: a semana pode ter virado."""
    global _MEM
    if _MEM is None:
        try:
            with open(ARQ, encoding="utf-8") as f: _MEM = json.load(f)
        except Exception: _MEM = {}
    if _MEM.get("gerado") != _hoje() or _MEM.get("versao") != VERSAO:
        _MEM = {"gerado": _hoje(), "versao": VERSAO, "estados": {}, "sem_historico": [], "falhou": []}
    return _MEM


def _mercado(tk):
    if tk.endswith(".SA"): return "B3"
    if tk.endswith("=X"): return "Forex"
    if tk.endswith("=F"): return "Commodities"
    try:
        import etf_universe as eu
        if tk in set(eu.get_etfs()): return "ETF"
    except Exception: pass
    return "EUA"


def _grava(m):
    m["gerado_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    m["ligado"] = LIGADO
    m["liberados"] = {l: sorted(t for t, e in m["estados"].items() if e[l]["liberado"] and e["liq"])
                      for l in LADOS}
    m["n_analisados"] = sum(1 for e in m["estados"].values() if e["liq"])
    m["n_mensal"] = {l: sum(1 for e in m["estados"].values() if e["liq"] and e[l]["mensal_ok"]) for l in LADOS}
    with open(ARQ, "w", encoding="utf-8") as f: json.dump(m, f, ensure_ascii=False)
    # qualidade dos dados por mercado: data do ultimo candle e quantos vieram sem fechamento
    dq = {}
    for e in m["estados"].values():
        q = dq.setdefault(e["mercado"], {"n": 0, "refeito": 0, "descartado": 0, "_c": {}, "_f": {}})
        q["n"] += 1; q["_c"][e["candle"]] = q["_c"].get(e["candle"], 0) + 1
        if e.get("fech"): q[e["fech"]] += 1
        for x in e.get("falta") or []: q["_f"][x] = q["_f"].get(x, 0) + 1
    for q in dq.values():
        c = q.pop("_c"); q["candle"] = max(c, key=c.get)
        f = q.pop("_f"); q["faltando"] = sorted(x for x, n in f.items() if n > 0.2*q["n"])
    m["dados"] = dq
    # por que cada ativo NAO esta na lista de compra: M=medias do mensal fora de ordem, I=alguma
    # delas nao aponta para cima, T=topos e fundos do semanal, S=medias do semanal, R=respeito, L=liquidez
    def motivo(e):
        x = e["compra"]
        return "".join(k for k, ruim in (("M", not x["mensal_alinhado"]), ("I", not x["mensal_apontado"]),
            ("T", not x["p1_topos_fundos"]), ("S", x["p2_medias"] == "nao"), ("R", not x["p3_respeita"]),
            ("L", not e["liq"])) if ruim)
    barrados = {t: motivo(e) for t, e in m["estados"].items() if not (e["compra"]["liberado"] and e["liq"])}
    # versao enxuta para as paginas: so a lista e as contagens
    lista = {l: [{"t": t.replace(".SA", ""), "m": m["estados"][t]["mercado"],
                  "p": m["estados"][t][l]["media_parada"], "a": m["estados"][t][l]["apoio_agora"],
                  "x": m["estados"][t][l]["p2_medias"]} for t in m["liberados"][l]] for l in LADOS}
    with open(os.path.join(DIR, "painel_filtro.json"), "w", encoding="utf-8") as f:
        json.dump({"gerado": m["gerado"], "gerado_utc": m["gerado_utc"], "ligado": LIGADO,
                   "n_analisados": m["n_analisados"], "n_mensal": m["n_mensal"],
                   "n_sem_historico": len(m["sem_historico"]), "dados": m["dados"], "barrados_compra": barrados,
                   "sem_historico": sorted(m["sem_historico"]), "nao_baixaram": sorted(m["falhou"]), "lista": lista}, f, ensure_ascii=False)


def garante(tickers):
    """Calcula o que ainda falta para estes tickers no dia de hoje."""
    import scanner as sc, run_backtest_v2 as rb, tendencia_qualificada as tq
    m = _le()
    vistos = set(m["estados"]) | set(m["sem_historico"]) | set(m["falhou"])
    falta = [t for t in dict.fromkeys(tickers) if t not in vistos]
    if not falta: return m
    print(f"  [filtro] mensal + semanal: calculando {len(falta)} ativo(s), {ANOS} de historico")
    sc.TF_CONFIG["filtro"] = ("1d", ANOS, None)
    dados = sc.fetch_batch(falta, timeframe="filtro", chunk=100)
    if len(falta) >= 20 and len(dados) < 0.5*len(falta):
        raise RuntimeError(f"filtro de tendencia: so {len(dados)} de {len(falta)} ativos baixaram")
    us, b3 = float(getattr(rb, "US_MIN_VOL_FIN_MI", 5.0)), float(getattr(rb, "B3_MIN_VOL_FIN_MI", 5.0))
    for t in falta:
        d = dados.get(t)
        if d is None: m["falhou"].append(t); continue
        d = d.dropna(subset=["Close"])
        try: e = {l: tq.avalia(d, l) for l in LADOS}
        except Exception as ex:
            print(f"  [filtro] {t}: {ex}"); m["falhou"].append(t); continue
        if not e["compra"] or not e["compra"]["mensal_hist"]: m["sem_historico"].append(t); continue
        e["compra"]["forca"] = tq.forca(d)     # so ordena os cards do RAPF e do 9.1
        e["compra"]["topo10"] = tq.topo10(d)   # idem: ha quanto tempo foi o topo de 10 anos
        e["mercado"] = _mercado(t)
        e["candle"] = d.index[-1].strftime("%Y-%m-%d")
        e["fech"] = sc.SEM_FECHAMENTO.get(t)   # None = veio completo do Yahoo
        e["falta"] = [x.strftime("%Y-%m-%d") for x in sc.DIAS_FALTANDO.get(t, [])]
        e["liq"] = True if e["mercado"] == "Forex" else bool(sc._liquidez_ok(t, d, us, b3))
        # RAPF e 9.1 no SEMANAL: aproveita os 10 anos ja baixados; so exige o mensal
        if e["liq"] and e["compra"]["mensal_ok"] and e["mercado"] in ("EUA", "B3"):
            try:
                import scanner_semanal_rapf; e["sem50"], e["semanal_rapf"] = scanner_semanal_rapf.avalia(d, e["mercado"])
                ant = scanner_semanal_rapf.anterior(d, e["mercado"])
                if e["semanal_rapf"] or ant:                  # so para quem deu gatilho: DIDI e figuras do diario
                    import diario_semanal; e["diario"] = diario_semanal.avalia(d, e["mercado"], [r for r in e["semanal_rapf"] if r["status"] == "ORDEM"] + ([ant] if ant else []))
                    if ant: e["semanal_ant"] = ant
                    if not e["semanal_rapf"] and not e["diario"]["entradas"]: del e["diario"]     # gatilho velho sem entrada do DIDI no prazo
            except Exception as ex: print(f"  [semanal] {t}: {ex}")
        # RAPF e 9.1 no MENSAL, com a entrada do DIDI no semanal: nao depende do filtro
        if e["liq"] and e["mercado"] in ("EUA", "B3"):
            try: import scanner_mensal_rapf; e.update(scanner_mensal_rapf.calcula(d, e["mercado"]))
            except Exception as ex: print(f"  [mensal] {t}: {ex}")
        if e["liq"] and (e["compra"]["liberado"] or e.get("diario") or e.get("didi_semanal")):        # mensal e semanal para o relatorio da operacao
            try: import graf_relatorio; e["graf_rel"] = graf_relatorio.series(d)
            except Exception as ex: print(f"  [relatorio] {t}: {ex}")
        m["estados"][t] = e
        if e["liq"] and (any(e[l]["liberado"] for l in LADOS) or e.get("diario") or e.get("didi_semanal")):    # ficha para o botao "Analisar com Claude"
            try:
                import ficha_ativo; ficha_ativo.grava(t, d, e, e["mercado"])
            except Exception as ex: print(f"  [ficha] {t}: {ex}")
    _grava(m)
    return m


def libera(tickers, lado, setup):
    """So os tickers que podem ser operados neste lado. Setup desligado: devolve todos."""
    tickers = list(tickers)
    if not LIGADO.get(setup, False) or not tickers: return tickers
    est = garante(tickers)["estados"]
    ok = [t for t in tickers if t in est and est[t][lado]["liberado"]]
    print(f"  [filtro] {setup} {lado}: {len(ok)} de {len(tickers)} ativos liberados pelo mensal + semanal")
    return ok


def estado(tk, lado):
    """Diagnostico para o selo do card (None se o ativo nao foi avaliado hoje)."""
    e = _le()["estados"].get(tk)
    return e[lado] if e else None


def ajusta_cabecalho(arq, campos):
    """Historico em CSV que ganhou coluna nova: regrava com o cabecalho atual, sem perder linhas."""
    import csv
    if not os.path.exists(arq): return
    with open(arq, encoding="utf-8", newline="") as f:
        r = csv.DictReader(f); velho = r.fieldnames or []; linhas = list(r)
    if velho == campos: return
    campos_ok = campos + [c for c in velho if c and c not in campos]
    if campos_ok != campos: raise RuntimeError(f"{arq}: coluna desconhecida {campos_ok[len(campos):]}")
    with open(arq + ".tmp", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore"); w.writeheader(); w.writerows(linhas)
    os.replace(arq + ".tmp", arq)


def main():
    import run_backtest_v2 as rb
    ap = argparse.ArgumentParser(); ap.add_argument("--quick", action="store_true"); a = ap.parse_args()
    m = garante(rb.get_universe(quick=a.quick))
    print(f"\n  {m['n_analisados']} ativos liquidos com historico | sem 50 meses de historico: "
          f"{len(m['sem_historico'])} | nao baixaram: {len(m['falhou'])}")
    for l in LADOS:
        x = m["liberados"][l]
        print(f"  {l.upper()}: mensal ok {m['n_mensal'][l]} | liberados {len(x)}")
        print("   ", " ".join(t.replace(".SA", "") for t in x))


if __name__ == "__main__":
    # roda como modulo importado, para a memoria ser a mesma que os scanners enxergam
    import filtro_tendencia as _f
    _f.main()
