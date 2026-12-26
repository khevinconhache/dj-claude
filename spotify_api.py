"""Conexión de DJ Claude con la API web de Spotify.

Para qué: la app de Spotify del teléfono no deja pegar canciones en una playlist; con esto DJ Claude crea la lista directo en la
cuenta y en el teléfono solo hay que abrirla.
Reglas de Spotify para apps "Personal" (developer.spotify.com, leídas el 16-12-2026): el dueño de la app necesita Premium;
la dirección de vuelta tiene que ser http://127.0.0.1:PUERTO/callback; solo se usan rutas de la especificación Personal
(open-api-schema-personal.yaml: POST /me/playlists, POST /playlists/{id}/items, PUT /playlists/{id}/images); un 429 con
QUOTA_EXCEEDED no se reintenta; y lo que devuelve Spotify no puede alimentar modelos de IA. El permiso de escuchado recientemente
quedó; lo que se haga con esos datos tiene que respetar esa regla.
Cómo: autorización OAuth con PKCE (sin clave secreta). El Client ID de la app de desarrollador y la llave de acceso se guardan
en ~/.config/dj-claude/ con permisos 600; la llave nunca se imprime. Solo usa la biblioteca estándar de Python.
Cada lista sale con la misma portada que da el botón "Portada" de la cabina (pedido del 16-12-2026): el mismo dibujo y color,
hecho con Chrome sin ventana y pasado a JPEG con sips; queda guardada junto a la lista como AAAA-MM-DD_…jpg.
Las listas se piden privadas salvo --publica, pero el 16-12-2026 Spotify las dejó públicas igual (ni al crear ni después respetó
"public": false); el resultado real queda en el registro y se avisa. Cada lista creada queda anotada en spotify_playlists_creadas.json,
y el mismo archivo no se sube dos veces (salvo --otra vez).

Uso:
  python3 spotify_api.py conectar CLIENT_ID     una sola vez: abre el navegador para que autorices
  python3 spotify_api.py yo                     comprueba la conexión
  python3 spotify_api.py crear setlists/2026-12-16_contexto_gym.json [--publica] [--nombre "…"] [--otra-vez]
  python3 spotify_api.py crear ../GYM_2026-12-16_SOLO_URIS.txt --nombre "Gym 16-12"   [--sin-portada]
  python3 spotify_api.py portada setlists/2026-12-16_contexto_gym.json   solo hace la portada, sin tocar Spotify
  python3 spotify_api.py aparatos                 lista dónde está abierto Spotify (no hace sonar nada)
  python3 spotify_api.py fija gym setlists/2026-12-16_contexto_gym.json "DJ Claude · Gym"   lista fija del contexto: la crea una vez
      y después le reemplaza canciones, descripción y portada (mismo enlace siempre); la usa renovar_dj.py
  python3 spotify_api.py cabina                   rehace ~/DJ-CLAUDE-CABINA/spotify.json (crear ya lo hace solo); después hay que
      subir ese archivo al artifact desde la cuenta personal para que «Abrir en Spotify» salga también en línea
  python3 spotify_api.py poner setlists/2026-12-16_contexto_gym.json [--en telefono|mac|NOMBRE]
      la pone a sonar desde la primera canción, sin aleatorio y sin repetir (si no estaba en Spotify, primero la crea);
      por omisión suena en el teléfono. Solo se corre cuando lo pedís: hace sonar música de verdad.
"""
import base64, datetime as dt, glob, hashlib, http.server, json, os, secrets, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request, webbrowser

