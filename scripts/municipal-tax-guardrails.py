#!/usr/bin/env python3
"""Guardrail: lo que es de un municipio vive en el catalogo sembrado, no en el codigo.

El impuesto municipal (el ICA) cambia de un municipio a otro y de un año a otro: la tarifa de cada actividad, la cuantia
minima, cada cuanto se declara, a que multiplo se aproxima, a quien se le paga y a quien no se le retiene. Todo eso es
dato del catalogo (`Seeds/ica-<pais>.json`, administrable despues desde la pantalla). Un nombre de municipio o una tarifa
escritos en un .cs compilan, pasan las pruebas y funcionan en el primer municipio; el defecto aparece cuando entra el
segundo, o cuando el primero cambia su estatuto (pendings/807: «para todo Colombia y de forma internacional; todo
administrable y nada quemado en el codigo»).

Para cada repo con un `Seeds/ica-*.json` bajo `src/`, el script lee del propio seed lo que no puede estar escrito en el
codigo, y lo busca en los `.cs` de `src/` (sin comentarios) y en los `appsettings*.json`:

1. En cualquier archivo, el nombre de un municipio o de un departamento sembrado, el id de un municipio, o el nombre o
   el numero de identificacion de su autoridad tributaria: en una cadena o en un identificador.
2. En los archivos del tema (los que nombran un tipo `Ica...`), un numero igual a una cifra sembrada: una tarifa, una
   cuantia minima o un multiplo de aproximacion. Las cifras menores que 100 no se miran: chocan con cualquier contador.

Lo que el dominio si fija en codigo se declara en `municipal-tax-guardrails.exceptions`, junto a este script, una por
linea: `ruta relativa a la raiz del micro | contenido de la linea, sin espacios a los lados`.

Un repo sin ese seed no tiene nada que mirar y pasa.

    python municipal-tax-guardrails.py [raiz]
"""
import glob, json, os, re, sys, unicodedata

RAIZ = sys.argv[1] if len(sys.argv) > 1 else "."
ROJO, VERDE, AMARILLO, RESET = "\033[0;31m", "\033[0;32m", "\033[0;33m", "\033[0m"
EXCEPCIONES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "municipal-tax-guardrails.exceptions")

# Por debajo de esto una cifra sembrada (4 UVT, 27 UVT, 12 meses) es indistinguible de un contador cualquiera.
CIFRA_MINIMA = 100
# Un nombre mas corto que esto casaria con media base de codigo.
NOMBRE_MINIMO = 4

RE_TEMA = re.compile(r"\bIca[A-Z]\w*")
RE_NUMERO = re.compile(r"(?<![\w.])(\d[\d_]*)(?:[lLmMuUdDfF]{0,2})(?![\w.]*\w)")
CLAVES_DE_CIFRA = re.compile(r"(rate|amount|increment|uvt|minimum)", re.IGNORECASE)


def normalizar(texto):
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sin_tildes).strip().lower()


def es_generado(ruta):
    p = ruta.replace("\\", "/")
    return "/obj/" in p or "/bin/" in p or "/node_modules/" in p


