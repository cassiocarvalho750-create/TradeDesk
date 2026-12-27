#!/usr/bin/env python3
"""
E-MAIL DIARIO do Mensal, do Semanal e do Diario RAPF + 9.1.
Le os paineis que a rodada acabou de publicar em docs/ e envia um e-mail so. Quem chama e o scan.yml, no fim da rodada.
Credenciais: Secrets EMAIL_FROM, EMAIL_APP_PASS e EMAIL_TO (as mesmas do e-mail antigo).

  python enviar_email_rapf.py             envia
  python enviar_email_rapf.py --previa    so grava previa_email.html, sem enviar
"""
import base64, datetime, html, io, json, os, sys

SITE = "https://cassiocarvalho750-create.github.io/TradeDesk/"
MAX_GRAF = 12                 # graficos no corpo; o resto fica no site
FONTE = "font-family:Segoe UI,Arial,sans-serif"
# estilos numa folha so: com estilo em cada celula o texto passava de 102 KB, e o Gmail corta o e-mail nesse tamanho
CSS = ("table.t{border-collapse:collapse;width:100%;margin:8px 0 4px}.t th,.t td{text-align:right;padding:7px 8px;white-space:nowrap}"
       ".t th{border-bottom:2px solid #d0d7de;font-size:12px;color:#57606a}.t td{border-bottom:1px solid #e7ebef;font-size:13px;color:#1f2328}"
       ".t th:first-child,.t td:first-child{text-align:left}a{color:#0969da}.t a{text-decoration:none;font-weight:600}")
R_MAX = 20.0                  # mesmo limite da regra gravada em historico_semanal_didi.py


def _le(nome):
    try:
        with open(os.path.join("docs", nome), encoding="utf-8") as f: return json.load(f)
    except Exception as ex: print(f"  [email] {nome}: {ex}"); return {}


def n2(v): return "—" if v is None else f"{float(v):.2f}"
def dm(s): return "/".join(reversed(s[:10].split("-")[1:])) if s else "—"
def tk(a): return a["ticker"].replace(".SA", "")
def link(a): return f'<a href="{html.escape(a.get("tv") or SITE)}">{html.escape(tk(a))}</a>'


def tabela(cab, linhas):
    L = lambda t, l: "<tr>" + "".join(f"<{t}>{c}</{t}>" for c in l) + "</tr>"
    return '<div style="overflow-x:auto"><table class="t">' + L("th", cab) + "".join(L("td", l) for l in linhas) + "</table></div>"


