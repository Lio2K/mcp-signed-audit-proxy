#!/usr/bin/env python3
"""Proxy MCP por stdio con política. Solo librería estándar.

Uso:  python3 proxy.py --politica <fichero> [--registro <jsonl> [--clave <ruta>]]
                       -- <orden del servidor MCP> [args...]

Lanza el servidor MCP real como hijo y reenvía cada línea JSON-RPC sin cambiarla
en los dos sentidos. Solo intercepta las peticiones `tools/call` del cliente:
si la política las deniega, responde él mismo con un error JSON-RPC y el
servidor nunca las ve. Cada `tools/call` se pasa al gancho `anotar(evento)`.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from politica import ErrorPolitica, Politica  # noqa: E402

CODIGO_BLOQUEO = 403  # fuera de los rangos reservados por JSON-RPC y MCP
CODIGO_PARSEO = -32700
CODIGO_INVALIDA = -32600


class _ClaveDuplicada(ValueError):
    pass


def _sin_duplicados(pares):
    # Un servidor podría quedarse con la otra copia de la clave: se rechaza.
    vistas = {}
    for k, v in pares:
        if k in vistas:
            raise _ClaveDuplicada(k)
        vistas[k] = v
    return vistas


def _no_anotar(evento):
    """Gancho por defecto: no hace nada (la auditoría lo sustituye)."""


def _linea(obj):
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _error(id_, codigo, mensaje, data=None):
    err = {"code": codigo, "message": mensaje}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": id_, "error": err}


class Proxy:
    def __init__(self, politica, comando, anotar=None, entorno=None):
        self.politica = politica
        self.comando = list(comando)
        self.anotar = anotar or _no_anotar
        self.entorno = os.environ if entorno is None else entorno
        self.salir_si_muere_servidor = False
        self._cerrojo = threading.Lock()
        self._salida = None

    # --- E/S ---------------------------------------------------------------
    def _escribir(self, datos):
        with self._cerrojo:
            self._salida.write(datos)
            self._salida.flush()

    def _bombear(self, proc):
        for linea in iter(proc.stdout.readline, b""):
            self._escribir(linea)  # servidor -> cliente, intacto
        if self.salir_si_muere_servidor:
            os._exit(proc.wait())

    def ejecutar(self, entrada, salida):
        """Atiende hasta que el cliente cierra la entrada; devuelve el código del servidor."""
        self._salida = salida
        proc = subprocess.Popen(self.comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        hilo = threading.Thread(target=self._bombear, args=(proc,), daemon=True)
        hilo.start()
        try:
            for linea in iter(entrada.readline, b""):
                respuesta = self._filtrar(linea)
                if respuesta is None:
                    try:
                        proc.stdin.write(linea)
                        proc.stdin.flush()
                    except (BrokenPipeError, OSError):
                        break
                elif respuesta:
                    self._escribir(respuesta)
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass
            codigo = proc.wait()
            hilo.join()
            proc.stdout.close()
        return codigo

    # --- política ----------------------------------------------------------
    def _filtrar(self, linea):
        """None = reenviar tal cual; bytes = responder al cliente; b'' = descartar."""
        if not linea.strip():
            return b""
        try:
            msg = json.loads(linea, object_pairs_hook=_sin_duplicados)
        except _ClaveDuplicada as e:
            return _linea(_error(None, CODIGO_INVALIDA,
                                 f"Proxy MCP: mensaje rechazado, clave JSON duplicada «{e}»"))
        except ValueError:
            return _linea(_error(None, CODIGO_PARSEO, "Proxy MCP: JSON no válido"))
        if isinstance(msg, list):  # lotes: ya no existen en MCP vigente
            llamadas = [m for m in msg if isinstance(m, dict) and m.get("method") == "tools/call"]
            if not llamadas:
                return None
            for m in llamadas:
                self._decidir(m)
            return _linea(_error(None, CODIGO_INVALIDA,
                                 "Proxy MCP: lotes con tools/call no admitidos"))
        if not isinstance(msg, dict) or msg.get("method") != "tools/call":
            return None
        decision, motivo, herramienta = self._decidir(msg)
        if decision == "permitir":
            return None
        if "id" not in msg:  # una notificación no admite respuesta: se descarta
            return b""
        texto = f"Proxy MCP: tools/call «{herramienta}» bloqueada: {motivo}"
        return _linea(_error(msg["id"], CODIGO_BLOQUEO, texto,
                             {"herramienta": herramienta, "decision": decision, "motivo": motivo}))

    def _decidir(self, msg):
        params = msg.get("params")
        herramienta = params.get("name") if isinstance(params, dict) else None
        argumentos = params.get("arguments", {}) if isinstance(params, dict) else None
        if not isinstance(herramienta, str) or not isinstance(argumentos, dict) or "id" not in msg:
            decision, motivo = "denegar", "tools/call mal formado (falta id, name o arguments objeto)"
        else:
            decision, motivo = self.politica.decidir(herramienta, argumentos, self.entorno)
        evento = {
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"),
            "herramienta": herramienta,
            "argumentos": argumentos,
            "decision": decision,
            "motivo": motivo,
        }
        try:
            self.anotar(evento)
        except Exception as e:  # sin registro no se ejecuta nada (falla cerrado)
            print(f"proxy MCP: fallo del gancho anotar: {e!r}", file=sys.stderr)
            if decision == "permitir":
                decision, motivo = "denegar", "no se pudo anotar la llamada en la auditoría"
        return decision, motivo, herramienta


def registro_como_gancho(ruta, clave=None):
    """Devuelve Registro(ruta, clave).anotar (carpeta hermana auditoria/) para usarlo de gancho."""
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if raiz not in sys.path:
        sys.path.insert(0, raiz)
    from auditoria import Registro
    return Registro(ruta, clave).anotar


def main(argv=None):
    p = argparse.ArgumentParser(description="Proxy MCP por stdio con política.")
    p.add_argument("--politica", required=True, help="fichero de política")
    p.add_argument("--registro", help="fichero JSONL del registro firmado (auditoria/)")
    p.add_argument("--clave", help="clave privada del registro (por defecto la de auditoria, "
                                   "fuera del repo: $LIO2K_MCP_CLAVE o ~/.config/lio2k-mcp/auditoria.key)")
    p.add_argument("comando", nargs=argparse.REMAINDER, help="-- orden del servidor MCP real")
    a = p.parse_args(argv)
    comando = a.comando[1:] if a.comando[:1] == ["--"] else a.comando
    if not comando:
        p.error("falta la orden del servidor MCP tras --")
    if a.clave and not a.registro:
        p.error("--clave solo tiene sentido con --registro")
    try:
        politica = Politica.cargar(a.politica)
    except (OSError, ErrorPolitica) as e:
        print(f"proxy MCP: política no válida: {e}", file=sys.stderr)
        return 2
    try:
        anotar = registro_como_gancho(a.registro, a.clave) if a.registro else None
    except (OSError, ValueError, RuntimeError) as e:
        print(f"proxy MCP: registro no válido: {e}", file=sys.stderr)
        return 2
    proxy = Proxy(politica, comando, anotar=anotar)
    proxy.salir_si_muere_servidor = True
    return proxy.ejecutar(sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    sys.exit(main())
