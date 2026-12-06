#!/usr/bin/env python3
"""
MAPA TICKER -> SETOR / INDUSTRIA  (+ o ETF que serve de termometro do grupo)

O painel do DIDI nao guarda setor nenhum para as acoes: so os 42 ETFs do painel
Setores tem essa informacao. Este script monta e mantem o arquivo
setores_map.json, que a analise de forca setorial usa para agrupar os sinais.

Preenchimento INCREMENTAL: a cada rodada busca apenas os tickers que apareceram
nos paineis de hoje e ainda nao estao no mapa (normalmente poucas dezenas na
primeira vez e quase nenhum depois). Com --backfill, completa tambem todos os
tickers que ja apareceram no historico de sinais, para que a analise de "ha
quanto tempo esse setor vem aparecendo" funcione desde o primeiro dia.

Dois niveis de agrupamento, como combinado:
  setor      -> os 11 setores amplos (a VTR entra como Imobiliario)
  industria  -> o recorte fino (a VTR entra tambem como REIT de saude)

USO:
  python mapa_setores.py                 # completa o que falta dos paineis de hoje
  python mapa_setores.py --backfill      # completa tambem o historico inteiro
  python mapa_setores.py --limite 150    # teto de buscas nesta rodada
"""
import argparse, csv, datetime, json, os, time

DIR = os.path.dirname(os.path.abspath(__file__))
ARQ = os.path.join(DIR, "setores_map.json")

PAINEIS = ["painel_us.json", "painel_b3.json", "painel_us_1wk.json", "painel_b3_1wk.json",
           "painel_us_4h.json", "painel_b3_4h.json", "painel_consolidacao.json",
           "painel_confluencia.json", "painel_pullback.json"]
HISTORICOS = ["historico_sinais_didi.csv", "historico_confluencia.csv",
              "historico_estrelas.csv", "historico_pullback.csv"]

# setor amplo (nomenclatura do Yahoo) -> ETF termometro
SETOR_ETF = {
    "Technology": "XLK", "Financial Services": "XLF", "Healthcare": "XLV",
    "Consumer Cyclical": "XLY", "Consumer Defensive": "XLP", "Energy": "XLE",
    "Industrials": "XLI", "Basic Materials": "XLB", "Utilities": "XLU",
    "Real Estate": "XLRE", "Communication Services": "XLC",
}
SETOR_PT = {
    "Technology": "Tecnologia", "Financial Services": "Financeiro", "Healthcare": "Saúde",
    "Consumer Cyclical": "Consumo Discricionário", "Consumer Defensive": "Consumo Básico",
    "Energy": "Energia", "Industrials": "Industrial", "Basic Materials": "Materiais Básicos",
    "Utilities": "Utilities", "Real Estate": "Imobiliário",
    "Communication Services": "Serviços de Comunicação",
}
# industria (trecho do nome, em ordem de prioridade) -> ETF tematico
IND_ETF = [
    ("Semiconductor", "SMH"), ("Software", "IGV"), ("Information Technology Services", "IGV"),
    ("Internet Content", "FDN"), ("Internet Retail", "FDN"),
    ("Biotechnology", "XBI"), ("Drug Manufacturers", "IBB"),
    ("Medical Devices", "IHI"), ("Medical Instruments", "IHI"), ("Diagnostics", "IHI"),
    ("Oil & Gas E&P", "XOP"), ("Oil & Gas Equipment", "OIH"), ("Oil & Gas Drilling", "OIH"),
    ("Solar", "TAN"), ("Uranium", "URA"),
    ("Gold", "GDX"), ("Silver", "SIL"), ("Copper", "COPX"),
    ("Steel", "XME"), ("Aluminum", "XME"), ("Other Industrial Metals", "XME"),
    ("Aerospace & Defense", "ITA"),
    ("Airlines", "JETS"), ("Railroads", "IYT"), ("Trucking", "IYT"), ("Integrated Freight", "IYT"),
    ("Residential Construction", "XHB"), ("Building Products", "XHB"),
    ("Banks - Regional", "KRE"),
    ("Apparel Retail", "XRT"), ("Specialty Retail", "XRT"), ("Department Stores", "XRT"),
    ("Discount Stores", "XRT"), ("Home Improvement Retail", "XRT"),
]


