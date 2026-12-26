#!/usr/bin/env node
// DJ Claude fuera del navegador: Setlist del día y Descubrimiento del día.
// Ejecuta el mismo código de la página (index.html) sobre dj_datos.json,
// así las listas coinciden con la vista «Hoy» del artifact para la misma fecha.
// Uso: TZ=America/Costa_Rica node setlist_del_dia.mjs [cantidad=50] [--md carpeta_salida]
// Salida: Markdown con las dos listas y, al final, un bloque JSON «datos-para-el-comentario»
// con los hechos de cada canción (fechas, picos, tomos, evidencia), para comentar sin inventar.
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const AQUI = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const N = Number(args.find(a => /^\d+$/.test(a)) || 50);
const iMd = args.indexOf("--md");
const SALIDA = iMd >= 0 ? args[iMd + 1] : null;

const html = fs.readFileSync(path.join(AQUI, "index.html"), "utf8");
const datos = JSON.parse(fs.readFileSync(path.join(AQUI, "dj_datos.json"), "utf8"));
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
let codigo = scripts[scripts.length - 1];
const corte = codigo.indexOf("(async function inicio()");
if (corte < 0) throw new Error("No encontré el arranque de la página: ¿cambió index.html?");
codigo = codigo.slice(0, corte);

// DOM de mentira: la lógica de las listas no toca la pantalla, solo la cabecera del script.
const nada = new Proxy(function () {}, {
  get: (_, k) => (k === Symbol.toPrimitive ? () => "" : nada),
  apply: () => nada,
  set: () => true,
});
const ctx = {
  console, Math, Date, JSON, Map, Set, Array, Object, String, Number, Promise, Float32Array, RegExp, Error, Symbol,
  document: { querySelector: () => nada, getElementById: () => null, addEventListener() {}, createElement: () => nada, createElementNS: () => nada, createTextNode: () => nada, fonts: nada, querySelectorAll: () => [] },
  window: {}, localStorage: { getItem: () => null, setItem() {} }, matchMedia: () => ({ matches: true }),
  fetch: async () => ({ ok: true, json: async () => datos }), location: { hash: "" }, innerWidth: 1400, innerHeight: 900,
  addEventListener() {}, setTimeout, clearTimeout, navigator: {},
};
vm.createContext(ctx);
vm.runInContext(codigo, ctx);
await vm.runInContext("cargar()", ctx);

// hechos de cada canción, calculados con las mismas funciones de la página
vm.runInContext(`
var __hechos = (x, i, n) => {
  const s = x.s, f = n > 1 ? i / (n - 1) : 0;
  const tomos = s.pl.map(([pi, pos]) => ({ tomo: P[pi].n, periodo: P[pi].per, guardada: D.P[pi].a[pos] >= 0 ? fday(D.P[pi].a[pos]) : null, puesto_en_el_tomo: pos + 1 }));
  const mesesSin = s.l >= 0 ? Math.max(0, LASTM - monthOfDay(s.l)) : null;
  return {
    n: i + 1, titulo: s.t, artista: artista(s), url: enlace(s),
    tramo: f < .2 ? "arranque" : f < .55 ? "subida" : f < .75 ? "pico" : "cierre",
    epoca: s.era >= 0 ? ERAS[s.era].n : null, tomos,
    reproducciones: s.p, ya_guardada_fuera_de_tomos: !!s.co, primera_escucha: s.f >= 0 ? fday(s.f) : null, ultima_escucha: s.l >= 0 ? fday(s.l) : null,
    meses_sin_sonar: mesesSin, pico_mensual: s.peak ? { veces: s.peak, mes: fmonth(s.peakM) } : null,
    completas_pct: s.dn, saltadas_pct: s.sk, la_buscaste: s.it, la_repetiste_con_atras: s.bk,
    energia: Math.round(s.en * 100), energia_fuente: s.enSrc, bpm: s.bpm || null, tono: camTxt(s.cam) || null,
    generos: s.tags.map(g => GEN[g]), anio_lanzamiento: s.rel || null, min: +s.dur.toFixed(1),
    por_que: x.why, patron: x.pat || null, puesto_en_su_patron: x.rk || null, candidatos_del_patron: x.de || null,
  };
};`, ctx);
const dia = vm.runInContext(`(() => { const it = setlistDelDia(0, ${N}); return it.map((x, i) => __hechos(x, i, it.length)); })()`, ctx);
const desc = vm.runInContext(`(() => { const it = setlistDescubrimiento(0, ${N}); return it.map((x, i) => __hechos(x, i, it.length)); })()`, ctx);
const fecha = vm.runInContext("hoyISO()", ctx);
const corteDatos = vm.runInContext("fday(LASTDAY)", ctx);
const nombresPatron = vm.runInContext("Object.fromEntries(patrones().map(p => [p.id, { nombre: p.t, criterio: p.d, candidatos: p.c.length }]))", ctx);

// garantía: el descubrimiento es música nueva (fuera de los tomos, de «Me gusta» y de otras playlists, con 3 reproducciones o menos)
const fallan = desc.filter(x => x.tomos.length || x.reproducciones > 3 || x.ya_guardada_fuera_de_tomos);
if (fallan.length) throw new Error(`El descubrimiento trae ${fallan.length} canciones que no son nuevas: ${fallan.map(x => x.titulo).join(", ")}`);
if (!dia.length || !desc.length) throw new Error("El archivo no alcanza para armar las listas.");
if (dia.length < N || desc.length < N) console.error(`Aviso: salieron ${dia.length} y ${desc.length} canciones; se pidieron ${N}.`);

