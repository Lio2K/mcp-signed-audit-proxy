"""Panel HTML autónomo del registro de auditoría.

    generar(ruta, clave[, testigo]) -> (html, ok, n_linea_fallo)
    escribir(ruta, clave, salida[, testigo]) -> (ok, n_linea_fallo)

Un solo fichero, sin servidor, sin red y sin JavaScript (el filtro es CSS con
botones de radio; la CSP del propio HTML prohíbe scripts y cargas externas).
Todo el texto del registro viene de herramientas no fiables: se escapa siempre.
Formato del registro: AUDITORIA.md; uso: README.md de esta carpeta.
"""

import base64
import datetime
import html
import json
import os
import re
from pathlib import Path

from . import verificar

__all__ = ["leer_filas", "resumir", "generar", "escribir"]

MAX_ARGS = 96          # caracteres de argumentos visibles en la tabla
MAX_TITULO = 2000      # caracteres del texto completo en el title
_LINEA_POL = re.compile(r"regla de la línea (\d+)")

# Matriz de puntos 5x7 para la firma Lio2K.
_GLIFOS = {
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
}
# 7 segmentos: rectángulos (x, y, w, h) en una celda de 20x36.
_SEG = {"a": (3, 0, 14, 3), "b": (17, 3, 3, 14), "c": (17, 19, 3, 14),
        "d": (3, 33, 14, 3), "e": (0, 19, 3, 14), "f": (0, 3, 3, 14),
        "g": (3, 16.5, 14, 3)}
_DIGITO = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc",
           "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg"}


def _e(texto):
    return html.escape(str(texto), quote=True)


def _corta(texto, n):
    return texto if len(texto) <= n else texto[: n - 1] + "…"


# Partición de las filas (cada una cae en una sola): (clave, rótulo del filtro, clase LED).
# «nofiable» solo aparece con la cadena rota; «otra» (ilegible o desconocida) solo si hay.
CLASES = (("permitida", "Permitidas", "c-perm"), ("confirmada", "Confirmadas", "c-conf"),
          ("pide", "Pide confirmación", "c-conf"), ("denegada", "Denegadas", "c-den"),
          ("otra", "Otras", "c-total"), ("nofiable", "No fiables", "c-den"))
_OPCIONALES = ("otra", "nofiable")

# Fuente opcional del título: Archivo 600 (SIL OFL 1.1) en woff2, en la ruta de la variable
# AUDITORIA_FUENTE o junto a este fichero; si no está, fuente del sistema.
_ARCHIVO = Path(os.environ.get("AUDITORIA_FUENTE")
                or Path(__file__).resolve().parent / "archivo-600.woff2")


def _clase(decision, motivo):
    """(clave de la partición, etiqueta) a partir de la decisión y el motivo del proxy."""
    motivo = motivo if isinstance(motivo, str) else ""
    if decision == "permitir":
        if motivo.startswith("confirmada"):
            return "confirmada", "confirmada"
        return "permitida", "permitida"
    if decision == "denegar":
        if motivo.startswith("requiere confirmación"):
            return "pide", "pide confirmación"
        return "denegada", "denegada"
    return "otra", "desconocida"


def leer_filas(ruta):
    """Una fila por línea del fichero (numeradas como verificar, desde 1)."""
    filas = []
    with open(ruta, encoding="utf-8", errors="replace") as f:
        for num, texto in enumerate(f, 1):
            fila = {"num": num, "ts": "", "herramienta": "", "args": "",
                    "motivo": "", "politica": "—", "d": "otra", "etiqueta": "ilegible"}
            try:
                linea = json.loads(texto)
                ev = linea.get("evento")
                ev = ev if isinstance(ev, dict) else {}
            except (ValueError, AttributeError):
                filas.append(fila)
                continue
            motivo = ev.get("motivo")
            fila["d"], fila["etiqueta"] = _clase(ev.get("decision"), motivo)
            fila["ts"] = str(ev.get("ts") or linea.get("ts") or "")
            fila["herramienta"] = str(ev.get("herramienta"))
            fila["args"] = json.dumps(ev.get("argumentos"), ensure_ascii=False, sort_keys=True)
            fila["motivo"] = str(motivo or "")
            m = _LINEA_POL.search(fila["motivo"])
            if m:
                fila["politica"] = "L" + m.group(1)
            elif "por_defecto" in fila["motivo"]:
                fila["politica"] = "por defecto"
            filas.append(fila)
    return filas


