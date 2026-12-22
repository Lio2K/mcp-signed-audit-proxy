# auditoria: registro encadenado y firmado

Desde la carpeta que contiene `auditoria/`:
```
python3 -m auditoria generar-clave            # opcional: se genera sola en el primer Registro
python3 -m auditoria verificar registro.jsonl  # OK, o la primera línea alterada/borrada/reordenada
```
En Python: `Registro(ruta, clave).anotar(evento) -> dict` y `verificar(ruta, clave_publica, testigo=None) -> (ok, n_linea o None)`. Cada `anotar` reescribe el testigo `<ruta>.ultimo` (último `n` y hash, firmados) y `verificar` lo usa para detectar el borrado de las últimas líneas; `(False, 0)` = testigo alterado (detalle en `AUDITORIA.md`).

**Clave.** Privada fuera del repo: por defecto `~/.config/lio2k-mcp/auditoria.key` (aún no existe hasta el primer uso; permisos 600), u otra ruta con la variable `LIO2K_MCP_CLAVE`. La pública queda al lado con `.pub`. Nunca va en el código ni en las pruebas (usan claves temporales).

**Ed25519 frente a HMAC.** Con la librería `cryptography` instalada se firma con Ed25519: un tercero verifica con la `.pub` y esa clave no sirve para firmar. Sin ella se usa HMAC-SHA256 de la librería estándar: la misma clave secreta firma y verifica, así que solo puede verificar quien podría falsificar; vale para uso local, no para auditores externos. `generar-clave --hmac` fuerza HMAC.

## Panel
`python3 -m auditoria panel <registro.jsonl> --clave <.pub> -o <panel.html> [--testigo RUTA]` (código `panel.py`) escribe un HTML de un solo fichero que se abre sin red: estado de la verificación (verde «Cadena verificada» o rojo «Cadena rota» con la línea donde falla; desde ahí cada fila sale «no fiable»), contadores LED (total y cada clase de la partición), filtro por decisión y la tabla (hora UTC, herramienta, argumentos resumidos a 96 caracteres con el JSON completo en el `title`, decisión y motivo, línea de la política `L<n>` o «por defecto»). Sale con 0 si la cadena está bien y 1 si está rota (el HTML se escribe igual).
- Tras el primer juicio de diseño: contadores y filtros son una partición que suma el total (Permitidas, Confirmadas, Pide confirmación, Denegadas, y «Otras»/«No fiables» solo si hay); con la cadena rota, desde la línea rota nada cuenta como válido: todo va a «No fiables». La cadena rota tiñe la banda de rojo, enciende el ojo LED junto a la matriz y el filete de la cabecera, y pone «NO FIABLE» en la primera celda con franja roja. A ≤600 px cada fila es un bloque (herramienta y decisión arriba; hora, política, argumentos y motivo debajo), sin scroll horizontal. Hover de fila y «Sin resultados con este filtro». El `h1` usa la fuente opcional Archivo 600 (OFL) incrustada en `data:` (CSP `font-src data:`), leída de la ruta de la variable `AUDITORIA_FUENTE` o de `archivo-600.woff2` junto a `panel.py` (no existe en el repo); si no está, fuente del sistema; no hay mono OFL en el repo, la mono sigue siendo la del sistema.
- La partición se deduce del `motivo` del proxy, sin cambiar el formato: «Confirmadas» son las permitidas con `confirmada por MCP_PROXY_CONFIRMAR` y «Pide confirmación» las denegadas con `requiere confirmación`.
- Tras el segundo juicio: la decisión de una fila no fiable va en gris `--tenue` (ya no verde); `td.herr` sin partir (`write_file`, `edit_file`) e insignia «no fiable» de 11 px a ≤600 px; pie «verificado con clave <.pub>»; a ≤600 px la última tarjeta y el último filtro impares ocupan todo el ancho y los filtros van en rejilla 1fr 1fr de 44 px; ojo LED de 28 px con halo de 24 px y fundido de 200 ms del verde al rojo al cargar en roto (sin animación con `prefers-reduced-motion`).
- Tras el tercer juicio: en las filas no fiables la insignia gris dice «REGISTRADA: <decisión>» (a ≤600 px en su propia línea) y, si el motivo contradice la decisión (permitida con «denegada…»/«requiere confirmación…» o al revés), debajo va en rojo de 12 px «Contradice la regla de la línea N: línea alterada» con N sacada del motivo («la regla por defecto» si no tiene); la primera fila alterada (`id="fallo"`) lleva marco rojo al 40 % y sus celdas al 100 %; filtros a 12 px en móvil; filtros y tarjetas con cifra 0 en tono tenue (`.cero`: filtro al 70 %, dígitos LED al 35 %).
- Tras el cuarto juicio (mejoras no bloqueantes de `CRITICA_PANEL.md`): (a) con la cadena rota la tarjeta «No fiables» va la primera (también a 1440) y a ≤600 px las tarjetas van en 3 columnas compactas (LED de 24 px; la última sobrante ocupa el hueco), así que el roto cabe en 2 filas y la fila 2 sube; (b) solo la primera fila alterada (`#fallo`) lleva la insignia roja maciza «NO FIABLE»; las demás no fiables llevan la franja roja y «no fiable» solo para lector de pantalla (`.sr`); (c) el estado vacío del filtro ofrece «Ver todas», un `label for="f-todas"` (sin JavaScript). Capturas sano/roto a 390 y 1440 en `capturas-2779/` (índice: el `README.md` de cada subcarpeta); el estado (c) no sale en ellas porque el capturador no hace clic.
- Seguridad: todo el texto del registro pasa por `html.escape`; el HTML no lleva JavaScript (el filtro es CSS con botones de radio) y su CSP `default-src 'none'` impide scripts y cargas externas aunque fallara el escapado.

