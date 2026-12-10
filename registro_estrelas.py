#!/usr/bin/env python3
"""
Registro da CONFLUENCIA POR ESTRELAS (forward testing).

A cada rodada com o pregao ja fechado, tira uma foto da aba Confluencia e grava
uma linha por ativo em historico_estrelas.csv. Em alguns meses da para rodar
  python backtest_sinais_reais.py estrelas
e medir qual grupo de estrelas (e qual criterio) realmente rende mais, com
sinais gerados AO VIVO, sem vies de olhar o futuro.

Diferenca para o registro_confluencia.py: aqui a data gravada e a do PREGAO
(o ultimo candle usado), nao a do dia em que o scan rodou. Assim rodar no
sabado nao cria um dia novo nem duplica a foto da sexta.

A prova de erro: so grava se todos os mercados presentes na foto ja fecharam
(BRT) — com candle em formacao os precos sao provisorios.
"""
import os, csv, datetime

DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(DIR, "historico_estrelas.csv")

FECHAMENTO_BRT = {"EUA": (18, 15), "B3": (18, 30)}

CAMPOS = [
    "data",            # data do pregao (ultimo candle)
    "ordem_geral",     # posicao na lista toda (1 = topo)
    "estrelas",        # 4 / 3 / 2 / 1
    "ordem_subgrupo",  # posicao dentro do grupo de estrelas
    "combo",           # criterios atendidos (ex.: 4+5+6)
    "ticker", "market",
    "entrada", "stop", "alvo_3r", "r_pct",
    # criterios (1, 2 e 3 sao obrigatorios, por isso nao viram coluna)
    "c4_rompe", "c5_didi", "c6_4h", "c7_forma",
    # figura
    "fig_tipo", "fig_dur", "fig_nota", "fig_forca", "fig_gatilho",
    # DIDI
    "didi_nota", "didi_atrasado", "didi_cruz_antigo", "engolfo_sem",
    "bb_fraca", "candle_vermelho",
    # contexto
    "retr_ma", "retr_dias", "incl_ema70", "dist_ema200", "qulla",
]


def _agora_brt(agora=None):
    if agora: return agora
    tz = datetime.timezone(datetime.timedelta(hours=-3))
    return datetime.datetime.now(datetime.timezone.utc).astimezone(tz)


def _mercado_fechado(market, agora=None):
    agora = _agora_brt(agora)
    if agora.weekday() >= 5: return True
    h, m = FECHAMENTO_BRT.get(market, (18, 30))
    return agora >= agora.replace(hour=h, minute=m, second=0, microsecond=0)


def _chaves():
    ch = set()
    if os.path.exists(CSV_PATH):
        with open(CSV_PATH, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                ch.add((row.get("data", ""), row.get("ticker", "")))
    return ch


def _migra_cabecalho():
    """Reescreve o CSV com o cabecalho atual se faltarem colunas (roda uma vez)."""
    if not os.path.exists(CSV_PATH): return
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        if r.fieldnames and all(c in r.fieldnames for c in CAMPOS): return
        linhas = list(r)
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, extrasaction="ignore")
        w.writeheader()
        for ln in linhas: w.writerow({c: ln.get(c, "") for c in CAMPOS})
    print(f"  [registro Estrelas] CSV migrado para {len(CAMPOS)} colunas")


def registrar(hits, agora=None):
    """hits: a lista JA ORDENADA que o scanner_confluencia gerou."""
    if not hits:
        print("  [registro Estrelas] nada a registrar (lista vazia)"); return 0
    mercados = {h.get("market") for h in hits if h.get("market")}
    abertos = [m for m in mercados if not _mercado_fechado(m, agora)]
    if abertos:
        print(f"  [registro Estrelas] pulado: mercado(s) ainda aberto(s): {', '.join(sorted(abertos))}")
        return 0

    _migra_cabecalho()
    ja = _chaves()
    sub = {}; regs = []
    for i, h in enumerate(hits, start=1):
        est = h.get("estrelas"); sub[est] = sub.get(est, 0) + 1
        data = h.get("data_pregao") or str(datetime.date.today())
        tk = (h.get("ticker") or "").replace(".SA", "").upper()
        if (data, tk) in ja: continue
        ent = h.get("entrada") if h.get("entrada") is not None else h.get("close")
        stp = h.get("stop") if h.get("stop") is not None else h.get("fig_stop")
        alvo = rp = None
        try:
            if ent and stp and ent > stp:          # compra: stop abaixo
                alvo = round(ent + 3*(ent-stp), 2); rp = round((ent-stp)/ent*100, 2)
            elif ent and stp and stp > ent:        # venda: stop acima
                alvo = round(ent - 3*(stp-ent), 2); rp = round((stp-ent)/ent*100, 2)
        except Exception:
            pass
        regs.append({
            "data": data, "ordem_geral": i, "estrelas": est, "ordem_subgrupo": sub[est],
            "combo": h.get("combo"), "ticker": tk, "market": h.get("market"),
            "entrada": ent, "stop": stp, "alvo_3r": alvo, "r_pct": rp,
            "c4_rompe": bool(h.get("rompe")), "c5_didi": bool(h.get("tem_didi")),
            "c6_4h": bool(h.get("c6")), "c7_forma": bool(h.get("forma")),
            "fig_tipo": h.get("fig_tipo") or "", "fig_dur": h.get("fig_dur"),
            "fig_nota": h.get("fig_nota"), "fig_forca": bool(h.get("fig_forca")),
            "fig_gatilho": h.get("fig_gatilho"),
            "didi_nota": h.get("didi_nota"), "didi_atrasado": bool(h.get("didi_atrasado")),
            "didi_cruz_antigo": bool(h.get("didi_cruz_antigo")),
            "engolfo_sem": h.get("engolfo_sem"), "bb_fraca": bool(h.get("bb_fraca")),
            "candle_vermelho": bool(h.get("candle_vermelho")),
            "retr_ma": h.get("retr_ma"), "retr_dias": h.get("retr_dias"),
            "incl_ema70": h.get("incl_ema70"), "dist_ema200": h.get("dist_ema200"),
            "qulla": h.get("qulla") or "",
        })
    if not regs:
        print(f"  [registro Estrelas] {len(hits)} na foto, 0 novos (ja registrados)"); return 0
    existe = os.path.exists(CSV_PATH)
    with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, extrasaction="ignore")
        if not existe: w.writeheader()
        for r in regs: w.writerow(r)
    print(f"  [registro Estrelas] +{len(regs)} linha(s) em historico_estrelas.csv")
    return len(regs)