def _grupo(f, n_fallo):
    """Clave de la partición: desde la línea rota todo cuenta como «nofiable», no como válida."""
    return "nofiable" if n_fallo and f["num"] >= n_fallo else f["d"]


def resumir(filas, n_fallo=None):
    """Recuento por clave de CLASES más «total»; las claves suman siempre el total."""
    r = {clave: 0 for clave, _, _ in CLASES}
    for f in filas:
        r[_grupo(f, n_fallo)] += 1
    r["total"] = len(filas)
    return r


def _matriz(texto, paso=6, r=2.2):
    puntos, x0 = [], 0
    for ch in texto:
        for y, fila in enumerate(_GLIFOS[ch]):
            for x, bit in enumerate(fila):
                clase = "on" if bit == "1" else "off"
                puntos.append('<circle class="%s" cx="%g" cy="%g" r="%g"/>'
                              % (clase, x0 + x * paso + paso / 2, y * paso + paso / 2, r))
        x0 += 6 * paso
    return ('<svg class="matriz" viewBox="0 0 %d %d" role="img" aria-label="Lio2K">%s</svg>'
            % (x0 - paso, 7 * paso, "".join(puntos)))


def _led(numero, minimo=3):
    cifras = str(numero).rjust(minimo, " ")
    partes = []
    for i, c in enumerate(cifras):
        encendidos = _DIGITO.get(c, "")
        for s, (x, y, w, h) in _SEG.items():
            partes.append('<rect class="%s" x="%g" y="%g" width="%g" height="%g" rx="1"/>'
                          % ("on" if s in encendidos else "off", x + i * 26, y, w, h))
    return ('<svg class="led" viewBox="0 0 %d 36" role="img" aria-label="%d">%s</svg>'
            % (26 * len(cifras) - 6, numero, "".join(partes)))


