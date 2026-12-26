#!/usr/bin/env python3
"""Servidor de DJ Claude para el widget del iPhone.

Escucha solo en 127.0.0.1; `tailscale serve` lo publica con https dentro de su red privada de Tailscale (iPhone y Mac), nunca en
internet. Dos rutas:
  POST /pedir   {"lista": "gym"}  arma la lista de hoy (o reusa la de hoy si ya se armó), la crea en Spotify si todavía no está y
                devuelve {nombre, url, canciones}. Una lista por pedido; nada se arma ni se renueva sin pedido.
  GET  /semana  lo que sonó en tu cuenta los últimos 7 días (de semana_vivo.py), calculado por este programa.
Además, cada 10 minutos anota lo que sonó (semana_vivo.registrar). Esos datos de Spotify no alimentan el motor ni a Claude
(términos de desarrollador de Spotify).
Uso: nohup ~/.venvs/dj-audio/bin/python dj_servidor.py >/dev/null 2>&1 &     (relanzar a mano tras un reinicio)
"""
import datetime as dt, http.server, json, os, subprocess, sys, threading, time
from zoneinfo import ZoneInfo

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import spotify_api as sp  # noqa: E402
import semana_vivo as sv  # noqa: E402

PUERTO = 8765
PYA = os.path.expanduser("~/.venvs/dj-audio/bin/python")
SET = os.path.join(AQUI, "setlists")
ENV = {**os.environ, "TZ": "America/Costa_Rica", "PYTHONHASHSEED": "0"}
MOTOR = lambda c: [PYA, os.path.join(AQUI, "motor_playlists.py"), c]
# clave del widget → (archivo de hoy, comando que lo arma)
LISTAS = {
    "gym": MOTOR("gym"), "trabajo": MOTOR("trabajo"), "noche": MOTOR("noche"), "sabado": MOTOR("sabado"),
    "dormidas": MOTOR("dormidas"), "descubrir": MOTOR("descubrir"),
    # a tu medida, las que pasaron la ronda 13 (evaluacion/resultados_r13_listas.json)
    "productores": [PYA, os.path.join(AQUI, "playlist_a_medida.py"), "productores"],
    "graves": [PYA, os.path.join(AQUI, "playlist_a_medida.py"), "graves"],
}
CERROJO = threading.Lock()


def hoy(): return dt.datetime.now(ZoneInfo("America/Costa_Rica")).date().isoformat()


def log(*a):
    open(os.path.join(AQUI, "dj_servidor.log"), "a", encoding="utf-8").write(
        dt.datetime.now(ZoneInfo("America/Costa_Rica")).strftime("%d-%m %H:%M:%S ") + " ".join(map(str, a)) + "\n")


def archivo_de_hoy(clave):
    f = os.path.join(SET, f"{hoy()}_contexto_{clave}.json")
    if not os.path.exists(f):
        r = subprocess.run(LISTAS[clave], cwd=AQUI, env=ENV, capture_output=True, text=True, timeout=600)
        if r.returncode or not os.path.exists(f): raise RuntimeError((r.stderr or r.stdout)[-300:])
    return f


def pedir(clave):
    if clave not in LISTAS and clave not in ("hoy", "descubrimiento"): raise KeyError(clave)
    with CERROJO:
        f = archivo_de_hoy(clave)
        reg = json.load(open(sp.REGISTRO, encoding="utf-8")) if os.path.exists(sp.REGISTRO) else []
        previa = next((r for r in reg if r["archivo"] == os.path.abspath(f)), None)
        if previa: return {"nombre": previa["nombre"], "url": previa["url"], "canciones": previa["canciones"], "ya_estaba": True}
        sp.crear(f)
        r = next(r for r in json.load(open(sp.REGISTRO, encoding="utf-8")) if r["archivo"] == os.path.abspath(f))
        return {"nombre": r["nombre"], "url": r["url"], "canciones": r["canciones"], "ya_estaba": False}


class H(http.server.BaseHTTPRequestHandler):
    def _json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/semana"): return self._json(200, sv.resumen())
        if self.path.startswith("/salud"): return self._json(200, {"ok": True, "hoy": hoy()})
        self._json(404, {"error": "no existe"})

    def do_POST(self):
        if not self.path.startswith("/pedir"): return self._json(404, {"error": "no existe"})
        try:
            n = int(self.headers.get("Content-Length") or 0); clave = (json.loads(self.rfile.read(n) or b"{}").get("lista") or "").strip()
            t = time.time(); out = pedir(clave); log("pedido", clave, out["url"], f"{time.time() - t:.0f}s")
            self._json(200, out)
        except KeyError: self._json(400, {"error": "lista desconocida"})
        except (SystemExit, Exception) as e: log("error", e); self._json(500, {"error": "no se pudo armar"})

    def log_message(self, *a): pass


def anotador():
    while True:
        try: sv.registrar()
        except (SystemExit, Exception) as e: log("semana", e)
        time.sleep(600)


if __name__ == "__main__":
    threading.Thread(target=anotador, daemon=True).start()
    log("arranca en 127.0.0.1:%d" % PUERTO)
    http.server.ThreadingHTTPServer(("127.0.0.1", PUERTO), H).serve_forever()
