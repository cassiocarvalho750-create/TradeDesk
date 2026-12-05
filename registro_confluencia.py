#!/usr/bin/env python3
"""
Registro da CONFLUENCIA (forward testing).

A cada dia de pregao fechado, tira uma "foto" da aba Confluencia — o cruzamento
DIDI x Qullamaggie — e grava uma linha por ativo num CSV historico. No futuro,
com meses de dados, roda-se o backtest sobre esses sinais REAIS (gerados ao
vivo, sem vies de olhar o futuro) para medir se a confluencia funciona e qual
prioridade / posicao na fila rende mais.

Replica EXATAMENTE a logica de docs/TradeDeskConfluencia.html:
  - DIDI aprovado: confluencia OR bb_primeira OR adx_ago==0
    (o DIDI escondido na pagina — atrasado ou cruz 6-10d — entra aqui quando ha
     confluencia com o Qullamaggie ou com uma figura de consolidacao)
  - prioridades = ESTRELAS (desde 28/11/2026):
      1 = ★★★ DIDI + Qullamaggie (rompendo ou consolidando)
      2 = ★★  DIDI + figura de consolidacao (bandeira/flamula/retangulo/triangulo)
      3 = ★   so DIDI
      4 = —   so Qullamaggie rompeu
    (de 26/09 a 28/11/2026: 1 = DIDI+rompeu, 2 = DIDI+consolidando, 3 = so DIDI, 4 = so rompeu;
     antes de 26/09 o 3 e o 4 eram invertidos. O backtest recalcula pelas colunas de sinais.)
  - ordem: prioridade -> faixa de momentum (forte>=30 / medio 10-30 / fraco<10 /
    sem dado) -> menor R% -> elite -> maior mom3
  - registra ordem_geral (posicao na lista toda) e ordem_subgrupo (dentro da prioridade)

Arquivo: historico_confluencia.csv
Anti-duplicata: nao grava o mesmo (data,ticker) duas vezes no mesmo dia.
A prova de erro: so grava se TODOS os mercados presentes na foto ja fecharam
hoje (BRT); se algum candle ainda esta em formacao, pula o dia inteiro (a foto
so vale com tudo fechado, senao rompimentos/precos sao provisorios).
"""
import os, csv, json, datetime

DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(DIR, "historico_confluencia.csv")

FECHAMENTO_BRT = {
    "EUA": (18, 15),
    "B3":  (18, 30),
}

CAMPOS = [
    "data",
    "ordem_geral",      # posicao na lista TOTAL (1 = topo)
    "prioridade",       # 1 / 2 / 3 / 4
    "ordem_subgrupo",   # posicao DENTRO da prioridade (1 = topo do subgrupo)
    "ticker", "market",
    # dados de entrada (do Qulla quando existe, senao do DIDI):
    "entrada", "stop", "alvo", "r_pct",
    # sinais que compoem a prioridade:
    "tem_didi", "q_rompeu", "q_consolidando", "elite",
    # momentum (com fallback DIDI):
    "mom1", "mom3", "mom6", "faixa_mom",
    # contexto DIDI (quando aplicavel):
    "didi_tipo", "quality", "engolfo_sem",
    # contexto Qulla (quando aplicavel):
    "consol_dias", "acima_ema20",
    # figura de consolidacao (quando aplicavel):
    "tem_cons", "cons_tipo", "cons_status",
]


def _agora_brt(agora=None):
    if agora:
        return agora
    tz = datetime.timezone(datetime.timedelta(hours=-3))
    return datetime.datetime.now(datetime.timezone.utc).astimezone(tz)


def _mercado_fechado(market, agora=None):
    agora = _agora_brt(agora)
    if agora.weekday() >= 5:
        return True
    h, m = FECHAMENTO_BRT.get(market, (18, 30))
    limite = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    return agora >= limite


def _norm(tk):
    return (tk or "").replace(".SA", "").upper()


def _didi_aprovado(a):
    if a.get("cruz_antigo"): return False   # cruzamento ha 6-10 pregoes: so vale junto com o Qulla
    return bool(a.get("confluencia")) or bool(a.get("bb_primeira")) or (a.get("adx_ago") == 0)


