#!/usr/bin/env python3
"""Guardrail: el ICA retenido se declara y se presenta como decidio el dominio (regla 85 de Kappali).

El ICA que una copropiedad retiene vive en una cuenta del pasivo que se salda con la declaracion del municipio. Cuatro
cosas de ese recorrido compilan y pasan las pruebas aunque esten mal, y el error solo se ve en una declaracion o en un
balance meses despues:

1. La solicitud de devolucion acredita la cuenta del ICA retenido. Si la consolidacion o el pago de una declaracion la
   leen como un movimiento del periodo, se declara como una retencion practicada que nunca existio. El unico sitio que
   decide que queda fuera del periodo es `WithholdingScope.IsOutsideThePeriod`, y el alcance del ICA (`IcaOf`) es el
   unico que nombra la solicitud: la retencion en la fuente no la conoce. Lo que el municipio responde a la solicitud
   (pago, compenso o nego) no toca ninguna cuenta del ICA retenido: sus asientos son movimientos corrientes y ningun
   alcance los nombra.
2. Las cuentas salen de las reglas contables sembradas, no del codigo: la del ICA retenido (credito de la regla de la
   retencion practicada), la cuenta por cobrar al municipio (debito de la regla de la solicitud de devolucion) y la del
   gasto de lo que el municipio niega (debito de la regla de la devolucion negada). El plazo para pedir la devolucion y
   su aviso salen de las condiciones del municipio, no de un numero en el codigo.
3. La semilla de cada pais con catalogo de ICA trae las tres reglas; la solicitud acredita la misma cuenta que la
   retencion y debita una cuenta del activo con tercero, la negativa acredita esa misma cuenta por cobrar y debita una
   cuenta del gasto, y la cuenta de la retencion cuelga de un pasivo marcado `fixedByTaxReturn`.
4. El Balance General netea los pasivos por esa marca (`Account.FixedByTaxReturn`) y no por codigos de cuenta: un saldo
   deudor pasa al activo en vez de salir como pasivo negativo.

Un repo sin `Seeds/ica-*.json` bajo `src/` no tiene nada que mirar y pasa.

    python ica-withholding-guardrails.py [raiz]
"""
import glob, json, os, re, sys

RAIZ = sys.argv[1] if len(sys.argv) > 1 else "."
ROJO, VERDE, RESET = "\033[0;31m", "\033[0;32m", "\033[0m"

PRODUCTO_RETENCION = "IcaWithholdingPractised"
PRODUCTO_SOLICITUD = "IcaWithholdingRefundClaim"
PRODUCTO_NEGADA = "IcaWithholdingRefundDenied"
TIPO_SOLICITUD = "SourceDocumentTypes.IcaWithholdingRefundClaim"
TIPO_RESPUESTA = "SourceDocumentTypes.IcaWithholdingRefundClaimResponse"
MARCA_DEL_BALANCE = "FixedByTaxReturn"

hallazgos = []


def falla(donde, motivo):
    hallazgos.append(f"{donde}: {motivo}")


def es_generado(ruta):
    p = ruta.replace("\\", "/")
    return "/obj/" in p or "/bin/" in p or "/node_modules/" in p


def partir(codigo):
    """Devuelve (codigo sin comentarios y con las cadenas vacias, [(linea, texto) de cada cadena])."""
    limpio, cadenas = [], []
    i, n, linea = 0, len(codigo), 1
    while i < n:
        c, dos = codigo[i], codigo[i:i + 2]
        if dos == "//":
            fin = codigo.find("\n", i)
            i = n if fin < 0 else fin
            continue
        if dos == "/*":
            fin = codigo.find("*/", i + 2)
            fin = n if fin < 0 else fin + 2
            saltos = codigo.count("\n", i, fin)
            limpio.append("\n" * saltos)
            linea += saltos
            i = fin
            continue
        if codigo.startswith('"""', i):
            comillas = len(codigo) - len(codigo[i:].lstrip('"')) - i
            cierre = codigo.find('"' * comillas, i + comillas)
            cierre = n if cierre < 0 else cierre
            texto = codigo[i + comillas:cierre]
            cadenas.append((linea, texto))
            limpio.append('""' + "\n" * texto.count("\n"))
            linea += texto.count("\n")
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
            cadenas.append((linea, contenido))
            limpio.append('""' + "\n" * contenido.count("\n"))
            linea += contenido.count("\n")
            i = j + 1
            continue
        if c == "'":
            fin = i + 1
            while fin < n and codigo[fin] != "'" and codigo[fin] != "\n":
                fin += 2 if codigo[fin] == "\\" else 1
            limpio.append("''")
            i = fin + 1
            continue
        if c == "\n":
            linea += 1
        limpio.append(c)
        i += 1
    return "".join(limpio), cadenas


