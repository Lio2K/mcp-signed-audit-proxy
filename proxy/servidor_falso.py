"""Servidor MCP falso por stdio para las pruebas del proxy.

Al arrancar emite una notificación con espacios y acentos (para ver que el
proxy la pasa intacta). A cada petición responde con `result.crudo` = la línea
exacta que recibió; a cada notificación, con una notificación `eco` igual.
"""
import json
import sys

ARRANQUE = '{"jsonrpc":"2.0",  "method":"notifications/message", "params":{"level":"info","data":"hola, ñandú"}}\n'


def main():
    salida = sys.stdout.buffer
    salida.write(ARRANQUE.encode("utf-8"))
    salida.flush()
    for linea in iter(sys.stdin.buffer.readline, b""):
        crudo = linea.decode("utf-8").rstrip("\n")
        msg = json.loads(crudo)
        if "id" in msg and "method" in msg:
            resultado = {"crudo": crudo}
            if msg["method"] == "initialize":
                resultado.update(protocolVersion=msg["params"].get("protocolVersion"),
                                 capabilities={"tools": {}},
                                 serverInfo={"name": "falso", "version": "0"})
            elif msg["method"] == "tools/call":
                resultado.update(content=[{"type": "text", "text": "ejecutada"}], isError=False)
            resp = {"jsonrpc": "2.0", "id": msg["id"], "result": resultado}
        else:
            resp = {"jsonrpc": "2.0", "method": "eco", "params": {"crudo": crudo}}
        salida.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
        salida.flush()


if __name__ == "__main__":
    main()
