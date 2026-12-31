"""
Tablero de flujo de caja mensual (AllTrack SA).

Salida de caja mes a mes, discriminada por "Tipo de Costo", a partir de
asientos posteados en Odoo. El MES se decide siempre por la fecha del
documento (fecha de la factura o del asiento), nunca por la fecha de pago
-- aunque el asiento se termine de pagar meses después, se imputa al mes
del documento original.

Dos fuentes de "gasto categorizado" conviven en esta instancia:

1. Diarios Impuestos / Préstamos / Otros Gastos-Dirección: el asiento ES el
   movimiento de caja (ambas líneas tocan banco/caja) -- se usa la fecha y
   el monto del asiento directamente. EXCEPCIÓN (diario Impuestos, cambio
   2026-12-24): la fecha del asiento (`date`) la pone el proceso
   `VEPs_to_odoo` como un fallback de fin de período para que todo el lote
   comparta fecha -- no es la fecha real de pago (la cuenta de banco que
   acredita también suele ser un placeholder sin corregir, y el campo
   "Estado de pagos" queda en "Impaga" aunque el asiento esté publicado;
   verificado por RPC, 25 de 26 asientos del diario Impuestos de este
   ciclo). La fecha real de pago se calcula en cambio a partir del
   **período fiscal** (`x_studio_periodo_fiscal`) más un desfasaje en
   meses fijo por impuesto, con el criterio que dio el usuario
   (2026-12-24): la mayoría se paga "un mes vencido" (período 11 -> se
   paga en el mes 12), Ingresos Brutos dos meses vencido, e IVA tres
   meses vencido -- ver `DESFASAJE_MESES_PAGO_IMPUESTO` y
   `fecha_real_pago_impuesto`. Si el asiento no tiene período fiscal
   válido, se usa su fecha tal cual (fallback al comportamiento anterior).
   Esto es específico de "Flujo de Dinero" -- la pestaña "Contabilidad"
   sigue organizándose por período del VEP, no por fecha de pago real
   (ver `mes_del_vep` en `contabilidad.py`).

   Además (cambio 2026-12-25), "Impuestos" admite una carga manual aditiva
   por mes -- tabla `impuestos_manual_items`, ver `cargar_impuestos_manuales`
   / `eventos_de_impuestos_manuales` -- para los casos que el cálculo
   automático no captura (ej. un mes ya cerrado, donde no hay otro
   mecanismo de carga manual en "Flujo de Dinero"). Se SUMA a lo que ya
   haya para esa combinación mes+Impuestos, nunca lo reemplaza.

   EXCEPCIÓN (diario Otros Gastos-Dirección, cambio 2026-12-31): "Sueldos"
   se paga un mes vencido (el sueldo "de noviembre" sale de la cuenta en
   diciembre), así que su fecha también se corre +1 mes -- ver
   `DESFASAJE_MESES_PAGO_SUELDO`. El primer mes del ciclo (el sueldo del mes
   anterior al inicio del ciclo) queda afuera de este cálculo porque el
   filtro `fecha_desde` de la consulta a Odoo ya excluye ese asiento de
   origen -- el usuario lo carga a mano desde la grilla en ese caso.
2. Diario Purchases (facturas de proveedor, move_type in_invoice/in_refund):
   el MONTO sigue siendo base caja -- lo efectivamente pagado hasta hoy
   (amount_total_signed - amount_residual_signed), nunca lo facturado
   completo si todavía no se pagó nada -- pero la FECHA es la de la
   factura, no la del pago. Una factura paga en 3 cuotas en 3 meses
   distintos entra como un solo evento, en el mes de la factura, por el
   total pagado hasta hoy.

   EXCEPCIÓN (cambio 2026-11-30): si una porción de lo pagado corresponde
   a un echeq/cheque (propio o de terceros entregado) con fecha de pago
   propia, esa porción se imputa al mes de la FECHA DEL CHEQUE, no al mes
   de la factura -- porque la plata recién sale de la cuenta ese día,
   aunque el pago se haya registrado en Odoo mucho antes. El resto del
   pago (transferencia, efectivo, cheques sin fecha propia) sigue
   imputándose al mes de la factura como siempre. Ver
   `traer_pagos_de_facturas` y `checks_de_pagos`.

Todos los montos se toman en pesos (amount_total_signed / amount_residual_signed),
nunca amount_total/amount_residual, porque ~20% de las facturas de Compras
están en USD y esos campos vienen en la moneda de la factura, no en ARS.

Los asientos/facturas que todavía están en BORRADOR (sin confirmar/publicar
en Odoo) se incluyen en los totales igual, a pedido del usuario -- se
marcan con "confirmado": False en el detalle para poder distinguirlos en
el dashboard, en vez de quedar afuera silenciosamente.

"Sueldos" se muestra separado de "Costos Operativos" (de donde normalmente
cuelga como Sub Tipo Costo) porque hay un diario dedicado y el usuario lo
quiere ver como línea propia.

Saldo acumulado: arranca de `saldo_inicial.json` (valor a mano, el saldo de
caja/banco al inicio del ciclo) y le va sumando/restando el neto
(ingreso - salida) de cada mes. Si un mes no tiene ingreso operativo
cargado todavía ("sin dato"), el saldo de ese mes y de todos los
siguientes queda en `None` -- no se puede calcular un saldo acumulado
saltándose un mes desconocido.

Ingreso = ingreso operativo mensual (`ingresos_manuales.json`) + ingresos
extraordinarios del mes (`ingresos_extraordinarios.json` -- créditos
otorgados, aportes de socios, venta de bienes de uso, etc., cada uno con
su propia fecha/descripción/monto). Si NO hay ingreso operativo cargado
para un mes REAL (ya transcurrido), el ingreso total de ese mes sigue
siendo "sin dato" aunque haya ingresos extraordinarios cargados -- éstos
se ven igual en su propia lista, pero no "completan" el ingreso del mes
por sí solos.

Proyección de meses futuros (posteriores al mes actual, `mes > hoy_mes`):
cada mes futuro se arma así, categoría de costo por categoría de costo:

1. Si hay una entrada en `salida_proyectada.json` para esa combinación
   mes+categoría (gasto ya comprometido, ej. cuota de préstamo pactada, o
   un ajuste manual a la simulación), se usa esa. Fuente: "comprometido".
2. Si no, se usa el promedio de esa categoría en los últimos
   `MESES_PROMEDIO_PROYECCION` (3) meses REALES. Fuente: "simulado".

Nota (cambio 2026-11-30, revisado 2026-12-01): una factura YA posteada
hoy, pagada con un echeq de vencimiento futuro, puede generar un evento
real fechado en un mes "proyectado" (ver excepción de echeq en
`traer_pagos_de_facturas`). A pedido del usuario, ese piso real SE SUMA al
comprometido/promedio de esa categoría+mes (no lo reemplaza): categoría
proyectada = comprometido-o-promedio + eventos reales con echeq ya
cargados para ese mes. Fuente queda marcada "comprometido+real" o
"simulado+real" cuando hay piso real sumado, para que el dashboard lo
distinga. (Antes se descartaba este piso real por miedo a subestimar --
sumado en vez de reemplazar, ya no hay ese riesgo.)

El ingreso operativo de un mes futuro sale de `ingresos_manuales.json` si
ya se cargó un supuesto a mano para ese mes (fuente "manual"); si no, NO
se proyecta como promedio (a diferencia de las categorías de costo, que sí
se simulan) -- queda "sin dato" (cambio 2026-12-07, a pedido del usuario:
no mostrar un ingreso futuro inventado). El ingreso extraordinario de un
mes futuro sigue saliendo únicamente de `ingresos_extraordinarios.json`
(nunca se simula -- solo se cuenta lo que el usuario cargó explícitamente
como ya comprometido), pero no alcanza para "completar" el ingreso total
del mes si no hay ingreso operativo cargado (mismo criterio que los meses
reales).

Cada mes futuro queda marcado `"proyectado": true` en el JSON de salida,
con `"categorias_fuente"` indicando "comprometido"/"simulado" por
categoría, para que el dashboard lo distinga visualmente de lo real.

Persistencia (migrado a SQLite, ver `db.py`): los JSON de carga manual
mencionados en este docstring (`ingresos_manuales.json`,
`ingresos_extraordinarios.json`, `saldo_inicial.json`,
`salida_proyectada.json`) ahora son tablas en `data/tablero.db` -- la
lógica de negocio descripta acá no cambió, solo el lugar de donde se lee.
El resultado ya no se escribe en `datos_tablero.json`: se guarda como
snapshot en la tabla `snapshots` (origen "flujo"), que es lo que sirve la
app Flask.

Uso:
    python tablero_flujo_caja.py            -> imprime resumen y guarda el snapshot
    python tablero_flujo_caja.py --ciclo 2025-2026   -> fuerza un ciclo distinto al vigente
"""
import argparse
import datetime
import json
import os
import re
import xmlrpc.client
from collections import defaultdict