const MESL = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "setiembre", "octubre", "noviembre", "diciembre"];
const [, m, d] = fecha.split("-").map(Number);
const hoy = `${d} de ${MESL[m - 1]}`;
const minutos = l => l.reduce((a, x) => a + x.min, 0);
const fdur = l => { const min = minutos(l); return min >= 60 ? `${Math.floor(min / 60)} h ${Math.round(min % 60)} min` : `${Math.round(min)} min`; };
const limpio = s => String(s ?? "—").replace(/\|/g, "/");
const cuenta = (l, f) => l.reduce((o, x) => { for (const k of [].concat(f(x))) if (k != null) o[k] = (o[k] || 0) + 1; return o; }, {});

// resúmenes cuantitativos
const resumenDia = {
  canciones: dia.length, duracion: fdur(dia), por_epoca: cuenta(dia, x => x.epoca), por_tomo: cuenta(dia, x => x.tomos.map(t => t.tomo)),
  desde_tu_historial_sin_tomo: dia.filter(x => !x.tomos.length).length,
  reproducciones_sumadas: dia.reduce((a, x) => a + x.reproducciones, 0),
  la_mas_antigua: [...dia].filter(x => x.primera_escucha || x.tomos[0]?.guardada).sort((a, b) => fechaNum(a.primera_escucha || a.tomos[0].guardada) - fechaNum(b.primera_escucha || b.tomos[0].guardada))[0]?.titulo,
  la_mas_oida: [...dia].sort((a, b) => b.reproducciones - a.reproducciones)[0]?.titulo,
  la_que_vuelve_tras_mas_tiempo: [...dia].filter(x => x.meses_sin_sonar != null).sort((a, b) => b.meses_sin_sonar - a.meses_sin_sonar)[0]?.titulo,
  pico_de_energia: [...dia].sort((a, b) => b.energia - a.energia)[0]?.titulo,
};
function fechaNum(f) { const [dd, mm, yy] = f.split("-").map(Number); return yy * 10000 + mm * 100 + dd; }
const resumenDesc = {
  canciones: desc.length, duracion: fdur(desc), por_patron: cuenta(desc, x => nombresPatron[x.patron]?.nombre),
  reproducciones: cuenta(desc, x => `${x.reproducciones} ${x.reproducciones === 1 ? "vez" : "veces"}`),
  nunca_en_un_tomo: desc.length, puesto_mediano_en_su_patron: (() => { const r = desc.map(x => x.puesto_en_su_patron / x.candidatos_del_patron).sort((a, b) => a - b); return `la canción mediana está dentro del ${Math.max(1, Math.round(r[r.length >> 1] * 100))} % de candidatos con más evidencia de su patrón`; })(),
  patrones: nombresPatron,
};

const tabla = (lista, desc) => [
  `| # | Canción | Artista | ${desc ? "Evidencia | Puesto | Repr. |" : "Época | Tomo | Repr. |"} Energía | Por qué |`,
  `|---|---|---|---|---|---|---|---|`,
  ...lista.map(x => `| ${x.n} | [${limpio(x.titulo)}](${x.url}) | ${limpio(x.artista)} | ${desc
    ? `${limpio(nombresPatron[x.patron]?.nombre)} | ${x.puesto_en_su_patron} de ${x.candidatos_del_patron} | ${x.reproducciones} |`
    : `${limpio(x.epoca)} | ${limpio(x.tomos.map(t => t.tomo).join(", ") || "historial")} | ${x.reproducciones} |`} ${x.energia} | ${limpio(x.por_que)} |`),
];
const enlaces = l => ["```text", ...l.map(x => x.url), "```"];
const md = [
  `# DJ Claude · ${hoy}`,
  "",
  `## Setlist del ${hoy}`,
  "",
  `${dia.length} canciones · cerca de ${fdur(dia)} · arco de energía. Solo tus canciones: tus tomos y tu historial, de tus cinco épocas.`,
  "",
  ...tabla(dia, false),
  "",
  "Enlaces para pegar en una playlist de Spotify:",
  "",
  ...enlaces(dia),
  "",
  `## Descubrimiento del ${hoy}`,
  "",
  `${desc.length} canciones · cerca de ${fdur(desc)} · arco de energía. Música nueva para vos: ninguna está en tus tomos, en tus «Me gusta» ni en otras playlists tuyas, ninguna pasó de tres reproducciones y ninguna salió en los seis días anteriores. Cada una entra por una evidencia medida en tus datos; «Puesto» es su lugar en el ranking de evidencia de ese patrón (1 = la evidencia más fuerte).`,
  "",
  ...tabla(desc, true),
  "",
  "Enlaces para pegar en una playlist de Spotify:",
  "",
  ...enlaces(desc),
  "",
].join("\n");

if (SALIDA) {
  fs.mkdirSync(SALIDA, { recursive: true });
  const f = path.join(SALIDA, `${fecha}_dj_claude.md`);
  if (!fs.existsSync(f)) fs.writeFileSync(f, md);
  console.error("archivo:", f);
}
const hechos = { fecha, datos_hasta: corteDatos, setlist: { resumen: resumenDia, canciones: dia }, descubrimiento: { resumen: resumenDesc, canciones: desc } };
process.stdout.write(md + "\n## datos-para-el-comentario\n\n```json\n" + JSON.stringify(hechos, null, 1) + "\n```\n");