def _didi_tipo(a):
    conf = bool(a.get("confluencia")); prim = bool(a.get("bb_primeira"))
    adx0 = (a.get("adx_ago") == 0)
    if a.get("cruz_antigo"): return "CRUZ_6_10D"   # cruzamento do DIDI ha 6-10 pregoes
    if conf and prim: return "3JUNTOS_ABERTURA"
    if conf:          return "3JUNTOS"
    if prim:          return "ABERTURA"
    if adx0:          return "ADXHOJE"
    return "ATRASADO"   # sem gatilho fresco hoje (so entra junto com o Qulla)


def _faixa_mom(m3):
    if m3 is None: return 3
    if m3 >= 30:   return 0   # forte
    if m3 >= 10:   return 1   # medio
    return 2                  # fraco

_FAIXA_ROT = {0: "forte", 1: "medio", 2: "fraco", 3: "sem_dado"}


def _carrega_chaves(path):
    chaves = set()
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                chaves.add((row.get("data", ""), row.get("ticker", "")))
    return chaves


def _le_painel(path):
    try:
        with open(path, encoding="utf-8") as f:
            return (json.load(f) or {}).get("ativos", []) or []
    except Exception:
        return []


def montar_confluencia(didi_ativos, qulla_ativos, cons_ativos=None):
    """Reproduz a lista ordenada da aba Confluencia. Retorna lista de dicts ja
    na ordem final, com prioridade e campos calculados."""
    # DIDI fresco entra sempre; ATRASADO (sem gatilho novo hoje) so junto com o Qulla (P1/P2)
    didi = {}; atrasado = set()
    for a in didi_ativos:
        k = _norm(a.get("ticker"))
        if _didi_aprovado(a):
            didi[k] = a; atrasado.discard(k)
        elif k not in didi:
            didi[k] = a; atrasado.add(k)
    qulla = {}
    for a in qulla_ativos:
        qulla[_norm(a.get("ticker"))] = a
    cons = {}
    for a in (cons_ativos or []):
        cons[_norm(a.get("ticker"))] = a

    tickers = set(didi) | set(qulla) | set(cons)
    linhas = []
    for tk in tickers:
        d = didi.get(tk); q = qulla.get(tk); co = cons.get(tk)
        if d is not None and tk in atrasado and q is None and co is None:
            continue   # DIDI escondido (atrasado/cruz antigo) sozinho: fica de fora.
                       # Junto com o Qulla (★★★) ou com uma figura (★★) ele conta.
        tem_didi = d is not None
        q_rompeu = bool(q and q.get("rompendo"))
        q_cons = bool(q and not q.get("rompendo"))
        tem_cons = co is not None
        # ESTRELAS (nov/2026): 1 = DIDI+Qulla, 2 = DIDI+figura, 3 = so DIDI, 4 = so Qulla rompeu
        if tem_didi and q is not None: prio = 1
        elif tem_didi and tem_cons:    prio = 2
        elif tem_didi:                 prio = 3
        elif q_rompeu:                 prio = 4
        else:                          continue  # so consolidando (Qulla ou figura) sem DIDI: fora

        # entrada: do Qulla quando existe (rompimento), senao o close do DIDI
        # (assim a prioridade 4 tambem fica backtestavel no forward test).
        # execucao validada: com rompimento (P1/P3) usa entrada/stop do Qulla;
        # sem rompimento (P2/P4) segue o DIDI: entrada no fechamento, stop no pivo, alvo 3R
        if q_rompeu:
            entrada, stop, alvo = q.get("entrada"), q.get("stop"), q.get("alvo_3r")
        else:
            entrada = d.get("close") if d else None
            stop = d.get("stop") if d else None
            alvo = round(entrada + 3 * (entrada - stop), 2) if (entrada and stop and entrada > stop) else None
        rpct = None
        if entrada and stop and entrada > 0:
            rpct = round((entrada - stop) / entrada * 100, 2)

        def _mom(k):
            v = q.get(k) if q else None
            if v is None and d is not None:
                v = d.get(k)
            return v
        m1, m3, m6 = _mom("mom1"), _mom("mom3"), _mom("mom6")

        linhas.append({
            "ticker": tk,
            "market": (q.get("market") if q else None) or (d.get("market") if d else "") or "",
            "prioridade": prio,
            "tem_didi": tem_didi, "q_rompeu": q_rompeu, "q_consolidando": q_cons,
            "elite": bool(q.get("puro")) if q else False,
            "entrada": entrada, "stop": stop, "alvo": alvo, "r_pct": rpct,
            "mom1": m1, "mom3": m3, "mom6": m6, "_fx": _faixa_mom(m3),
            "faixa_mom": _FAIXA_ROT[_faixa_mom(m3)],
            "didi_tipo": _didi_tipo(d) if d else "",
            "quality": d.get("quality") if d else None,
            "engolfo_sem": (d.get("engolfo_sem") if d else None),
            # vai para o fim do grupo: Bollinger quase nao abriu (<5%) ou candle vermelho no gatilho
            "_no_fim": bool(d and (d.get("candle_vermelho") or (d.get("bb_abre_pct") is not None and d.get("bb_abre_pct") < 5))),
            "tem_cons": tem_cons,
            "cons_tipo": co.get("tipo") if co else "",
            "cons_status": co.get("status") if co else "",
            "consol_dias": q.get("consol_dias") if q else None,
            "acima_ema20": (bool(q.get("acima_ema20")) if q else None),
            "forming": bool(q.get("forming")) if q else False,
        })

    # mesma ordenacao da pagina: prio -> faixa mom -> menor R% -> elite -> maior mom3
    # chave de momentum POR PRIORIDADE (igual a pagina):
    #  prio 1: so menor R% | prio 4 (so rompeu): 3M<30 topo, 30-60 meio, 60+ fim | prio 2 e 3: faixa como antes
    def _chave_mom(x):
        if x["prioridade"] == 1: return 0
        if x["prioridade"] == 4:
            m = x["mom3"]
            if m is None: return 1
            if m >= 60: return 2
            if m >= 30: return 1
            return 0
        return x["_fx"]
    # ranking (igual a pagina): 1 DIDI+rompeu, 2 DIDI+consolid, 3 so DIDI, 4 so rompeu
    # prio 3 (so DIDI): so pelo momentum 3M, do maior para o menor (igual a pagina)
    # ORDEM (out/2026, igual a pagina): nas prioridades com DIDI (1, 2 e 3) vale a NOTA de qualidade,
    # da maior para a menor, com "Bollinger quase nao abriu"/"candle vermelho" no fim do grupo.
    # A prioridade 4 (so rompeu) segue como antes.
    # dentro das 3 estrelas, o Qulla ROMPENDO vem antes do consolidando (igual a pagina)
    linhas.sort(key=lambda x: (
        x["prioridade"],
        (0 if x["q_rompeu"] else 1) if x["prioridade"] == 1 else 0,
        (1 if x["_no_fim"] else 0) if x["prioridade"] <= 3 else 0,
        # desempate: faixa de 5 pontos de nota -> engolfo semanal -> nota exata (igual a pagina)
        (-((x["quality"] or -1)//5) if x["prioridade"] <= 3 else 0),
        (0 if x.get("engolfo_sem") else 1) if x["prioridade"] <= 3 else 0,
        (-(x["quality"]) if x["quality"] is not None else 1.0) if x["prioridade"] <= 3 else 0,
        _chave_mom(x),
        (1e9 if x["r_pct"] is None else x["r_pct"]),
        0 if x["elite"] else 1,
        -(x["mom3"] or 0),
    ))
    return linhas


def _painel(nome):
    """Le o painel preferindo a RAIZ (onde os scanners acabaram de escrever),
    caindo para docs/ (copia publicada) se nao existir na raiz."""
    raiz = os.path.join(DIR, nome)
    if os.path.exists(raiz):
        return _le_painel(raiz)
    return _le_painel(os.path.join(DIR, "docs", nome))


def _migra_cabecalho():
    """Se o CSV foi criado com menos colunas, reescreve com o cabecalho atual
    (linhas antigas ficam com as colunas novas em branco). Roda uma vez so."""
    if not os.path.exists(CSV_PATH):
        return
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        if r.fieldnames and all(c in r.fieldnames for c in CAMPOS):
            return
        linhas = list(r)
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, extrasaction="ignore")
        w.writeheader()
        for ln in linhas:
            w.writerow({c: ln.get(c, "") for c in CAMPOS})
    print(f"  [registro Confluencia] CSV migrado para {len(CAMPOS)} colunas")


def registrar(didi_ativos=None, qulla_ativos=None, cons_ativos=None, data=None, agora=None):
    """Tira a foto da Confluencia e grava no CSV. Se os painels nao forem
    passados, le painel_us/painel_b3/painel_qulla (raiz, ou docs/ como fallback)."""
    data = data or str(datetime.date.today())
    if didi_ativos is None:
        didi_ativos = _painel("painel_us.json") + _painel("painel_b3.json")
    if qulla_ativos is None:
        qulla_ativos = _painel("painel_qulla.json")
    if cons_ativos is None:
        cons_ativos = _painel("painel_consolidacao.json")

    linhas = montar_confluencia(didi_ativos, qulla_ativos, cons_ativos)
    if not linhas:
        print("  [registro Confluencia] nada a registrar (lista vazia)")
        return 0

    # a prova de erro: so grava se TODOS os mercados presentes ja fecharam,
    # e se nenhum ativo esta 'em formacao' (candle provisorio).
    mercados = {ln["market"] for ln in linhas}
    if any(not _mercado_fechado(mk, agora) for mk in mercados):
        abertos = [mk for mk in mercados if not _mercado_fechado(mk, agora)]
        print(f"  [registro Confluencia] pulado: mercado(s) ainda aberto(s): {', '.join(abertos)}")
        return 0
    if any(ln["forming"] for ln in linhas):
        print("  [registro Confluencia] pulado: ha ativo em formacao (candle provisorio)")
        return 0

    _migra_cabecalho()
    ja = _carrega_chaves(CSV_PATH)
    # numera ordem geral e ordem no subgrupo
    sub = {}
    registros = []
    for i, ln in enumerate(linhas, start=1):
        p = ln["prioridade"]
        sub[p] = sub.get(p, 0) + 1
        if (data, ln["ticker"]) in ja:
            continue
        registros.append({
            "data": data,
            "ordem_geral": i,
            "prioridade": p,
            "ordem_subgrupo": sub[p],
            "ticker": ln["ticker"], "market": ln["market"],
            "entrada": ln["entrada"], "stop": ln["stop"], "alvo": ln["alvo"], "r_pct": ln["r_pct"],
            "tem_didi": ln["tem_didi"], "q_rompeu": ln["q_rompeu"],
            "q_consolidando": ln["q_consolidando"], "elite": ln["elite"],
            "mom1": ln["mom1"], "mom3": ln["mom3"], "mom6": ln["mom6"], "faixa_mom": ln["faixa_mom"],
            "didi_tipo": ln["didi_tipo"], "quality": ln["quality"],
            "engolfo_sem": ln["engolfo_sem"],
            "consol_dias": ln["consol_dias"], "acima_ema20": ln["acima_ema20"],
            "tem_cons": ln["tem_cons"], "cons_tipo": ln["cons_tipo"], "cons_status": ln["cons_status"],
        })

    if not registros:
        print(f"  [registro Confluencia] {len(linhas)} na foto, 0 novos (ja registrados hoje)")
        return 0

    existe = os.path.exists(CSV_PATH)
    with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        if not existe:
            w.writeheader()
        for r in registros:
            w.writerow(r)
    print(f"  [registro Confluencia] +{len(registros)} sinais em historico_confluencia.csv "
          f"(prio1:{sub.get(1,0)} prio2:{sub.get(2,0)} prio3:{sub.get(3,0)} prio4:{sub.get(4,0)})")
    return len(registros)


if __name__ == "__main__":
    registrar()
