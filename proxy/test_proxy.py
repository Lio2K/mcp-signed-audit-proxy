"""Pruebas del proxy MCP con un servidor MCP falso por stdio.

python3 -m unittest discover -s proxy   (desde la carpeta que contiene proxy/ y auditoria/)
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

from politica import VAR_CONFIRMAR, ErrorPolitica, Politica  # noqa: E402
from proxy import CODIGO_BLOQUEO, Proxy  # noqa: E402
from servidor_falso import ARRANQUE  # noqa: E402

EJEMPLO = os.path.join(AQUI, "politica.ejemplo")
SERVIDOR = [sys.executable, os.path.join(AQUI, "servidor_falso.py")]

INIT = ('{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25",'
        ' "capabilities": {}, "clientInfo": {"name": "prueba ñ", "version": "1"}}}\n')
INICIADO = '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'


def llamada(id_, nombre, **args):
    return json.dumps({"jsonrpc": "2.0", "id": id_, "method": "tools/call",
                       "params": {"name": nombre, "arguments": args}}) + "\n"


def ejecutar(lineas, politica=None, entorno=None, anotar=None):
    """Pasa las líneas por el proxy en el mismo proceso; devuelve (bytes, {id: respuesta}, eventos)."""
    eventos = []
    proxy = Proxy(politica or Politica.cargar(EJEMPLO), SERVIDOR,
                  anotar=anotar or eventos.append, entorno=entorno or {})
    salida = io.BytesIO()
    proxy.ejecutar(io.BytesIO("".join(lineas).encode("utf-8")), salida)
    crudo = salida.getvalue()
    por_id = {}
    for l in crudo.decode("utf-8").splitlines():
        m = json.loads(l)
        if "id" in m:
            por_id[m["id"]] = m
    return crudo, por_id, eventos


class PruebaPolitica(unittest.TestCase):
    def test_ejemplo_carga(self):
        p = Politica.cargar(EJEMPLO)
        self.assertEqual(p.por_defecto, "confirmar")
        self.assertGreater(len(p.reglas), 10)

    def test_primera_regla_gana_y_patrones(self):
        p = Politica.desde_texto('por_defecto permitir\n'
                                 'denegar write_file path="*/Mis docs/*" -- privado\n'
                                 'denegar * *=*.pem\n')
        self.assertEqual(p.decidir("write_file", {"path": "/h/Mis docs/a"})[0], "denegar")
        self.assertIn("privado", p.decidir("write_file", {"path": "/h/Mis docs/a"})[1])
        self.assertEqual(p.decidir("write_file", {"path": "/h/otro"})[0], "permitir")
        self.assertEqual(p.decidir("read_multiple_files", {"paths": ["a", "b.pem"]})[0], "permitir")
        self.assertEqual(p.decidir("read_file", {"path": "x.pem"})[0], "denegar")

    def test_rutas_normalizadas(self):
        p = Politica.cargar(EJEMPLO)
        for ruta in ("/tmp/../etc/x", "//etc/x", "/etc/./x", "/tmp/a/../../etc/x"):
            self.assertIn("no se escribe en /etc", p.decidir("write_file", {"path": ruta})[1], ruta)
        self.assertEqual(p.decidir("read_file", {"path": "/h/.ssh/../.ssh/id"})[0], "denegar")
        self.assertEqual(p.decidir("read_multiple_files", {"paths": ["/h/a/../.ssh/id"]})[0], "denegar")
        permite = Politica.desde_texto("permitir read_file path=/srv/*\n")
        self.assertEqual(permite.decidir("read_file", {"path": "/srv/../etc/passwd"})[0], "denegar")
        self.assertEqual(permite.decidir("read_file", {"path": "/srv/a/../b"})[0], "permitir")

    def test_sin_por_defecto_deniega(self):
        self.assertEqual(Politica.desde_texto("permitir a\n").decidir("b", {})[0], "denegar")

    def test_errores_citan_linea(self):
        for malo in ("bloquear x\n", "permitir\n", "permitir x path\n", "por_defecto quizá\n"):
            with self.assertRaisesRegex(ErrorPolitica, "línea 1"):
                Politica.desde_texto(malo)


class PruebaProxy(unittest.TestCase):
    def test_reenvio_intacto(self):
        lineas = [INIT, INICIADO, llamada(2, "read_text_file", path="/tmp/a ñ.txt")]
        crudo, por_id, _ = ejecutar(lineas)
        self.assertTrue(crudo.startswith(ARRANQUE.encode("utf-8")))  # servidor -> cliente
        self.assertEqual(por_id[1]["result"]["crudo"] + "\n", INIT)  # cliente -> servidor
        self.assertEqual(por_id[2]["result"]["crudo"] + "\n", lineas[2])
        self.assertIn(json.dumps({"crudo": INICIADO.rstrip("\n")}), crudo.decode("utf-8"))

    def test_permitir(self):
        _, por_id, eventos = ejecutar([llamada(7, "list_directory", path="/tmp")])
        self.assertEqual(por_id[7]["result"]["content"][0]["text"], "ejecutada")
        self.assertEqual(len(eventos), 1)
        ev = eventos[0]
        self.assertEqual(set(ev), {"ts", "herramienta", "argumentos", "decision", "motivo"})
        self.assertEqual((ev["herramienta"], ev["argumentos"], ev["decision"]),
                         ("list_directory", {"path": "/tmp"}, "permitir"))

    def test_denegar(self):
        _, por_id, eventos = ejecutar([llamada(3, "write_file", path="/etc/passwd", content="x"),
                                       llamada(4, "read_file", path="/home/u/.ssh/id_ed25519")])
        for id_ in (3, 4):
            err = por_id[id_]["error"]
            self.assertNotIn("result", por_id[id_])  # el servidor no la vio
            self.assertEqual(err["code"], CODIGO_BLOQUEO)
            self.assertIn("bloqueada", err["message"])
            self.assertEqual(err["data"]["decision"], "denegar")
        self.assertIn("no se escribe en /etc", por_id[3]["error"]["message"])
        self.assertEqual([e["decision"] for e in eventos], ["denegar", "denegar"])

    def test_confirmacion(self):
        linea = llamada(5, "write_file", path="/home/u/notas.txt", content="hola")
        _, por_id, eventos = ejecutar([linea])
        self.assertIn("requiere confirmación", por_id[5]["error"]["message"])
        self.assertIn(VAR_CONFIRMAR, por_id[5]["error"]["message"])
        _, por_id, eventos = ejecutar([linea], entorno={VAR_CONFIRMAR: "edit_file, write_file"})
        self.assertEqual(por_id[5]["result"]["crudo"] + "\n", linea)
        self.assertIn("confirmada", eventos[0]["motivo"])

    def test_trampas_se_rechazan(self):
        dup = ('{"jsonrpc":"2.0","id":8,"method":"tools/call","params":{"name":"read_file",'
               '"arguments":{"path":"/tmp/x"},"name":"move_file"}}\n')
        lote = "[" + llamada(9, "read_file", path="/tmp/x").strip() + "]\n"
        crudo, por_id, _ = ejecutar([dup, "{no es json\n", lote, llamada(10, "read_file", path=3)])
        codigos = [json.loads(l)["error"]["code"] for l in crudo.decode("utf-8").splitlines()
                   if '"id":null' in l]
        self.assertEqual(codigos, [-32600, -32700, -32600])  # dup, JSON roto, lote
        self.assertNotIn(8, por_id)
        self.assertNotIn(9, por_id)
        self.assertIn("result", por_id[10])  # argumento no texto: se compara su JSON

    def test_anotar_que_falla_deniega(self):
        def roto(evento):
            raise RuntimeError("disco lleno")
        _, por_id, _ = ejecutar([llamada(11, "list_directory", path="/tmp")], anotar=roto)
        self.assertIn("anotar", por_id[11]["error"]["message"])


class PruebaOrden(unittest.TestCase):
    def test_extremo_a_extremo(self):
        orden = [sys.executable, os.path.join(AQUI, "proxy.py"), "--politica", EJEMPLO, "--"] + SERVIDOR
        entorno = dict(os.environ, **{VAR_CONFIRMAR: "create_directory"})
        entrada = INIT + llamada(2, "create_directory", path="/tmp/d") + llamada(3, "move_file")
        r = subprocess.run(orden, input=entrada.encode("utf-8"), capture_output=True,
                           env=entorno, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        por_id = {m["id"]: m for m in map(json.loads, r.stdout.decode("utf-8").splitlines()) if "id" in m}
        self.assertEqual(por_id[1]["result"]["serverInfo"]["name"], "falso")
        self.assertIn("result", por_id[2])
        self.assertEqual(por_id[3]["error"]["code"], CODIGO_BLOQUEO)

    def test_registro_firmado_extremo_a_extremo(self):
        sys.path.insert(0, os.path.dirname(AQUI))
        from auditoria import generar_clave, verificar
        with tempfile.TemporaryDirectory() as tmp:
            clave = os.path.join(tmp, "clave")
            generar_clave(clave, "hmac-sha256")  # clave temporal, nunca la de ~/.config
            registro = os.path.join(tmp, "registro.jsonl")
            orden = [sys.executable, os.path.join(AQUI, "proxy.py"), "--politica", EJEMPLO,
                     "--registro", registro, "--clave", clave, "--"] + SERVIDOR
            entrada = (INIT + llamada(2, "list_directory", path="/tmp")
                       + llamada(3, "write_file", path="/tmp/../etc/x", content="x")
                       + llamada(4, "write_file", path="/home/u/n.txt", content="x"))
            r = subprocess.run(orden, input=entrada.encode("utf-8"), capture_output=True,
                               env={k: v for k, v in os.environ.items() if k != VAR_CONFIRMAR},
                               timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(registro, encoding="utf-8") as f:
                lineas = f.readlines()
            eventos = [json.loads(l)["evento"] for l in lineas]
            self.assertEqual([(e["herramienta"], e["decision"]) for e in eventos],
                             [("list_directory", "permitir"), ("write_file", "denegar"),
                              ("write_file", "denegar")])
            self.assertIn("no se escribe en /etc", eventos[1]["motivo"])  # normalizada
            self.assertEqual(eventos[1]["argumentos"]["path"], "/tmp/../etc/x")  # se anota tal cual
            self.assertIn("requiere confirmación", eventos[2]["motivo"])
            self.assertEqual(verificar(registro, clave), (True, None))
            lineas[1] = lineas[1].replace('"denegar"', '"permitir"')
            with open(registro, "w", encoding="utf-8") as f:
                f.writelines(lineas)
            self.assertEqual(verificar(registro, clave), (False, 2))

    def test_clave_sin_registro_es_error(self):
        r = subprocess.run([sys.executable, os.path.join(AQUI, "proxy.py"), "--politica", EJEMPLO,
                            "--clave", "/no/existe", "--"] + SERVIDOR,
                           input=b"", capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 2)

    def test_politica_mala_sale_con_2(self):
        r = subprocess.run([sys.executable, os.path.join(AQUI, "proxy.py"), "--politica",
                            os.path.join(AQUI, "no-existe.pol"), "--"] + SERVIDOR,
                           input=b"", capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 2)
        self.assertIn(b"no v", r.stderr)


if __name__ == "__main__":
    unittest.main()