def partir(codigo):
    """Separa un .cs en (codigo sin comentarios ni cadenas, codigo sin comentarios y con sus cadenas)."""
    limpio, entero = [], []
    i, n = 0, len(codigo)
    while i < n:
        c = codigo[i]
        dos = codigo[i:i + 2]
        if dos == "//":
            fin = codigo.find("\n", i)
            i = n if fin < 0 else fin
            continue
        if dos == "/*":
            fin = codigo.find("*/", i + 2)
            fin = n if fin < 0 else fin + 2
            limpio.append("\n" * codigo.count("\n", i, fin))
            entero.append("\n" * codigo.count("\n", i, fin))
            i = fin
            continue
        # Cadena cruda: tres o mas comillas, cierra con las mismas.
        if codigo.startswith('"""', i):
            comillas = len(codigo) - len(codigo[i:].lstrip('"')) - i
            cierre = codigo.find('"' * comillas, i + comillas)
            cierre = n if cierre < 0 else cierre
            texto = codigo[i + comillas:cierre]
            entero.append(texto)
            limpio.append('""' + "\n" * texto.count("\n"))
            i = min(n, cierre + comillas)
            continue
        if c == '"':
            literal = i > 0 and "@" in codigo[max(0, i - 2):i]
            j, texto = i + 1, []
            while j < n:
                if literal:
                    if codigo[j] == '"':
                        if codigo[j + 1:j + 2] == '"':
                            texto.append('"')
                            j += 2
                            continue
                        break
                else:
                    if codigo[j] == "\\":
                        texto.append(codigo[j:j + 2])
                        j += 2
                        continue
                    if codigo[j] == '"' or codigo[j] == "\n":
                        break
                texto.append(codigo[j])
                j += 1
            contenido = "".join(texto)
            entero.append('"' + contenido + '"')
            limpio.append('""' + "\n" * contenido.count("\n"))
            i = j + 1
            continue
        if c == "'":
            fin = i + 1
            while fin < n and codigo[fin] != "'" and codigo[fin] != "\n":
                fin += 2 if codigo[fin] == "\\" else 1
            limpio.append("''")
            entero.append("''")
            i = fin + 1
            continue
        limpio.append(c)
        entero.append(c)
        i += 1
    return "".join(limpio), "".join(entero)


def cifras_de(nodo, clave, salida):
    if isinstance(nodo, dict):
        for k, v in nodo.items():
            cifras_de(v, k, salida)
    elif isinstance(nodo, list):
        for v in nodo:
            cifras_de(v, clave, salida)
    elif isinstance(nodo, (int, float)) and not isinstance(nodo, bool):
        if clave and CLAVES_DE_CIFRA.search(clave) and nodo == int(nodo) and int(nodo) >= CIFRA_MINIMA:
            salida.add(int(nodo))


def leer_excepciones():
    if not os.path.exists(EXCEPCIONES):
        return set()
    salida = set()
    for renglon in open(EXCEPCIONES, encoding="utf-8-sig"):
        renglon = renglon.strip()
        if not renglon or renglon.startswith("#") or "|" not in renglon:
            continue
        ruta, contenido = renglon.split("|", 1)
        salida.add((ruta.strip().replace("\\", "/"), contenido.strip()))
    return salida


seeds = [s for s in glob.glob(f"{RAIZ}/**/src/**/Seeds/ica-*.json", recursive=True) + glob.glob(f"{RAIZ}/src/**/Seeds/ica-*.json", recursive=True) if not es_generado(s)]
seeds = sorted(set(os.path.normpath(s) for s in seeds))

if not seeds:
    print(f"{VERDE}  OK  Sin catalogo de impuesto municipal sembrado: nada que mirar{RESET}")
    sys.exit(0)

