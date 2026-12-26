#!/bin/sh
# Arma dj_datos.json. Sin config.json propio, usa el historial inventado de ejemplo/.
set -e
cd "$(dirname "$0")"
export PYTHONHASHSEED=0
mkdir -p trabajo
[ -f config.json ] || python3 ejemplo/generar.py
python3 etapa1_agregar.py "$(python3 -c 'from configuracion import ruta; print(ruta("historial"))')" trabajo
python3 etapa2_construir.py trabajo dj_datos.json
echo "Listo. Abrí la página con: python3 -m http.server 8742   →   http://localhost:8742"
