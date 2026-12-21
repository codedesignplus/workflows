#!/usr/bin/env python3
"""Guardrail: un micro de plataforma (CodeDesignPlus) no escucha eventos de un producto (Kappali).

Los micros CodeDesignPlus.Net.Microservice.* son transversales: no saben de copropiedades, arriendos ni cuentas de cobro.
Cuando un micro de Kappali necesita que uno de plataforma haga algo, se lo pide por gRPC con una operacion generica; al
reves si vale, y Kappali escucha los eventos de plataforma (TenantPurged, PaymentResponseAssociated...). Decision del
usuario del 16-dic-2026: el alta de la constructora paso del evento a gRPC hacia ms-users (pendings/748) y el desembolso
de ms-payments dejo de escuchar DisbursementRequired de ms-invoicing (pendings/802).

Un micro escucha el evento de otro declarando su gemelo con el dueño en el atributo:

    [EventKey("FinancialDocumentAggregate", 1, "DisbursementRequiredDomainEvent", "ms-invoicing", "kappali")]

El script revisa src/ de cada micro de plataforma (un .csproj CodeDesignPlus.Net.Microservice.*) y falla si un EventKey,
en su forma de texto o en la generica EventKey<T>, declara:

1. un negocio (quinto argumento) que no es "codedesignplus";
2. un micro dueño (cuarto argumento) que no esta en MICROS_DE_PLATAFORMA.

Un EventKey sin dueño es un evento del propio micro y no se mira.

La lista va escrita aqui porque el CI corre con el repo de un solo micro y no ve a los demas. Para que no se quede atras,
cuando se corre desde la raiz del espacio de trabajo tambien falla si un micro de plataforma tiene un AppName que no esta en
la lista: al crear uno nuevo hay que anadirlo aqui.

Sale con 0 si no hay micros de plataforma (un repo de Kappali): ahi la regla no aplica.

    python platform-events-guardrails.py [raiz]
"""
import glob, io, json, os, re, sys

RAIZ = sys.argv[1] if len(sys.argv) > 1 else "."
ROJO, VERDE, RESET = "\033[0;31m", "\033[0;32m", "\033[0m"

NEGOCIO_DE_PLATAFORMA = "codedesignplus"

# ms-archetype es la plantilla de la que nacen los micros de plataforma (CodeDesignPlus.Net.Microservice).
MICROS_DE_PLATAFORMA = {
    "ms-archetype", "ms-catalogs", "ms-electronicinvoicing", "ms-emails", "ms-filestorage", "ms-licenses", "ms-locations",
    "ms-microsoftgraph", "ms-modules", "ms-notification", "ms-payments", "ms-rbac", "ms-roles", "ms-services",
    "ms-tenants", "ms-users",
}

RE_TEXTO = re.compile(r'\[EventKey\(\s*"[^"]+"\s*,\s*\d+\s*,\s*"([^"]+)"(?:\s*,\s*"([^"]*)")?(?:\s*,\s*"([^"]*)")?\s*\)\]')
RE_GENERICA = re.compile(r'\[EventKey<\w+>\(\s*\d+\s*,\s*"([^"]+)"(?:\s*,\s*"([^"]*)")?(?:\s*,\s*"([^"]*)")?\s*\)\]')


def norm(p):
    return p.replace("\\", "/")


def fuera_de_compilacion(p):
    return "/obj/" in norm(p) or "/bin/" in norm(p)


def micros_de_plataforma(raiz):
    """Las carpetas raiz de los micros de plataforma: las que tienen un .csproj CodeDesignPlus.Net.Microservice.* en src/."""
    micros = set()
    for csproj in glob.glob(f"{raiz}/**/src/**/CodeDesignPlus.Net.Microservice.*.csproj", recursive=True):
        p = norm(csproj)
        if fuera_de_compilacion(p):
            continue
        micros.add(p.split("/src/")[0])
    return sorted(micros)


def app_names(micro):
    nombres = set()
    for ep in glob.glob(f"{micro}/src/entrypoints/*/appsettings.json"):
        if fuera_de_compilacion(ep):
            continue
        try:
            core = json.load(io.open(ep, encoding="utf-8-sig")).get("Core", {})
        except Exception:
            continue
        if core.get("AppName"):
            nombres.add(core["AppName"])
    return nombres


def violaciones(micro):
    propios = app_names(micro)
    encontradas = []
    for cs in glob.glob(f"{micro}/src/**/*.cs", recursive=True):
        if fuera_de_compilacion(cs):
            continue
        texto = io.open(cs, encoding="utf-8-sig", errors="replace").read()
        for regex in (RE_TEXTO, RE_GENERICA):
            for m in regex.finditer(texto):
                evento, dueno, negocio = m.group(1), m.group(2), m.group(3)
                linea = texto.count("\n", 0, m.start()) + 1
                donde = f"{norm(os.path.relpath(cs, RAIZ))}:{linea}"
                if negocio and negocio.lower() != NEGOCIO_DE_PLATAFORMA:
                    encontradas.append(f"{donde}: {evento} es del negocio \"{negocio}\"")
                elif dueno and dueno not in MICROS_DE_PLATAFORMA and dueno not in propios:
                    encontradas.append(f"{donde}: {evento} es de \"{dueno}\", que no es un micro de plataforma")
    return encontradas


def main():
    micros = micros_de_plataforma(RAIZ)

    if not micros:
        print(f"{VERDE}OK{RESET}: no hay micros de plataforma; la regla no aplica.")
        return 0

    fallos = []
    for micro in micros:
        fallos += violaciones(micro)
        for nombre in sorted(app_names(micro) - MICROS_DE_PLATAFORMA):
            fallos.append(f"{norm(micro)}: el AppName \"{nombre}\" no esta en MICROS_DE_PLATAFORMA de este script; anadelo.")

    if fallos:
        print(f"{ROJO}FALLA{RESET}: un micro de plataforma escucha eventos de un producto. Pidele la operacion por gRPC "
              f"(regla 82 de rules/, pendings/802).")
        for fallo in fallos:
            print(f"  - {fallo}")
        return 1

    print(f"{VERDE}OK{RESET}: {len(micros)} micro(s) de plataforma sin eventos de producto.")
    return 0


sys.exit(main())