_CSS = """
:root{--fondo:#0b0b0c;--panel:rgb(20,20,22);--filete:rgb(38,38,42);--off:#2c2c2c;--texto:#ecebe6;
--tenue:#a3a29c;--ok:#3ddc84;--rojo:#ff4d4d;--ambar:#ffb547;--r1:4px;--r2:12px;
--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;
--sans:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;--titulo:"Archivo",var(--sans)}
*{box-sizing:border-box}
body{margin:0;background:var(--fondo);color:var(--texto);font:14px/1.5 var(--sans)}
main{max-width:1200px;margin:0 auto;padding:32px 16px 48px}
header{position:relative;display:flex;align-items:center;justify-content:space-between;gap:16px;
flex-wrap:wrap;border-bottom:1px solid var(--filete);padding-bottom:24px}
header::after{content:"";position:absolute;left:0;bottom:-1px;width:48px;height:1px;background:var(--rojo);
box-shadow:0 0 8px var(--rojo)}
.cad-rota header::after{width:100%}
.matriz{height:32px;width:auto}.matriz .on{fill:var(--texto)}.matriz .off{fill:var(--off)}
.marca{display:flex;align-items:center;gap:16px}
.ojo{flex:none;width:28px;height:28px;border-radius:50%;background:var(--off)}
.cad-rota .ojo{background:var(--rojo);box-shadow:0 0 24px var(--rojo);
animation:encender .2s ease-out,latido 1.6s ease-in-out .2s infinite}
@keyframes encender{from{background:var(--ok);box-shadow:0 0 24px var(--ok)}}
.etq{font:12px/1 var(--mono);letter-spacing:.12em;text-transform:uppercase;color:var(--tenue);
border:1px solid var(--filete);border-radius:var(--r1);padding:4px 8px}
.meta{font:12px/1.5 var(--mono);color:var(--tenue);text-align:right}
.estado{display:flex;align-items:center;gap:16px;margin:24px 0;padding:16px 24px;
background:var(--panel);border:1px solid var(--filete);border-radius:var(--r2)}
.estado h1{margin:0;font:600 24px/1.3 var(--titulo)}.estado p{margin:0;color:var(--tenue)}
.punto{flex:none;width:14px;height:14px;border-radius:50%}
.ok .punto{background:var(--ok);box-shadow:0 0 12px var(--ok)}
.estado.roto{border-color:var(--rojo);background:rgba(255,77,77,.12)}.estado.roto h1{color:var(--rojo)}
.estado.roto p{color:var(--texto)}
.roto .punto{background:var(--rojo);box-shadow:0 0 14px var(--rojo);animation:latido 1.6s ease-in-out infinite}
@keyframes latido{50%{opacity:.35}}
.contadores{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:16px;margin-bottom:32px}
.contador{background:var(--panel);border:1px solid var(--filete);border-radius:var(--r2);padding:16px}
.contador span{display:block;font:12px/1 var(--mono);letter-spacing:.12em;text-transform:uppercase;
color:var(--tenue);margin-bottom:12px}
.led{height:36px;width:auto}.led .off{fill:var(--off)}
.c-total .on{fill:var(--texto)}.c-perm .on{fill:var(--ok)}.c-den .on{fill:var(--rojo)}.c-conf .on{fill:var(--ambar)}
.radio{position:absolute;opacity:0;pointer-events:none}
.filtros{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}
.filtros label{min-height:44px;display:inline-flex;align-items:center;padding:0 16px;cursor:pointer;
font:12px/1 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--tenue);
border:1px solid var(--filete);border-radius:var(--r1);transition:color .2s,border-color .2s}
.filtros .l-pide{color:var(--ambar)}.filtros .l-nofiable{color:var(--rojo)}
.filtros label.cero{color:var(--tenue);opacity:.7}.contador.cero .led .on{opacity:.35}
.caja{overflow-x:auto;border:1px solid var(--filete);border-radius:var(--r2)}
table{width:100%;border-collapse:collapse}
th{font:12px/1 var(--mono);letter-spacing:.12em;text-transform:uppercase;color:var(--tenue);
text-align:left;padding:12px 16px;border-bottom:1px solid var(--filete);background:var(--panel)}
td{padding:12px 16px;border-bottom:1px dashed var(--filete);vertical-align:top}
tbody tr:last-child td{border-bottom:0}
td.n,td.hora,td.args,td.pol{font:12px/1.5 var(--mono)}td.n,td.hora{color:var(--tenue);white-space:nowrap}td.pol{white-space:nowrap}
td.herr{font:600 14px/1.5 var(--mono);white-space:nowrap}
td.args{color:var(--tenue);word-break:break-all;max-width:420px}
tbody tr:hover td{background:#1a1a1d}
.d{display:inline-block;font:12px/1 var(--mono);text-transform:uppercase;letter-spacing:.06em;
padding:4px 8px;border-radius:var(--r1);border:1px solid currentColor;white-space:nowrap}
.d-permitida{color:var(--ok)}.d-confirmada,.d-pide{color:var(--ambar)}.d-denegada{color:var(--rojo)}
.d-otra{color:var(--tenue)}
td small{display:block;color:var(--tenue);margin-top:4px;font-size:12px}
.d-nf{color:var(--fondo);background:var(--rojo);border-color:var(--rojo);margin-top:4px;font-weight:600}
tr.nofiable td.n{box-shadow:inset 4px 0 0 var(--rojo)}tr.nofiable td:not(.n):not(.dec){opacity:.55}
tr.nofiable .d:not(.d-nf){color:var(--tenue);border-color:var(--tenue)}
td small.contra{color:var(--rojo);font-size:12px}
tr#fallo{outline:1px solid rgba(255,77,77,.4);outline-offset:-1px}tr#fallo td{opacity:1}
.vacio{padding:24px 16px;color:var(--tenue)}
#f-todas:checked~.caja .sinres{display:none}
.vertodas{display:inline-flex;align-items:center;min-height:44px;margin-left:12px;padding:0 16px;cursor:pointer;
font:12px/1 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--texto);
border:1px solid var(--texto);border-radius:var(--r1)}.vertodas:hover{background:#1a1a1d}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media (max-width:600px){
.caja{overflow:visible}thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
table,tbody{display:block}
tbody tr{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:4px 12px;
padding:12px 16px;border-bottom:1px dashed var(--filete)}
tbody tr:last-child{border-bottom:0}
tbody td{padding:0;border:0}td.dec{display:contents}
td.n{grid-area:1/1;display:flex;gap:8px;align-items:center}td.n br{display:none}
td.n .d-nf{margin:0;font-size:11px;padding:2px 6px}
td.herr{grid-area:1/2}.dec .d{grid-area:1/3;justify-self:end}
.contadores{grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:24px}
.contador{display:flex;flex-direction:column;justify-content:space-between;padding:8px 12px}
.contador span{letter-spacing:.04em;line-height:1.2;margin-bottom:8px}.led{height:24px}
.contadores>:last-child:nth-child(3n+2){grid-column:span 2}.contadores>:last-child:nth-child(3n+1){grid-column:1/-1}
.filtros{display:grid;grid-template-columns:1fr 1fr}.filtros label{justify-content:center;text-align:center;padding:0 8px;font-size:12px;letter-spacing:.04em}
.filtros>:last-child:nth-child(odd){grid-column:1/-1}
td.hora{grid-area:2/1/3/3}td.pol{grid-area:2/3;justify-self:end}
td.args{grid-column:1/-1;max-width:none}.dec small{grid-column:1/-1;margin:0}
td.vacio{grid-column:1/-1}
tr.nofiable{box-shadow:inset 4px 0 0 var(--rojo)}tr.nofiable td.n{box-shadow:none}
tr.nofiable .dec .d{grid-area:auto;grid-column:1/-1;justify-self:start}
tbody tr:hover{background:#1a1a1d}tbody tr:hover td{background:none}
}
footer{margin-top:32px;font:12px/1.5 var(--mono);color:var(--tenue);display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
"""