def linea_de(texto, posicion):
    return texto.count("\n", 0, posicion) + 1


def raiz_del_micro(ruta):
    p = os.path.abspath(ruta).replace("\\", "/")
    corte = p.rfind("/src/")
    return p[:corte] if corte >= 0 else os.path.abspath(RAIZ).replace("\\", "/")


catalogos = [s for s in glob.glob(f"{RAIZ}/**/src/**/Seeds/ica-*.json", recursive=True) + glob.glob(f"{RAIZ}/src/**/Seeds/ica-*.json", recursive=True) if not es_generado(s)]
catalogos = sorted(set(os.path.normpath(s) for s in catalogos))

if not catalogos:
    print(f"{VERDE}  OK  Sin catalogo de ICA sembrado: nada que mirar{RESET}")
    sys.exit(0)

mirados = 0
for micro in sorted({raiz_del_micro(s) for s in catalogos}):
    fuentes = {}
    for ruta in glob.glob(f"{micro}/src/**/*.cs", recursive=True):
        if not es_generado(ruta):
            fuentes[ruta.replace("\\", "/")[len(micro) + 1:]] = partir(open(ruta, encoding="utf-8-sig", errors="ignore").read())
    mirados += len(fuentes)

    # --- 1. Lo que queda fuera del periodo lo decide un solo sitio -----------------------------------------------------
    alcances = [(r, c) for r, (c, _) in fuentes.items() if re.search(r"\brecord\s+WithholdingScope\b", c)]
    if len(alcances) != 1:
        falla(micro, f"se esperaba un solo `record WithholdingScope` y hay {len(alcances)}: el guardrail quedo ciego")
    else:
        ruta, codigo = alcances[0]
        ica = re.search(r"\bWithholdingScope\s+IcaOf\s*\(.*?;", codigo, re.S)
        renta = re.search(r"\bWithholdingScope\s+IncomeTax\s*=.*?;", codigo, re.S)
        fuera = re.search(r"\bbool\s+IsOutsideThePeriod\s*\(.*?;", codigo, re.S)
        if not ica or not renta or not fuera:
            falla(ruta, "no se encontro `IcaOf`, `IncomeTax` o `IsOutsideThePeriod` en `WithholdingScope`: cambio su forma y el guardrail quedo ciego")
        else:
            # El nombre de la respuesta empieza por el de la solicitud: se busca la palabra entera.
            nombra = lambda tipo, donde: re.search(re.escape(tipo) + r"\b", donde) is not None
            if not nombra(TIPO_SOLICITUD, ica.group(0)):
                falla(f"{ruta}:{linea_de(codigo, ica.start())}", f"el alcance del ICA (`IcaOf`) no nombra `{TIPO_SOLICITUD}`: el asiento de una solicitud de"
                      " devolucion se consolidaria como una retencion practicada")
            if nombra(TIPO_SOLICITUD, renta.group(0)):
                falla(f"{ruta}:{linea_de(codigo, renta.start())}", "el alcance de la retencion en la fuente (`IncomeTax`) nombra la solicitud de devolucion de ICA: esa"
                      " declaracion no cambia por el ICA")
            for alcance, cual in ((ica, "del ICA (`IcaOf`)"), (renta, "de la retencion en la fuente (`IncomeTax`)")):
                if nombra(TIPO_RESPUESTA, alcance.group(0)):
                    falla(f"{ruta}:{linea_de(codigo, alcance.start())}", f"el alcance {cual} nombra `{TIPO_RESPUESTA}`: lo que el municipio responde no toca"
                          " ninguna cuenta del ICA retenido y es un movimiento corriente de su periodo")
            if "RefundClaimSourceType" not in fuera.group(0) or "DeclarationSourceType" not in fuera.group(0):
                falla(f"{ruta}:{linea_de(codigo, fuera.start())}", "`IsOutsideThePeriod` dejo de mirar el pago de la declaracion o la solicitud de devolucion")
    for ruta, (codigo, _) in fuentes.items():
        for hallado in re.finditer(r"\.\s*(DeclarationSourceType|RefundClaimSourceType)\b", codigo):
            falla(f"{ruta}:{linea_de(codigo, hallado.start())}", f"lee `{hallado.group(1)}` por su cuenta: que un asiento queda fuera del periodo se pregunta con"
                  " `WithholdingScope.IsOutsideThePeriod`, que tambien deja fuera la solicitud de devolucion")
    if not any(re.search(r"\.\s*IsOutsideThePeriod\s*\(", c) for c, _ in fuentes.values()):
        falla(micro, "nadie llama a `IsOutsideThePeriod`: la consolidacion y el pago de la declaracion ya no dejan fuera la solicitud de devolucion")

    # --- 2 y 3. Las cuentas salen de las reglas sembradas ---------------------------------------------------------------
    productos = {}
    for ruta, (codigo, cadenas) in fuentes.items():
        if not re.search(r"\bclass\s+AccountingProducts\b", codigo):
            continue
        original = open(f"{micro}/{ruta}", encoding="utf-8-sig", errors="ignore").read()
        for nombre in (PRODUCTO_RETENCION, PRODUCTO_SOLICITUD, PRODUCTO_NEGADA):
            hallado = re.search(rf"\b{nombre}\s*=\s*new\s*\(\s*Guid\.Parse\(\s*\"([0-9a-fA-F-]{{36}})\"", original)
            if hallado:
                productos[nombre] = hallado.group(1).lower()
    if len(productos) != 3:
        falla(micro, f"`AccountingProducts` no declara `{PRODUCTO_RETENCION}`, `{PRODUCTO_SOLICITUD}` y `{PRODUCTO_NEGADA}` con su id: el guardrail quedo ciego")
        continue

    codigos_prohibidos = {}
    for catalogo in [c for c in catalogos if raiz_del_micro(c) == micro]:
        pais = re.search(r"ica-(.+)\.json$", os.path.basename(catalogo)).group(1)
        semilla = os.path.join(os.path.dirname(catalogo), f"seed-{pais}.json")
        relativa = semilla.replace("\\", "/")[len(micro) + 1:]
        if not os.path.exists(semilla):
            falla(relativa, f"hay catalogo de ICA para «{pais}» y no su semilla contable")
            continue
        datos = json.load(open(semilla, encoding="utf-8-sig"))
        plan = {a.get("code"): a for a in (datos.get("chartOfAccounts") or {}).get("accounts") or []}
        reglas = {str(r.get("productId", "")).lower(): r for r in datos.get("accountingRules") or []}
        retencion, solicitud = reglas.get(productos[PRODUCTO_RETENCION]), reglas.get(productos[PRODUCTO_SOLICITUD])
        if not retencion or not solicitud:
            falla(relativa, "falta la regla contable de la retencion de ICA practicada o la de su solicitud de devolucion: sin ella el asiento va a"
                  " una cuenta puente o la solicitud se rechaza")
            continue
        cuenta_retenida, cuenta_por_cobrar = retencion.get("creditAccountCode"), solicitud.get("debitAccountCode")
        if solicitud.get("creditAccountCode") != cuenta_retenida:
            falla(relativa, f"la solicitud de devolucion acredita {solicitud.get('creditAccountCode')} y la retencion se causa en {cuenta_retenida}: deben ser"
                  " la misma cuenta, o la solicitud no baja lo que se pide")
        por_cobrar = plan.get(cuenta_por_cobrar)
        if not por_cobrar or por_cobrar.get("type") != "Asset" or not por_cobrar.get("requiresThirdParty"):
            falla(relativa, f"la cuenta debito de la solicitud de devolucion ({cuenta_por_cobrar}) debe existir en el plan, ser del activo y exigir tercero:"
                  " es una cuenta por cobrar al municipio")
        if cuenta_por_cobrar == cuenta_retenida:
            falla(relativa, f"la solicitud de devolucion debita y acredita la misma cuenta ({cuenta_retenida})")
        marcada, actual, vueltas = False, cuenta_retenida, 0
        while actual in plan and vueltas < 20:
            if plan[actual].get("type") == "Liability" and plan[actual].get("fixedByTaxReturn") is True:
                marcada = True
            actual, vueltas = plan[actual].get("parentCode"), vueltas + 1
        if not marcada:
            falla(relativa, f"la cuenta del ICA retenido ({cuenta_retenida}) no cuelga de un pasivo con `fixedByTaxReturn`: el Balance General no la"
                  " presentaria neta y un saldo a favor saldria como pasivo negativo")
        negada = reglas.get(productos[PRODUCTO_NEGADA])
        cuenta_de_lo_negado = (negada or {}).get("debitAccountCode")
        if not negada:
            falla(relativa, "falta la regla contable de la devolucion de ICA negada: sin ella lo que el municipio niega no se puede registrar")
        else:
            if negada.get("creditAccountCode") != cuenta_por_cobrar:
                falla(relativa, f"la devolucion negada acredita {negada.get('creditAccountCode')} y la solicitud se registra en {cuenta_por_cobrar}: deben ser"
                      " la misma cuenta, o lo negado no baja lo que el municipio debe")
            gasto = plan.get(cuenta_de_lo_negado)
            if not gasto or gasto.get("type") != "Expense":
                falla(relativa, f"la cuenta debito de la devolucion negada ({cuenta_de_lo_negado}) debe existir en el plan y ser del gasto: lo negado se"
                      " pierde, no se traslada a otro activo ni a un pasivo")
        for cuenta, que in ((cuenta_retenida, "la cuenta del ICA retenido"), (cuenta_por_cobrar, "la cuenta por cobrar al municipio"),
                            (cuenta_de_lo_negado, "la cuenta del gasto de la devolucion negada")):
            if cuenta:
                codigos_prohibidos[str(cuenta)] = que

    for ruta, (codigo, cadenas) in fuentes.items():
        for linea, texto in cadenas:
            if texto.strip() in codigos_prohibidos:
                falla(f"{ruta}:{linea}", f"el codigo lleva escrita {codigos_prohibidos[texto.strip()]} (\"{texto.strip()}\"): sale de la regla contable de la"
                      " copropiedad, que el contador puede cambiar")
        for hallado in re.finditer(r"\bRefundClaim(?:Warning)?Months\b\s*(?:=(?!=)|\?\?|:)\s*\d", codigo):
            falla(f"{ruta}:{linea_de(codigo, hallado.start())}", "el plazo para pedir la devolucion (o su aviso) lleva un numero en el codigo: sale de las"
                  " condiciones del municipio")
        for numero, renglon in enumerate(codigo.split("\n"), 1):
            if re.search(r"RefundClaim(Deadline|WarningFrom)\b", renglon) and re.search(r"(Plus|Add)(Months|Years|Days)\s*\(\s*-?\d", renglon):
                falla(f"{ruta}:{numero}", "la fecha limite de la devolucion (o la del aviso) se calcula con un numero escrito: sale de las condiciones del"
                      " municipio")

    # --- 4. El Balance General netea por la marca, no por codigos ---------------------------------------------------
    balances = [(r, v) for r, v in fuentes.items() if os.path.basename(r) == "GetBalanceSheetQueryHandler.cs"]
    if not balances:
        falla(micro, "no se encontro `GetBalanceSheetQueryHandler.cs`: cambio de nombre y el guardrail quedo ciego")
    for ruta, (codigo, cadenas) in balances:
        if not re.search(rf"\.\s*{MARCA_DEL_BALANCE}\b", codigo):
            falla(ruta, f"el Balance General ya no lee `Account.{MARCA_DEL_BALANCE}`: los impuestos por pagar se presentan netos por esa marca, y su saldo"
                  " deudor pasa al activo")
        for linea, texto in cadenas:
            if re.fullmatch(r"\d{3,}", texto.strip()):
                falla(f"{ruta}:{linea}", f"el Balance General nombra una cuenta por su codigo (\"{texto.strip()}\"): que pasivos se netean lo dice la marca"
                      f" `{MARCA_DEL_BALANCE}` del plan, no una lista en el codigo")

if hallazgos:
    for h in hallazgos:
        print(f"{ROJO}  FALLA {h}{RESET}")
    print(f"\n{ROJO}El ICA retenido: la solicitud de devolucion queda fuera de la consolidacion y del pago por `IsOutsideThePeriod`, las cuentas y el"
          f" plazo salen de la regla contable y de las condiciones del municipio, y el Balance netea por `{MARCA_DEL_BALANCE}` (regla 85 de rules/,"
          f" pendings/807 y 811).{RESET}")
    sys.exit(1)

print(f"{VERDE}  OK  El ICA retenido se declara y se presenta como decidio el dominio ({mirados} archivo(s)){RESET}")
