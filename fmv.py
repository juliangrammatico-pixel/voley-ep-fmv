"""Lee los proximos partidos de Estudiantil Porteno en la FMV y los guarda en proximos.json."""
import html, json, re, time, urllib.request
from datetime import datetime, timezone

URL = "https://metrovoley.com.ar/clubs/491/matches?scope=proximos&page={}"


def leer(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for intento in range(4):  # la FMV a veces tarda o corta: reintenta antes de rendirse
        time.sleep(1 + 5 * intento)  # la FMV pide 1 segundo entre pedidos (robots.txt)
        try:
            s = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
            break
        except urllib.error.HTTPError as e:
            if e.code == 404 or intento == 3:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if intento == 3:
                raise
    m = re.search(r'data-page="([^"]*)"', s)
    if not m:
        raise SystemExit("La FMV cambio la pagina: no encuentro data-page")
    return json.loads(html.unescape(m.group(1)))["props"]


def pagina(n):
    return leer(URL.format(n))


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


# ---------- equipos del club y tablas de posiciones (sin nombres de jugadoras) ----------
COLS = ["position", "teamName", "teamLetter", "played", "won", "lost", "setsWon", "setsLost", "points"]
equipos = []
for t in leer("https://metrovoley.com.ar/clubs/491/teams")["teams"]:
    tablas = []
    for st in leer(f"https://metrovoley.com.ar/teams/{t['id']}").get("standings") or []:
        tablas.append({
            "torneo": st.get("tournamentName") or "",
            "etapa": st.get("stageName") or "",
            "grupo": st.get("groupName") or "",
            "pos": st.get("position"),
            "filas": [[r.get(c) for c in COLS] + [r.get("teamId") == t["id"]] for r in st.get("rows") or []],
        })
    equipos.append({
        "id": t["id"],
        "eq": t["name"] + (" " + t["letter"] if t.get("letter") else ""),
        "ram": t.get("genderName") or "",
        "cat": t.get("categoryName") or "",
        "niv": t.get("divisionName") or "",
        "torneo": (t.get("currentTournament") or {}).get("name") or "",
        "pos": (t.get("standing") or {}).get("position"),
        "grupo": (t.get("standing") or {}).get("groupName") or "",
        "tablas": tablas,
    })
with open("equipos.json", "w", encoding="utf-8") as f:
    json.dump({"actualizado": salida["actualizado"], "columnas": COLS + ["nosotros"], "equipos": equipos}, f, ensure_ascii=False, indent=1)
print(len(equipos), "equipos")

# ---------- tabla general de inferiores (todas las categorías juntas, la que cuenta para ascenso/descenso) ----------
torneos = []
for n in (1, 2, 3):
    try:
        torneos += leer(f"https://metrovoley.com.ar/tournaments?page={n}")["tournaments"]
    except Exception:
        break
generales = []
for t in [t for t in torneos if t.get("categoryName") == "Inferiores"]:
    base = f"https://metrovoley.com.ar/tournaments/{t['id']}/standings"
    for st in leer(base).get("stages") or []:
        q = leer(f"{base}?stage={st['id']}&category=all")
        grupos = q.get("allGroupStandings") or [
            {"id": gr["id"], "name": gr.get("name"), "standings": q.get("standings")} for gr in st.get("groups") or []][:1]
        for g in grupos:
            filas = g.get("standings")
            if filas is None:  # la FMV no manda todas las regiones juntas: se pide cada una
                filas = leer(f"{base}?stage={st['id']}&group={g['id']}&category=all").get("standings")
            filas = filas or []
            if not any("Estudiantil Porte" in (r.get("clubName") or "") for r in filas):
                continue
            generales.append({
                "ram": t.get("genderName") or "", "niv": t.get("divisionName") or "",
                "etapa": st.get("name") or "", "grupo": g.get("name") or "",
                "filas": [[r.get("position"), r.get("teamName"), r.get("teamLetter"), r.get("played"), r.get("won"),
                           r.get("lost"), r.get("setsWon"), r.get("setsLost"), r.get("points"),
                           "Estudiantil Porte" in (r.get("clubName") or "")] for r in filas],
            })
with open("equipos.json", encoding="utf-8") as f:
    todo = json.load(f)
todo["generales"] = generales
with open("equipos.json", "w", encoding="utf-8") as f:
    json.dump(todo, f, ensure_ascii=False, indent=1)
print(len(generales), "tablas generales")
