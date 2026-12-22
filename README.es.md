# mcp-signed-audit-proxy

Un proxy MCP que aplica una política y deja un registro de auditoría firmado que delata cualquier cambio. Usa solo la librería estándar de Python.

*Read in English: [README.md](README.md).*

Se pone por **stdio** entre un cliente MCP (por ejemplo, Claude Code) y un servidor MCP real. Reenvía cada mensaje JSON-RPC byte a byte, en los dos sentidos. Antes de reenviar un `tools/call`, lo pasa por una política escrita en un fichero de texto. Si la política lo bloquea, el proxy responde él mismo con un error JSON-RPC y el servidor nunca recibe la petición. Cada `tools/call`, permitido o bloqueado, puede quedar en un registro encadenado y firmado. Cualquiera que tenga la clave pública puede verificarlo. Un panel HTML estático muestra ese registro.

Vídeo de la demo (24 s): [demo/panel.mp4](demo/panel.mp4). Primero se ve la cadena verificada y después cómo el panel detecta una línea alterada.

## Instalación (un comando)
Basta con Python 3.8 o posterior; no hay nada que instalar. Clona el repo y registra el proxy delante del servidor oficial de ficheros (`@modelcontextprotocol/server-filesystem`) con una sola orden:

```
claude mcp add ficheros-vigilado -- python3 /ruta/abs/mcp-signed-audit-proxy/proxy/proxy.py \
  --politica /ruta/abs/mcp-signed-audit-proxy/proxy/politica.ejemplo \
  --registro /ruta/abs/registro.jsonl \
  -- npx -y @modelcontextprotocol/server-filesystem /ruta/abs/a/tu/carpeta
```

Cambia cada `/ruta/abs` por tus rutas absolutas. Todo lo que va tras el segundo `--` es la orden que arranca el servidor real. Para conceder de antemano las herramientas que piden confirmación, añade `-e MCP_PROXY_CONFIRMAR=write_file,edit_file` justo después de `claude mcp add`. Para comprobarlo, ejecuta `claude mcp list` o escribe `/mcp` dentro de Claude Code. Se probó con Claude Code 2.1.332 y server-filesystem 2.5.0 (ver `PRUEBA_REAL.md`).

El proxy funciona con la especificación MCP 2026-07-28 y con la 2025-11-25, porque no toca el saludo `initialize`.

## Formato de la política
Va una regla por línea. Las líneas vacías y las que empiezan por `#` se ignoran. **Gana la primera regla que case.**

```
por_defecto confirmar
denegar * *=*/.ssh/* -- las claves SSH no se tocan
permitir read_text_file
denegar write_file path=/etc/* -- no se escribe en /etc
confirmar write_file
```

- La forma es `<acción> <herramienta> [argumento=patrón ...] [-- motivo]`. La acción es `permitir`, `denegar` o `confirmar`. El texto que va tras ` -- ` sale en el mensaje de bloqueo.
- La herramienta y los patrones son globs (`*`, `?`, `[...]`) y distinguen mayúsculas. Si una regla lleva varios `argumento=patrón`, tienen que casar todos. `*=patrón` casa si algún argumento cumple el patrón. Si falta un argumento, la regla no casa.
- Los valores que no son texto (listas, números, objetos) se comparan con su JSON. Por eso `*=*.pem` casa con `{"paths": ["a.pem"]}`. Si un patrón lleva espacios, va entre comillas: `path="*/Mis docs/*"`.
- `por_defecto <acción>` se aplica cuando no casa ninguna regla. Si falta, la política deniega. Una línea mal escrita detiene el arranque con código de salida 2 y un mensaje que dice el número de línea.
- **Confirmar** todavía no pregunta al usuario. La llamada se deniega con «requiere confirmación», salvo que la variable de entorno `MCP_PROXY_CONFIRMAR` la conceda. La variable lleva una lista de herramientas o globs separada por comas; con `*` se conceden todas.
- Ejemplo completo: `proxy/politica.ejemplo`.

Un bloqueo llega al cliente como error JSON-RPC con código 403, que está fuera de los rangos que reservan JSON-RPC y MCP.

## Registro de auditoría firmado
Con `--registro <registro.jsonl>`, el proxy añade una línea firmada por cada `tools/call` **antes** de reenviarlo. Si no puede escribirla, deniega la llamada (falla cerrado). Cada línea lleva:

