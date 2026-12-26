#!/usr/bin/env python3
"""Inventa un historial de Spotify completo, con el mismo formato de los archivos que entrega Spotify, para probar DJ Claude.

Artistas, canciones, discos y escuchas son inventados; ningún dato es de una persona real. Siempre sale lo mismo (semilla fija).
Escribe ejemplo/historial (historial extendido), ejemplo/cuenta (playlists), ejemplo/exportify (energía, BPM y tono) y
trabajo/generos_1.tsv (géneros por artista). Uso: python3 ejemplo/generar.py
"""
import csv, datetime as dt, json, math, os, random

AQUI = os.path.dirname(os.path.abspath(__file__)); RAIZ = os.path.dirname(AQUI)
CONF = json.load(open(os.path.join(RAIZ, "config.ejemplo.json"), encoding="utf-8"))
r = random.Random(37)
# género: (familia de países, idioma, energía media, bpm medio)
GEN = {"reggaeton": ("PR", "es", .74, 94), "trap_latino": ("PR", "es", .6, 140), "rap_es": ("AR", "es", .62, 92), "hiphop": ("US", "en", .62, 90), "rnb": ("US", "en", .46, 100),
       "pop": ("US", "en", .66, 118), "pop_latino": ("CO", "es", .7, 110), "indie": ("GB", "en", .56, 116), "alt_es": ("MX", "es", .58, 120), "rock": ("GB", "en", .78, 128),
       "rock_es": ("AR", "es", .74, 130), "cantautor": ("CL", "es", .36, 104), "tropical": ("CU", "es", .7, 100), "clasica": ("AT", "", .15, 84), "jazz": ("US", "", .34, 112), "electronica": ("FR", "en", .8, 124)}
A1 = "Los Faroles,Niebla,Marta Quimera,El Tren,Costa Muda,Luz de,Ruta,Casa,Vera Lunar,Tigre de,Río,Las Horas,Nico Farolas,Polvo de,Radio,Jardín,Club,Isla,Bruno Cometa,Norte".split(",")
A2 = "Azules,Papel,Tardía,Mudo,Eléctrico,Invierno,Salitre,Domingo,Cobre,Vidrio,Lento,Verano".split(",")
C1 = "Carta,Lluvia,Medianoche,Semáforo,Bicicleta,Espejo,Verano,Ceniza,Balcón,Mapa,Fiebre,Puerto,Tormenta,Reloj,Neón,Cuarto,Eco,Jirafa,Domingo,Sal".split(",")
C2 = "en llamas,sin nombre,de ayer,al revés,para dos,del sur,a oscuras,sin prisa,de papel,otra vez,que no fue,en voz baja,y nada más,de enero".split(",")

artistas, usados = [], set()
while len(artistas) < 190:
    n = f"{r.choice(A1)} {r.choice(A2)}"
    if n in usados: continue
    usados.add(n); g = r.choices(list(GEN), weights=[9, 6, 6, 9, 6, 6, 6, 7, 5, 6, 4, 6, 3, 2, 2, 3])[0]
    ini = r.choice([2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025])       # año en que lo descubre
    artistas.append(dict(n=n, g=g, ini=ini, peso=r.paretovariate(1.1)))
canciones = []
for a in artistas:
    pais, idi, e0, b0 = GEN[a["g"]]; vistos = set()
    for k in range(r.randint(5, 14)):
        t = f"{r.choice(C1)} {r.choice(C2)}"
        if t in vistos: continue
        vistos.add(t); e = min(.98, max(.04, r.gauss(e0, .13)))
        naci = dt.date(max(2014, a["ini"]), 1, 1) + dt.timedelta(days=r.randint(0, 900))
        canciones.append(dict(t=t, a=a, uri="spotify:track:EJEMPLO" + "".join(r.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=15)), disco=f"{t.split()[0]} {1 + k // 5}", dur=int(r.gauss(200, 32) * 1000),
                              peso=a["peso"] * r.paretovariate(1.3), nace=naci, vida=r.expovariate(1 / 200) + 40, e=e, dan=min(.97, max(.1, r.gauss(.45 + .3 * e0, .12))), val=min(.97, max(.04, r.gauss(.5, .2))),
                              bpm=max(60, r.gauss(b0, 9)), key=r.randint(0, 11), mod=int(r.random() < .55)))