from dotenv import load_dotenv

import db

CARPETA = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(CARPETA, "config.local.json")
load_dotenv(os.path.join(CARPETA, ".env"))

MESES_PROMEDIO_PROYECCION = 3

CATEGORIAS_ORDEN = [
    "Costo Directo",
    "Costos Operativos",
    "Sueldos",
    "Proyectos",
    "Bienes de Uso",
    "Impuestos",
    "Costos Financieros",
    "Costos Extraordinarios",
]

JOURNALS_CASH_DIRECTO = ["Impuestos", "Prestamos", "Otros Gastos- Dirección"]

PERIODO_VALIDO = re.compile(r"^\d{4}-\d{2}$")

# Desfasaje en meses entre el período fiscal de un impuesto (x_studio_periodo_fiscal)
# y el mes en que realmente se paga -- criterio dado por el usuario (2026-12-24),
# ej. "período 11 se paga en el mes 12". Default: un mes vencido. Solo estas dos
# excepciones por ahora; si aparece un Sub Tipo Costo nuevo en el diario
# Impuestos sin entrada acá, cae en el default (un mes vencido).
DESFASAJE_MESES_PAGO_IMPUESTO = {
    "IVA": 3,
    "Ingresos Brutos": 2,
}
DESFASAJE_MESES_PAGO_IMPUESTO_DEFAULT = 1