- el evento (`ts`, `herramienta`, `argumentos`, `decision`, `motivo`);
- el número de secuencia `n`;
- el hash de la línea anterior (`prev`);
- la firma.

El testigo `<registro.jsonl>.ultimo` guarda el último `n` y su hash, también firmados. Con él se detecta que se han borrado líneas del final.

- **Clave.** Por defecto, la privada se crea en el primer uso en `~/.config/lio2k-mcp/auditoria.key` (permisos 600), o en la ruta de `$LIO2K_MCP_CLAVE`. La pública queda al lado, con `.pub`. Con `--clave <ruta>`, la clave tiene que existir antes. Créala con `python3 -m auditoria generar-clave <ruta>`.
- **Ed25519 o HMAC.** Si está instalada la librería `cryptography`, se firma con Ed25519: un tercero verifica con la `.pub` y con ella no puede firmar. Sin esa librería se usa HMAC-SHA256 de la librería estándar. La misma clave secreta firma y verifica, así que solo sirve para uso local.
- **Verificar**, desde la raíz del repo: `python3 -m auditoria verificar registro.jsonl --clave <clave.pub>`. Devuelve `OK` (código 0), o `FALLO en la línea N` (código 1) si esa es la primera línea alterada, borrada, reordenada o truncada.

Formato de línea y modelo de amenazas: `auditoria/AUDITORIA.md`.

## Panel
`python3 -m auditoria panel registro.jsonl --clave <clave.pub> -o panel.html` escribe un HTML de un solo fichero. No necesita servidor, ni red, ni JavaScript. Muestra:

- el estado de la verificación;
- contadores LED que suman el total;
- un filtro por decisión;
- la tabla de llamadas con la línea de la política que decidió cada una.

Si la cadena está rota, desde la línea rota cada fila sale «no fiable». Si la decisión de una fila contradice su motivo, el panel la marca como alterada. El HTML escapa todo el texto del registro y su CSP `default-src 'none'` bloquea scripts y cargas externas. La orden sale con 0 si la cadena está bien y con 1 si está rota.

## Demo
`demo/panel.mp4` dura 24 s y no tiene audio. Primero enseña el panel de un registro sano de 6 líneas («Cadena verificada»). Luego funde al mismo registro con la línea 2 cambiada de `denegar` a `permitir` sin volver a firmar. El panel se pone en rojo y cuenta 5 líneas no fiables. La línea 2 lleva la insignia «NO FIABLE» y las líneas 3 a 6 salen apagadas con una franja roja. Después el vídeo se acerca a la línea 2: «Contradice la regla de la línea 32: línea alterada». Las rutas de ese registro (`/tmp/a`…) son de ejemplo.

## Pruebas
Desde la raíz del repo: `python3 -m unittest discover -s proxy` y `python3 -m unittest discover -s auditoria`. Las del proxy usan un servidor MCP falso (`proxy/servidor_falso.py`) y prueban también el registro firmado de extremo a extremo. `PRUEBA_REAL.md` recoge una prueba con el servidor oficial de ficheros y otra dentro de Claude Code.

## Límites conocidos
- Antes de casar patrones, las cadenas con `/` se normalizan con `posixpath.normpath`, también dentro de listas y objetos. No se resuelven enlaces simbólicos, `~`, rutas relativas ni rutas de Windows con `\`. El límite de verdad sigue siendo la lista de carpetas permitidas del servidor.
- Solo se comparan uno a uno los argumentos de primer nivel. Lo anidado se compara como JSON.
- «Confirmar» aún no pregunta al usuario; solo se concede con `MCP_PROXY_CONFIRMAR`.
- El proxy rechaza el JSON no válido, las claves duplicadas y los lotes que llevan `tools/call`. Descarta un `tools/call` sin `id`. No filtra los mensajes del servidor al cliente (sampling, elicitation).
- Solo funciona con el transporte stdio, no con HTTP.
- En WSL sin Node propio, el `npx` de Windows no pasa el stdin. Lanza el paquete con `node.exe`, como en `PRUEBA_REAL.md`.
- El panel incrusta la fuente Archivo solo si hay una copia local. Si no, usa la del sistema.

## Licencia
MIT © 2026 Lio2K. Ver `LICENSE`.