def _estado(ok, n, total):
    if ok:
        return ('<section class="estado ok"><div class="punto" aria-hidden="true"></div><div>'
                '<h1>Cadena verificada</h1><p>Las %d líneas tienen su firma y enlazan con la '
                'anterior; el testigo coincide si existe.</p></div></section>' % total)
    if n == 0:
        detalle = "El testigo (último número y hash guardados aparte) está alterado, ilegible o falta."
    else:
        detalle = ("La cadena se rompe en la línea %d: alterada, borrada, reordenada o truncada. "
                   "Desde ahí el registro no es fiable." % n)
    return ('<section class="estado roto" role="alert"><div class="punto" aria-hidden="true"></div>'
            '<div><h1>Cadena rota</h1><p>%s</p></div></section>' % _e(detalle))


def _contradice(f):
    """Aviso si el motivo no concuerda con la decisión registrada (señal de línea alterada)."""
    motivo = f["motivo"]
    permite = f["d"] in ("permitida", "confirmada")
    niega = f["d"] in ("denegada", "pide")
    if not ((permite and motivo.startswith(("denegada", "requiere confirmación")))
            or (niega and motivo.startswith(("confirmada", "permitida")))):
        return ""
    m = _LINEA_POL.search(motivo)
    regla = "la regla de la línea %s" % m.group(1) if m else "la regla por defecto"
    return "Contradice %s: línea alterada" % regla


def _fila(f, n_fallo):
    grupo = _grupo(f, n_fallo)
    nofiable = grupo == "nofiable"
    hora = f["ts"][:19].replace("T", " ")
    etiqueta = f["etiqueta"]
    aviso = ""
    if nofiable and f["d"] != "otra":
        etiqueta = "registrada: " + etiqueta
        aviso = _contradice(f)
    aviso = '<small class="contra">%s</small>' % _e(aviso) if aviso else ""
    fallo = nofiable and f["num"] == n_fallo
    # Insignia maciza solo en la primera fila alterada; el resto, franja y texto para lector.
    insignia = ('<br><span class="d d-nf">no fiable</span>' if fallo
                else '<span class="sr"> no fiable</span>' if nofiable else "")
    return ('<tr data-d="%s"%s><td class="n">%d%s</td><td class="hora" title="%s">%s</td>'
            '<td class="herr">%s</td><td class="args" title="%s">%s</td>'
            '<td class="dec"><span class="d d-%s">%s</span><small>%s</small>%s</td>'
            '<td class="pol">%s</td></tr>'
            % (grupo, (' class="nofiable"' if nofiable else "")
               + (' id="fallo"' if fallo else ""), f["num"], insignia,
               _e(f["ts"]), _e(hora), _e(f["herramienta"]), _e(_corta(f["args"], MAX_TITULO)),
               _e(_corta(f["args"], MAX_ARGS)), f["d"], _e(etiqueta), _e(f["motivo"]), aviso,
               _e(f["politica"])))


def _clases_visibles(r):
    return [c for c in CLASES if c[0] not in _OPCIONALES or r[c[0]]]


