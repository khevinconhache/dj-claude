"""Lee config.json, o config.ejemplo.json si todavía no hay uno propio. Todo lo personal vive ahí y no en el código."""
import json, os

AQUI = os.path.dirname(os.path.abspath(__file__))
_f = next(f for f in (os.environ.get("DJ_CONFIG"), os.path.join(AQUI, "config.json"), os.path.join(AQUI, "config.ejemplo.json")) if f and os.path.exists(f))
CONF = json.load(open(_f, encoding="utf-8"))


def ruta(clave):
    v = CONF.get(clave) or ""
    return v if os.path.isabs(v) else os.path.normpath(os.path.join(AQUI, os.path.expanduser(v)))


def mes(t):
    """«2023-04» -> meses desde enero de 2014."""
    a, m = str(t).split("-")[:2]
    return (int(a) - 2014) * 12 + int(m) - 1