AQUI = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.expanduser("~/.config/dj-claude")
F_CLIENTE, F_TOKEN = os.path.join(CONF, "spotify_client_id"), os.path.join(CONF, "spotify_token.json")
REGISTRO = os.path.join(AQUI, "spotify_playlists_creadas.json")
FIJAS = os.path.join(AQUI, "spotify_fijas.json")   # una lista fija por contexto (16-12-2026): mismo enlace siempre, canciones renovadas
CABINA = os.path.expanduser("~/DJ-CLAUDE-CABINA")
PUERTO = 8888
REDIR = f"http://127.0.0.1:{PUERTO}/callback"   # Spotify exige la IP de loopback explícita (no "localhost") para http
# Todos los permisos de la especificación Personal; recortá la lista si no los necesitás.
# El código solo escribe en listas que él mismo creó (spotify_playlists_creadas.json); biblioteca, seguidos y tomos no se tocan sin pedido expreso.
ALCANCES = " ".join(["playlist-read-private", "playlist-read-collaborative", "playlist-modify-public", "playlist-modify-private",
                     "ugc-image-upload", "user-library-read", "user-library-modify", "user-follow-read", "user-follow-modify",
                     "user-top-read", "user-read-recently-played", "user-read-currently-playing", "user-read-playback-state",
                     "user-modify-playback-state", "user-read-playback-position", "user-read-private", "user-read-email",
                     "app-remote-control", "streaming"])
API, CUENTAS = "https://api.spotify.com/v1", "https://accounts.spotify.com"


def guardar_privado(ruta, texto):
    os.makedirs(CONF, mode=0o700, exist_ok=True)
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(texto)
    os.chmod(ruta, 0o600)


def post_form(url, datos):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(datos).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Spotify rechazó la autorización ({e.code}): {e.read().decode(errors='replace')[:300]}")


