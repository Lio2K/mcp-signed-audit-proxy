"""Registro de auditoría encadenado y firmado.

Cada evento es una línea JSON con el SHA-256 de la línea anterior y una firma.
Interfaz fija (la usa el proxy):
    Registro(ruta, clave).anotar(evento) -> dict con la línea escrita
    verificar(ruta, clave_publica[, testigo]) -> (ok, n_linea_fallo o None)
Tras cada anotar se guarda aparte el testigo <ruta>.ultimo (último n y hash, firmados).
Formato y modelo de amenazas: AUDITORIA.md de esta carpeta.
"""

import base64
import datetime
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

try:  # Ed25519 si está la librería; si no, HMAC-SHA256 (ver README.md)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey, Ed25519PublicKey)
    from cryptography.exceptions import InvalidSignature
    HAY_ED25519 = True
except ImportError:  # pragma: no cover
    HAY_ED25519 = False

__all__ = ["Registro", "verificar", "generar_clave", "ruta_clave_por_defecto", "ruta_testigo"]

VAR_ENTORNO = "LIO2K_MCP_CLAVE"
GENESIS = "0" * 64
PREFIJO_HMAC = b"hmac-sha256:"


def ruta_clave_por_defecto():
    """Ruta de la clave privada: $LIO2K_MCP_CLAVE o ~/.config/lio2k-mcp/auditoria.key."""
    otra = os.environ.get(VAR_ENTORNO)
    if otra:
        return Path(otra).expanduser()
    return Path.home() / ".config" / "lio2k-mcp" / "auditoria.key"