def etf_de(setor, industria):
    """Devolve (etf do setor amplo, etf tematico da industria ou None)."""
    e_set = SETOR_ETF.get(setor or "", "")
    e_ind = None
    ind = industria or ""
    for trecho, etf in IND_ETF:
        if trecho.lower() in ind.lower():
            e_ind = etf; break
    return e_set, e_ind


def carrega():
    if os.path.exists(ARQ):
        try:
            with open(ARQ, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and "tickers" in d: return d
        except Exception:
            pass
    return {"atualizado": None, "tickers": {}}


def salva(m):
    m["atualizado"] = datetime.date.today().isoformat()
    with open(ARQ, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1, sort_keys=True)


def _json(nome):
    for p in (os.path.join(DIR, nome), os.path.join(DIR, "docs", nome)):
        try:
            with open(p, encoding="utf-8") as f: return json.load(f)
        except Exception:
            continue
    return None


def dos_paineis():
    """Tickers que aparecem nos paineis de hoje, com o mercado de cada um."""
    out = {}
    for nome in PAINEIS:
        d = _json(nome)
        for a in ((d or {}).get("ativos") or []):
            tk = (a.get("ticker") or "").upper().replace(".SA", "")
            if not tk: continue
            mkt = a.get("market") or ("B3" if (a.get("ticker") or "").endswith(".SA") else "EUA")
            out[tk] = mkt
    return out


def do_historico():
    """Tickers que ja apareceram em qualquer historico de sinais."""
    out = {}
    for nome in HISTORICOS:
        p = os.path.join(DIR, nome)
        if not os.path.exists(p): continue
        try:
            with open(p, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    tk = (row.get("ticker") or "").upper().replace(".SA", "")
                    if tk: out[tk] = row.get("market") or "EUA"
        except Exception:
            continue
    return out


def busca(tk, mercado):
    """Setor e industria no Yahoo. Devolve None se nao vier nada util."""
    import yfinance as yf
    alvo = tk + ".SA" if mercado == "B3" else tk
    try:
        t = yf.Ticker(alvo)
        info = t.get_info() if hasattr(t, "get_info") else t.info
    except Exception:
        return None
    if not isinstance(info, dict): return None
    setor = (info.get("sector") or "").strip()
    ind = (info.get("industry") or "").strip()
    if not setor and not ind: return None
    e_set, e_ind = etf_de(setor, ind)
    return {"setor": setor, "setor_pt": SETOR_PT.get(setor, setor), "industria": ind,
            "etf_setor": e_set, "etf_industria": e_ind, "market": mercado,
            "em": datetime.date.today().isoformat()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true", help="completa tambem o historico inteiro")
    ap.add_argument("--limite", type=int, default=400, help="teto de buscas nesta rodada")
    ap.add_argument("--pausa", type=float, default=0.25)
    a = ap.parse_args()

    mapa = carrega(); tk_map = mapa["tickers"]
    alvo = dos_paineis()
    if a.backfill:
        h = do_historico(); h.update(alvo); alvo = h
    faltam = [(tk, mk) for tk, mk in sorted(alvo.items()) if tk not in tk_map]
    print(f"  mapa de setores: {len(tk_map)} ja mapeados | {len(alvo)} nos paineis/historico | "
          f"{len(faltam)} a buscar")
    if not faltam:
        salva(mapa); return

    ok = ruim = 0
    for i, (tk, mk) in enumerate(faltam[:a.limite], start=1):
        r = busca(tk, mk)
        if r: tk_map[tk] = r; ok += 1
        else: ruim += 1
        if i % 25 == 0:
            print(f"    {i}/{min(len(faltam), a.limite)}  ({ok} ok, {ruim} sem dado)")
            salva(mapa)          # salva no meio do caminho: se cair, nao perde o que ja buscou
        time.sleep(a.pausa)
    salva(mapa)
    print(f"  mapa de setores: +{ok} ticker(s), {ruim} sem dado | total {len(tk_map)}")
    if len(faltam) > a.limite:
        print(f"  faltaram {len(faltam)-a.limite} para a proxima rodada (teto --limite)")


if __name__ == "__main__":
    main()
