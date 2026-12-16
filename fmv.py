"""Lee los proximos partidos de Estudiantil Porteno en la FMV y los guarda en proximos.json."""
import html, json, re, urllib.request
from datetime import datetime, timezone

URL = "https://metrovoley.com.ar/clubs/491/matches?scope=proximos&page={}"


def pagina(n):
    req = urllib.request.Request(URL.format(n), headers={"User-Agent": "Mozilla/5.0"})
    s = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
    m = re.search(r'data-page="([^"]*)"', s)
    if not m:
        raise SystemExit("La FMV cambio la pagina: no encuentro data-page")
    return json.loads(html.unescape(m.group(1)))["props"]


def simple(p):
    v = p.get("venueInfo") or {}
    fecha = p.get("scheduledAt") or ""
    return {
        "d": fecha[:10],
        "h": fecha[11:16],
        "local": (p.get("homeTeam") or {}).get("name", ""),
        "visita": (p.get("awayTeam") or {}).get("name", ""),
        "cat": " ".join(x for x in [p.get("categoryName"), p.get("divisionName"), p.get("tournamentGenre")] if x),
        "fase": p.get("stageName") or "",
        "lugar": ", ".join(x for x in [v.get("place"), v.get("address"), v.get("city")] if x) or p.get("venue") or "",
    }


props = pagina(1)
partidos = props["matches"]
for n in range(2, (props.get("pagination") or {}).get("lastPage", 1) + 1):
    partidos += pagina(n)["matches"]
lista = sorted((simple(p) for p in partidos if p.get("scheduledAt")), key=lambda x: x["d"] + x["h"])
salida = {"actualizado": datetime.now(timezone.utc).isoformat(timespec="minutes"), "partidos": lista}
with open("proximos.json", "w", encoding="utf-8") as f:
    json.dump(salida, f, ensure_ascii=False, indent=1)
print(len(lista), "partidos")
