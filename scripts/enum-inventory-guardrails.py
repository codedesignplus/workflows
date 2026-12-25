#!/usr/bin/env python3
"""Guardrail: un enum no entra sin justificarse (regla 27 de rules/, pendings/812).

Cada repositorio .NET lleva en su raiz enum-inventory.md, con una fila por cada `public enum` que declara:

    | ExpenseStatus | Kappali.Net.Microservice.Expenses | enum | transiciones en ExpenseAggregate.Submit/Approve/Pay |

El inventario vive en el repo que declara los enums, y no en este, porque este repositorio es publico y las
justificaciones explican reglas de repos privados. Ademas asi el enum y su justificacion entran en el mismo commit.

Falla si:

1. un `public enum` del codigo no tiene fila;
2. una fila no corresponde a ningun enum del codigo: si se deja, el nombre puede volver sin que nadie lo mire;
3. una fila clasificada como "enum" no trae justificacion, o la clasificacion no es "enum" ni "sin clasificar".

No comprueba que las filas "sin clasificar" esten bien: son las que ya existian al congelar el inventario y se revisan
al trabajar en su modulo.

La solucion de cada enum es la carpeta del .sln mas cercano hacia arriba: en los SDK cada paquete tiene la suya.

    python enum-inventory-guardrails.py [raiz]

La raiz es un repositorio, o la carpeta de trabajo que los contiene: en ese caso los revisa todos.
"""
import glob, io, os, re, subprocess, sys

RAIZ = sys.argv[1] if len(sys.argv) > 1 else "."
ROJO, VERDE, RESET = "\033[0;31m", "\033[0;32m", "\033[0m"

INVENTARIO = "enum-inventory.md"
CLASIFICACIONES = {"enum", "sin clasificar"}
SIN_JUSTIFICAR = {"", "-", "—"}

RE_ENUM = re.compile(r"^[ \t]*(?:\[[^\]\n]*\][ \t]*)*public[ \t]+enum[ \t]+(\w+)", re.M)
RE_NOMBRE = re.compile(r"^\w+$")

AYUDA = """
No basta con anadir la fila. Pase cada enum por las tres pruebas de la regla 27:
  1. Nada se bifurca sobre el                 -> es un catalogo, siembrelo
  2. La lista no es nuestra                   -> es un catalogo, aunque hoy nos bifurquemos
  3. Alguien de fuera podria anadir un valor  -> es un catalogo

Si sobrevive a las tres, justifiquelo en enum-inventory.md, en la raiz de este repositorio: nombre la bifurcacion
concreta que habria que escribir para anadir un valor. Si no puede escribir esa linea, no es un enum."""


def repositorios(raiz):
    if os.path.exists(os.path.join(raiz, ".git")):
        return [raiz]
    return sorted(os.path.dirname(g) for g in glob.glob(os.path.join(raiz, "*", ".git")))


def archivos_cs(repo):
    """Los .cs versionados y los nuevos sin versionar. Pasar por git deja fuera bin/, obj/ y los worktrees."""
    salida = subprocess.run(
        ["git", "-C", repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.cs"],
        capture_output=True, check=True).stdout.decode("utf-8")
    return [f for f in salida.split("\0") if f and os.path.isfile(os.path.join(repo, f))]


def solucion_de(repo, archivo, vistas):
    carpeta = os.path.dirname(archivo)
    if carpeta not in vistas:
        absoluta = os.path.join(repo, carpeta)
        soluciones = glob.glob(os.path.join(glob.escape(absoluta), "*.sln")) + \
            glob.glob(os.path.join(glob.escape(absoluta), "*.slnx"))
        if soluciones:
            vistas[carpeta] = os.path.basename(os.path.realpath(absoluta))
        elif carpeta:
            vistas[carpeta] = solucion_de(repo, carpeta, vistas)
        else:
            vistas[carpeta] = "sin-solucion"
    return vistas[carpeta]


def declarados(repo):
    enums, vistas = {}, {}
    for archivo in archivos_cs(repo):
        texto = io.open(os.path.join(repo, archivo), encoding="utf-8-sig", errors="replace").read()
        for nombre in RE_ENUM.findall(texto):
            enums.setdefault((nombre, solucion_de(repo, archivo, vistas)), archivo)
    return enums


def inventariados(repo):
    """(enum, solucion) -> (clasificacion, justificacion)."""
    ruta = os.path.join(repo, INVENTARIO)
    if not os.path.isfile(ruta):
        return {}
    filas = {}
    for linea in io.open(ruta, encoding="utf-8-sig"):
        celdas = [c.strip() for c in linea.strip().split("|", 4)]
        if len(celdas) == 5 and not celdas[0] and RE_NOMBRE.match(celdas[1]) and celdas[1] != "Enum":
            justificacion = celdas[4][:-1].strip() if celdas[4].endswith("|") else celdas[4]
            filas[(celdas[1], celdas[2])] = (celdas[3], justificacion)
    return filas


def fallos_de(repo):
    codigo, filas = declarados(repo), inventariados(repo)
    fallos = [f"{enum} ({solucion}) no tiene fila: {codigo[(enum, solucion)]}"
              for enum, solucion in sorted(codigo.keys() - filas.keys())]
    fallos += [f"{enum} ({solucion}) tiene fila y ya no existe en el codigo: borrela"
               for enum, solucion in sorted(filas.keys() - codigo.keys())]
    for (enum, solucion), (clasificacion, justificacion) in sorted(filas.items()):
        if clasificacion not in CLASIFICACIONES:
            fallos.append(f"{enum} ({solucion}): la clasificacion \"{clasificacion}\" no existe; use enum o sin clasificar")
        elif clasificacion == "enum" and justificacion in SIN_JUSTIFICAR:
            fallos.append(f"{enum} ({solucion}) dice enum y no nombra su bifurcacion")
    return len(codigo), fallos


def main():
    repos = repositorios(RAIZ)
    if not repos:
        print(f"{ROJO}FALLA{RESET}: {RAIZ} no es un repositorio git ni contiene ninguno.")
        return 2

    total, fallos = 0, []
    for repo in repos:
        cuantos, propios = fallos_de(repo)
        total += cuantos
        fallos += [f if len(repos) == 1 else f"{os.path.basename(repo)}: {f}" for f in propios]

    if fallos:
        print(f"{ROJO}FALLA{RESET}: el inventario de enums no corresponde al codigo (regla 27 de rules/).")
        for fallo in fallos:
            print(f"  - {fallo}")
        print(AYUDA)
        return 1

    print(f"{VERDE}OK{RESET}: {total} enum(s), todos inventariados.")
    return 0


sys.exit(main())
