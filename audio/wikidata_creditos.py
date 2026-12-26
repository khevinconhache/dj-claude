"""Créditos desde Wikidata por id de Spotify (propiedad P2207): productor (P162), compositor (P86) y letrista (P676).
Consulta en bloques de 150 ids por SPARQL, sin cuenta;
solo viajan ids de Spotify. Cobertura baja (2 de las 150 canciones más escuchadas traen productor) pero barata.
Salida: audio/wd_creditos.jsonl. Uso: python3 audio/wikidata_creditos.py
"""
import collections, json, os, sys, time, urllib.parse, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__)); DJ = os.path.dirname(AQUI)
SALIDA = os.path.join(AQUI, "wd_creditos.jsonl")
UA = "DJClaudeLocal/0.1 (personal offline music analysis)"
PROPS = {"P162": "productores", "P86": "compositores", "P676": "letristas"}

def sparql(ids):
    vals = " ".join(f'"{i}"' for i in ids)
    q = ("SELECT ?sp ?p ?valLabel WHERE { VALUES ?sp { " + vals + " } ?item wdt:P2207 ?sp . "
         "VALUES ?p { wdt:P162 wdt:P86 wdt:P676 } ?item ?p ?val . SERVICE wikibase:label { bd:serviceParam wikibase:language \"es,en\". } }")
    data = urllib.parse.urlencode({"query": q}).encode()
    for n in range(4):
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql", data=data,
                                         headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
            with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read().decode("utf-8"))["results"]["bindings"]
        except Exception:  # noqa: BLE001
            time.sleep(5 + 10 * n)
    return None

def main():
    D = json.load(open(os.path.join(DJ, "dj_datos.json"), encoding="utf-8"))
    ids = [t[0] for t in sorted(D["T"], key=lambda t: -t[4]) if t[0]]
    hechos = set()
    if os.path.exists(SALIDA):
        for l in open(SALIDA, encoding="utf-8"): hechos.add(json.loads(l)["id"])
    ids = [i for i in ids if i not in hechos]
    print(f"ids pendientes {len(ids)}", file=sys.stderr, flush=True)
    with open(SALIDA, "a", encoding="utf-8") as o:
        for k in range(0, len(ids), 150):
            bloque = ids[k:k + 150]; b = sparql(bloque)
            if b is None: print("bloque sin respuesta", k, file=sys.stderr, flush=True); continue
            c = collections.defaultdict(lambda: collections.defaultdict(list))
            for x in b:
                cat = PROPS[x["p"]["value"].rsplit("/", 1)[-1]]; v = x["valLabel"]["value"]
                if v not in c[x["sp"]["value"]][cat]: c[x["sp"]["value"]][cat].append(v)
            for i in bloque:  # una línea por id, con o sin créditos, para poder retomar
                o.write(json.dumps({"id": i, "fuente": "wikidata", "creditos": dict(c.get(i, {}))}, ensure_ascii=False) + "\n")
            o.flush(); time.sleep(1.5)
            if (k // 150) % 20 == 0: print(f"wikidata {k}/{len(ids)} · {time.strftime('%H:%M')}", file=sys.stderr, flush=True)
    print("wikidata listo", file=sys.stderr, flush=True)

if __name__ == "__main__":
    main()
