# mcp-signed-audit-proxy

A policy-enforcing MCP proxy with a tamper-evident, signed audit log. Pure Python standard library.

*Leer en español: [README.es.md](README.es.md).*

It sits between an MCP client (for example Claude Code) and a real MCP server over **stdio**. It forwards every JSON-RPC message byte for byte in both directions. Before forwarding a `tools/call`, it checks it against a plain-text policy file. If the policy blocks the call, the proxy answers with a JSON-RPC error itself and the server never sees the request. Every `tools/call`, allowed or blocked, can be written to a hash-chained, signed log that anyone holding the public key can verify. A static HTML panel shows that log.

Demo video (24 s): [demo/panel.mp4](demo/panel.mp4). The panel first shows a verified chain, then catches a tampered line.

## Install (one command)
You need Python 3.8 or later. There is nothing to install. Clone the repo, then register the proxy in front of the official filesystem server (`@modelcontextprotocol/server-filesystem`) with one command:

```
claude mcp add files-guarded -- python3 /abs/path/mcp-signed-audit-proxy/proxy/proxy.py \
  --politica /abs/path/mcp-signed-audit-proxy/proxy/politica.ejemplo \
  --registro /abs/path/audit.jsonl \
  -- npx -y @modelcontextprotocol/server-filesystem /abs/path/to/your/folder
```

Replace every `/abs/path` with your own absolute paths. Everything after the second `--` is the command that starts the real server. To pre-approve the tools that need confirmation, add `-e MCP_PROXY_CONFIRMAR=write_file,edit_file` right after `claude mcp add`. To check it, run `claude mcp list`, or type `/mcp` inside Claude Code. It was tested with Claude Code 2.1.332 and server-filesystem 2.5.0 (see `PRUEBA_REAL.md`, in Spanish).

The proxy works with MCP spec 2026-07-28 and with 2025-11-25. It does not touch the `initialize` handshake.

## Policy format
The policy has one rule per line. Blank lines and lines starting with `#` are ignored. **The first rule that matches wins.** The CLI flags and the rule keywords are in Spanish.

```
por_defecto confirmar
denegar * *=*/.ssh/* -- SSH keys are off limits
permitir read_text_file
denegar write_file path=/etc/* -- no writes to /etc
confirmar write_file
```

- The syntax is `<action> <tool> [arg=pattern ...] [-- reason]`. The action is `permitir` (allow), `denegar` (deny) or `confirmar` (confirm). The text after ` -- ` appears in the block message.
- Tool names and patterns are case-sensitive globs (`*`, `?`, `[...]`). If a rule has several `arg=pattern` pairs, all of them must match. `*=pattern` matches if any argument matches. If an argument is missing, the rule does not match.
- Non-string values (lists, numbers, objects) are matched against their JSON. So `*=*.pem` matches `{"paths": ["a.pem"]}`. Quote patterns that contain spaces: `path="*/My docs/*"`.
- `por_defecto <action>` applies when no rule matches. If there is no default, the call is denied. A malformed line stops startup with exit code 2 and reports the line number.
- **Confirm** does not prompt the user yet. The call is denied with "requiere confirmación" unless the `MCP_PROXY_CONFIRMAR` environment variable grants it. The variable takes a comma-separated list of tools or globs; `*` grants all.
- Full example: `proxy/politica.ejemplo`.

A blocked call reaches the client as `{"jsonrpc":"2.0","id":3,"error":{"code":403,"message":"Proxy MCP: tools/call «write_file» bloqueada: …","data":{"herramienta":…,"decision":"denegar","motivo":…}}}`. Code 403 is outside the ranges that JSON-RPC and MCP reserve.

## Signed audit log
With `--registro <log.jsonl>`, the proxy appends one signed line for every `tools/call` **before** it forwards the call. If the log cannot be written, the call is denied (fail closed). Each line contains the event (`ts`, `herramienta`, `argumentos`, `decision`, `motivo`), a sequence number `n`, the hash of the previous line (`prev`) and a signature. A witness file `<log.jsonl>.ultimo` holds the last `n` and its hash, also signed. This catches lines removed from the end of the log.