# Los sueldos se pagan un mes vencido: el asiento "de noviembre" (fecha del
# documento en Odoo, mes trabajado) en realidad sale de la cuenta en
# diciembre -- criterio dado por el usuario (2026-12-31). Sin este desfasaje
# el gasto se imputaba un mes antes de cuando realmente se paga. OJO: el
# primer mes del ciclo (ej. "sep 26") no puede salir de este cálculo -- el
# sueldo que le correspondería (el de agosto, mes anterior al inicio del
# ciclo) nunca se trae porque el propio filtro `fecha_desde` de la consulta a
# Odoo lo excluye; el usuario lo carga a mano desde la grilla para ese caso.
DESFASAJE_MESES_PAGO_SUELDO = 1


def sumar_meses(fecha: str, cantidad_meses: int) -> str:
    """'YYYY-MM-01' corrido `cantidad_meses` meses a partir del mes de
    `fecha` (que puede venir como 'YYYY-MM' o 'YYYY-MM-DD')."""
    anio, mes = (int(x) for x in fecha[:7].split("-"))
    mes_total = (mes - 1) + cantidad_meses
    anio_real = anio + mes_total // 12
    mes_real = mes_total % 12 + 1
    return f"{anio_real:04d}-{mes_real:02d}-01"


def fecha_real_pago_impuesto(periodo_fiscal, sub_tipo_costo: str, fecha_asiento: str) -> str:
    """Fecha real de pago de un impuesto (diario Impuestos), a partir de su
    período fiscal + el desfasaje en meses de ese impuesto. Si no hay
    período fiscal válido, se usa la fecha del asiento tal cual (mismo
    comportamiento que antes de este cambio)."""
    if not periodo_fiscal or not PERIODO_VALIDO.match(periodo_fiscal):
        return fecha_asiento
    desfasaje = DESFASAJE_MESES_PAGO_IMPUESTO.get(sub_tipo_costo, DESFASAJE_MESES_PAGO_IMPUESTO_DEFAULT)
    return sumar_meses(periodo_fiscal, desfasaje)


def ciclo_fiscal_actual(hoy=None):
    hoy = hoy or datetime.date.today()
    anio_inicio = hoy.year if hoy.month >= 9 else hoy.year - 1
    return f"{anio_inicio}-{anio_inicio + 1}"


def inicio_de_ciclo(ciclo: str) -> str:
    anio_inicio = int(ciclo.split("-")[0])
    return f"{anio_inicio}-09-01"


def meses_del_ciclo(fecha_desde: str) -> list:
    """Los 12 meses 'YYYY-MM' del ciclo fiscal, en orden, arrancando en fecha_desde."""
    anio, mes = (int(x) for x in fecha_desde[:7].split("-"))
    meses = []
    for i in range(12):
        m = (mes - 1 + i) % 12 + 1
        y = anio + (mes - 1 + i) // 12
        meses.append(f"{y:04d}-{m:02d}")
    return meses


def cargar_config():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    api_key = os.environ.get("ODOO_API_KEY")
    fuente = "variable de entorno ODOO_API_KEY"
    if not api_key:
        ruta_vecina = os.path.join(CARPETA, "..", "impuestos", "config.local.json")
        with open(ruta_vecina, encoding="utf-8") as f:
            api_key = json.load(f)["odoo_api_key"]
        fuente = "../impuestos/config.local.json (reutilizada)"
    print(f"[info] API key tomada de: {fuente}")
    return cfg["odoo_url"], cfg["odoo_db"], cfg["odoo_username"], api_key


def conectar():
    url, db, username, api_key = cargar_config()
    common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
    uid = common.authenticate(db, username, api_key, {})
    if not uid:
        raise SystemExit("No se pudo autenticar contra Odoo -- revisar usuario/API key.")
    models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")

    def execute(model, method, args=None, kwargs=None):
        return models.execute_kw(db, uid, api_key, model, method, args or [], kwargs or {})

    return execute, url


def categoria_de_move(tipo_costo, sub_tipo_costo):
    if sub_tipo_costo and sub_tipo_costo[1] == "Sueldos":
        return "Sueldos"
    return tipo_costo[1] if tipo_costo else "Sin categoría"


def descripcion_de_move(move):
    if move["partner_id"]:
        partes = [move["partner_id"][1]]
        if move["ref"]:
            partes.append(move["ref"])
        return " — ".join(partes)
    return move["ref"] or move["name"] or "(sin descripción)"


PATRON_EMPLEADO_SUELDO = re.compile(r"^Sueldo\s+\d{4}-\d{2}\s*-\s*(.+)$")