def conectar(cid):
    cid = cid.strip()
    verificador = secrets.token_urlsafe(72)[:96]
    reto = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    estado = secrets.token_urlsafe(16)
    url = f"{CUENTAS}/authorize?" + urllib.parse.urlencode(dict(client_id=cid, response_type="code", redirect_uri=REDIR, scope=ALCANCES,
                                                                code_challenge_method="S256", code_challenge=reto, state=estado))
    llegado = {}

    class Atiende(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            p = urllib.parse.urlparse(self.path)
            if p.path != "/callback":
                self.send_response(404); self.end_headers(); return
            llegado.update({k: v[0] for k, v in urllib.parse.parse_qs(p.query).items()})
            ok = "code" in llegado and llegado.get("state") == estado
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(("<p style='font:18px system-ui;margin:3em'>" + ("Listo: DJ Claude quedó conectado a tu Spotify. Podés cerrar esta pestaña."
                              if ok else "No se completó la autorización. Volvé a Claude.") + "</p>").encode())

        def log_message(self, *a): pass

    srv = http.server.HTTPServer(("127.0.0.1", PUERTO), Atiende); srv.timeout = 5
    print("Si no se abre solo, abrí esta dirección en el navegador:\n" + url, flush=True)
    if not os.environ.get("DJ_SIN_NAVEGADOR"): webbrowser.open(url)  # con la variable, la página la abre Claude en su pestaña
    fin = time.time() + 900
    while not llegado and time.time() < fin: srv.handle_request()
    srv.server_close()
    if not llegado: raise SystemExit("Pasaron 15 minutos sin autorización; no se guardó nada.")
    if llegado.get("state") != estado: raise SystemExit("La respuesta no corresponde a esta solicitud; no se guardó nada.")
    if "error" in llegado: raise SystemExit(f"Spotify devolvió: {llegado['error']}")
    tok = post_form(f"{CUENTAS}/api/token", dict(grant_type="authorization_code", code=llegado["code"], redirect_uri=REDIR,
                                                 client_id=cid, code_verifier=verificador))
    tok["expira"] = time.time() + tok.get("expires_in", 3600)
    guardar_privado(F_CLIENTE, cid); guardar_privado(F_TOKEN, json.dumps(tok))
    print("Conectado. Permisos concedidos:", tok.get("scope", "?"))


def llave():
    if not os.path.exists(F_TOKEN): raise SystemExit("Falta conectar: python3 spotify_api.py conectar CLIENT_ID")
    tok = json.load(open(F_TOKEN, encoding="utf-8"))
    if tok.get("expira", 0) - 60 < time.time():
        nuevo = post_form(f"{CUENTAS}/api/token", dict(grant_type="refresh_token", refresh_token=tok["refresh_token"],
                                                       client_id=open(F_CLIENTE, encoding="utf-8").read().strip()))
        nuevo.setdefault("refresh_token", tok["refresh_token"]); nuevo["expira"] = time.time() + nuevo.get("expires_in", 3600)
        guardar_privado(F_TOKEN, json.dumps(nuevo)); tok = nuevo
    return tok["access_token"]


def api(metodo, ruta, cuerpo=None, intentos=4):
    url = ruta if ruta.startswith("http") else API + ruta
    for _ in range(intentos):
        req = urllib.request.Request(url, method=metodo, data=json.dumps(cuerpo).encode() if cuerpo is not None else None,
                                     headers={"Authorization": f"Bearer {llave()}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                txt = r.read()
                try: return json.loads(txt) if txt else {}
                except ValueError: return {}  # las órdenes de reproducción a veces responden con texto que no es JSON (24-12-2026)
        except urllib.error.HTTPError as e:
            cuerpo_err = e.read().decode(errors="replace")[:400]
            if e.code == 429:
                if "QUOTA_EXCEEDED" in cuerpo_err: raise SystemExit("Spotify dice que se agotó la cuota de la app; no se reintenta. Probá mañana.")
                time.sleep(int(e.headers.get("Retry-After", "3")) + 1); continue
            if e.code == 403:
                raise SystemExit("Spotify respondió 403. Causas probables: la cuenta dueña de la app no tiene Premium, la cuenta que autorizó "
                                 "no es la dueña ni está en User Management, o falta un permiso (volver a correr «conectar»). Detalle: " + cuerpo_err)
            if e.code == 404 and "NO_ACTIVE_DEVICE" in cuerpo_err:
                raise SystemExit("No hay ningún aparato con Spotify abierto. Abrí Spotify en el teléfono y volvé a pedirlo.")
            if e.code == 401: raise SystemExit("La autorización ya no sirve; volvé a correr: python3 spotify_api.py conectar CLIENT_ID")
            raise SystemExit(f"Spotify respondió {e.code} en {ruta}: {cuerpo_err}")
    raise SystemExit("Spotify sigue pidiendo esperar (429); probá en un rato.")


CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# Copia del dibujo de portadaBlob() de cabina_de_los_tomos.html (mismo color por título, curva de energía, Figtree).
PLANTILLA = r"""<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Figtree:wght@600;700;800&display=swap">
<style>html,body{margin:0;background:#000;overflow:hidden}canvas{display:block}</style></head>
<body><canvas id="c" width="640" height="640"></canvas><script>
const D = __DATOS__;
const COVERS = ["#E13300", "#1E3264", "#8D67AB", "#148A08", "#BC5900", "#477D95", "#8C1932", "#0D73EC", "#BA5D07", "#E8115B", "#27856A", "#7358FF", "#DC148C", "#A56752"];
function hash(str) { let h = 2166136261; for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; }
(async () => {
  try { await document.fonts.load("800 64px Figtree"); await document.fonts.load("700 20px Figtree"); await document.fonts.load("600 20px Figtree"); } catch {}
  const W = 640, x = document.getElementById("c").getContext("2d");
  x.fillStyle = COVERS[hash(D.titulo) % COVERS.length]; x.fillRect(0, 0, W, W);
  const g = x.createLinearGradient(0, 0, W, W); g.addColorStop(0, "rgba(255,255,255,.18)"); g.addColorStop(1, "rgba(0,0,0,.42)"); x.fillStyle = g; x.fillRect(0, 0, W, W);
  const en = D.en, n = D.n;
  if (en.length > 2) {
    const X = i => 40 + i * (W - 80) / (en.length - 1), Y = e => W - 52 - e * 150;
    x.beginPath(); x.moveTo(X(0), W - 40); en.forEach((e, i) => x.lineTo(X(i), Y(e))); x.lineTo(X(en.length - 1), W - 40); x.closePath(); x.fillStyle = "rgba(255,255,255,.14)"; x.fill();
    x.beginPath(); en.forEach((e, i) => i ? x.lineTo(X(i), Y(e)) : x.moveTo(X(i), Y(e))); x.strokeStyle = "rgba(255,255,255,.85)"; x.lineWidth = 4; x.lineJoin = "round"; x.stroke();
  }
  x.fillStyle = "rgba(255,255,255,.82)"; x.font = "700 20px Figtree, sans-serif"; x.fillText("DJ CLAUDE", 40, 64);
  let size = 76, lines;
  const wrap = (t, s) => { x.font = `800 ${s}px Figtree, sans-serif`; const words = t.split(/\s+/), out = []; let cur = ""; for (const w of words) { const prueba = cur ? cur + " " + w : w; if (x.measureText(prueba).width > W - 80 && cur) { out.push(cur); cur = w; } else cur = prueba; } if (cur) out.push(cur); return out; };
  do { lines = wrap(D.titulo, size); size -= 4; } while ((lines.length > 4 || lines.some(l => x.measureText(l).width > W - 80)) && size > 30);
  size += 4; x.font = `800 ${size}px Figtree, sans-serif`; x.fillStyle = "#fff";
  const lh = size * 1.02, top = 120;
  lines.slice(0, 5).forEach((l, i) => x.fillText(l, 40, top + size + i * lh));
  x.font = "600 20px Figtree, sans-serif"; x.fillStyle = "rgba(255,255,255,.8)";
  x.fillText(`${n} canciones · ${D.fecha}`, 40, W - 214);
})();
</script></body></html>"""


def portada(archivo, titulo=None):
    """Hace (o reutiliza) la portada JPEG de la lista y devuelve sus bytes; queda al lado del archivo de la lista."""
    destino = archivo.rsplit(".", 1)[0] + ".jpg"
    if not os.path.exists(destino):
        d = json.load(open(archivo, encoding="utf-8")) if archivo.endswith(".json") else {}
        canc = d.get("canciones", [])
        datos = {"titulo": titulo or d.get("titulo") or os.path.basename(archivo).rsplit(".", 1)[0],
                 "en": [(c["energia"] if c.get("energia") is not None else 50) / 100 for c in canc],
                 "n": len(canc) or len(leer_lista(archivo)[0]), "fecha": dt.date.today().strftime("%d/%m/%Y")}
        with tempfile.TemporaryDirectory() as tmp:
            html, png = os.path.join(tmp, "portada.html"), os.path.join(tmp, "portada.png")
            open(html, "w", encoding="utf-8").write(PLANTILLA.replace("__DATOS__", json.dumps(datos, ensure_ascii=False).replace("</", "<\\/")))
            subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
                            f"--user-data-dir={os.path.join(tmp, 'perfil')}", "--window-size=640,640", "--force-device-scale-factor=1",
                            "--virtual-time-budget=8000", f"--screenshot={png}", "file://" + html], check=True, capture_output=True, timeout=120)
            for calidad in (88, 75, 60):  # Spotify acepta hasta 256 KB en base64
                subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(calidad), png, "--out", destino], check=True, capture_output=True)
                if len(base64.b64encode(open(destino, "rb").read())) <= 250_000: break
    return open(destino, "rb").read()