- **Key.** By default the private key is created on first use in `~/.config/lio2k-mcp/auditoria.key` (mode 600), or at the path in `$LIO2K_MCP_CLAVE`. The public key sits next to it with a `.pub` suffix. If you pass `--clave <path>`, the key must already exist. Create it with `python3 -m auditoria generar-clave <path>`. If it is missing, the proxy exits with code 2 and Claude Code only shows "Connection closed".
- **Ed25519 or HMAC.** If the `cryptography` package is installed, lines are signed with Ed25519, so a third party can verify with the `.pub` file and cannot forge lines. Without that package, HMAC-SHA256 from the standard library is used. With HMAC, the same secret signs and verifies, so it is good for local use only, not for external auditors.
- **Verify** from the repo root: `python3 -m auditoria verificar log.jsonl --clave <key.pub>`. It prints `OK` (exit code 0), or `FALLO en la línea N` (exit code 1) when the first line was altered, deleted, reordered or truncated.

Line format and threat model: `auditoria/AUDITORIA.md` (in Spanish).

## Panel
`python3 -m auditoria panel log.jsonl --clave <key.pub> -o panel.html` writes a single HTML file. It needs no server, no network and no JavaScript. It shows:

- the verification status;
- LED-style counters that add up to the total;
- a filter by decision;
- the table of calls with the policy line that decided each one.

When the chain is broken, every row from the broken line onward is marked "no fiable" (untrusted). If a row's decision contradicts its recorded reason, the panel flags it as altered. All log text is HTML-escaped, and a `default-src 'none'` CSP blocks scripts and external loads. The command exits with 0 when the chain is intact and 1 when it is broken. The panel UI is in Spanish.

## Demo
`demo/panel.mp4` (24 s, no audio) first shows the panel for a healthy 6-line log: "Cadena verificada" (chain verified). It then fades to the same log with line 2 edited from `denegar` to `permitir` without re-signing. The panel turns red and counts 5 untrusted lines ("No fiables"). Line 2 gets the "NO FIABLE" (untrusted) badge, and lines 3 to 6 are dimmed with a red stripe. The video then zooms in on line 2: "Contradice la regla de la línea 32: línea alterada" (contradicts the rule on line 32: line altered). The paths in that log (`/tmp/a`…) are made-up examples.

## Tests
From the repo root:

```
python3 -m unittest discover -s proxy
python3 -m unittest discover -s auditoria
```

The proxy tests use a fake stdio MCP server (`proxy/servidor_falso.py`). They cover byte-exact forwarding, allow, deny, confirm, path normalization and traps such as duplicate keys, broken JSON, batches and a failing hook. They also run the full proxy with the signed log end to end. `PRUEBA_REAL.md` records a run against the official filesystem server and inside Claude Code.

## Known limits
- Before patterns are matched, string arguments that contain `/` are normalized with `posixpath.normpath`, including inside lists and objects. So `/tmp/../etc/x` matches `path=/etc/*`. The proxy does **not** resolve symlinks, `~`, relative paths (`a/../../etc` stays `../etc`) or Windows paths with `\`. Keep the server's own allowed-directories list as the real boundary.
- Only top-level arguments are matched one by one. Nested values are compared as JSON.
- "Confirm" does not ask the user yet. It is granted only through `MCP_PROXY_CONFIRMAR`.
- The proxy rejects invalid JSON (-32700), messages with duplicate keys (-32600) and batches that contain `tools/call` (-32600). It silently drops a `tools/call` without an `id`. It does **not** filter server-to-client messages (sampling, elicitation).
- Stdio transport only. There is no HTTP transport.
- Messages, CLI flags, policy keywords and the panel are in Spanish.
- On WSL without a native Node, the Windows `npx` does not pass stdin through, and the server shows as "Connection closed". Launch the package with `node.exe` as in `PRUEBA_REAL.md`.
- The panel embeds the Archivo font only if a vendored copy is present. Otherwise it falls back to the system font.

## License
MIT © 2026 Lio2K. See `LICENSE`.