nombres, cifras = {}, set()
for seed in seeds:
    try:
        datos = json.load(open(seed, encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        print(f"{ROJO}  FALLA {seed}: no es JSON valido ({error}){RESET}")
        sys.exit(2)
    municipios = datos.get("icaRateSchedules") or []
    if not municipios:
        print(f"{ROJO}  FALLA {seed}: no trae municipios; el guardrail no tendria con que comparar{RESET}")
        sys.exit(2)
    for municipio in municipios:
        for campo in ("cityName", "stateName"):
            valor = municipio.get(campo) or ""
            # «Bogotá, D.C.» tambien se escribe «Bogotá»: se busca el nombre entero y su primera parte.
            for trozo in {valor, valor.split(",")[0]}:
                if len(normalizar(trozo)) >= NOMBRE_MINIMO:
                    nombres[normalizar(trozo)] = f"el nombre de un municipio o departamento sembrado («{valor}»)"
        if municipio.get("cityId"):
            nombres[str(municipio["cityId"]).lower()] = f"el id del municipio «{municipio.get('cityName')}»"
        for vigencia in municipio.get("terms") or []:
            autoridad, identificacion = vigencia.get("authorityName") or "", vigencia.get("authorityDocumentNumber") or ""
            if len(normalizar(autoridad)) >= NOMBRE_MINIMO:
                nombres[normalizar(autoridad)] = f"el nombre de la autoridad tributaria de «{municipio.get('cityName')}»"
            if len(normalizar(str(identificacion))) >= NOMBRE_MINIMO:
                nombres[normalizar(str(identificacion))] = f"la identificacion de la autoridad tributaria de «{municipio.get('cityName')}»"
        cifras_de({"terms": municipio.get("terms"), "rates": municipio.get("rates")}, None, cifras)

if not nombres or not cifras:
    print(f"{ROJO}  FALLA el seed no dio nombres ({len(nombres)}) o cifras ({len(cifras)}) que buscar: cambio su forma y el guardrail quedo ciego{RESET}")
    sys.exit(2)

excepciones = leer_excepciones()
usadas, hallazgos, mirados = set(), [], 0
raiz_abs = os.path.abspath(RAIZ)


def raiz_del_micro(ruta):
    """La carpeta que contiene `src/`: las excepciones se escriben relativas a ella."""
    p = os.path.abspath(ruta).replace("\\", "/")
    corte = p.rfind("/src/")
    return p[:corte] if corte >= 0 else raiz_abs.replace("\\", "/")


def reportar(ruta, numero, renglon, motivo):
    relativa = os.path.abspath(ruta).replace("\\", "/")[len(raiz_del_micro(ruta)) + 1:]
    clave = (relativa, renglon.strip())
    if clave in excepciones:
        usadas.add(clave)
        return
    hallazgos.append(f"{relativa}:{numero}: {motivo}\n          {renglon.strip()[:160]}")


micros = sorted({raiz_del_micro(s) for s in seeds})
for micro in micros:
    for ruta in glob.glob(f"{micro}/src/**/*.cs", recursive=True):
        if es_generado(ruta):
            continue
        mirados += 1
        texto = open(ruta, encoding="utf-8-sig", errors="ignore").read()
        renglones = texto.split("\n")
        codigo, entero = partir(texto)
        # Se busca en todo lo que no es comentario, no solo dentro de las comillas: un nombre de municipio tampoco va en el
        # nombre de una clase o de una variable.
        for numero, renglon in enumerate(entero.split("\n"), 1):
            normal = normalizar(renglon)
            for nombre, que in nombres.items():
                if nombre in normal:
                    reportar(ruta, numero, renglones[numero - 1] if numero <= len(renglones) else renglon, f"{que}")
        if not RE_TEMA.search(codigo) and "Ica" not in os.path.basename(ruta):
            continue
        for numero, renglon in enumerate(codigo.split("\n"), 1):
            for encontrado in RE_NUMERO.finditer(renglon):
                valor = int(encontrado.group(1).replace("_", ""))
                if valor in cifras:
                    reportar(ruta, numero, renglones[numero - 1], f"el numero {valor} es una cifra sembrada de un municipio (tarifa, cuantia minima o aproximacion)")
    for ruta in glob.glob(f"{micro}/src/**/appsettings*.json", recursive=True):
        if es_generado(ruta):
            continue
        mirados += 1
        for numero, renglon in enumerate(open(ruta, encoding="utf-8-sig", errors="ignore").read().split("\n"), 1):
            normal = normalizar(renglon)
            for nombre, que in nombres.items():
                if nombre in normal:
                    reportar(ruta, numero, renglon, f"configuracion con {que}")

for ruta, contenido in sorted(excepciones - usadas):
    if any(os.path.exists(os.path.join(micro, ruta)) for micro in micros):
        print(f"{AMARILLO}  AVISO {ruta} | {contenido}: la excepcion ya no casa; borrela de municipal-tax-guardrails.exceptions{RESET}")

if hallazgos:
    for h in hallazgos:
        print(f"{ROJO}  FALLA {h}{RESET}")
    print(f"\n{ROJO}Lo que es de un municipio (su nombre, sus tarifas, su cuantia minima, su aproximacion, su autoridad) va en el"
          f" catalogo sembrado y se administra desde la pantalla, no en el codigo ni en appsettings (pendings/807).{RESET}")
    sys.exit(1)

print(f"{VERDE}  OK  Nada de un municipio escrito en el codigo ({mirados} archivo(s), {len(nombres)} nombre(s) y {len(cifras)} cifra(s) del seed){RESET}")
