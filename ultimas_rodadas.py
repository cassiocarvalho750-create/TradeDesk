#!/usr/bin/env python3
"""Anota quando cada painel foi gerado (docs/ultimas_rodadas.json), para a pagina OutrosScanners.html."""
import datetime, glob, json, os
out = {}
for f in glob.glob("docs/painel_*.json"):
    try:
        d = json.load(open(f, encoding="utf-8"))
        if d.get("gerado_utc"): t = datetime.datetime.strptime(d["gerado_utc"].replace("T", " ").replace("Z", "").replace(" UTC", "")[:16], "%Y-%m-%d %H:%M") - datetime.timedelta(hours=3)
        elif d.get("captura"): t = datetime.datetime.strptime(d["captura"], "%d/%m/%Y %H:%M")
        elif d.get("gerado"): t = datetime.datetime.strptime(d["gerado"], "%Y-%m-%d")
        else: continue
        out[os.path.basename(f)[7:-5]] = t.strftime("%d/%m/%Y %H:%M" if t.hour or t.minute else "%d/%m/%Y")
    except Exception as ex: print(f"  [ultimas rodadas] {f}: {ex}")
json.dump(out, open("docs/ultimas_rodadas.json", "w", encoding="utf-8"), ensure_ascii=False); print(f"  ultimas_rodadas.json: {len(out)} paineis")