def subir_portada(pid, jpg):
    for _ in range(3):
        req = urllib.request.Request(f"{API}/playlists/{pid}/images", data=base64.b64encode(jpg), method="PUT",
                                     headers={"Authorization": f"Bearer {llave()}", "Content-Type": "image/jpeg"})
        try:
            with urllib.request.urlopen(req, timeout=60): return True
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(int(e.headers.get("Retry-After", "3")) + 1); continue
            print(f"aviso: Spotify no aceptó la portada ({e.code}): {e.read().decode(errors='replace')[:200]}", file=sys.stderr); return False
        except urllib.error.URLError as e:
            print(f"aviso: no se pudo subir la portada: {e}", file=sys.stderr); return False
    return False


def leer_lista(archivo):
    if archivo.endswith(".json"):
        d = json.load(open(archivo, encoding="utf-8"))
        ids = [c["id"] for c in d.get("canciones", []) if c.get("id")] or [i["id"] for i in d.get("items", []) if i.get("id")]
        return ids, d.get("titulo"), d.get("nota", "")
    ids = [l.strip().rsplit(":", 1)[-1].split("/")[-1].split("?")[0] for l in open(archivo, encoding="utf-8") if l.strip()]
    return ids, None, ""


def a_la_cabina():
    """Escribe ~/DJ-CLAUDE-CABINA/spotify.json con el enlace de cada lista de la cabina que ya está en Spotify.
    Solo enlaza si es la misma lista, canción por canción: cuando el motor arma otra, el botón desaparece solo."""
    if not os.path.isdir(CABINA): return []
    reg = json.load(open(REGISTRO, encoding="utf-8")) if os.path.exists(REGISTRO) else []
    por_ids = {}
    for r in reg:  # la última creada gana
        if os.path.exists(r["archivo"]): por_ids[tuple(leer_lista(r["archivo"])[0])] = r
    listas = {}
    for f in sorted(glob.glob(os.path.join(CABINA, "contexto_*.json"))):
        try: d = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError): continue
        ids = [i.get("id") or "" for i in d.get("items", [])]
        r = por_ids.get(tuple(i for i in ids if i))
        if r: listas[os.path.basename(f)[len("contexto_"):-len(".json")]] = {"url": r["url"], "nombre": r["nombre"], "ids": ids}
    fj = json.load(open(FIJAS, encoding="utf-8")) if os.path.exists(FIJAS) else {}
    for clave, f in fj.items():
        listas[clave] = {"url": f["url"], "nombre": f["nombre"], "fija": True, "fecha": f["fecha"], "ids": f["ids"]}
    destino = os.path.join(CABINA, "spotify.json"); tmp = destino + ".tmp"
    json.dump({"nota": "Listas de la cabina que DJ Claude ya creó en Spotify (spotify_api.py). La página muestra «Abrir en Spotify» si coinciden.",
               "listas": listas}, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, destino)
    return sorted(listas)


