"""Pruebas del registro: cadena válida, línea editada, borrada, reordenada y
firma de otra clave, con Ed25519 (si hay cryptography) y con HMAC.
Usan claves temporales; nunca la de ~/.config."""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import auditoria  # noqa: E402
from auditoria import Registro, generar_clave, verificar  # noqa: E402
from auditoria.__main__ import main  # noqa: E402
from auditoria import panel  # noqa: E402

ALGS = ["hmac-sha256"] + (["ed25519"] if auditoria.HAY_ED25519 else [])


class TestRegistro(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _registro(self, alg, nombre="clave", n=5):
        priv = self.dir / nombre
        pub = generar_clave(priv, alg)
        log = self.dir / ("log_%s.jsonl" % nombre)
        reg = Registro(log, priv)
        for i in range(n):
            reg.anotar({"herramienta": "leer", "i": i})
        return log, priv, pub

    def _lineas(self, log):
        return log.read_text(encoding="utf-8").splitlines(keepends=True)

    def test_cadena_valida_y_reapertura(self):
        for alg in ALGS:
            with self.subTest(alg=alg):
                log, priv, pub = self._registro(alg, alg)
                self.assertEqual(verificar(log, pub), (True, None))
                linea = Registro(log, priv).anotar({"herramienta": "escribir"})
                self.assertEqual(linea["n"], 6)
                self.assertEqual(verificar(log, pub), (True, None))

    def test_linea_editada(self):
        for alg in ALGS:
            with self.subTest(alg=alg):
                log, _, pub = self._registro(alg, alg)
                lineas = self._lineas(log)
                d = json.loads(lineas[2])
                d["evento"]["herramienta"] = "borrar_todo"
                lineas[2] = json.dumps(d, sort_keys=True, separators=(",", ":")) + "\n"
                log.write_text("".join(lineas), encoding="utf-8")
                self.assertEqual(verificar(log, pub), (False, 3))

    def test_linea_borrada(self):
        for alg in ALGS:
            with self.subTest(alg=alg):
                log, _, pub = self._registro(alg, alg)
                lineas = self._lineas(log)
                del lineas[1]
                log.write_text("".join(lineas), encoding="utf-8")
                self.assertEqual(verificar(log, pub), (False, 2))
                del lineas[0]  # sin la primera también falla en la 1
                log.write_text("".join(lineas), encoding="utf-8")
                self.assertEqual(verificar(log, pub), (False, 1))

    def test_truncado_final_con_testigo(self):
        for alg in ALGS:
            with self.subTest(alg=alg):
                log, priv, pub = self._registro(alg, alg)
                testigo = auditoria.ruta_testigo(log)
                self.assertEqual(json.loads(testigo.read_text())["n"], 5)
                lineas = self._lineas(log)
                log.write_text("".join(lineas[:3]), encoding="utf-8")  # borra las 2 últimas
                self.assertEqual(verificar(log, pub), (False, 4))
                self.assertEqual(main(["verificar", str(log), "--clave", str(pub)]), 1)
                log.write_text("".join(lineas), encoding="utf-8")
                self.assertEqual(verificar(log, pub), (True, None))
                viejo = testigo.read_text()
                Registro(log, priv).anotar({"herramienta": "otra"})
                testigo.write_text(viejo)  # testigo antiguo (firmado): sobra la línea 6
                self.assertEqual(verificar(log, pub), (False, 6))
                d = json.loads(viejo)
                d["n"] = 6  # testigo editado sin la clave
                testigo.write_text(json.dumps(d))
                self.assertEqual(verificar(log, pub), (False, 0))
                testigo.unlink()  # sin testigo se vuelve a la cadena sola
                self.assertEqual(verificar(log, pub), (True, None))
                # testigo pedido que no existe (ruta de prueba, no existe): falla cerrado
                self.assertEqual(verificar(log, pub, self.dir / "no-existe.ultimo"), (False, 0))

    def test_reordenada(self):
        for alg in ALGS:
            with self.subTest(alg=alg):
                log, _, pub = self._registro(alg, alg)
                lineas = self._lineas(log)
                lineas[1], lineas[3] = lineas[3], lineas[1]
                log.write_text("".join(lineas), encoding="utf-8")
                self.assertEqual(verificar(log, pub), (False, 2))

    def test_firma_de_otra_clave(self):
        for alg in ALGS:
            with self.subTest(alg=alg):
                log, _, _ = self._registro(alg, alg)
                otra = generar_clave(self.dir / ("otra_" + alg), alg)
                self.assertEqual(verificar(log, otra), (False, 1))

    def test_permisos_y_no_sobrescribe(self):
        priv = self.dir / "sub" / "k"
        generar_clave(priv, ALGS[-1])
        self.assertEqual(stat.S_IMODE(os.stat(priv).st_mode), 0o600)
        with self.assertRaises(FileExistsError):
            generar_clave(priv, ALGS[-1])

    def test_ruta_por_variable_de_entorno(self):
        priv = self.dir / "env" / "k"
        viejo = os.environ.get(auditoria.VAR_ENTORNO)
        os.environ[auditoria.VAR_ENTORNO] = str(priv)
        try:
            Registro(self.dir / "l.jsonl").anotar({"a": 1})  # genera la clave sola
            self.assertTrue(priv.exists())
            self.assertEqual(main(["verificar", str(self.dir / "l.jsonl")]), 0)
        finally:
            if viejo is None:
                del os.environ[auditoria.VAR_ENTORNO]
            else:
                os.environ[auditoria.VAR_ENTORNO] = viejo

    def test_orden_verificar_fallo(self):
        log, _, pub = self._registro(ALGS[-1], "cli")
        lineas = self._lineas(log)
        del lineas[2]
        log.write_text("".join(lineas), encoding="utf-8")
        self.assertEqual(main(["verificar", str(log), "--clave", str(pub)]), 1)


class TestPanel(unittest.TestCase):
    """Panel HTML:escapado, cadena rota marcada, recuento y autonomía."""

    EVENTOS = [
        {"herramienta": "read_text_file", "argumentos": {"path": "/tmp/a"},
         "decision": "permitir", "motivo": "regla de la línea 4"},
        {"herramienta": "write_file", "argumentos": {"path": "/etc/x"},
         "decision": "denegar", "motivo": "denegada por la regla de la línea 32: no se escribe en /etc"},
        {"herramienta": "write_file", "argumentos": {"path": "/tmp/b"},
         "decision": "denegar", "motivo": "requiere confirmación (regla de la línea 40); para concederla…"},
        {"herramienta": "edit_file", "argumentos": {"path": "/tmp/c"},
         "decision": "permitir", "motivo": "confirmada por MCP_PROXY_CONFIRMAR (regla por_defecto)"},
        {"herramienta": "<script>alert(1)</script>",
         "argumentos": {"p": "\"><img src=x onerror=alert(1)>"},
         "decision": "denegar", "motivo": "denegada por la regla por_defecto <b>"},
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        priv = self.dir / "k"
        self.pub = generar_clave(priv, ALGS[-1])
        self.log = self.dir / "r.jsonl"
        reg = Registro(self.log, priv)
        for ev in self.EVENTOS:
            reg.anotar(ev)

    def tearDown(self):
        self.tmp.cleanup()

    def test_escapado_html(self):
        doc, ok, _ = panel.generar(self.log, self.pub)
        self.assertTrue(ok)
        self.assertNotIn("<script", doc)
        self.assertNotIn("<img", doc)
        self.assertNotIn("<b>", doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", doc)
        self.assertIn("&quot;&gt;&lt;img src=x", doc)

    def test_registro_manipulado_marcado_roto(self):
        lineas = self.log.read_text(encoding="utf-8").splitlines(keepends=True)
        d = json.loads(lineas[1])
        d["evento"]["decision"] = "permitir"
        lineas[1] = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
        self.log.write_text("".join(lineas), encoding="utf-8")
        doc, ok, n = panel.generar(self.log, self.pub)
        self.assertEqual((ok, n), (False, 2))
        self.assertIn('class="estado roto"', doc)
        self.assertIn("se rompe en la línea 2", doc)
        self.assertEqual(doc.count('class="nofiable"'), 4)  # líneas 2 a 5
        self.assertNotIn("Cadena verificada", doc)
        self.assertIn('<body class="cad-rota">', doc)  # ojo LED encendido
        # la insignia va en la primera celda (visible a 390 sin scroll)
        self.assertEqual(doc.count('<td class="n">2<br><span class="d d-nf">no fiable</span></td>'), 1)
        self.assertNotIn('<td class="n">1<br>', doc)

    def test_recuento_con_cadena_rota(self):
        """Desde la línea rota nada cuenta como válido: va a «No fiables»."""
        filas = panel.leer_filas(self.log)
        r = panel.resumir(filas, 2)
        self.assertEqual((r["permitida"], r["denegada"], r["pide"], r["confirmada"], r["nofiable"]),
                         (1, 0, 0, 0, 4))
        lineas = self.log.read_text(encoding="utf-8").splitlines(keepends=True)
        lineas[1] = lineas[1].replace("/etc/x", "/etc/y")
        self.log.write_text("".join(lineas), encoding="utf-8")
        doc, ok, _ = panel.generar(self.log, self.pub)
        self.assertFalse(ok)
        self.assertIn("No fiables · 4", doc)
        self.assertIn("Denegadas · 0", doc)
        self.assertIn('class="sinres" data-d="denegada"', doc)

    def test_filtros_particion_suman_total(self):
        import re
        for corte in (None, 1, 3):
            with self.subTest(corte=corte):
                r = panel.resumir(panel.leer_filas(self.log), corte)
                self.assertEqual(sum(r[c] for c, _, _ in panel.CLASES), r["total"])
        doc, _, _ = panel.generar(self.log, self.pub)
        cifras = [int(x) for x in re.findall(r'<label class="l-\w+" for="f-\w+">[^<]* · (\d+)</label>', doc)]
        self.assertEqual(sum(cifras), 5)
        self.assertIn("Todas · 5", doc)
        self.assertNotIn("No fiables", doc)  # sana: sin filtro de no fiables
        self.assertNotIn("Con confirmación", doc)

    def test_recuento_y_linea_de_politica(self):
        filas = panel.leer_filas(self.log)
        self.assertEqual(panel.resumir(filas),
                         {"total": 5, "permitida": 1, "confirmada": 1, "pide": 1, "denegada": 2,
                          "otra": 0, "nofiable": 0})
        self.assertEqual([f["politica"] for f in filas],
                         ["L4", "L32", "L40", "por defecto", "por defecto"])
        self.assertEqual([f["etiqueta"] for f in filas],
                         ["permitida", "denegada", "pide confirmación", "confirmada", "denegada"])

    def test_segundo_juicio_css_y_pie(self):
        """Cambios del segundo juicio de diseño."""
        doc, _, _ = panel.generar(self.log, self.pub)
        self.assertIn("verificado con clave %s" % self.pub.name, doc)
        # la decisión no fiable deja de ser verde (gris tenue) en vez de solo atenuarse
        self.assertIn("tr.nofiable .d:not(.d-nf){color:var(--tenue);border-color:var(--tenue)}", doc)
        self.assertNotIn("td.dec>*{opacity", doc)
        self.assertIn("td.herr{font:600 14px/1.5 var(--mono);white-space:nowrap}", doc)
        self.assertNotIn("overflow-wrap:anywhere", doc)
        # (a 390 px, tarjetas en 3 columnas desde el cuarto juicio: ver test_cuarto_juicio_a)
        self.assertIn(".contadores>:last-child:nth-child(3n+2){grid-column:span 2}", doc)
        self.assertIn(".filtros{display:grid;grid-template-columns:1fr 1fr}", doc)
        self.assertIn(".ojo{flex:none;width:28px;height:28px", doc)
        self.assertIn("animation:encender .2s ease-out", doc)
        self.assertIn("prefers-reduced-motion:reduce){*{animation:none!important", doc)

    def _altera_decision(self, indice):
        lineas = self.log.read_text(encoding="utf-8").splitlines(keepends=True)
        d = json.loads(lineas[indice])
        d["evento"]["decision"] = "permitir"
        lineas[indice] = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
        self.log.write_text("".join(lineas), encoding="utf-8")

    def test_tercer_juicio_linea_de_contradiccion(self):
        """Tercer juicio de diseño: la fila alterada se explica; N sale del motivo."""
        for indice, n in ((1, 32), (2, 40)):
            with self.subTest(linea=indice + 1):
                self.setUp()
                self._altera_decision(indice)
                doc, ok, fallo = panel.generar(self.log, self.pub)
                self.assertEqual((ok, fallo), (False, indice + 1))
                self.assertEqual(doc.count('<small class="contra">'), 1)
                self.assertIn('<small class="contra">Contradice la regla de la línea %d: '
                              'línea alterada</small>' % n, doc)
                self.assertIn('<span class="d d-permitida">registrada: permitida</span>', doc)
                self.assertEqual(doc.count('id="fallo"'), 1)
                self.assertIn('<tr data-d="nofiable" class="nofiable" id="fallo"><td class="n">%d<'
                              % (indice + 1), doc)
                self.tearDown()
        self.setUp()
        doc, ok, _ = panel.generar(self.log, self.pub)
        self.assertTrue(ok)
        self.assertNotIn('<small class="contra">', doc)  # sana: sin aviso ni «registrada»
        self.assertNotIn("registrada:", doc)
        self.assertNotIn('id="fallo"', doc)
        self.assertIn("td small.contra{color:var(--rojo);font-size:12px}", doc)
        self.assertIn("tr#fallo{outline:1px solid rgba(255,77,77,.4)", doc)
        self.assertIn("font-size:12px;letter-spacing:.04em}", doc)
        self.assertNotIn("font-size:11px;letter-spacing", doc)
        self.assertIn("tr.nofiable .dec .d{grid-area:auto;grid-column:1/-1", doc)  # cabe a 390
        # cifras 0 en tono tenue (filtro y tarjeta); las de cifra > 0 no
        self._altera_decision(1)
        doc, _, _ = panel.generar(self.log, self.pub)
        self.assertIn('<label class="l-denegada cero" for="f-denegada">Denegadas · 0</label>', doc)
        self.assertIn('<div class="contador c-den cero"><span>Denegadas</span>', doc)
        self.assertIn('<label class="l-nofiable" for="f-nofiable">', doc)
        self.assertIn(".contador.cero .led .on{opacity:.35}", doc)

    def test_cuarto_juicio_a_tarjetas_compactas_y_no_fiables_primero(self):
        """Crítica del cuarto juicio (a): a 390 px las tarjetas caben en 2 filas."""
        import re
        doc, _, _ = panel.generar(self.log, self.pub)
        movil = doc[doc.index("@media (max-width:600px)"):]
        self.assertIn(".contadores{grid-template-columns:repeat(3,1fr)", movil)
        self.assertIn(".led{height:24px}", movil)
        self.assertNotIn(".contadores>:last-child:nth-child(odd)", doc)
        tarjetas = re.findall(r'<div class="contador [^"]*"><span>([^<]+)</span>', doc)
        self.assertEqual(tarjetas[0], "Total")  # sana: sin tarjeta «No fiables»
        self._altera_decision(1)
        doc, ok, _ = panel.generar(self.log, self.pub)
        self.assertFalse(ok)
        tarjetas = re.findall(r'<div class="contador [^"]*"><span>([^<]+)</span>', doc)
        self.assertEqual(tarjetas[:2], ["No fiables", "Total"])
        self.assertEqual(len(tarjetas), 6)  # 6 tarjetas = 2 filas de 3

    def test_cuarto_juicio_b_insignia_solo_en_la_primera_alterada(self):
        """Cuarto juicio (b): una sola insignia roja maciza; el resto, franja y texto oculto."""
        self._altera_decision(1)
        doc, ok, n = panel.generar(self.log, self.pub)
        self.assertEqual((ok, n), (False, 2))
        self.assertEqual(doc.count('<span class="d d-nf">no fiable</span>'), 1)
        self.assertIn('id="fallo"><td class="n">2<br><span class="d d-nf">no fiable</span></td>', doc)
        for num in (3, 4, 5):
            self.assertIn('<tr data-d="nofiable" class="nofiable"><td class="n">%d'
                          '<span class="sr"> no fiable</span></td>' % num, doc)
        self.assertIn("tr.nofiable td.n{box-shadow:inset 4px 0 0 var(--rojo)}", doc)  # franja

    def test_cuarto_juicio_c_vacio_con_ver_todas(self):
        """Cuarto juicio (c): el filtro vacío ofrece «Ver todas» sin JavaScript (label del radio)."""
        self._altera_decision(1)
        doc, _, _ = panel.generar(self.log, self.pub)
        vacias = doc.count('<tr class="sinres"')
        self.assertGreater(vacias, 0)
        self.assertEqual(doc.count('<label class="vertodas" for="f-todas">Ver todas</label>'), vacias)
        self.assertIn('<input class="radio" type="radio" name="f" id="f-todas" checked>', doc)
        self.assertIn(".vertodas{display:inline-flex;align-items:center;min-height:44px", doc)
        self.assertNotIn("<script", doc)

    def test_orden_panel_autonomo(self):
        salida = self.dir / "panel.html"
        self.assertEqual(main(["panel", str(self.log), "--clave", str(self.pub),
                               "-o", str(salida)]), 0)
        doc = salida.read_text(encoding="utf-8")
        self.assertIn("default-src 'none'", doc)
        for externo in ("http://", "https://", "src=\"", "<link", "<script"):
            self.assertNotIn(externo, doc)
        self.assertEqual(doc.count("<tr data-d="), 5)
        self.assertIn("Cadena verificada", doc)


if __name__ == "__main__":
    unittest.main()