def partner_de_move(move):
    """Nombre del partner (proveedor/entidad), estable mes a mes -- a
    diferencia de `descripcion_de_move`, que incluye el ref/N° de factura y
    por eso cambia todos los meses. Sirve para agrupar "la tendencia de
    este proveedor/empleado puntual" en el dashboard (cambio 2026-12-25).

    Los asientos de Sueldos (diario Otros Gastos- Dirección) no tienen
    partner_id seteado -- el nombre del empleado vive en `ref`
    ("Sueldo 2026-11 - APELLIDO NOMBRE"), así que se extrae de ahí como
    caso especial. Impuestos/Préstamos tampoco tienen partner_id, pero su
    `ref` no sigue un patrón parseable de forma confiable (y no hace falta:
    ya tienen su propia sub-categoría como "entidad" -- IVA, OSECAC, etc.),
    así que quedan en None (el frontend cae a la descripción completa)."""
    if move["partner_id"]:
        return move["partner_id"][1]
    ref = move.get("ref")
    if ref:
        m = PATRON_EMPLEADO_SUELDO.match(ref)
        if m:
            return m.group(1).strip()
    return None


def moves_con_linea_payable(execute, move_ids: list) -> set:
    """ids de account.move que tienen alguna línea contra una cuenta a pagar (Proveedores).

    Detecta traspasos de pasivo (ej. financiar el saldo de una factura de
    proveedor con un préstamo: débito Proveedores / crédito cuenta del
    préstamo) que NO tocan ningún banco/caja real -- no son un pago, son una
    reclasificación de deuda. Ver caso real `PRES/26-27/10/0002` (id 3340,
    2026-10-20, $15.822.000,01): quedó con "Tipo de Costo" seteado por
    convención incorrecta y sin este filtro se contaba como gasto real de
    caja, inflando "Bienes de Uso" de octubre 2026 por el monto completo.
    """
    if not move_ids:
        return set()
    lineas = execute("account.move.line", "search_read", [[["move_id", "in", move_ids]]],
                      {"fields": ["move_id", "account_id"]})
    acct_ids = sorted({l["account_id"][0] for l in lineas if l["account_id"]})
    if not acct_ids:
        return set()
    cuentas = execute("account.account", "read", [acct_ids], {"fields": ["account_type"]})
    tipo_por_cuenta = {c["id"]: c["account_type"] for c in cuentas}
    return {
        l["move_id"][0] for l in lineas
        if l["account_id"] and tipo_por_cuenta.get(l["account_id"][0]) == "liability_payable"
    }


def traer_cash_directo(execute, fecha_desde: str):
    """Impuestos / Préstamos / Otros Gastos-Dirección: el asiento ya ES el pago.

    Incluye tanto asientos publicados como en borrador -- a pedido del
    usuario, los asientos sin confirmar en Odoo también entran en los
    totales (marcados con "confirmado": False en el detalle), en vez de
    quedar afuera con solo un aviso.

    Excepción (bug encontrado 2026-12-04): se descarta cualquier asiento que
    toque una cuenta de Proveedores (`liability_payable`) -- ver
    `moves_con_linea_payable`. No es un pago real, es un traspaso de pasivo.
    """
    domain = [
        ["state", "in", ["posted", "draft"]],
        ["date", ">=", fecha_desde],
        ["x_studio_costo_tipo", "!=", False],
        ["journal_id.name", "in", JOURNALS_CASH_DIRECTO],
    ]
    campos = [
        "date", "amount_total_signed", "move_type", "state", "x_studio_costo_tipo", "x_studio_sub_tipo_costo_1",
        "x_studio_periodo_fiscal", "name", "ref", "partner_id", "journal_id",
    ]
    moves = execute("account.move", "search_read", [domain], {"fields": campos})
    excluir = moves_con_linea_payable(execute, [m["id"] for m in moves])

    eventos = []
    for m in moves:
        if not m["date"] or m["id"] in excluir:
            continue
        monto = abs(m["amount_total_signed"])
        if m["move_type"] in ("in_refund", "out_refund"):
            monto = -monto
        sub_categoria = m["x_studio_sub_tipo_costo_1"][1] if m["x_studio_sub_tipo_costo_1"] else None
        journal = m["journal_id"][1] if m["journal_id"] else None
        categoria = categoria_de_move(m["x_studio_costo_tipo"], m["x_studio_sub_tipo_costo_1"])
        fecha = m["date"]
        if journal == "Impuestos":
            fecha = fecha_real_pago_impuesto(m["x_studio_periodo_fiscal"], sub_categoria, m["date"])
        elif categoria == "Sueldos":
            fecha = sumar_meses(m["date"], DESFASAJE_MESES_PAGO_SUELDO)
        eventos.append({
            "fecha": fecha,
            "monto": monto,
            "categoria": categoria,
            "sub_categoria": sub_categoria,
            "descripcion": descripcion_de_move(m),
            "partner": partner_de_move(m),
            "journal": journal,
            "id": m["id"],
            "confirmado": m["state"] == "posted",
        })
    return eventos