def fija(clave, archivo, nombre):
    """Lista fija de un contexto: la crea una vez y después le reemplaza las canciones,
    la descripción y la portada, así el enlace de «Abrir en Spotify» no cambia nunca y siempre abre la de hoy."""
    archivo = os.path.abspath(archivo)
    fj = json.load(open(FIJAS, encoding="utf-8")) if os.path.exists(FIJAS) else {}
    ids, titulo, nota = leer_lista(archivo)
    if not ids: raise SystemExit("El archivo no trae canciones.")
    hoy = os.path.basename(archivo)[:10]
    desc = " ".join(f"{titulo or nombre} ({hoy[8:10]}-{hoy[5:7]}). {nota} Armada por DJ Claude con tu historial; se renueva sola.".split())[:300]
    uris = [f"spotify:track:{i}" for i in ids]
    previa = fj.get(clave)
    if previa:
        pid = previa["playlist_id"]
        api("PUT", f"/playlists/{pid}/items", {"uris": uris[:100]})   # reemplaza todo
        for k in range(100, len(uris), 100): api("POST", f"/playlists/{pid}/items", {"uris": uris[k:k + 100]})
        api("PUT", f"/playlists/{pid}", {"description": desc})
    else:
        pl = api("POST", "/me/playlists", {"name": nombre, "description": desc, "public": False})
        pid = pl["id"]
        api("PUT", f"/playlists/{pid}", {"public": False})
        for k in range(0, len(uris), 100): api("POST", f"/playlists/{pid}/items", {"uris": uris[k:k + 100]})
    con_tapa = subir_portada(pid, portada(archivo, titulo or nombre))
    dentro, sig = [], api("GET", f"/playlists/{pid}/items?limit=100")
    while sig:
        dentro += [(x.get("item") or {}).get("id") for x in sig.get("items", [])]
        sig = api("GET", sig["next"]) if sig.get("next") else None
    url = f"https://open.spotify.com/playlist/{pid}"
    fj[clave] = {"playlist_id": pid, "url": url, "nombre": nombre, "archivo": archivo, "fecha": hoy, "ids": ids,
                 "verificadas_en_orden": dentro == ids, "portada": con_tapa, "renovada": dt.datetime.now().isoformat(timespec="seconds")}
    tmp = FIJAS + ".tmp"; json.dump(fj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, FIJAS)
    a_la_cabina()
    return {"clave": clave, "nombre": nombre, "url": url, "fecha": hoy, "canciones": len(ids), "mismo_orden": dentro == ids, "portada": con_tapa}


