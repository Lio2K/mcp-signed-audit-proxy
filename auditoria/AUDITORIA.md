# Registro de auditoría: formato y modelo de amenazas

## Formato de línea (JSONL, una por evento, claves ordenadas, sin espacios)
`{"alg":"ed25519","evento":{...},"firma":"<b64>","n":7,"prev":"<sha256 hex>","ts":"2026-12-21T02:03:29.515+00:00"}`
- `n`: número de evento desde 1, sin huecos. `prev`: SHA-256 del texto exacto de la línea anterior (64 ceros en la primera).
- `alg`: `ed25519` (firma en base64) o `hmac-sha256` (firma en hex); debe coincidir con el tipo de la clave del verificador (sin rebaja de algoritmo).
- `firma`: sobre el JSON canónico de la línea sin el campo `firma`.
- `verificar` da la primera línea con `n`, `prev`, `alg` o firma incorrectos: así detecta edición, borrado intermedio y reordenación.

## Modelo de amenazas
1. Protege contra quien edita, borra o reordena líneas del JSONL sin la clave privada: la cadena o la firma fallan en esa línea.
2. Con Ed25519 cualquiera con la `.pub` verifica, y verificar no permite firmar; con HMAC quien verifica también puede falsificar (ver README.md).
3. Truncado del final (borrar las últimas N líneas): tras cada `anotar` se guarda aparte el testigo `<registro>.ultimo` (`{"alg","firma","hash","n"}`, firmado igual que las líneas, escrito con `os.replace`). `verificar` lo usa si existe (o el de `--testigo`): faltan líneas → FALLO en la primera que falta; sobran → FALLO en `n`+1 del testigo; testigo editado, ilegible o pedido y ausente → `(False, 0)`. Límites: si borran el testigo junto con el final, o lo cambian por una copia antigua de un registro truncado a esa altura, no se nota; para eso guarda el testigo en otra máquina o carpeta (`--testigo`).
4. No protege si roban la clave privada (`~/.config/lio2k-mcp/auditoria.key`, aún no existe hasta el primer uso; permisos 600) ni contra un proceso con permisos del dueño que reescriba todo el fichero y vuelva a firmarlo.
5. `ts` lo pone la máquina local: sirve de orden aproximado, no de sello de tiempo de confianza.
6. El contenido del evento va en claro: el proxy no debe anotar secretos en `evento`.

## Historial
- 2026-12-21: primera versión, módulo `auditoria` con `Registro.anotar`, `verificar` y órdenes `verificar` y `generar-clave`; 8 pruebas.
- 2026-12-21: testigo `<registro>.ultimo` y `verificar(ruta, clave, testigo=None)` / `--testigo` para detectar el truncado final (antes pendiente); prueba `test_truncado_final_con_testigo`. El proxy lo conecta con `--registro` (ver `../README.md`).
- 2026-12-21: `panel.py` y orden `panel` (HTML autónomo; ver `README.md` § Panel). Solo lee: usa `verificar` tal cual y no cambia el formato. 4 pruebas nuevas en `TestPanel` (escapado, registro manipulado marcado roto, recuento, sin recursos externos).
- 2026-12-21: sin referencias internas antes de publicar. La fuente del título se busca en la variable `AUDITORIA_FUENTE` o en `archivo-600.woff2` junto a `panel.py` (no existe en el repo; sin ella, fuente del sistema). `--panel` y `--filete` pasan a `rgb(20,20,22)` y `rgb(38,38,42)`, que son los mismos colores.
