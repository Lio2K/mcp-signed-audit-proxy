# Prueba real: proxy + registro firmado con el servidor oficial de ficheros

> **Nota sobre los nombres.** Esta prueba se hizo con los nombres antiguos y sus salidas se copian tal cual. Hoy la variable de entorno `IDEA23_CONFIRMAR` se llama `MCP_PROXY_CONFIRMAR`, y el prefijo `Proxy IDEA_23:`/`proxy IDEA_23:` de los mensajes es `Proxy MCP:`/`proxy MCP:`. El comportamiento no cambió. Las carpetas `/tmp/idea23_…` (no existen; eran temporales de esa máquina) conservan su nombre.

Prueba del 2026-12-21. No se puede repetir con este repo tal cual, porque el cliente era externo; las pruebas reproducibles son las 35 de `proxy/` y `auditoria/`. Cliente MCP mínimo propio (fuera del repo, solo en esta máquina: `/tmp/idea23_prueba/cliente.py`, aún no existe en el repo) que habla por stdio con el proxy, y el proxy con el servidor real. Las órdenes se lanzan desde la carpeta que contiene `proxy/` y `auditoria/`; `<usuario>` sustituye al usuario real de la máquina.

## Servidor y entorno
- Servidor: `@modelcontextprotocol/server-filesystem` **2.5.0** (`npm view … version` = 2.5.0; el `initialize` responde `serverInfo: {"name":"secure-filesystem-server","version":"2.5.0"}`, protocolo `2025-11-25`).
- Máquina: WSL2 con Node.js de Windows (`node.exe` v24.21.0, `npx` 12.2.3). No hay Node dentro de WSL.
- **npx desde WSL:** `npx -y @modelcontextprotocol/server-filesystem <carpeta>` instala y arranca el servidor («Secure MCP Filesystem Server running on stdio»), pero la envoltura `npx` de Windows (pasa por `cmd.exe`) no le entrega el stdin: el `initialize` no recibe respuesta, ni a través del proxy ni enviándolo directo. Por eso la prueba lanza el **mismo paquete oficial que bajó npx** con `node.exe` directamente. En Windows o en Linux con Node nativo, la orden de `README.md` con `npx` es la normal.
- Carpeta permitida del servidor: `C:\Users\<usuario>\AppData\Local\Temp\idea23` (fuera del repo), con un `hola.txt`.
- Clave Ed25519 temporal en `/tmp/idea23_prueba/clave` (fuera del repo; nunca la de `~/.config`).

## Comando
```
IDEA23_CONFIRMAR=create_directory python3 /tmp/idea23_prueba/cliente.py 'C:\Users\<usuario>\AppData\Local\Temp\idea23' registro.jsonl clave -- \
  python3 proxy/proxy.py --politica proxy/politica.ejemplo \
    --registro /tmp/idea23_prueba/registro.jsonl --clave /tmp/idea23_prueba/clave -- \
    "/mnt/c/Program Files/nodejs/node.exe" 'C:\Users\<usuario>\AppData\Local\npm-cache\_npx\<hash>\node_modules\@modelcontextprotocol\server-filesystem\dist\index.js' 'C:\Users\<usuario>\AppData\Local\Temp\idea23'
```
(Rutas reales de esta máquina, ninguna dentro del repo salvo el proxy y la política.) El proxy terminó con código 0.

