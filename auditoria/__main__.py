"""python3 -m auditoria verificar <fichero> [--clave RUTA] [--testigo RUTA]
python3 -m auditoria panel <fichero> [--clave RUTA] [--testigo RUTA] -o <salida.html>
python3 -m auditoria generar-clave [RUTA] [--hmac]"""

import argparse
import sys

from . import generar_clave, ruta_clave_por_defecto, verificar


def _clave_para_verificar():
    priv = ruta_clave_por_defecto()
    pub = priv.with_name(priv.name + ".pub")
    return pub if pub.exists() else priv


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m auditoria")
    sub = p.add_subparsers(dest="orden", required=True)
    v = sub.add_parser("verificar", help="comprueba la cadena y las firmas")
    v.add_argument("fichero")
    v.add_argument("--clave", help="clave pública (.pub) o, con HMAC, la secreta")
    v.add_argument("--testigo", help="último n y hash guardados aparte (por defecto <fichero>.ultimo)")
    pa = sub.add_parser("panel", help="HTML autónomo con verificación, resumen y tabla")
    pa.add_argument("fichero")
    pa.add_argument("--clave", help="clave pública (.pub) o, con HMAC, la secreta")
    pa.add_argument("--testigo", help="como en verificar")
    pa.add_argument("-o", "--salida", required=True, help="fichero .html que se escribe")
    g = sub.add_parser("generar-clave", help="crea la clave privada (600) y su .pub")
    g.add_argument("ruta", nargs="?")
    g.add_argument("--hmac", action="store_true", help="HMAC-SHA256 en vez de Ed25519")
    a = p.parse_args(argv)

    if a.orden == "verificar":
        ok, n = verificar(a.fichero, a.clave or _clave_para_verificar(), a.testigo)
        if ok:
            print("OK")
        elif n == 0:
            print("FALLO: testigo alterado o ilegible")
        else:
            print("FALLO en la línea %d (alterada, borrada o reordenada)" % n)
        return 0 if ok else 1
    if a.orden == "panel":
        from .panel import escribir
        ok, n = escribir(a.fichero, a.clave or _clave_para_verificar(), a.salida, a.testigo)
        estado = "OK" if ok else ("FALLO: testigo" if n == 0 else "FALLO en la línea %d" % n)
        print("panel: %s (%s)" % (a.salida, estado))
        return 0 if ok else 1
    try:
        ruta = generar_clave(a.ruta, "hmac-sha256" if a.hmac else None)
    except FileExistsError as e:
        print("ya existe: %s" % e.filename, file=sys.stderr)
        return 2
    print("clave para verificar: %s" % ruta)
    return 0


if __name__ == "__main__":
    sys.exit(main())