def crear(archivo, publica=False, nombre=None, otra=False, con_portada=True):
    archivo = os.path.abspath(archivo)
    reg = json.load(open(REGISTRO, encoding="utf-8")) if os.path.exists(REGISTRO) else []
    previa = next((r for r in reg if r["archivo"] == archivo), None)
    if previa and not otra: raise SystemExit(f"Esa lista ya está en Spotify: {previa['url']} (usá --otra-vez para crearla de nuevo)")
    ids, titulo, nota = leer_lista(archivo)
    if not ids: raise SystemExit("El archivo no trae canciones.")
    nombre = nombre or titulo or os.path.basename(archivo).rsplit(".", 1)[0]
    desc = " ".join(f"{nota} Armada por DJ Claude con tu historial.".split())[:300]
    yo = api("GET", "/me")
    pl = api("POST", "/me/playlists", {"name": nombre, "description": desc, "public": publica})
    if not publica:  # Spotify a veces ignora "public": false al crear (pasó el 16-12-2026): se cambia y se comprueba
        api("PUT", f"/playlists/{pl['id']}", {"public": False})
    uris = [f"spotify:track:{i}" for i in ids]
    for k in range(0, len(uris), 100):
        api("POST", f"/playlists/{pl['id']}/items", {"uris": uris[k:k + 100]})
    con_tapa = subir_portada(pl["id"], portada(archivo, nombre)) if con_portada else False
    dentro, sig = [], api("GET", f"/playlists/{pl['id']}/items?limit=100")
    while sig:
        dentro += [(x.get("item") or {}).get("id") for x in sig.get("items", [])]
        sig = api("GET", sig["next"]) if sig.get("next") else None
    url = pl.get("external_urls", {}).get("spotify", f"https://open.spotify.com/playlist/{pl['id']}")
    quedo_publica = api("GET", f"/playlists/{pl['id']}").get("public")
    reg.append({"archivo": archivo, "nombre": nombre, "playlist_id": pl["id"], "url": url, "canciones": len(ids),
                "verificadas_en_orden": dentro == ids, "portada": con_tapa, "publica": quedo_publica, "creada": dt.datetime.now().isoformat(timespec="seconds")})
    json.dump(reg, open(REGISTRO, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    en_cabina = a_la_cabina()
    print(json.dumps({"nombre": nombre, "url": url, "canciones": len(ids), "en_spotify": len(dentro), "mismo_orden": dentro == ids, "portada": con_tapa, "publica": quedo_publica,
                      "en_la_cabina": en_cabina, "cuenta": yo.get("display_name") or yo.get("id")}, ensure_ascii=False))


def aparatos():
    return api("GET", "/me/player/devices").get("devices", [])


def poner(objetivo, donde=None):
    """Pone a sonar una lista desde la primera canción, sin aleatorio ni repetición, en el aparato pedido."""
    if objetivo.startswith(("spotify:playlist:", "https://open.spotify.com/playlist/")):
        pid = objetivo.rstrip("/").split(":")[-1].split("/")[-1].split("?")[0]
    else:
        archivo = os.path.abspath(objetivo)
        reg = json.load(open(REGISTRO, encoding="utf-8")) if os.path.exists(REGISTRO) else []
        previa = next((r for r in reversed(reg) if r["archivo"] == archivo), None)
        if not previa:
            crear(archivo); reg = json.load(open(REGISTRO, encoding="utf-8")); previa = reg[-1]
        pid = previa["playlist_id"]
    lista = aparatos()
    if not lista: raise SystemExit("No hay ningún aparato con Spotify abierto. Abrí Spotify en el teléfono y volvé a pedirlo.")
    tipos = {"telefono": "smartphone", "teléfono": "smartphone", "celular": "smartphone", "mac": "computer", "compu": "computer"}
    quiero = (donde or "telefono").lower()
    elegido = (next((d for d in lista if d.get("type", "").lower() == tipos.get(quiero, "")), None)
               or next((d for d in lista if quiero in (d.get("name") or "").lower()), None))
    if not elegido:
        if donde: raise SystemExit(f"No encontré «{donde}» entre los aparatos con Spotify abierto: " + ", ".join(d.get("name", "?") for d in lista))
        elegido = next((d for d in lista if d.get("is_active")), lista[0])
    did = elegido["id"]
    if not elegido.get("is_active"):
        api("PUT", "/me/player", {"device_ids": [did], "play": False}); time.sleep(1.5)
    q = lambda **k: "?" + urllib.parse.urlencode(dict(k, device_id=did))
    api("PUT", "/me/player/shuffle" + q(state="false")); api("PUT", "/me/player/repeat" + q(state="off")); time.sleep(1)
    api("PUT", "/me/player/play" + q(), {"context_uri": f"spotify:playlist:{pid}", "offset": {"position": 0}, "position_ms": 0})
    estado = {}
    for _ in range(4):  # Spotify no garantiza el orden de las órdenes de reproducción: se comprueba y se corrige
        time.sleep(1.5); estado = api("GET", "/me/player") or {}
        if estado.get("shuffle_state"): api("PUT", "/me/player/shuffle" + q(state="false")); continue
        if (estado.get("context") or {}).get("uri") == f"spotify:playlist:{pid}": break
    print(json.dumps({"suena": (estado.get("item") or {}).get("name"), "en": (estado.get("device") or {}).get("name"),
                      "lista": f"https://open.spotify.com/playlist/{pid}", "aleatorio": estado.get("shuffle_state"),
                      "repetir": estado.get("repeat_state"), "sonando": estado.get("is_playing")}, ensure_ascii=False))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a: raise SystemExit(__doc__)
    if a[0] == "conectar" and len(a) > 1: conectar(a[1])
    elif a[0] == "yo":
        yo = api("GET", "/me"); print(json.dumps({"cuenta": yo.get("display_name"), "id": yo.get("id"), "pais": yo.get("country"),
                                                  "plan": yo.get("product")}, ensure_ascii=False))
    elif a[0] == "crear" and len(a) > 1:
        crear(a[1], publica="--publica" in a, nombre=a[a.index("--nombre") + 1] if "--nombre" in a else None, otra="--otra-vez" in a,
              con_portada="--sin-portada" not in a)
    elif a[0] == "fija" and len(a) > 3:
        print(json.dumps(fija(a[1], a[2], a[3]), ensure_ascii=False))
    elif a[0] == "cabina":
        print(json.dumps({"en_la_cabina": a_la_cabina(), "archivo": os.path.join(CABINA, "spotify.json")}, ensure_ascii=False))
    elif a[0] == "aparatos":
        for d in aparatos(): print(json.dumps({k: d.get(k) for k in ("name", "type", "is_active", "volume_percent")}, ensure_ascii=False))
    elif a[0] == "poner" and len(a) > 1:
        poner(a[1], a[a.index("--en") + 1] if "--en" in a else None)
    elif a[0] == "portada" and len(a) > 1:
        jpg = portada(os.path.abspath(a[1])); print(os.path.abspath(a[1]).rsplit(".", 1)[0] + ".jpg", len(jpg), "bytes")
    else: raise SystemExit(__doc__)
