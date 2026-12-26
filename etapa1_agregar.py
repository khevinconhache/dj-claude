#!/usr/bin/env python3
"""Etapa 1 del DJ personal: agrega el historial extendido de Spotify por canción
y une las playlists anuales. No conserva IP, plataforma ni país de conexión.

Uso: python3 etapa1_agregar.py <carpeta_historial_extendido> <carpeta_salida>
"""
import collections, csv, datetime as dt, glob, json, os, re, sys, unicodedata

HIST = sys.argv[1]
OUT = sys.argv[2]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from configuracion import CONF, mes, ruta  # noqa: E402
ACCOUNT = ruta("cuenta")          # el export «Datos de la cuenta» de Spotify: playlists, biblioteca y último año
CR = dt.timezone(dt.timedelta(hours=CONF.get("huso", 0)))
EPOCH = dt.date(2014, 1, 1)

# Los «tomos»: una playlist por período, en el orden en que se guardó cada canción (config.json).
ANUALES = [(x["playlist"], x["nombre"], x["periodo"]) for x in CONF["tomos"]]
FALTAN = []
EXPORTIFY = ruta("exportify")     # CSV de Exportify: energía, BPM y tono de las canciones guardadas


def read_exportify(fn):
    with open(os.path.join(EXPORTIFY, fn), encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def norm(s):
    s = (s or "").lower().strip()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\s+-\s+(\d{4}\s+)?(remaster(ed)?|remasterizado|mono|stereo|live|en vivo|single version|radio edit).*$", "", s)
    s = re.sub(r"[\"'’`´.,!¡?¿()\[\]]", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def loosen_full(s):
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def loosen(s):
    s = re.sub(r"\(.*?\)|\[.*?\]", "", s or "")
    s = re.sub(r"\s-\s.*$", "", s)
    return loosen_full(s)


def local(ts):
    return dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc).astimezone(CR)


songs = {}
uri2key = {}
podcast = collections.Counter()
hourgrid = collections.Counter()   # (dow, hour) -> ms
daily = collections.Counter()      # day index -> ms
first_play_of_artist = {}
records = 0
musica = []
for f in sorted(glob.glob(os.path.join(HIST, "Streaming_History_Audio_*.json"))):
    for r in json.load(open(f)):
        records += 1
        if r.get("spotify_episode_uri"):
            podcast[r.get("episode_show_name") or "?"] += r["ms_played"]
            continue
        if r.get("spotify_track_uri"):
            musica.append(r)
musica.sort(key=lambda r: r["ts"])

# ---------- separar lo que no es tuyo (ver filtro_dispositivos.py) ----------
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filtro_dispositivos  # noqa: E402
excluir, auditoria, conservadas = filtro_dispositivos.clasificar(musica)
print("registros excluidos", len(excluir))

for i, r in enumerate(musica):
        if i in excluir:
            continue
        uri = r.get("spotify_track_uri")
        name = r["master_metadata_track_name"] or ""
        artist = r["master_metadata_album_artist_name"] or ""
        # la identidad la da el URI: Spotify cambia títulos con los años («Soltera (Remix)» → «Soltera - Remix»)
        key = uri2key.get(uri) or (norm(name) + "\x00" + norm(artist))
        uri2key[uri] = key
        s = songs.get(key)
        if s is None:
            s = songs[key] = dict(name=name, artist=artist, album=r["master_metadata_album_album_name"] or "",
                                  uris=collections.Counter(), starts=0, plays=0, ms=0, skips=0, done=0,
                                  intent=0, back=0, shuffle=0, first=None, last=None,
                                  months=collections.Counter(), firstany=None)
        ms = r["ms_played"]
        t = local(r["ts"])
        day = (t.date() - EPOCH).days
        s["uris"][uri] += 1
        s["starts"] += 1
        s["ms"] += ms
        hourgrid[(t.weekday(), t.hour)] += ms
        daily[day] += ms
        if s["firstany"] is None or day < s["firstany"]:
            s["firstany"] = day
        if r.get("skipped") or (r.get("reason_end") == "fwdbtn" and ms < 30000):
            s["skips"] += 1
        if r.get("reason_end") == "trackdone":
            s["done"] += 1
        if r.get("reason_start") in ("clickrow", "playbtn", "clickside", "uriopen"):
            s["intent"] += 1
        if r.get("reason_start") == "backbtn":
            s["back"] += 1
        if r.get("shuffle"):
            s["shuffle"] += 1
        if ms >= 30000:
            s["plays"] += 1
            m = (t.year - 2014) * 12 + t.month - 1
            s["months"][m] += 1
            if s["first"] is None or day < s["first"]:
                s["first"] = day
            if s["last"] is None or day > s["last"]:
                s["last"] = day

print("registros", records, "canciones", len(songs))

# ---------- complemento: lo escuchado después del historial extendido ----------
# El export de cuenta trae el último año sin dispositivo ni URI. Solo se suma lo posterior al último
# registro del historial extendido.
ultimo_ext = dt.datetime.strptime(musica[-1]["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
porNombre = {}
for _k, _s in songs.items():
    porNombre.setdefault((norm(_s["name"]), norm(_s["artist"])), _k)
complemento = dict(registros=0, reproducciones=0, desde=None, hasta=None, canciones_nuevas=0)
for f in sorted(glob.glob(os.path.join(ACCOUNT, "StreamingHistory_music_*.json"))):
    for r in json.load(open(f)):
        fin = dt.datetime.strptime(r["endTime"], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
        if fin <= ultimo_ext + dt.timedelta(minutes=1):
            continue
        name, artist, ms = r.get("trackName") or "", r.get("artistName") or "", r.get("msPlayed") or 0
        if not name:
            continue
        key = porNombre.get((norm(name), norm(artist)))
        if key is None:
            key = norm(name) + "\x00" + norm(artist)
            if key not in songs:
                songs[key] = dict(name=name, artist=artist, album="", uris=collections.Counter(), starts=0, plays=0, ms=0,
                                  skips=0, done=0, intent=0, back=0, shuffle=0, first=None, last=None,
                                  months=collections.Counter(), firstany=None)
                complemento["canciones_nuevas"] += 1
            porNombre[(norm(name), norm(artist))] = key
        s = songs[key]
        t = fin.astimezone(CR)
        day = (t.date() - EPOCH).days
        s["starts"] += 1
        s["ms"] += ms
        hourgrid[(t.weekday(), t.hour)] += ms
        daily[day] += ms
        if s["firstany"] is None or day < s["firstany"]:
            s["firstany"] = day
        if ms >= 30000:
            s["plays"] += 1
            s["months"][(t.year - 2014) * 12 + t.month - 1] += 1
            if s["first"] is None or day < s["first"]:
                s["first"] = day
            if s["last"] is None or day > s["last"]:
                s["last"] = day
            complemento["reproducciones"] += 1
        complemento["registros"] += 1
        iso = t.date().isoformat()
        complemento["desde"] = min(complemento["desde"] or iso, iso)
        complemento["hasta"] = max(complemento["hasta"] or iso, iso)
print("complemento del export de cuenta", os.path.basename(ACCOUNT), complemento)

# ---------- playlists (anuales y todas las demás) ----------
pls = {}
for f in sorted(glob.glob(os.path.join(ACCOUNT, "Playlist*.json"))):
    for p in json.load(open(f))["playlists"]:
        pls.setdefault(p["name"].strip(), p)


LOOSE = {}
for _k, _s in songs.items():
    LOOSE.setdefault((loosen(_s["name"]), loosen(_s["artist"])), []).append(_k)
enlaces_flexibles = 0


def ensure_song(name, artist, album, uri):
    global enlaces_flexibles
    if uri and uri in uri2key:
        return uri2key[uri]
    key = norm(name) + "\x00" + norm(artist)
    if key not in songs:
        # variante de título (feat., remasterizado, «- Live»...): mismo título base y mismo artista,
        # siempre que las palabras del título guardado estén todas en la versión del historial
        cands = LOOSE.get((loosen(name), loosen(artist)), [])
        want = set(loosen_full(name).split())
        good = [k for k in cands if want <= set(loosen_full(songs[k]["name"]).split())]
        if good:
            key = max(good, key=lambda k: songs[k]["plays"])
            enlaces_flexibles += 1
            if uri:
                uri2key[uri] = key
            return key
    if key not in songs:
        songs[key] = dict(name=name, artist=artist, album=album or "", uris=collections.Counter(), starts=0,
                          plays=0, ms=0, skips=0, done=0, intent=0, back=0, shuffle=0, first=None, last=None,
                          months=collections.Counter(), firstany=None)
    if uri:
        songs[key]["uris"][uri] += 0
        uri2key[uri] = key
    return key


anuales = []
for raw, vis, per in ANUALES:
    items = []
    if raw.startswith("csv:"):
        for row in read_exportify(raw[4:]):
            # Exportify deja «undefined» en canciones que ya no existen en Spotify: se descartan
            if (row.get("Track Name") or "undefined") == "undefined" or not row.get("Track URI"):
                continue
            first_artist = row["Artist Name(s)"].split(",")[0].strip()
            uri = row["Track URI"] if row["Track URI"].startswith("spotify:track:") else None
            key = ensure_song(row["Track Name"], first_artist, row["Album Name"], uri)
            items.append(dict(key=key, added=(row["Added At"] or "")[:10] or None))
    else:
        p = pls[raw]
        for it in p["items"]:
            t = it.get("track")
            if not t:
                continue
            key = ensure_song(t["trackName"], t["artistName"], t["albumName"], t["trackUri"])
            items.append(dict(key=key, added=it["addedDate"]))
    cf = next(x for x in CONF["tomos"] if x["nombre"] == vis)
    anuales.append(dict(nombre=vis, periodo=per, tm=[mes(cf["desde"]), mes(cf["hasta"])], otra=bool(cf.get("otra_cuenta")), color=cf.get("color"), items=items))
    print(f"{vis:14} {len(items)}")

# ---------- canciones ya conocidas fuera de los tomos ----------
# «Me gusta» y cualquier otra playlist de la cuenta: lo que ya guardaste no es descubrimiento.
nombres_tomos = {raw for raw, _, _ in ANUALES}
conocidas = set()
lib = os.path.join(ACCOUNT, "YourLibrary.json")
if os.path.exists(lib):
    for t in json.load(open(lib)).get("tracks", []):
        k = uri2key.get(t.get("uri")) or porNombre.get((norm(t.get("track")), norm(t.get("artist"))))
        if k:
            conocidas.add(k)
for nombre, p in pls.items():
    if nombre in nombres_tomos:
        continue
    for it in p.get("items", []):
        t = it.get("track")
        if not t:
            continue
        k = uri2key.get(t.get("trackUri")) or porNombre.get((norm(t.get("trackName")), norm(t.get("artistName"))))
        if k:
            conocidas.add(k)
for k in conocidas:
    songs[k]["conocida"] = 1
print("canciones ya guardadas en «Me gusta» u otras playlists:", len(conocidas))

# ---------- rasgos de audio y géneros de Spotify (Exportify) ----------
feats = {}
spgen = collections.defaultdict(collections.Counter)
for fn in sorted(os.listdir(EXPORTIFY)) if os.path.isdir(EXPORTIFY) else []:
    if not fn.endswith(".csv"):
        continue
    for row in read_exportify(fn):
        uri = row["Track URI"]
        key = uri2key.get(uri)
        if key is None:
            continue
        try:
            feats[key] = dict(
                dan=float(row["Danceability"]), ene=float(row["Energy"]), val=float(row["Valence"]),
                tem=float(row["Tempo"]), aco=float(row["Acousticness"]), ins=float(row["Instrumentalness"]),
                spe=float(row["Speechiness"]), key=int(row["Key"]), mod=int(row["Mode"]),
                rel=(row["Release Date"] or "")[:4], dur=int(row["Duration (ms)"]))
        except (ValueError, KeyError):
            pass
        artists = [a.strip() for a in row["Artist Name(s)"].split(",") if a.strip()]
        if len(artists) == 1 and row.get("Genres"):
            for g in row["Genres"].split(","):
                if g.strip():
                    spgen[artists[0]][g.strip()] += 1
print("enlaces flexibles de playlists", enlaces_flexibles)
print("canciones con rasgos de audio", len(feats), "artistas con géneros de Spotify", len(spgen))

# ---------- vecindad de escucha (para Descubrir) ----------
# Qué sonó justo después de qué, dentro de una misma sesión (menos de 10 min entre una y otra),
# solo con reproducciones tuyas. Sirve para encontrar artistas y canciones periféricas
# que aparecen pegadas a sus favoritas y que dejó correr.
art_plays = collections.Counter()
for _s in songs.values():
    art_plays[_s["artist"]] += _s["plays"]
vecA = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
vecS = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
prev = None
for i, r in enumerate(musica):
    if i in excluir:
        prev = None
        continue
    fin = dt.datetime.strptime(r["ts"], "%Y-%m-%dT%H:%M:%SZ").timestamp()
    ini = fin - r["ms_played"] / 1000
    a2 = r["master_metadata_album_artist_name"] or ""
    k2 = uri2key.get(r["spotify_track_uri"])
    if prev and ini - prev[0] < 600 and prev[3] >= 30000 and k2:
        completa = 1 if (r.get("reason_end") == "trackdone" or r["ms_played"] >= 120000) else 0
        a1, k1 = prev[1], prev[2]
        if a1 != a2 and art_plays[a2] <= 10 and art_plays[a1] >= 80:
            x = vecA[a2][a1]; x[0] += 1; x[1] += completa
        if k1 != k2 and songs[k2]["plays"] <= 3 and songs[k1]["plays"] >= 15:
            x = vecS[k2][k1]; x[0] += 1; x[1] += completa
    prev = (fin, a2, k2, r["ms_played"])


def resumir_vecinos(d, minimo=2):
    out = {}
    for objetivo, vec in d.items():
        n = sum(v[0] for v in vec.values())
        if n < minimo:
            continue
        c = sum(v[1] for v in vec.values())
        top = sorted(vec.items(), key=lambda kv: -kv[1][0])[:5]
        out[objetivo] = dict(n=n, c=c, nb=[[k, v[0]] for k, v in top])
    return out


vecindad = dict(art=resumir_vecinos(vecA), can=resumir_vecinos(vecS))
print("vecindad: artistas", len(vecindad["art"]), "canciones", len(vecindad["can"]))

json.dump(dict(
    songs={k: dict(v, uris=dict(v["uris"]), months=dict(v["months"])) for k, v in songs.items()},
    limpieza=dict(
        excluidos=len(excluir),
        dispositivos=[dict(nombre=n, criterio=x["criterio"], registros=x["registros"], repr=x["repr"],
                           horas=round(x["ms"] / 3.6e6, 1), desde=x["desde"], hasta=x["hasta"],
                           artistas=[a for a, _ in x["artistas"].most_common(8)])
                      for n, x in sorted(auditoria.items(), key=lambda kv: -kv[1]["registros"])],
        conservadas=dict(conservadas),
        por_anio={y: sum(1 for i in excluir if musica[i]["ts"][:4] == y and musica[i]["ms_played"] >= 30000)
                  for y in sorted({r["ts"][:4] for r in musica})},
        total_anio={y: sum(1 for r in musica if r["ts"][:4] == y and r["ms_played"] >= 30000)
                    for y in sorted({r["ts"][:4] for r in musica})},
    ),
    vecindad=vecindad, complemento=complemento, cuenta=os.path.basename(ACCOUNT),
    anuales=anuales, faltan=FALTAN, feats=feats,
    spgen={a: [g for g, _ in c.most_common(4)] for a, c in spgen.items()},
    hourgrid=[[d, h, ms] for (d, h), ms in hourgrid.items()],
    daily=dict(daily), podcast=podcast.most_common(30), records=records,
), open(os.path.join(OUT, "etapa1.json"), "w"), ensure_ascii=False)

# ---------- artistas a clasificar ----------
art = collections.defaultdict(lambda: dict(plays=0, ms=0, top=[], years=set(), inpl=0))
for k, s in songs.items():
    a = art[s["artist"]]
    a["plays"] += s["plays"]
    a["ms"] += s["ms"]
    a["top"].append((s["plays"], s["name"]))
    for m in s["months"]:
        a["years"].add(2014 + m // 12)
for p in anuales:
    for it in p["items"]:
        art[songs[it["key"]]["artist"]]["inpl"] += 1
sel = [(n, a) for n, a in art.items() if n and (a["plays"] >= 3 or a["inpl"] > 0)]
sel.sort(key=lambda x: -x[1]["ms"])
ya = set()
prev = os.path.join(OUT, "artistas_a_clasificar.tsv")
if os.path.exists(prev):
    ya = {l.split("\t")[0] for l in open(prev).read().splitlines()[1:]}
nuevos = [(n, a) for n, a in sel if n not in ya]
with open(os.path.join(OUT, "artistas_extra.tsv" if ya else "artistas_a_clasificar.tsv"), "w") as fh:
    fh.write("artista\treproducciones\taños_escuchado\tcanciones_mas_oidas\n")
    for n, a in (nuevos if ya else sel):
        top = "; ".join(t for _, t in sorted(a["top"], reverse=True)[:3])
        ys = sorted(a["years"])
        yr = f"{ys[0]}-{ys[-1]}" if ys else "-"
        fh.write(f"{n}\t{a['plays']}\t{yr}\t{top}\n")
print("artistas a clasificar", len(sel))