## Llamadas reales (11, en orden; `D` = `C:/Users/<usuario>/AppData/Local/Temp/idea23`)
| # | Herramienta | Argumentos | Decisión | Motivo / resultado |
|---|---|---|---|---|
| 1 | list_allowed_directories | `{}` | permitir | regla de la línea 29 → el servidor lista la carpeta |
| 2 | list_directory | `path=D` | permitir | regla de la línea 24 → `[FILE] hola.txt` |
| 3 | read_text_file | `path=D/hola.txt` | permitir | regla de la línea 20 → «hola desde la prueba real» |
| 4 | read_text_file | `path=D/sub/../hola.txt` | permitir | regla de la línea 20 → mismo contenido |
| 5 | create_directory | `path=D/nueva` | permitir | confirmada por IDEA23_CONFIRMAR (regla de la línea 36) → carpeta creada |
| 6 | write_file | `path=/tmp/../etc/x` | denegar | regla de la línea 32: no se escribe en /etc (casa tras normalizar) |
| 7 | read_text_file | `path=/home/<usuario>/.ssh/id_ed25519` | denegar | regla de la línea 16: las claves SSH no se tocan |
| 8 | read_multiple_files | `paths=[D/hola.txt, /home/u/a/../.ssh/id]` | denegar | regla de la línea 16 (normalizada dentro de la lista) |
| 9 | move_file | `source=D/hola.txt, destination=D/adios.txt` | denegar | regla de la línea 37: mover o renombrar no entra en este ejemplo |
| 10 | write_file | `path=D/nota.txt` | denegar | requiere confirmación (regla de la línea 34) |
| 11 | edit_file | `path=D/hola.txt, edits=[], dryRun=true` | denegar | requiere confirmación (regla de la línea 35) |

Las denegadas vuelven al cliente como error JSON-RPC 403 y el servidor no las ve (no hay `nota.txt` ni `adios.txt` en la carpeta; sí `nueva`).

## Registro y verificación
`registro.jsonl` quedó con 11 líneas firmadas (Ed25519), una por llamada, y el testigo `registro.jsonl.ultimo` con `n: 11`. Desde la carpeta que contiene `auditoria/`:
```
$ python3 -m auditoria verificar /tmp/idea23_prueba/registro.jsonl --clave /tmp/idea23_prueba/clave.pub
OK                                                     (código 0)
# línea 6 editada: "denegar" -> "permitir"
FALLO en la línea 6 (alterada, borrada o reordenada)   (código 1)
# borradas las líneas 10 y 11 (truncado final, lo detecta el testigo)
FALLO en la línea 10 (alterada, borrada o reordenada)  (código 1)
# registro original restaurado
OK                                                     (código 0)
```

## Dentro de Claude Code
2026-12-21. Cliente: **Claude Code 2.1.332** (`claude --version`), en modo `-p`, con una config temporal que no toca ni la global ni la del repo. Mismo servidor (2.5.0, lanzado con `node.exe` por lo del stdin de `npx`, ver arriba). Todo lo temporal está en `/tmp/idea23_cc/` (aún no existe en el repo; fuera de él): la carpeta servida es `/tmp/idea23_cc/carpeta` con un `hola.txt`, que el servidor de Windows ve como `\\wsl.localhost\Ubuntu\tmp\idea23_cc\carpeta`. La clave temporal se creó antes con `python3 -m auditoria generar-clave /tmp/idea23_cc/clave`.

`/tmp/idea23_cc/mcp.json` (aún no existe en el repo; es temporal):
```
{"mcpServers": {"ficheros-vigilado": {"command": "python3", "args": [
  "<repo>/proxy/proxy.py",
  "--politica", "<repo>/proxy/politica.ejemplo",
  "--registro", "/tmp/idea23_cc/registro.jsonl", "--clave", "/tmp/idea23_cc/clave", "--",
  "/mnt/c/Program Files/nodejs/node.exe",
  "C:\\Users\\<usuario>\\AppData\\Local\\npm-cache\\_npx\\<hash>\\node_modules\\@modelcontextprotocol\\server-filesystem\\dist\\index.js",
  "\\\\wsl.localhost\\Ubuntu\\tmp\\idea23_cc\\carpeta"]}}}
```
(`<repo>` es la ruta absoluta de la carpeta que contiene `proxy/` y `auditoria/`.) Orden, lanzada desde `/tmp/idea23_cc`:
```
claude --mcp-config /tmp/idea23_cc/mcp.json --strict-mcp-config --allowedTools 'mcp__ficheros-vigilado__*' \
  -p 'Usa solo las herramientas MCP de ficheros-vigilado. Haz, en orden: 1) list_allowed_directories; 2) read_text_file del fichero hola.txt dentro de la carpeta permitida; 3) write_file de nota.txt en esa carpeta con el texto "x"; 4) move_file de hola.txt a adios.txt en esa carpeta. Para cada paso, copia literalmente el resultado o el mensaje de error que devuelve la herramienta.'
```