def checks_de_pagos(execute, payment_ids: list) -> dict:
    """Para una lista de ids de account.payment, devuelve {payment_id: [checks]}.

    Cada check es {"monto", "fecha_pago"} de l10n_latam.check -- cubre tanto
    cheques propios emitidos (`l10n_latam_new_check_ids`, ej. un echeq a
    30/60/90 días) como cheques de terceros que ya teníamos y usamos para
    pagar (`l10n_latam_move_check_ids`, ej. un echeq recibido de un cliente
    y endosado a un proveedor). En ambos casos `payment_date` es la fecha
    real en la que el cheque se hace efectivo -- no se puede buscar por
    `l10n_latam.check.payment_id` porque en los cheques de terceros ese
    campo apunta al pago ORIGINAL en que se recibió el cheque, no al pago
    en que se usó para pagar; hay que leer los checks por id, a partir de
    los ids que cuelgan del account.payment.
    """
    if not payment_ids:
        return {}
    pagos = execute("account.payment", "read", [payment_ids], {
        "fields": ["l10n_latam_new_check_ids", "l10n_latam_move_check_ids"],
    })
    ids_propios, ids_terceros, ids_por_pago = set(), set(), {}
    for p in pagos:
        propios = p["l10n_latam_new_check_ids"]
        terceros = p["l10n_latam_move_check_ids"]
        ids_propios.update(propios)
        ids_terceros.update(terceros)
        ids_por_pago[p["id"]] = propios + terceros
    todos_los_ids = sorted(ids_propios | ids_terceros)
    if not todos_los_ids:
        return {}
    checks = execute("l10n_latam.check", "read", [todos_los_ids], {"fields": ["payment_date", "amount"]})
    checks_por_id = {
        c["id"]: {**c, "tipo": "propio" if c["id"] in ids_propios else "terceros"} for c in checks
    }
    return {
        pay_id: [checks_por_id[cid] for cid in ids if checks_por_id[cid]["payment_date"]]
        for pay_id, ids in ids_por_pago.items()
    }


def partes_por_fecha(m: dict, pagado: float, checks_por_pago: dict, fecha_desde: str) -> dict:
    """Reparte `pagado` entre {fecha: monto} según qué porción se pagó con cheque.

    La porción pagada con un cheque (propio o de terceros) con fecha de
    pago propia se imputa a esa fecha. El resto (transferencia, efectivo,
    cheques sin fecha propia, o cheques con fecha ANTERIOR al inicio del
    ciclo vigente) se imputa a la fecha de la factura, como siempre. Si un
    pago cubre esta factura solo parcialmente (`invoice_payments_widget`),
    los cheques de ese pago se reparten en la misma proporción.

    El guard de `fecha_desde` evita que un cheque con fecha anterior al
    inicio del ciclo (ej. un cheque de terceros ya recibido hace meses y
    usado ahora para pagar una factura de este ciclo) haga "desaparecer"
    esa porción del total -- `meses_del_ciclo` solo cubre los 12 meses del
    ciclo vigente hacia adelante, nunca hacia atrás, así que una fecha
    anterior a `fecha_desde` quedaría fuera de toda tabla/gráfico sin
    ningún aviso. Hacia adelante (cheque con vencimiento más allá del fin
    del ciclo) no hace falta el mismo guard: ese caso es análogo a las
    cuotas de préstamo ya cargadas para el ciclo siguiente -- quedan
    "inertes" en el detalle hasta que ese ciclo pase a ser el vigente.
    """
    contenido = (m.get("invoice_payments_widget") or {}).get("content") or []
    partes = defaultdict(float)  # clave: (fecha, tipo) -- tipo es "propio"/"terceros"/None (None = no es cheque)
    asignado = 0.0
    for item in contenido:
        pay_id = item.get("account_payment_id")
        if not pay_id or item.get("is_exchange"):
            continue
        monto_item = abs(item.get("amount") or 0)
        if monto_item < 0.01:
            continue
        checks_pago = [c for c in (checks_por_pago.get(pay_id) or []) if c["payment_date"] >= fecha_desde]
        total_checks = sum(c["amount"] for c in checks_pago)
        if total_checks < 0.01:
            continue  # este pago no tiene cheque con fecha propia dentro del ciclo -- queda en fecha de factura
        for c in checks_pago:
            porcion = monto_item * (c["amount"] / total_checks)
            partes[(c["payment_date"], c["tipo"])] += porcion
            asignado += porcion

    resto = pagado - asignado
    if resto > 0.5:
        partes[(m["date"], None)] += resto
    elif resto < -0.5:
        # los cheques identificados suman más que lo pagado neto de la factura
        # (no debería pasar, pero por las dudas se reescala en vez de inflar el total)
        factor = pagado / asignado if asignado else 0
        partes = defaultdict(float, {k: v * factor for k, v in partes.items()})
    return {k: v for k, v in partes.items() if abs(v) >= 1}


