"""Créditos desde la API oficial de Genius.

Genius es la fuente más completa de productores y autores de hip hop y música urbana latina. Su sitio web bloquea las
consultas automáticas con un CAPTCHA, así que se usa su API oficial (api.genius.com), con la clave de acceso que cada quien
genera en su cuenta y guarda en ~/.config/dj-claude/genius_token (permisos 600). El script solo lee ese archivo;
la clave no se copia a ningún otro lado ni se imprime.

Por canción: una búsqueda (título y artista) y la ficha de la canción elegida, que trae productores, autores y otros
créditos (mezcla, ingeniería, sello, «Recorded At»). Solo viajan títulos y artistas. De una en una; retoma donde quedó.

Límite diario (descubierto el 28-11-2026): la API acepta 10.000 consultas en 24 horas móviles y después responde 429
«API rate limit exceeded… Try again in <fecha> UTC». La primera noche se gastó en hora y media y el script anotó como
«sin resultado» las canciones rechazadas. Desde entonces: una consulta cada 9 s (unas 9.600 por día), ante ese 429 espera
hasta la hora que indica Genius, y una canción cuya consulta falló no se escribe, así se reintenta. Orden: primero las
canciones que no tienen productor en ninguna otra fuente, de la más escuchada a la menos; después el resto.
Salida: audio/gn_creditos.jsonl. Uso: python3 audio/genius_creditos.py
"""
import calendar, json, os, re, sys, time, urllib.parse, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__)); DJ = os.path.dirname(AQUI)
sys.path.insert(0, AQUI)
from wikipedia_creditos import sim, norm  # noqa: E402

SALIDA = os.path.join(AQUI, "gn_creditos.jsonl")
CLAVE = os.path.expanduser("~/.config/dj-claude/genius_token")
UA = "DJClaudeLocal/0.1 (personal offline music analysis)"
PASO = 9.0  # segundos entre consultas: 86.400 / 9 = 9.600 por día, debajo del límite de 10.000
_ult = [0.0]

class Fallo(Exception):
    """La consulta no se pudo hacer: la canción no se escribe y se reintenta en otra corrida."""

def api(ruta, token, **q):
    url = "https://api.genius.com/" + ruta + ("?" + urllib.parse.urlencode(q) if q else "")
    n = 0
    while True:
        espera = _ult[0] + PASO - time.monotonic()
        if espera > 0: time.sleep(espera)
        _ult[0] = time.monotonic()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Authorization": "Bearer " + token})
            with urllib.request.urlopen(req, timeout=30) as r: return json.loads(r.read().decode("utf-8")).get("response", {})
        except urllib.error.HTTPError as e:
            if e.code in (401, 403): raise SystemExit("Genius rechazó la clave (401/403): revisá ~/.config/dj-claude/genius_token")
            if e.code == 404: return {}
            cuerpo = e.read().decode("utf-8", "replace") if e.code == 429 else ""
            m = re.search(r"Try again in (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC", cuerpo)
            if m:  # límite diario: dormir hasta la hora que da Genius, sin contar el intento
                hasta = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")) + 120
                seg = max(60, hasta - time.time())
                print(f"límite diario de Genius: pausa de {seg / 3600:.1f} h (hasta {time.strftime('%d-%m %H:%M', time.localtime(hasta))})",
                      file=sys.stderr, flush=True)
                while time.time() < hasta: time.sleep(min(300, max(1, hasta - time.time())))  # por reloj: la Mac puede dormir
                continue
            n += 1
            if n >= 4: raise Fallo(f"HTTP {e.code}")
            time.sleep(30 * n)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            n += 1
            if n >= 4: raise Fallo(type(e).__name__)
            time.sleep(10 * n)

def main():
    if not os.path.exists(CLAVE):
        raise SystemExit("Falta la clave de Genius en ~/.config/dj-claude/genius_token (ver LEEME de audio/).")
    token = open(CLAVE, encoding="utf-8").read().strip()
    D = json.load(open(os.path.join(DJ, "dj_datos.json"), encoding="utf-8")); T, A = D["T"], D["A"]
    hechos = set()
    if os.path.exists(SALIDA):
        for l in open(SALIDA, encoding="utf-8"):
            try: hechos.add(json.loads(l)["id"])
            except Exception: pass  # noqa: BLE001
    import creditos  # noqa: E402  (productores ya conocidos por MusicBrainz, Wikipedia y Wikidata)
    por, _ = creditos.cargar(D)
    sin_prod = lambda i: not por.get(i, {}).get("productores")
    pend = [i for i in sorted(range(len(T)), key=lambda i: (not sin_prod(i), -T[i][4])) if T[i][0] and T[i][0] not in hechos]
    print(f"canciones pendientes {len(pend)} (ya hechas {len(hechos)}; sin productor en otra fuente {sum(map(sin_prod, pend))})",
          file=sys.stderr, flush=True); t0 = time.time(); fallos = 0
    with open(SALIDA, "a", encoding="utf-8") as o:
        for n, i in enumerate(pend):
            t = T[i]; artista = A[t[2]][0]; reg = {"id": t[0], "titulo": t[1], "artista": artista, "fuente": "genius"}
            try:
                hits = (api("search", token, q=f"{norm(t[1])} {artista}").get("hits") or [])
            except Fallo:
                fallos += 1; continue
            mejor, pm = None, 0
            for h in hits:
                r = h.get("result") or {}
                pa = (r.get("primary_artist") or {}).get("name", "")
                p = sim(r.get("title", ""), t[1]) * (1 if (norm(artista) in norm(r.get("artist_names", pa)) or sim(pa, artista) >= .8) else 0)
                if p > pm: mejor, pm = r, p
            if not mejor or pm < .8: reg["estado"] = "sin_match"
            else:
                try:
                    s = api(f"songs/{mejor['id']}", token, text_format="plain").get("song") or {}
                except Fallo:
                    fallos += 1; continue
                if not s: fallos += 1; continue  # ficha vacía: no se da por hecha
                otros = {}
                for cp in s.get("custom_performances") or []:
                    otros[cp.get("label", "")] = [a.get("name") for a in cp.get("artists") or []]
                reg.update({"estado": "ok", "genius_id": mejor["id"], "titulo_gn": s.get("title"),
                            "productores": [a.get("name") for a in s.get("producer_artists") or []],
                            "autores": [a.get("name") for a in s.get("writer_artists") or []],
                            "otros": otros, "album": (s.get("album") or {}).get("name"), "fecha": s.get("release_date")})
            o.write(json.dumps(reg, ensure_ascii=False) + "\n"); o.flush()
            if n % 100 == 0: print(f"genius {n}/{len(pend)} · {time.strftime('%d-%m %H:%M')} · {n / max(time.time() - t0, 1) * 3600:.0f} por hora · fallos {fallos}", file=sys.stderr, flush=True)
    print(f"genius listo · fallos {fallos} (se reintentan corriendo otra vez)", file=sys.stderr, flush=True)

if __name__ == "__main__":
    main()