## Regenerar los paneles de demo
Deja un registro sano de 6 líneas y su copia rota (línea 2 cambiada de «denegar» a «permitir» sin volver a firmar), cada uno con su panel. Clave temporal de la demo dentro de la carpeta de salida, nunca la de `~/.config`. Desde la carpeta que contiene `auditoria/`, con una carpeta que aún no exista y fuera del repo (`~/audit_demo/paneles` aún no existe hasta que la crees):
```
python3 - ~/audit_demo/paneles <<'EOF'
import subprocess, sys
from pathlib import Path
from auditoria import Registro, generar_clave
d = Path(sys.argv[1]).resolve(); d.mkdir(parents=True); k = d / "k"
generar_clave(k)
eventos = [
    ("read_text_file", {"path": "/tmp/a"}, "permitir", "regla de la línea 4"),
    ("write_file", {"content": "x" * 120, "path": "/tmp/../etc/x"}, "denegar",
     "denegada por la regla de la línea 32: no se escribe en /etc"),
    ("write_file", {"path": "/tmp/b"}, "denegar", "requiere confirmación (regla de la línea 40)"),
    ("edit_file", {"path": "/tmp/c"}, "permitir", "confirmada por MCP_PROXY_CONFIRMAR (regla por_defecto)"),
    ("read_text_file", {"path": "/tmp/d"}, "permitir", "regla de la línea 4"),
    ("list_directory", {"path": "/tmp"}, "permitir", "regla de la línea 6"),
]
r = Registro(d / "sano.jsonl", k)
for h, a, dec, mot in eventos:
    r.anotar({"herramienta": h, "argumentos": a, "decision": dec, "motivo": mot})
lineas = (d / "sano.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
lineas[1] = lineas[1].replace('"decision":"denegar"', '"decision":"permitir"')
(d / "roto.jsonl").write_text("".join(lineas), encoding="utf-8")
(d / "roto.jsonl.ultimo").write_text((d / "sano.jsonl.ultimo").read_text())
for caso in ("sano", "roto"):
    (d / caso).mkdir()
    subprocess.run([sys.executable, "-m", "auditoria", "panel", str(d / (caso + ".jsonl")),
                    "--clave", str(d / "k.pub"), "-o", str(d / caso / "index.html")])
EOF
```
Debe imprimir `panel: …/sano/index.html (OK)` y `panel: …/roto/index.html (FALLO en la línea 2)`. Las rutas `/tmp/a`… son argumentos de ejemplo dentro del registro (no existen ni se tocan). Para capturarlos y montar el vídeo: `demo/DEMO.md`.

Formato de línea y modelo de amenazas: `AUDITORIA.md`. Pruebas: `python3 -m unittest discover -s auditoria` (desde la carpeta que contiene `auditoria/`).