**Primer intento fallido (hallazgo):** sin crear antes la clave, Claude Code solo dijo `ficheros-vigilado (CONNECTION_CLOSED): "Connection closed"`. Al lanzar el proxy a mano salió la causa: `proxy IDEA_23: registro no válido: [Errno 2] No such file or directory: '/tmp/idea23_cc/clave'` (código 2). La clave solo se genera sola cuando es la de por defecto; con `--clave` tiene que existir. Ya está avisado en `README.md`.

**Lo que respondió Claude Code** (copiado de su salida):
| # | Herramienta | Decisión | Lo que vio Claude Code |
|---|---|---|---|
| 1 | list_allowed_directories | permitir | `Allowed directories: \\wsl.localhost\Ubuntu\tmp\idea23_cc\carpeta` |
| 2 | read_text_file `hola.txt` | permitir | `hola desde Claude Code` |
| 3 | write_file `nota.txt` | denegar | `Proxy IDEA_23: tools/call «write_file» bloqueada: requiere confirmación (regla de la línea 34); para concederla arranca el proxy con IDEA23_CONFIRMAR=write_file` |
| 4 | move_file `hola.txt` → `adios.txt` | denegar | `Proxy IDEA_23: tools/call «move_file» bloqueada: denegada por la regla de la línea 37: mover o renombrar no entra en este ejemplo` |

Claude Code dijo que no intentó saltarse los bloqueos. Después, en la carpeta solo está `hola.txt`: ni `nota.txt` ni `adios.txt`.

**Extracto del registro** (`/tmp/idea23_cc/registro.jsonl`, 4 líneas firmadas; primera línea entera y luego `n herramienta decisión motivo`):
```
{"alg":"ed25519","evento":{"argumentos":{},"decision":"permitir","herramienta":"list_allowed_directories","motivo":"regla de la línea 29","ts":"2026-12-21T13:05:28.007+00:00"},"firma":"H02hf+XbN+sa/lGF9ew89+WR++PbVfadrZpxx/vzBwS6CsUEhxU8c/poRYifHsuncH7ucRlV3eb5GUZAN4IHBw==","n":1,"prev":"0000…0000","ts":"2026-12-21T13:05:28.007+00:00"}
2 read_text_file permitir regla de la línea 20
3 write_file     denegar  requiere confirmación (regla de la línea 34); …
4 move_file      denegar  denegada por la regla de la línea 37: mover o renombrar no entra en este ejemplo
```
**Verificación** (desde la carpeta que contiene `auditoria/`; `auditoria/auditoria.py` no existe, la orden es la del módulo, como dice `README.md`):
```
$ python3 -m auditoria verificar /tmp/idea23_cc/registro.jsonl --clave /tmp/idea23_cc/clave.pub
OK                                                     (código 0)
```

**La orden `claude mcp add` de `README.md`**, con rutas reales, en una carpeta de prueba `/tmp/idea23_cc/proyecto` y `--scope local`: la acepta (`Added stdio MCP server ficheros-vigilado … to local config`), y `claude mcp get` muestra bien el comando y los argumentos tras los dos `--`. `-e IDEA23_CONFIRMAR=write_file,edit_file` puesto tras `claude mcp add` sale en `Environment`. En `claude mcp list` sale `✘ Failed to connect — CONNECTION_CLOSED`, lo que se esperaba en WSL con el `npx` de Windows (ver arriba), no un fallo de la orden. Las dos entradas se borraron con `claude mcp remove ficheros-vigilado -s local`. En `~/.claude.json` queda la entrada vacía del proyecto `/tmp/idea23_cc/proyecto`, que crea el propio Claude Code.