# ---------------------------------------------------------------- grafico (fundo claro, os dois do site lado a lado)
def grafico(a):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt, numpy as np
    g = a["graf"]; N = len(g["c"]); f = lambda k, m: np.array([np.nan if v is None else v for v in g[k][-m:]], float)
    fig = plt.figure(figsize=(11, 4.6), facecolor="white"); gs = fig.add_gridspec(3, 2, height_ratios=[3, 1, 1], width_ratios=[1, 1.05], hspace=.12, wspace=.14, left=.045, right=.985, top=.92, bottom=.07)
    ax, d1, d2, bx = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[2, 0]), fig.add_subplot(gs[:, 1])
    def velas(x, m):
        o, h, l, c = (f(k, m) for k in "ohlc")
        for i in range(len(c)):
            if np.isnan(c[i]) or np.isnan(o[i]): continue
            cor = "#1a7f37" if c[i] >= o[i] else "#cf222e"
            x.plot([i, i], [l[i], h[i]], color=cor, lw=.8); x.add_patch(plt.Rectangle((i-.32, min(o[i], c[i])), .64, max(abs(c[i]-o[i]), 1e-6), color=cor, lw=0))
    m = min(60, N); velas(ax, m); X = np.arange(m)
    ax.fill_between(X, f("bi", m), f("bs", m), color="#8c959f", alpha=.12, lw=0); ax.plot(X, f("bs", m), color="#8c959f", lw=.8); ax.plot(X, f("bi", m), color="#8c959f", lw=.8)
    for k, c, t in (("m20", "#bf3989", "MM20"), ("m8", "#bf8700", "MM8"), ("m3", "#1f2328", "MM3")): ax.plot(X, f(k, m), color=c, lw=1.3, label=t)
    nv = a.get("niveis")
    if nv:
        i0 = g["d"][-m:].index(nv["data"]) if nv["data"] in g["d"][-m:] else m-1
        for v, c, t in ((nv["entrada"], "#0969da", "Compra"), (nv["stop"], "#cf222e", "Stop")): ax.plot([i0, m+1], [v, v], color=c, lw=1.4); ax.annotate(f"{t} {v:.2f}", (i0-1, v), color=c, fontsize=8, fontweight="bold", ha="right", va="center", bbox=dict(fc="white", ec="none", alpha=.85, pad=1.2), zorder=9)
    ax.set_title("Diário: setup do DIDI", loc="left", fontsize=9, color="#57606a"); ax.legend(fontsize=7, frameon=False, ncol=3, loc="lower right", bbox_to_anchor=(1, .985), borderaxespad=0)
    d1.plot(X, f("dl", m), color="#cf222e", lw=1.2); d1.plot(X, f("dc", m), color="#1a7f37", lw=1.2); d1.axhline(0, color="#bf8700", lw=.7, ls="--"); d1.set_ylabel("Didi", fontsize=8, color="#57606a")
    d2.plot(X, f("dim", m), color="#cf222e", lw=1); d2.plot(X, f("dip", m), color="#1a7f37", lw=1); d2.plot(X, f("adx", m), color="#1f2328", lw=1.5); d2.set_ylabel("ADX", fontsize=8, color="#57606a")
    velas(bx, N); X = np.arange(N)
    for k, c, t in (("e50", "#4c5fd7", "MME50"), ("e21", "#bf8700", "MME21"), ("e9", "#8250df", "MME9")): bx.plot(X, f(k, N), color=c, lw=1.3, label=t)
    for q in a.get("figuras") or []:
        c = "#57606a" if q["tipo"] == "consolidacao" else "#0a7e8c" if q["lado"] == "compra" else "#d1246b"
        if q.get("pts"):
            px, py = zip(*q["pts"]); bx.plot(px, py, color=c, lw=1.8, marker="o", ms=3.5); bx.plot([px[0], N], [q["nivel"]]*2, color=c, lw=1, ls="--"); bx.annotate(q["nome"], (px[0], q["nivel"]), color=c, fontsize=8, fontweight="bold", va="bottom" if q["lado"] == "compra" else "top")
        else:
            for r in (q["sup"], q["inf"]): bx.plot(*zip(*r), color=c, lw=1.8)
            bx.annotate(q["nome"], q["sup"][0], color=c, fontsize=8, fontweight="bold", va="bottom")
    bx.set_title("Diário: médias de 9, 21 e 50 e figuras", loc="left", fontsize=9, color="#57606a"); bx.legend(fontsize=7, frameon=False, ncol=3, loc="lower right", bbox_to_anchor=(1, .985), borderaxespad=0)
    for x, k in ((ax, m), (d1, m), (d2, m), (bx, N)):
        x.set_xlim(-1, k+1); x.tick_params(labelsize=7, colors="#57606a", length=2); x.grid(True, color="#eef1f4", lw=.6); x.set_axisbelow(True); [s.set_color("#d0d7de") for s in x.spines.values()]
        t = list(range(0, k, max(1, k//5))); x.set_xticks(t); x.set_xticklabels([dm(g["d"][-k:][i]) for i in t] if x in (d2, bx) else [])
    b = io.BytesIO(); fig.savefig(b, format="png", dpi=95); plt.close(fig); return b.getvalue()


# ---------------------------------------------------------------- texto
DIDI = {"entrada": "entrada", "recente": "há {} pregão|pregões", "radar": "radar", "nao": "—"}
W1 = {"entrada": "entrada", "formando": "dando entrada", "recente": "há {} semana|semanas", "radar": "radar", "nao": "sem entrada"}
H1 = {"entrada": "entrada", "formando": "dando entrada", "recente": "há {} candle|candles", "radar": "radar", "nao": "—"}


def didi(x, T):
    if not x: return "—"
    t = T[x["estado"]].format(x.get("ha"))
    if "|" in t: a, b = t.split("|"); t = a if x.get("ha") == 1 else a.rsplit(" ", 1)[0] + " " + b
    return t


def monta(agora=None):
    agora = agora or datetime.datetime.now(datetime.timezone.utc)
    S, D, N = _le("painel_semanal_rapf.json"), _le("painel_rapf91.json"), _le("painel_mensal_rapf.json"); hoje = (agora - datetime.timedelta(hours=3)).strftime("%Y-%m-%d")
    velho = []
    for nome, p in (("Mensal", N), ("Semanal", S), ("Diário", D)):
        try: idade = (agora - datetime.datetime.strptime(p["gerado_utc"], "%Y-%m-%d %H:%M UTC").replace(tzinfo=datetime.timezone.utc)).total_seconds()/3600
        except Exception: idade = 999
        if idade > 3: velho.append(nome)
    dia = S.get("diario") or []; candle = max([x["candle"] for x in dia] or [""])
    cabe = lambda x: x["vale"] and x.get("niveis") and x["niveis"]["r_pct"] <= R_MAX
    novas = [x for x in dia if x["estado"] == "entrada" and cabe(x) and not x.get("aberto")]
    ainda = [x for x in dia if x["estado"] == "recente" and cabe(x) and x["niveis"].get("ordem") == "ativada" and not x["niveis"].get("stop_tocado")]
    H = [f'<html><head><meta charset="utf-8"><style>{CSS}</style></head><body><div style="{FONTE};max-width:900px;margin:auto;color:#1f2328;line-height:1.5">', f'<h1 style="font-size:20px;margin:12px 0 2px">TradeDesk, {dm(hoje)}</h1>']
    aviso = lambda t: f'<p style="background:#fff8c5;border:1px solid #d4a72c;border-radius:6px;padding:9px 12px;font-size:13px;margin:10px 0">{t}</p>'
    if velho: H.append(aviso(f"<b>Atenção:</b> a rodada de hoje não atualizou: {' e '.join(velho)}. Os dados abaixo podem ser antigos."))
    elif candle and candle < hoje: H.append(aviso(f"Sem pregão novo hoje: o último candle é de {dm(candle)}."))
    P = lambda t: f'<p style="font-size:14px;margin:6px 0">{t}</p>'; T2 = lambda t: f'<h2 style="font-size:16px;margin:26px 0 2px;padding-top:14px;border-top:1px solid #d0d7de">{t}</h2>'
    # 1) semanal + DIDI no diario
    H.append(T2("Semanal RAPF + 9.1: entradas do DIDI no diário")); imgs = {}
    if novas:
        H.append(P(f"<b>{len(novas)} ativo(s) com ordem para o próximo pregão.</b> Compra stop 1 centavo acima da máxima do candle do DIDI; se não disparar no dia, cancele. Metade sai no 2:1; o stop do resto sobe para a entrada." + (f" Com 0,5% em cada, seriam {len(novas)*.5:.1f}% de risco: o limite é 6%, contando o que já está aberto.".replace(".", ",", 1) if len(novas) > 6 else "")))
        H.append(tabela(["Ativo", "Setor", "Setup", "Compra", "Stop", "2:1", "3:1", "Risco"], [[link(x), html.escape(x.get("setor") or "—"), " + ".join(x["setups"])] + ([n2(x["niveis"][k]) for k in ("entrada", "stop", "alvo2", "alvo3")] + [f"{x['niveis']['r_pct']:.1f}%"]) for x in novas]))
    else: H.append(P("Nenhuma entrada nova hoje."))
    if ainda: H.append(P("Ordens dos últimos dias que dispararam, com o stop ainda não tocado: " + ", ".join(f"{link(x)} (em {dm(x['niveis']['exec_data'])}, a {n2(x['niveis']['entrada'])}, stop {n2(x['niveis']['stop'])})" for x in ainda) + "."))
    ante = [x for x in dia if x["estado"] == "entrada" and not x.get("aberto") and x.get("niveis") and (x.get("antecipada") or {}).get("semana") == "aberta" and x["niveis"]["r_pct"] <= R_MAX]
    if ante:
        conf = {0: 81, 1: 84, 2: 86, 3: 97}; d0 = datetime.date.fromisoformat(ante[0]["niveis"]["data"]).weekday()
        H.append(P("<b>Antecipadas, fora da regra:</b> os dois gatilhos apareceram com a semana ainda aberta" + (f"; no backtest, {conf[d0]}% das semanas confirmaram com o sinal neste dia" if d0 in conf else "") + ". " + ", ".join(f"{link(x)} (ordem {n2(x['niveis']['entrada'])}, stop {n2(x['niveis']['stop'])})" for x in ante) + "."))
    for i, x in enumerate(novas[:MAX_GRAF]):
        try: imgs[f"g{i}"] = grafico(x)
        except Exception as ex: print(f"  [email] grafico {x['ticker']}: {ex}"); continue
        H.append(f'<div style="margin:16px 0"><div style="font-size:15px;font-weight:600;margin-bottom:4px">{link(x)}</div><img src="cid:g{i}" alt="Gráfico diário de {tk(x)}" style="width:100%;max-width:900px;border:1px solid #d0d7de;border-radius:6px"></div>')
    if len(novas) > MAX_GRAF: H.append(P(f"Os gráficos dos outros {len(novas)-MAX_GRAF} estão no site."))
    # 2) avisos do historico
    hs = (S.get("historico") or {}).get("ops") or []; ev = []
    for o in hs:
        if candle and o.get("data_2r") == candle: ev.append(f"<b>{tk(o)}</b> chegou ao 2:1: realizar metade e subir o stop para {n2(o['entrada'])}")
        elif candle and o["fechada"].get("mme21") == candle: ev.append(f"<b>{tk(o)}</b> encerrou com {o['r']['mme21']:+.2f}R (saída pela MME21 ou stop)")
    ab = [o for o in hs if o["situacao"] in ("aberta", "parcial")]
    if ev or ab:
        H.append(T2("Histórico do scanner")); H.append(P("Segue todas as entradas da regra, não as que você fez de fato."))
        if ev: H.append("<ul style='font-size:14px;margin:6px 0;padding-left:20px'>" + "".join(f"<li>{e}</li>" for e in ev) + "</ul>")
        if ab: H.append(tabela(["Em andamento", "Entrada", "Stop", "2:1", "Resultado"], [[tk(o) + (" (2:1 feito)" if o["situacao"] == "parcial" else ""), n2(o["entrada"]), n2(o["entrada"] if o["situacao"] == "parcial" else o["stop"]), n2(o["alvo_2r"]), f"{o['r']['mme21']:+.2f}R" if o["r"].get("mme21") is not None else "—"] for o in ab]))
    # 3) todos os gatilhos semanais
    M = {x["ticker"]: x for x in dia}; L = S.get("ativos") or []; ordn = [a for a in L if a["status"] == "ORDEM"]; form = [a for a in L if a["status"] != "ORDEM"]
    H.append(T2(f"Semanal: {len(ordn)} ordem(ns), {len(form)} formando"))
    if ordn: H.append(tabela(["Ativo", "Setup", "Entrada", "Stop", "2:1", "3:1", "Risco", "DIDI no diário"], [[link(a), " + ".join(a["setups"]), n2(a["ent_graf"]), n2(a["stop"]), n2(a["alvo2_graf"]), n2(a["alvo3_graf"]), f"{(a['ent_graf']-a['stop'])/a['ent_graf']*100:.1f}%", didi(M.get(a["ticker"]), DIDI)] for a in ordn]))
    if form: H.append(P("Formando, só vale se a semana fechar assim: " + ", ".join(link(a) for a in form) + "."))
    # 4) diario
    M = {x["ticker"]: x for x in D.get("hora") or []}; L = D.get("ativos") or []; ordn = [a for a in L if a["status"] == "ORDEM"]; form = [a for a in L if a["status"] != "ORDEM"]
    H.append(T2(f"Diário RAPF + 9.1: {len(ordn)} ordem(ns)"))
    if ordn:
        H.append(P("Compra stop só no próximo pregão. Pelo DIDI no 1h ou no 4h, a compra fica 1 centavo acima da máxima do candle do DIDI, só no candle seguinte; no backtest, a vantagem sobre a ordem do diário não ficou comprovada."))
        H.append(tabela(["Ativo", "Setup", "Entrada", "Stop", "2:1", "3:1", "Risco", "DIDI no 1h", "DIDI no 4h"], [[link(a), " + ".join(a["setups"]), n2(a["ent_graf"]), n2(a["stop"]), n2(a["alvo2_graf"]), n2(a["alvo3_graf"]), f"{(a['ent_graf']-a['stop'])/a['ent_graf']*100:.1f}%", didi(M.get(a["ticker"]), H1), didi((M.get(a["ticker"]) or {}).get("h4"), H1)] for a in ordn]))
    else: H.append(P("Nenhum gatilho hoje."))
    if form: H.append(P("Formando: " + ", ".join(link(a) for a in form) + "."))
    # 5) mensal, com a entrada do DIDI no semanal: a ordem vale a semana inteira, entao ela se repete ate disparar ou vencer
    M = {x["ticker"]: x for x in N.get("semanal") or []}; L = N.get("ativos") or []; ordn = [a for a in L if a["status"] == "ORDEM"]; form = [a for a in L if a["status"] != "ORDEM"]
    ms = [x for x in M.values() if x["vale"] and x["estado"] != "formando" and (x.get("niveis") or {}).get("ordem") == "aguardando"]
    H.append(T2(f"Mensal RAPF + 9.1: {len(ordn)} gatilho(s) com o mês fechado, {len(form)} formando"))
    if ms:
        H.append(P(f"<b>{len(ms)} ordem(ns) do DIDI no semanal em aberto.</b> Compra stop 1 centavo acima da máxima do candle semanal, válida só na semana seguinte a ele. São operações de vários meses."))
        H.append(tabela(["Ativo", "Setup", "Semana do DIDI", "Compra", "Stop", "2:1", "3:1", "Risco"], [[link(x), " + ".join(x["setups"]), dm(x["niveis"]["data"])] + [n2(x["niveis"][k]) for k in ("entrada", "stop", "alvo2", "alvo3")] + [f"{x['niveis']['r_pct']:.1f}%"] for x in ms]))
    elif ordn: H.append(P("Nenhuma ordem do DIDI no semanal em aberto."))
    if ordn: H.append(P("Gatilhos do último mês fechado: " + ", ".join(f"{link(a)} (DIDI: {didi(M.get(a['ticker']), W1)})" for a in ordn) + "."))
    if form: H.append(P("Formando, só vale se o mês fechar assim: " + ", ".join(link(a) for a in form) + "."))
    H.append(f'<p style="margin:24px 0 6px"><a href="{SITE}TradeDeskMensalRAPF.html" style="color:#0969da">Abrir o Mensal</a> &nbsp; <a href="{SITE}TradeDeskSemanalRAPF.html" style="color:#0969da">Abrir o Semanal</a> &nbsp; <a href="{SITE}TradeDeskRAPF.html" style="color:#0969da">Abrir o Diário</a></p><p style="font-size:12px;color:#57606a">Sinais técnicos para análise própria. Não é recomendação de investimento.</p></div></body></html>')
    nd = len([a for a in (D.get("ativos") or []) if a["status"] == "ORDEM"])
    assunto = ("[dados antigos] " if velho else "") + f"TradeDesk {dm(hoje)}: {len(novas)} entrada(s) no semanal, {nd} no diário" + (f", {len(ms)} no mensal" if ms else "")
    return assunto, "".join(H), imgs


def main():
    assunto, corpo, imgs = monta(); print(f"  [email] {assunto} | {len(imgs)} graficos | texto {len(corpo.encode())//1024} KB")
    if "--previa" in sys.argv:
        for k, b in imgs.items(): corpo = corpo.replace(f"cid:{k}", "data:image/png;base64," + base64.b64encode(b).decode())
        open("previa_email.html", "w", encoding="utf-8").write(corpo.replace("<style>", f"<title>{assunto}</title><style>", 1)); return 0
    import smtplib
    from email.mime.image import MIMEImage
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    de, senha = os.environ.get("EMAIL_FROM", ""), os.environ.get("EMAIL_APP_PASS", ""); para = [x.strip() for x in (os.environ.get("EMAIL_TO") or de).split(",") if x.strip()]
    if not de or not senha: print("ERRO: faltam os Secrets EMAIL_FROM e EMAIL_APP_PASS."); return 1
    msg = MIMEMultipart("related"); msg["Subject"], msg["From"], msg["To"] = assunto, de, ", ".join(para); msg.attach(MIMEText(corpo, "html", "utf-8"))
    for k, b in imgs.items(): i = MIMEImage(b, "png"); i.add_header("Content-ID", f"<{k}>"); i.add_header("Content-Disposition", "inline", filename=f"{k}.png"); msg.attach(i)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s: s.login(de, senha); s.sendmail(de, para, msg.as_string())
    except Exception as ex: print(f"ERRO ao enviar: {ex}"); return 1
    print("  [email] enviado"); return 0


if __name__ == "__main__": raise SystemExit(main())
