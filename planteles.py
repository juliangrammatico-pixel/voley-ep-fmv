"""Agrega a Firebase (documento fmv/datos) los partidos jugados de EP con sus planteles.

Los nombres de las jugadoras van solo a Firebase (privado, con login), nunca a este repositorio.
No se guardan edades. Necesita la variable FIREBASE_KEY (secreto de GitHub) y equipos.json de fmv.py.
"""
import html
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import firebase_admin
from firebase_admin import credentials, firestore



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


firebase_admin.initialize_app(credentials.Certificate(json.loads(os.environ["FIREBASE_KEY"])))
ref = firestore.client().collection("fmv").document("datos")
D = json.loads(ref.get().to_dict()["j"])
antes = json.dumps(D, ensure_ascii=False)

jugadores = D["players"]
por_fid = {p[1]: i for i, p in enumerate(jugadores)}
conocidos = {m[0] for m in D["matches"]}
a_refrescar = set()


def nombre(r):
    """'Gerardo Santana' + apellido 'Santana' -> 'Santana Gerardo' (regla del club: Apellido Nombre)."""
    ape = (r.get("lastName") or "").strip()
    resto = (r.get("name") or "").replace(ape, "", 1).split() if ape else (r.get("name") or "").split()
    return " ".join([ape] + resto).strip()


def indice(r, sexo):
    fid = str(r["playerId"])
    if fid not in por_fid:
        por_fid[fid] = len(jugadores)
        jugadores.append([nombre(r), fid, None, sexo, 0, 0])  # sin edad, a propósito
    a_refrescar.add(fid)
    return por_fid[fid]


def es_ep(equipo):
    n = (equipo or {}).get("name") or ""
    return n == "EP" or n.startswith("EP ")


def fila(p):
    local = es_ep(p.get("homeTeam"))
    nos, ellos = (p["homeTeam"], p["awayTeam"]) if local else (p["awayTeam"], p["homeTeam"])
    sm, so = (p["homeScore"], p["awayScore"]) if local else (p["awayScore"], p["homeScore"])
    parc = " ".join(
        f"{s['homeScore']}-{s['awayScore']}" if local else f"{s['awayScore']}-{s['homeScore']}"
        for s in p.get("sets") or [] if s.get("countsForResult", True)
    )
    sexo = p.get("tournamentGenre") or ""
    try:
        pl = leer(f"https://metrovoley.com.ar/matches/{p['id']}/players")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return None  # la FMV no respondió: el partido se agrega mañana
        pl = {}  # partido sin planilla de jugadores
    except Exception:
        return None
    roster = pl.get("homeRoster" if local else "awayRoster") or []
    ro = [[indice(r, sexo), r.get("jersey"), int(bool(r.get("isLibero"))), int(bool(r.get("isCaptain")))] for r in roster]
    y, m, d = p["scheduledAt"][:10].split("-")
    return [
        str(p["id"]), f"{d}/{m}/{y}", p.get("categoryName") or "", "Fem" if sexo.startswith("Fem") else "Masc",
        p.get("divisionName") or "", " · ".join(x for x in [p.get("tournamentName"), p.get("stageName")] if x),
        nos.get("name") or "", ellos.get("name") or "", sm, so, parc, ro, [], int(local),
    ]


# 1) partidos jugados nuevos (los ya guardados no se vuelven a pedir)
url = "https://metrovoley.com.ar/clubs/491/matches?scope=resultados&page={}"
props = leer(url.format(1))
partidos = props["matches"]
for n in range(2, (props.get("pagination") or {}).get("lastPage", 1) + 1):
    partidos += leer(url.format(n))["matches"]
nuevos = [f for f in (fila(p) for p in partidos if p.get("status") == 2 and str(p["id"]) not in conocidos) if f]
D["matches"] = nuevos + D["matches"]

# 2) partidos y sets jugados de cada jugadora que apareció en un partido nuevo
for fid in a_refrescar:
    try:
        met = leer(f"https://metrovoley.com.ar/players/{fid}").get("metrics") or {}
    except Exception:  # algunas jugadoras no tienen página pública
        continue
    j = jugadores[por_fid[fid]]
    j[4], j[5] = met.get("matchesPlayed", j[4]), met.get("setsPlayed", j[5])

# 3) posiciones actuales (de equipos.json)
with open("equipos.json", encoding="utf-8") as f:
    eqs = json.load(f)["equipos"]
pos = []
for e in eqs:
    if not e.get("pos"):
        continue
    t = (e.get("tablas") or [{}])[0]
    yo = next((r for r in t.get("filas") or [] if r[-1]), None)
    det = " ".join(x for x in [t.get("torneo"), t.get("etapa")] if x) + " · " + (t.get("grupo") or "")
    if yo:
        det += f" {yo[8]} pts {yo[4]} G"
    pos.append({"eq": e["eq"], "cat": e["cat"] + " · " + e["niv"], "ram": e["ram"], "pos": f"{e['pos']}°", "det": det})
if pos:
    D["pos"] = pos

if json.dumps(D, ensure_ascii=False) != antes:
    D["fecha"] = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%d/%m/%Y")
    j = json.dumps(D, ensure_ascii=False, separators=(",", ":"))
    ref.set({"j": j, "v": datetime.now(timezone.utc).isoformat(timespec="minutes")})
    print(f"Firebase actualizado: {len(nuevos)} partidos nuevos, {len(a_refrescar)} jugadoras, {len(j)} bytes")
else:
    print("Sin cambios")