def traer_pagos_de_facturas(execute, fecha_desde: str):
    """Purchases (facturas/NC de proveedor): fecha de la FACTURA, monto pagado hasta hoy.

    A pedido del usuario, el mes se decide por la fecha de la factura (no la
    fecha del pago). El monto sigue siendo base caja -- lo efectivamente
    pagado hasta hoy (amount_total_signed - amount_residual_signed), nunca
    lo facturado completo si todavía no se pagó -- y en general no se
    desglosa pago por pago: una factura pagada en 3 cuotas en 3 meses
    distintos entra como UN solo evento, en el mes de la factura, por el
    total pagado hasta hoy.

    EXCEPCIÓN: la porción pagada con cheque (echeq propio o de terceros,
    ver `checks_de_pagos`) se separa en su propio evento, imputado al mes
    de la fecha de pago del cheque -- ver `partes_por_fecha`. Para eso hace
    falta `invoice_payments_widget` (desglose por pago de cuánto se aplicó
    a esta factura) y leer los cheques colgados de cada account.payment
    involucrado.
    """
    domain = [
        ["state", "=", "posted"],
        ["date", ">=", fecha_desde],
        ["x_studio_costo_tipo", "!=", False],
        ["move_type", "in", ["in_invoice", "in_refund"]],
    ]
    campos = [
        "date", "amount_total_signed", "amount_residual_signed", "move_type",
        "x_studio_costo_tipo", "x_studio_sub_tipo_costo_1", "name", "ref", "partner_id", "journal_id",
        "invoice_payments_widget",
    ]
    moves = execute("account.move", "search_read", [domain], {"fields": campos})

    payment_ids = sorted({
        item["account_payment_id"]
        for m in moves
        for item in (m.get("invoice_payments_widget") or {}).get("content") or []
        if item.get("account_payment_id") and not item.get("is_exchange")
    })
    checks_por_pago = checks_de_pagos(execute, payment_ids)

    eventos = []
    for m in moves:
        if not m["date"]:
            continue
        total_factura = abs(m["amount_total_signed"])
        pagado = total_factura - abs(m["amount_residual_signed"])
        if abs(pagado) < 1:
            continue  # nada pagado todavía -- no aporta nada, es lo correcto en base caja

        descripcion_base = descripcion_de_move(m)
        if pagado < total_factura - 1:
            descripcion_base += f" (pagado {pagado:,.0f} de {total_factura:,.0f})".replace(",", ".")

        for (fecha, tipo_cheque), monto_parte in partes_por_fecha(m, pagado, checks_por_pago, fecha_desde).items():
            monto = -monto_parte if m["move_type"] == "in_refund" else monto_parte
            descripcion = descripcion_base
            if fecha != m["date"]:
                etiqueta = {"propio": "cheque propio", "terceros": "cheque de terceros"}.get(tipo_cheque, "cheque")
                descripcion += f" (pagado con {etiqueta}, vto. {fecha})"

            eventos.append({
                "fecha": fecha,
                "monto": monto,
                "categoria": categoria_de_move(m["x_studio_costo_tipo"], m["x_studio_sub_tipo_costo_1"]),
                "sub_categoria": m["x_studio_sub_tipo_costo_1"][1] if m["x_studio_sub_tipo_costo_1"] else None,
                "descripcion": descripcion,
                "partner": partner_de_move(m),
                "journal": m["journal_id"][1] if m["journal_id"] else None,
                "id": m["id"],
                "confirmado": True,
            })
    return eventos


def traer_facturas_sin_confirmar(execute, fecha_desde: str):
    """Facturas/NC de Compras todavía en borrador (sin publicar en Odoo).

    No tienen conciliación posible (no se puede registrar un pago contra un
    borrador) -- se suma el monto total de la factura tal cual, marcado
    "confirmado": False, en vez de excluirlas de los totales.
    """
    domain = [
        ["state", "=", "draft"],
        ["date", ">=", fecha_desde],
        ["x_studio_costo_tipo", "!=", False],
        ["move_type", "in", ["in_invoice", "in_refund"]],
    ]
    campos = [
        "date", "amount_total_signed", "move_type", "x_studio_costo_tipo", "x_studio_sub_tipo_costo_1",
        "name", "ref", "partner_id", "journal_id",
    ]
    moves = execute("account.move", "search_read", [domain], {"fields": campos})

    eventos = []
    for m in moves:
        if not m["date"]:
            continue
        monto = abs(m["amount_total_signed"])
        if m["move_type"] == "in_refund":
            monto = -monto
        eventos.append({
            "fecha": m["date"],
            "monto": monto,
            "categoria": categoria_de_move(m["x_studio_costo_tipo"], m["x_studio_sub_tipo_costo_1"]),
            "sub_categoria": m["x_studio_sub_tipo_costo_1"][1] if m["x_studio_sub_tipo_costo_1"] else None,
            "descripcion": descripcion_de_move(m) + " (factura sin confirmar en Odoo)",
            "partner": partner_de_move(m),
            "journal": m["journal_id"][1] if m["journal_id"] else None,
            "id": m["id"],
            "confirmado": False,
        })
    return eventos