INI, FIN = dt.date(2014, 1, 3), dt.date(2026, 11, 30)
regs = []; dia = INI
while dia <= FIN:
    vivas = [c for c in canciones if c["nace"] <= dia]
    if vivas and r.random() < .9:
        pesos = [c["peso"] * (math.exp(-(dia - c["nace"]).days / c["vida"]) + .02) for c in vivas]
        for hora, n in ((8, 3), (15, 5), (20, 5)):
            if r.random() < .35: continue
            t = dt.datetime(dia.year, dia.month, dia.day, hora, r.randint(0, 59)) - dt.timedelta(hours=CONF["huso"])
            ajeno = dia.year == 2021 and r.random() < .15
            plat = "Android OS 12 API 31 (ejemplo)" if ajeno else r.choices(["iOS 17.0 (ejemplo)", "OS X 14 (ejemplo)", "Partner cast_tv (ejemplo)"], weights=[8, 3, 1])[0]
            pais = "ES" if dt.date(2024, 7, 5) <= dia <= dt.date(2024, 7, 19) else CONF["pais"]
            for c in r.choices(vivas, weights=pesos, k=r.randint(n, n * 2)):
                salta = r.random() < .22; ms = r.randint(3000, 28000) if salta else c["dur"]; t += dt.timedelta(milliseconds=ms + 1500)
                regs.append(dict(ts=t.strftime("%Y-%m-%dT%H:%M:%SZ"), platform=plat, ms_played=ms, conn_country=pais, master_metadata_track_name=c["t"], master_metadata_album_artist_name=c["a"]["n"],
                                 master_metadata_album_album_name=c["disco"], spotify_track_uri=c["uri"], spotify_episode_uri=None, episode_show_name=None, reason_start=r.choice(["clickrow", "trackdone", "trackdone", "fwdbtn"]),
                                 reason_end="fwdbtn" if salta else "trackdone", shuffle=r.random() < .3, skipped=salta))
    dia += dt.timedelta(days=1)
regs.sort(key=lambda x: x["ts"])
for d in ("historial", "cuenta", "exportify"): os.makedirs(os.path.join(AQUI, d), exist_ok=True)
os.makedirs(os.path.join(RAIZ, "trabajo"), exist_ok=True)
json.dump(regs, open(os.path.join(AQUI, "historial", "Streaming_History_Audio_ejemplo.json"), "w", encoding="utf-8"), ensure_ascii=False)
pls = []
for x in CONF["tomos"]:
    y = int(x["desde"][:4]); cs = sorted((c for c in canciones if c["nace"].year == y), key=lambda c: -c["peso"])[:70]; cs.sort(key=lambda c: c["nace"])
    pls.append(dict(name=x["playlist"], items=[dict(track=dict(trackName=c["t"], artistName=c["a"]["n"], albumName=c["disco"], trackUri=c["uri"]), addedDate=min(dt.date(y, 12, 30), c["nace"] + dt.timedelta(days=r.randint(0, 25))).isoformat()) for c in cs]))
json.dump(dict(playlists=pls), open(os.path.join(AQUI, "cuenta", "Playlist1.json"), "w", encoding="utf-8"), ensure_ascii=False)
with open(os.path.join(AQUI, "exportify", "canciones.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(["Track URI", "Track Name", "Artist Name(s)", "Album Name", "Release Date", "Duration (ms)", "Genres", "Danceability", "Energy", "Key", "Mode", "Speechiness", "Acousticness", "Instrumentalness", "Valence", "Tempo", "Added At"])
    for c in canciones: w.writerow([c["uri"], c["t"], c["a"]["n"], c["disco"], c["nace"].isoformat(), c["dur"], c["a"]["g"], round(c["dan"], 3), round(c["e"], 3), c["key"], c["mod"], .06, round(1 - c["e"], 3), 0, round(c["val"], 3), round(c["bpm"], 1), ""])
with open(os.path.join(RAIZ, "trabajo", "generos_1.tsv"), "w", encoding="utf-8") as fh:
    fh.write("artista\tgeneros\tpais\tidioma\tseguridad\n")
    for a in artistas: fh.write(f"{a['n']}\t{a['g']}\t{GEN[a['g']][0]}\t{GEN[a['g']][1] or '?'}\talta\n")
print(len(artistas), "artistas,", len(canciones), "canciones,", len(regs), "escuchas inventadas")
