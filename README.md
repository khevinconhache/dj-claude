# DJ Claude

Un DJ personal que trabaja con tu propio historial de Spotify. Le pedís «top 100 de 2022 en arco» o «reggaetón para entrenar, subiendo» y arma la lista con canciones que de verdad escuchaste, ordenadas por energía, tempo y tono.

![La cabina](capturas/cabina.jpg)

**Todo lo que se ve en este repositorio es inventado:** artistas, canciones y doce años de escuchas salen de `ejemplo/generar.py`.

## Qué hace

- **Cabina.** Pedidos en lenguaje natural. Fuera de Claude los entiende un intérprete de reglas; si publicás la página como artifact en Claude, los atiende Claude con herramientas que consultan tu archivo.
- **Hoy.** Un setlist y un descubrimiento distintos cada día, sin repetir lo de los días anteriores.
- **Descubrir.** Artistas, discos y canciones que tus datos conectan con lo que más escuchás.
- **Archivo.** Tus años en gráficos: eras de gusto, obsesiones, horarios, idiomas y cuánto dura una canción en tu rotación.
- **Tomos.** Tus playlists anuales, en el orden en que guardaste cada canción.

![El archivo](capturas/archivo.jpg)

## Probarlo con los datos de ejemplo

Necesita Python 3. Con `numpy` instalado, además calcula recomendaciones por co-escucha (EASE).

```bash
./construir.sh
python3 -m http.server 8742     # abrí http://localhost:8742
```

`node setlist_del_dia.mjs` da el setlist del día en la terminal, con el mismo código de la página.

## Usarlo con tu historial

1. Pedí en Spotify, en la página de privacidad de tu cuenta, el **historial de streaming ampliado** y los **datos de la cuenta**. Pueden tardar varios días.
2. Copiá `config.ejemplo.json` como `config.json`, quitá `"ejemplo": true` y poné las rutas, tu huso horario y tus playlists anuales.
3. Clasificá tus artistas en `trabajo/generos_1.tsv` (artista, géneros, país, idioma, seguridad). La etapa 1 escribe la lista en `trabajo/artistas_a_clasificar.tsv`; se la podés pasar a Claude.
4. Corré `./construir.sh`.

Si alguien más usó tu cuenta, `config.json` permite excluir sus dispositivos y repartir las sesiones de los compartidos.

`config.json`, `trabajo/` y los archivos de Spotify quedan fuera de git. **`dj_datos.json` sí está en el repositorio, con el ejemplo: si lo reconstruís con tus datos, no lo subás.**

## Cómo está hecho

| Pieza | Qué hace |
|---|---|
| `etapa1_agregar.py` | Une el historial y las playlists por canción |
| `filtro_dispositivos.py` | Separa lo que no escuchaste vos |
| `etapa2_construir.py` | Arma `dj_datos.json`, la base que lee la página |
| `aprendido.py`, `evaluacion/` | Modelo de afinidad y sus pruebas con cortes en el tiempo |
| `historia.py` | Eras, obsesiones, rutinas |
| `index.html` | La página completa |
| `audio/` | Tempo, tono y créditos desde Deezer, MusicBrainz, Wikipedia, Wikidata y Genius |
| `motor_playlists.py`, `playlist_a_medida.py` | Listas por contexto (gimnasio, trabajo, noche) |
| `spotify_api.py`, `dj_servidor.py` | Crean las listas en tu cuenta cuando se las pedís |

Las últimas tres filas son opcionales, necesitan tus propios datos o llaves y **no corren con el ejemplo**. Se publican para mostrar cómo están construidas. Las llaves se guardan en `~/.config/dj-claude`, nunca en el código. El modelo de `modelo_cabina.json` se ajustó con el historial de una sola persona, así que en tu caso es un punto de partida.

No está afiliado a Spotify.

Hecho por Casa Sánchez Zamora con [Claude Code](https://claude.com/claude-code).