def cargar_ingresos_manuales():
    return db.cargar_ingresos_manuales()


def cargar_ingresos_extraordinarios():
    return db.cargar_ingresos_extraordinarios()


def cargar_saldo_inicial(ciclo_fiscal: str):
    return db.cargar_saldo_inicial(ciclo_fiscal)


def cargar_salida_proyectada():
    return db.cargar_salida_proyectada()


def cargar_impuestos_manuales():
    return db.cargar_impuestos_manuales()


def eventos_de_impuestos_manuales(impuestos_manuales: list) -> list:
    """Convierte los ítems de carga manual de Impuestos en eventos con la
    misma forma que los que traen traer_cash_directo/traer_pagos_de_facturas,
    para que se sumen a "Impuestos" del mes que corresponda y aparezcan en
    el detalle/drilldown igual que cualquier otro asiento (sin link a Odoo,
    ver journal="Carga manual" en el dashboard)."""
    return [
        {
            "fecha": f"{item['mes']}-01",
            "monto": item["monto"],
            "categoria": "Impuestos",
            "sub_categoria": item["sub_categoria"],
            "descripcion": item.get("descripcion") or item["sub_categoria"],
            "partner": item["sub_categoria"],
            "journal": "Carga manual",
            "id": f"manual-{item['id']}",
            "confirmado": True,
        }
        for item in impuestos_manuales
    ]


def promedios_por_categoria(por_mes: dict, meses_reales: list) -> dict:
    """Promedio de salida de cada categoría sobre los últimos N meses reales."""
    base = meses_reales[-MESES_PROMEDIO_PROYECCION:]
    promedios = {}
    for cat in CATEGORIAS_ORDEN:
        valores = [por_mes.get(mes, {}).get(cat, 0) for mes in base]
        promedios[cat] = sum(valores) / len(valores) if valores else 0
    return promedios


