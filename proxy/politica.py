"""Cargador y evaluador de la política del proxy MCP.

Formato (una regla por línea, gana la primera que case; ver README.md):

    por_defecto <acción>
    <acción> <herramienta> [argumento=patrón ...] [-- motivo]

Acciones: permitir, denegar, confirmar. Herramienta y patrones son globs de
fnmatch (distinguen mayúsculas). `*=patrón` casa con cualquier argumento.
Solo librería estándar.
"""
import fnmatch
import json
import posixpath
import shlex
from dataclasses import dataclass

ACCIONES = ("permitir", "denegar", "confirmar")
VAR_CONFIRMAR = "MCP_PROXY_CONFIRMAR"


class ErrorPolitica(ValueError):
    """La política no se puede leer; el mensaje cita la línea."""


def normalizar(valor):
    """Normaliza las rutas (cadenas con «/») con posixpath.normpath, también
    dentro de listas y objetos: «/tmp/../etc/x» pasa a «/etc/x» y «//etc» a «/etc».
    El resto de valores no cambia."""
    if isinstance(valor, str):
        if "/" not in valor:
            return valor
        ruta = posixpath.normpath(valor)
        if ruta.startswith("//"):  # normpath respeta «//» inicial (POSIX); aquí no
            ruta = "/" + ruta.lstrip("/")
        return ruta
    if isinstance(valor, list):
        return [normalizar(v) for v in valor]
    if isinstance(valor, dict):
        return {k: normalizar(v) for k, v in valor.items()}
    return valor


def _texto(valor):
    """Los patrones se comparan con el texto ya normalizado: tal cual si es cadena,
    JSON si no."""
    valor = normalizar(valor)
    if isinstance(valor, str):
        return valor
    return json.dumps(valor, ensure_ascii=False, sort_keys=True)


@dataclass
class Regla:
    accion: str
    herramienta: str
    argumentos: list  # [(clave, patrón)]
    motivo: str
    linea: int

    def casa(self, herramienta, argumentos):
        if not fnmatch.fnmatchcase(herramienta, self.herramienta):
            return False
        for clave, patron in self.argumentos:
            if clave == "*":
                valores = list(argumentos.values())
            elif clave in argumentos:
                valores = [argumentos[clave]]
            else:
                return False
            if not any(fnmatch.fnmatchcase(_texto(v), patron) for v in valores):
                return False
        return True


class Politica:
    def __init__(self, reglas, por_defecto="denegar"):
        self.reglas = list(reglas)
        self.por_defecto = por_defecto

    @classmethod
    def cargar(cls, ruta):
        with open(ruta, encoding="utf-8") as f:
            return cls.desde_texto(f.read())

    @classmethod
    def desde_texto(cls, texto):
        reglas, por_defecto = [], "denegar"
        for n, bruta in enumerate(texto.splitlines(), 1):
            linea = bruta.strip()
            if not linea or linea.startswith("#"):
                continue
            izq, sep, motivo = linea.partition(" -- ")
            try:
                partes = shlex.split(izq)
            except ValueError as e:
                raise ErrorPolitica(f"línea {n}: {e}") from None
            if partes[0] == "por_defecto":
                if len(partes) != 2 or partes[1] not in ACCIONES:
                    raise ErrorPolitica(f"línea {n}: usa «por_defecto permitir|denegar|confirmar»")
                por_defecto = partes[1]
                continue
            if partes[0] not in ACCIONES or len(partes) < 2:
                raise ErrorPolitica(
                    f"línea {n}: se esperaba «<permitir|denegar|confirmar> <herramienta> [arg=patrón ...]»")
            argumentos = []
            for p in partes[2:]:
                clave, igual, patron = p.partition("=")
                if not igual or not clave:
                    raise ErrorPolitica(f"línea {n}: «{p}» no es argumento=patrón")
                argumentos.append((clave, patron))
            reglas.append(Regla(partes[0], partes[1], argumentos, motivo.strip(), n))
        return cls(reglas, por_defecto)

    def decidir(self, herramienta, argumentos, entorno=None):
        """Devuelve (decision, motivo) con decision 'permitir' o 'denegar'."""
        entorno = {} if entorno is None else entorno
        for r in self.reglas:
            if r.casa(herramienta, argumentos):
                accion = r.accion
                motivo = f"regla de la línea {r.linea}" + (f": {r.motivo}" if r.motivo else "")
                break
        else:
            accion, motivo = self.por_defecto, "regla por_defecto"
        if accion == "confirmar":
            concedidas = [t.strip() for t in entorno.get(VAR_CONFIRMAR, "").split(",") if t.strip()]
            if any(fnmatch.fnmatchcase(herramienta, c) for c in concedidas):
                return "permitir", f"confirmada por {VAR_CONFIRMAR} ({motivo})"
            return "denegar", (f"requiere confirmación ({motivo}); para concederla arranca el proxy "
                               f"con {VAR_CONFIRMAR}={herramienta}")
        if accion == "denegar":
            return "denegar", f"denegada por la {motivo}"
        return "permitir", motivo