def _css_filtros(claves):
    """Reglas del filtro CSS (botones de radio) para las claves visibles."""
    ids = ["todas"] + claves
    marcado = ",".join("#f-%s:checked~.filtros [for=f-%s]" % (i, i) for i in ids)
    foco = ",".join("#f-%s:focus-visible~.filtros [for=f-%s]" % (i, i) for i in ids)
    ocultar = ",".join("#f-%s:checked~.caja tbody tr:not([data-d=%s])" % (c, c) for c in claves)
    return ("%s{color:var(--texto);border-color:var(--texto);opacity:1}\n"
            "%s{outline:2px solid var(--ambar);outline-offset:2px}\n%s{display:none}\n"
            % (marcado, foco, ocultar))


def _fuentes():
    try:
        datos = base64.b64encode(_ARCHIVO.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return ('@font-face{font-family:"Archivo";font-weight:600;font-display:swap;'
            'src:url(data:font/woff2;base64,%s) format("woff2")}\n' % datos)


def generar(ruta, clave, testigo=None):
    """Devuelve (html, ok, n) con (ok, n) de verificar(ruta, clave, testigo)."""
    ok, n = verificar(ruta, clave, testigo)
    filas = leer_filas(ruta)
    n_fallo = None if ok else max(n, 1)
    r = resumir(filas, n_fallo)
    visibles = _clases_visibles(r)
    claves = [c for c, _, _ in visibles]
    cuerpo = "".join(_fila(f, n_fallo) for f in filas) or (
        '<tr><td colspan="6" class="vacio">El registro está vacío.</td></tr>')
    # Una fila «sin resultados» por filtro vacío: solo se ve con su filtro marcado.
    cuerpo += "".join('<tr class="sinres" data-d="%s"><td colspan="6" class="vacio">'
                      'Sin resultados con este filtro. <label class="vertodas" for="f-todas">'
                      'Ver todas</label></td></tr>' % c for c in claves if not r[c])
    ahora = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    cero = lambda c: " cero" if not r[c] else ""  # noqa: E731 (cifra 0: tono tenue)
    tarjeta = lambda c, t, led: '<div class="contador %s%s"><span>%s</span>%s</div>' % (  # noqa: E731
        led, cero(c), t, _led(r[c]))
    # Con la cadena rota, «No fiables» va la primera (a 390 px queda sobre el pliegue).
    primero = [v for v in visibles if v[0] == "nofiable"]
    contadores = "".join(tarjeta(*v) for v in primero) + tarjeta("total", "Total", "c-total")
    contadores += "".join(tarjeta(*v) for v in visibles if v not in primero)
    radios = "\n".join('<input class="radio" type="radio" name="f" id="f-%s"%s>'
                       % (c, " checked" if c == "todas" else "") for c in ["todas"] + claves)
    etiquetas = '<label for="f-todas">Todas · %d</label>' % r["total"] + "".join(
        '<label class="l-%s%s" for="f-%s">%s · %d</label>' % (c, cero(c), c, t, r[c])
        for c, t, _ in visibles)
    doc = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; font-src data:">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>Auditoría MCP · %(nombre)s</title><style>%(fuentes)s%(css)s%(filtros)s</style></head>
<body class="%(cuerpo_css)s"><main>
<header><div class="marca">%(matriz)s<span class="ojo" aria-hidden="true"></span><span class="etq">Auditoría MCP</span></div>
<div class="meta">%(nombre)s<br>generado %(ahora)s</div></header>
%(estado)s
<section class="contadores" aria-label="Resumen">%(contadores)s</section>
%(radios)s
<nav class="filtros" aria-label="Filtrar por decisión">%(etiquetas)s</nav>
<div class="caja"><table><thead><tr><th>#</th><th>Hora (UTC)</th><th>Herramienta</th>
<th>Argumentos</th><th>Decisión</th><th>Política</th></tr></thead><tbody>%(cuerpo)s</tbody></table></div>
<footer><span>Lio2K™ · proxy MCP con política</span><span>verificado con clave %(clave)s</span></footer>
</main></body></html>
""" % {"nombre": _e(Path(ruta).name), "css": _CSS, "fuentes": _fuentes(),
       "filtros": _css_filtros(claves), "cuerpo_css": "cad-ok" if ok else "cad-rota",
       "matriz": _matriz("LIO2K"), "ahora": _e(ahora), "estado": _estado(ok, n, r["total"]),
       "contadores": contadores, "radios": radios, "etiquetas": etiquetas,
       "cuerpo": cuerpo, "clave": _e(Path(clave).name)}
    return doc, ok, n


def escribir(ruta, clave, salida, testigo=None):
    doc, ok, n = generar(ruta, clave, testigo)
    Path(salida).write_text(doc, encoding="utf-8")
    return ok, n