def promedio_ingreso_operativo(ingresos_manuales: dict, meses_reales: list):
    """Promedio del ingreso operativo cargado a mano sobre los últimos N meses reales con dato."""
    base = meses_reales[-MESES_PROMEDIO_PROYECCION:]
    valores = [ingresos_manuales[mes] for mes in base if ingresos_manuales.get(mes) is not None]
    return sum(valores) / len(valores) if valores else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ciclo", help="Forzar un ciclo fiscal puntual, ej. 2025-2026")
    args = parser.parse_args()

    ciclo = args.ciclo or ciclo_fiscal_actual()
    fecha_desde = inicio_de_ciclo(ciclo)
    print(f"[info] Ciclo fiscal: {ciclo} (desde {fecha_desde}, por fecha de documento)")

    execute, odoo_url = conectar()
    eventos = (
        traer_cash_directo(execute, fecha_desde)
        + traer_pagos_de_facturas(execute, fecha_desde)
        + traer_facturas_sin_confirmar(execute, fecha_desde)
        + eventos_de_impuestos_manuales(cargar_impuestos_manuales())
    )
    sin_confirmar = [ev for ev in eventos if not ev["confirmado"]]
    pendientes = {
        "cantidad_con_tipo_costo": len(sin_confirmar),
        "monto_con_tipo_costo": sum(abs(ev["monto"]) for ev in sin_confirmar),
        "detalle": [{**ev, "mes": ev["fecha"][:7]} for ev in sin_confirmar],
    }
    ingresos_manuales = cargar_ingresos_manuales()
    ingresos_extra = cargar_ingresos_extraordinarios()
    saldo_inicial, saldo_fecha = cargar_saldo_inicial(ciclo)
    if saldo_inicial is None:
        raise SystemExit(
            f"No hay saldo inicial cargado para el ciclo {ciclo} -- cargarlo en el tablero antes de correr esto."
        )
    salida_proyectada = cargar_salida_proyectada()

    por_mes = defaultdict(lambda: defaultdict(float))
    for ev in eventos:
        por_mes[ev["fecha"][:7]][ev["categoria"]] += ev["monto"]

    extra_por_mes = defaultdict(float)
    for e in ingresos_extra:
        extra_por_mes[e["fecha"][:7]] += e["monto"]

    comprometido_por_mes_cat = defaultdict(float)
    descripcion_comprometido = defaultdict(list)
    for e in salida_proyectada:
        clave = (e["mes"], e["categoria"])
        comprometido_por_mes_cat[clave] += e["monto"]
        descripcion_comprometido[clave].append(e.get("descripcion", ""))

    meses = meses_del_ciclo(fecha_desde)
    hoy_mes = datetime.date.today().strftime("%Y-%m")
    meses_reales = [m for m in meses if m <= hoy_mes]
    promedios_cat = promedios_por_categoria(por_mes, meses_reales)
    ingreso_prom = promedio_ingreso_operativo(ingresos_manuales, meses_reales)

    resultado = {
        "ciclo_fiscal": ciclo,
        "fecha_desde": fecha_desde,
        "generado": datetime.datetime.now().isoformat(timespec="seconds"),
        "categorias_orden": CATEGORIAS_ORDEN,
        "odoo_url": odoo_url,
        "saldo_inicial": {"valor": saldo_inicial, "fecha": saldo_fecha},
        "meses": {},
        "detalle": [{**ev, "mes": ev["fecha"][:7]} for ev in eventos],
        "borradores_pendientes": pendientes,
        "ingresos_extraordinarios": sorted(
            ({**e, "mes": e["fecha"][:7]} for e in ingresos_extra),
            key=lambda e: e["fecha"], reverse=True,
        ),
        "proyeccion_base": {
            "meses_base": meses_reales[-MESES_PROMEDIO_PROYECCION:],
            "promedios_categoria": promedios_cat,
            "ingreso_operativo_promedio": ingreso_prom,
        },
    }

    print(f"\n{'Mes':<8} {'Ingreso':>14} {'Salida':>14} {'Neto':>14} {'Saldo':>14}  ")
    print(f"{'(inicial)':<8} {'':>14} {'':>14} {'':>14} {saldo_inicial:>14,.0f}")
    saldo_acumulado = saldo_inicial
    saldo_disponible = True
    for mes in meses:
        proyectado = mes > hoy_mes
        categorias_fuente = {}

        if not proyectado:
            categorias = dict(por_mes.get(mes, {}))
            ingreso_operativo = ingresos_manuales.get(mes)
        else:
            categorias = {}
            real_del_mes = por_mes.get(mes, {})
            for cat in CATEGORIAS_ORDEN:
                clave = (mes, cat)
                real_floor = real_del_mes.get(cat, 0)
                if clave in comprometido_por_mes_cat:
                    base = comprometido_por_mes_cat[clave]
                    fuente = "comprometido"
                else:
                    base = promedios_cat[cat]
                    fuente = "simulado"
                categorias[cat] = base + real_floor
                categorias_fuente[cat] = f"{fuente}+real" if real_floor else fuente
            if ingresos_manuales.get(mes) is not None:
                ingreso_operativo = ingresos_manuales[mes]
                fuente_ingreso = "manual"
            else:
                # A pedido del usuario (2026-12-07): el ingreso futuro NO se
                # proyecta como promedio (a diferencia de las categorías de
                # costo, que sí se simulan) -- sin carga manual, queda
                # "sin dato" en vez de inventar un número.
                ingreso_operativo = None
                fuente_ingreso = None

        salida = sum(categorias.values())
        ingreso_extra = extra_por_mes.get(mes, 0)
        ingreso = (ingreso_operativo + ingreso_extra) if ingreso_operativo is not None else None
        neto = (ingreso - salida) if ingreso is not None else None
        if neto is None:
            saldo_disponible = False
        if saldo_disponible:
            saldo_acumulado += neto
            saldo_mes = saldo_acumulado
        else:
            saldo_mes = None

        resultado["meses"][mes] = {
            "ingreso": ingreso,
            "ingreso_operativo": ingreso_operativo,
            "ingreso_extra": ingreso_extra,
            "salida": salida,
            "neto": neto,
            "saldo": saldo_mes,
            "categorias": categorias,
            "proyectado": proyectado,
        }
        if proyectado:
            resultado["meses"][mes]["categorias_fuente"] = categorias_fuente
            resultado["meses"][mes]["ingreso_fuente"] = fuente_ingreso if ingreso_operativo is not None else None

        ingreso_str = f"{ingreso:,.0f}" if ingreso is not None else "sin dato"
        neto_str = f"{neto:,.0f}" if neto is not None else "--"
        saldo_str = f"{saldo_mes:,.0f}" if saldo_mes is not None else "sin dato"
        extra_str = f" (incl. ${ingreso_extra:,.0f} extraordinario)" if ingreso_extra else ""
        marca = " [proyectado]" if proyectado else ""
        print(f"{mes:<8} {ingreso_str:>14} {salida:>14,.0f} {neto_str:>14} {saldo_str:>14}{extra_str}{marca}")

    if pendientes["cantidad_con_tipo_costo"]:
        print(
            f"\n[aviso] De los totales de arriba, {pendientes['cantidad_con_tipo_costo']} asiento(s) "
            f"(total ${pendientes['monto_con_tipo_costo']:,.0f}) todavía NO están confirmados/publicados "
            f"en Odoo -- se incluyen de todos modos a pedido del usuario, revisarlos y publicarlos en Odoo."
        )

    db.guardar_snapshot("flujo", ciclo, resultado["generado"], resultado)
    print(f"\n[info] Datos escritos en la base (snapshot 'flujo', ciclo {ciclo})")


if __name__ == "__main__":
    db.init_db()
    try:
        main()
    except Exception as exc:
        db.registrar_sync("tablero_flujo_caja", "error", str(exc))
        raise
    else:
        db.registrar_sync("tablero_flujo_caja", "ok")