def _escribir_privado(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(datos)
    os.chmod(ruta, 0o600)


def generar_clave(ruta=None, alg=None):
    """Crea la clave privada (permisos 600) y, con Ed25519, su pública en <ruta>.pub.

    Devuelve la ruta de la clave que se pasa a verificar (la .pub con Ed25519;
    con HMAC es la misma clave secreta). No sobrescribe una clave existente.
    """
    ruta = Path(ruta).expanduser() if ruta else ruta_clave_por_defecto()
    alg = alg or ("ed25519" if HAY_ED25519 else "hmac-sha256")
    if alg == "ed25519":
        priv = Ed25519PrivateKey.generate()
        _escribir_privado(ruta, priv.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        pub = ruta.with_name(ruta.name + ".pub")
        pub.write_bytes(priv.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo))
        return pub
    if alg == "hmac-sha256":
        _escribir_privado(ruta, PREFIJO_HMAC + secrets.token_hex(32).encode())
        return ruta
    raise ValueError("alg desconocido: %s" % alg)


class _Firmante:
    """Carga una clave de fichero o bytes y firma o comprueba según su tipo."""

    def __init__(self, clave):
        datos = clave if isinstance(clave, bytes) else Path(clave).expanduser().read_bytes()
        datos = datos.strip()
        self.priv = self.pub = self.secreto = None
        if datos.startswith(PREFIJO_HMAC):
            self.alg = "hmac-sha256"
            self.secreto = bytes.fromhex(datos[len(PREFIJO_HMAC):].decode())
            return
        if not HAY_ED25519:
            raise RuntimeError("clave Ed25519 sin la librería cryptography")
        self.alg = "ed25519"
        if b"PRIVATE KEY" in datos:
            self.priv = serialization.load_pem_private_key(datos, password=None)
            self.pub = self.priv.public_key()
        else:
            self.pub = serialization.load_pem_public_key(datos)
        if not isinstance(self.pub, Ed25519PublicKey):
            raise ValueError("la clave no es Ed25519")

    def firmar(self, mensaje):
        if self.secreto is not None:
            return hmac.new(self.secreto, mensaje, hashlib.sha256).hexdigest()
        if self.priv is None:
            raise ValueError("hace falta la clave privada para firmar")
        return base64.b64encode(self.priv.sign(mensaje)).decode()

    def comprobar(self, mensaje, firma):
        if self.secreto is not None:
            return hmac.compare_digest(self.firmar(mensaje), firma)
        try:
            self.pub.verify(base64.b64decode(firma, validate=True), mensaje)
            return True
        except (InvalidSignature, ValueError):
            return False


def _canonico(linea):
    """Bytes firmados: la línea sin 'firma', claves ordenadas, sin espacios."""
    sin_firma = {k: v for k, v in linea.items() if k != "firma"}
    return json.dumps(sin_firma, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode()


def _hash(texto):
    return hashlib.sha256(texto.encode()).hexdigest()


class Registro:
    """Anota eventos en un JSONL encadenado. clave=None usa la ruta por defecto
    y genera la clave si no existe."""

    def __init__(self, ruta, clave=None):
        self.ruta = Path(ruta)
        if clave is None:
            clave = ruta_clave_por_defecto()
            if not clave.exists():
                generar_clave(clave)
        self.firmante = _Firmante(clave)
        self.n, self.prev = 0, GENESIS
        if self.ruta.exists():
            ultima = None
            with open(self.ruta, encoding="utf-8") as f:
                for texto in f:
                    if texto.strip():
                        ultima = texto.rstrip("\n")
            if ultima is not None:
                self.n = json.loads(ultima)["n"]
                self.prev = _hash(ultima)

    def anotar(self, evento):
        linea = {
            "n": self.n + 1,
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"),
            "prev": self.prev,
            "alg": self.firmante.alg,
            "evento": evento,
        }
        linea["firma"] = self.firmante.firmar(_canonico(linea))
        texto = json.dumps(linea, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with open(self.ruta, "a", encoding="utf-8") as f:
            f.write(texto + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.n, self.prev = linea["n"], _hash(texto)
        self._guardar_testigo()
        return linea

    def _guardar_testigo(self):
        """Guarda aparte (<ruta>.ultimo) el último número y hash, firmados, para
        que verificar detecte el borrado de las últimas líneas."""
        testigo = {"n": self.n, "hash": self.prev, "alg": self.firmante.alg}
        testigo["firma"] = self.firmante.firmar(_canonico(testigo))
        ruta = ruta_testigo(self.ruta)
        tmp = ruta.with_name(ruta.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(testigo, sort_keys=True, separators=(",", ":")) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ruta)


def ruta_testigo(ruta):
    """Fichero del testigo de un registro: <ruta>.ultimo."""
    ruta = Path(ruta)
    return ruta.with_name(ruta.name + ".ultimo")


def verificar(ruta, clave_publica, testigo=None):
    """(True, None) si la cadena está intacta; si no, (False, nº de línea 1-based)
    de la primera línea alterada, borrada (hueco), reordenada o, con testigo,
    de la primera que falta al final. (False, 0) = testigo alterado.

    testigo: ruta del fichero con el último número y hash; None usa
    <ruta>.ultimo si existe (sin él no se detecta el truncado final)."""
    firmante = _Firmante(clave_publica)
    ok, n, ultimo = _verificar_cadena(ruta, firmante)
    if not ok:
        return False, n
    if testigo is None:
        testigo = ruta_testigo(ruta)
        if not testigo.exists():
            return True, None
    try:
        t = json.loads(Path(testigo).read_text(encoding="utf-8"))
        bueno = (isinstance(t, dict) and isinstance(t.get("n"), int)
                 and t.get("alg") == firmante.alg
                 and firmante.comprobar(_canonico(t), t.get("firma", "")))
    except (OSError, ValueError, TypeError, AttributeError):
        bueno = False
    if not bueno:
        return False, 0
    if t["n"] > n:  # faltan líneas al final
        return False, n + 1
    if t["n"] < n:  # hay líneas que el testigo no conoce
        return False, t["n"] + 1
    if t["hash"] != ultimo:
        return False, n
    return True, None


def _verificar_cadena(ruta, firmante):
    """(ok, n, hash de la última línea) si va bien; (False, nº de línea, None) si no."""
    prev, n = GENESIS, 0
    with open(ruta, encoding="utf-8") as f:
        for num, texto in enumerate(f, 1):
            texto = texto.rstrip("\n")
            try:
                linea = json.loads(texto)
                ok = (isinstance(linea, dict)
                      and linea.get("n") == n + 1
                      and linea.get("prev") == prev
                      and linea.get("alg") == firmante.alg
                      and firmante.comprobar(_canonico(linea), linea.get("firma", "")))
            except (ValueError, TypeError, AttributeError):
                ok = False
            if not ok:
                return False, num, None
            prev, n = _hash(texto), n + 1
    return True, n, prev
