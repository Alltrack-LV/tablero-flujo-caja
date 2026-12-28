"""
Tablero de Contabilidad mensual (AllTrack SA) -- segunda pestaña del mismo
Artifact que "Flujo de Dinero", con otro recorte de categorías de egreso,
pegado a impuestos/cargas en vez del "Tipo de Costo" de Odoo.

Reusa conexión/ciclo fiscal de `tablero_flujo_caja.py`. Requiere que
`datos_tablero.json` ya exista (lee el ingreso mensual de ahí -- "Ingresos"
en Contabilidad es el mismo dato que "Flujo de Dinero", no se recalcula).

Fuentes por columna (decididas con el usuario 2026-12-04, ver
ESTADO_PROYECTO.md):

- Ingresos: igual que "Flujo de Dinero" (`datos_tablero.json`, campo
  `ingreso` por mes).
- Otros Gastos: total en pesos de TODAS las facturas del diario "Purchases"
  de cada mes (cambio 2026-12-28, a pedido del usuario -- reemplaza a las
  dos columnas que había antes: "Gastos", 100% carga manual sin ninguna
  fuente en Odoo, y "Otros Gastos", automática pero limitada a las
  facturas en USD; ahora es una sola columna automática con el total de
  gastos del mes, sin carga manual). Las facturas en pesos se suman
  directo (`amount_total_signed`, ya en moneda de la compañía); las
  facturas en USD (la única otra moneda que aparece en ese diario) se
  convierten con la cotización de `res.currency.rate` vigente al último
  día de ese mes (si el mes todavía no cerró -- ej. el actual -- se usa
  la cotización más reciente disponible, con nota aclaratoria en el
  tooltip) -- mismo criterio de conversión que ya usaba la columna vieja
  para sus facturas en USD. Ya no se excluyen las facturas con Tipo de
  Comprobante "Factura A" (hasta 2026-12-28 se excluían para que "Otros
  Gastos" fuera solo lo no documentado -- esa distinción dejó de aplicar
  porque ahora la columna es el total de gastos, no un resto). Ver
  `traer_otros_gastos` (antes `traer_otros_gastos_usd`, solo USD).
- Sueldos: diario "Otros Gastos- Dirección", Sub Tipo Costo = "Sueldos",
  tomando SOLO la primera línea de cada asiento (el resto son "Adicional"/
  reintegros que no son sueldo real -- verificado por RPC, patrón 100%
  consistente en los 27 asientos del ciclo).
- Cargas Sociales / VEP IVA / VEP IIBB / VEP Ganancias / VEP Adelanto de
  Ganancias: diario "Impuestos", filtrando por Sub Tipo Costo EXACTO
  (ver `IMPUESTOS_SUB_TIPO`). El mes se decide por
  `x_studio_periodo_fiscal` cuando es un "YYYY-MM" válido; si no hay
  período válido se usa la fecha del asiento. Si el período SÍ es válido
  pero es anterior al inicio del ciclo vigente, el VEP pertenece a un
  ciclo anterior y se EXCLUYE de Contabilidad (no se le imputa la fecha
  del asiento) -- a diferencia de "Flujo de Dinero" (que si lo hace, ahí
  importa el movimiento de caja, no el período). Corregido 2026-12-09:
  antes se le imputaba la fecha del asiento igual, lo que inflaba el
  primer mes del ciclo con impuestos de períodos previos (bug reportado
  por el usuario: IIBB de septiembre 2026 incluía por error el VEP de
  IIBB período 2026-08, pagado el 30/09 pero del ciclo anterior). Ver
  `mes_del_vep`.
  "Ganancias"/"Anticipo de Ganancias" son exactamente los Sub Tipo Costo
  de la EMPRESA -- las cargas personales de Leandro usan un Sub Tipo Costo
  totalmente distinto ("Ganancias y Bienes Pesonales", "Autónomos"), así
  que no hace falta ningún filtro adicional por partner/descripción.
  VEP IVA en particular (cambio 2026-12-07, a pedido del usuario): si el
  mes tiene entrada en `vep_iva_f2051.json`, esa pisa el valor de Odoo --
  es el "Saldo de impuesto a favor de ARCA" (última línea, neto de
  retenciones/percepciones/pagos a cuenta) del F.2051 (DJ IVA Simple) de
  ese período, fuente más confiable que el diario Impuestos de Odoo (se
  detectaron montos bien distintos entre ambas fuentes). Sin entrada ahí,
  sigue saliendo de Odoo como antes.
- Impuestos al Débito y Crédito: sin fuente confiable en Odoo (no hay
  `account.bank.statement` cargado -- 0 en toda la base -- y solo existe
  una línea suelta de $570,13 en todo el ciclo). Carga manual por ahora,
  banco por banco, hasta que se resuelva una fuente mejor.
  Desde 2026-12-07 el monto cargado sale de sumar el impuesto Ley 25413
  de los resúmenes de los 3 bancos (BBVA, Banco Pampa, ICBC); desde
  2026-12-09 se le suma también el "Importe retenido" neto de "Importe
  devuelto" del reporte propio de MercadoPago (mismo impuesto, retenido
  directamente por MercadoPago en sus operaciones). El desglose por
  fuente se guarda en `contabilidad_manual.json` bajo `"detalle"` solo
  para el tooltip (ver `construir_fuentes_mes`), no participa del
  cálculo.
- Préstamos: diario "Prestamos", reusando `traer_cash_directo` de
  `tablero_flujo_caja.py` (ya excluye el traspaso de pasivo id 3340, ver
  bug corregido 2026-12-04) y filtrando por journal == "Prestamos".
- Retenciones (columna nueva, 2026-12-09): sale de `retenciones_f2051.json`
  -- es la línea "Total de retenciones, percepciones y pagos a cuenta neto
  de restituciones" del F.2051 de cada período, la misma fuente que VEP
  IVA. Al principio se la dejó solo informativa (ese monto ya está
  descontado dentro de VEP IVA, que usa la línea siguiente del F.2051,
  "Saldo de impuesto a favor de ARCA", ya neta de retenciones), pero el
  usuario pidió explícitamente (2026-12-09, mismo día) que SÍ sume a Total
  Egresos -- queda documentado acá que esto puede leerse como un doble
  descuento (VEP IVA ya neto + Retenciones aparte), fue decisión expresa
  del usuario, no un error. Es categoría manual (como "Impuestos al Débito
  y Crédito"): sin entrada en `retenciones_f2051.json` para ese mes, queda
  "sin dato", nunca 0.
- Saldo de inicio de ciclo: el mismo `saldo_inicial.json` que usa
  "Flujo de Dinero" (mismo concepto -- caja/banco al inicio del ciclo).

Tooltips ("fuentes", 2026-12-09): cada mes real trae `fuentes` (texto por
columna, incluyendo "Ingresos") explicando de dónde sale ese número --
para "Impuestos al Débito y Crédito" es el desglose banco por banco
cuando existe, para "VEP IVA" distingue F.2051 vs. Odoo, para el resto es
la fuente fija (diario + Sub Tipo Costo). Ver `construir_fuentes_mes`.

Persistencia (migrado a SQLite, ver `db.py`): `retenciones_f2051.json` y
`vep_iva_f2051.json` mencionados en este docstring ahora son tablas en
`data/tablero.db`. El resultado ya no se escribe en
`datos_contabilidad.json`: se guarda como snapshot en la tabla `snapshots`
(origen "contabilidad"). La vieja columna manual "Gastos" guardaba sus
ítems en la tabla `contabilidad_manual_items` -- esa tabla sigue existiendo
con el historial ya cargado, pero dejó de usarse (ver columna "Otros
Gastos" arriba).

Uso:
    python contabilidad.py            -> imprime resumen y guarda el snapshot
    python contabilidad.py --ciclo 2025-2026   -> fuerza un ciclo distinto al vigente
"""
import argparse
import calendar
import datetime
import os
import re

import db
import tablero_flujo_caja as tfc

CARPETA = os.path.dirname(os.path.abspath(__file__))

CATEGORIAS_ORDEN = [
    "Otros Gastos",
    "Sueldos",
    "Cargas Sociales",
    "VEP IVA",
    "VEP IIBB",
    "VEP Ganancias",
    "VEP Adelanto Ganancias",
    "Impuestos al Debito y Credito",
    "Prestamos",
    "Retenciones",
]

# categoría Contabilidad -> Sub Tipo Costo exacto en diario "Impuestos"
IMPUESTOS_SUB_TIPO = {
    "Cargas Sociales": "Cargas Sociales Empleadores SICOSS",
    "VEP IVA": "IVA",
    "VEP IIBB": "Ingresos Brutos",
    "VEP Ganancias": "Ganancias",
    "VEP Adelanto Ganancias": "Anticipo de Ganancias",
}

# Descripción fija de la fuente, para el tooltip -- categorías que no
# cambian de fuente mes a mes (las que sí, como VEP IVA e Impuestos al
# Débito y Crédito, se arman aparte en construir_fuentes_mes).
TEXTO_MANUAL_JSON = "Carga manual (contabilidad_manual.json)"
FUENTE_FIJA = {
    # "Otros Gastos" no tiene entrada fija acá -- se arma aparte en
    # construir_fuentes_mes porque el texto depende de cuánto de ese mes
    # fue en pesos vs. en USD (ver traer_otros_gastos).
    "Sueldos": 'Diario "Otros Gastos- Dirección", Sub Tipo Costo = Sueldos (solo primera línea de cada asiento)',
    "Cargas Sociales": 'Diario "Impuestos", Sub Tipo Costo = Cargas Sociales Empleadores SICOSS',
    "VEP IIBB": 'Diario "Impuestos", Sub Tipo Costo = Ingresos Brutos',
    "VEP Ganancias": 'Diario "Impuestos", Sub Tipo Costo = Ganancias',
    "VEP Adelanto Ganancias": 'Diario "Impuestos", Sub Tipo Costo = Anticipo de Ganancias',
    "Prestamos": 'Diario "Prestamos"',
}

PERIODO_VALIDO = re.compile(r"^\d{4}-\d{2}$")


def fmt_ar(monto: float) -> str:
    """Mismo formato que fmt() en el dashboard: entero, separador de miles '.'."""
    return f"{round(monto):,}".replace(",", ".")


def construir_fuentes_mes(mes: str, vep_iva_f2051: dict, detalle: dict, otros_gastos: dict, retenciones_f2051: dict) -> dict:
    """{categoria: texto de tooltip} para un mes real. 'Ingresos' incluido aparte."""
    fuentes = dict(FUENTE_FIJA)

    if mes in vep_iva_f2051:
        fuentes["VEP IVA"] = f'F.2051 (DJ IVA Simple) período {mes} — "Saldo de impuesto a favor de ARCA"'
    else:
        fuentes["VEP IVA"] = 'Diario "Impuestos", Sub Tipo Costo = IVA'

    detalle_debito_credito = detalle.get("Impuestos al Debito y Credito", {}).get(mes)
    if detalle_debito_credito:
        partes = " · ".join(f"{banco}: ${fmt_ar(monto)}" for banco, monto in detalle_debito_credito.items())
        fuentes["Impuestos al Debito y Credito"] = f"Resúmenes bancarios y MercadoPago (impuesto Ley 25413) — {partes}"
    else:
        fuentes["Impuestos al Debito y Credito"] = TEXTO_MANUAL_JSON

    og = otros_gastos.get(mes)
    if og:
        partes_og = []
        if og["monto_pesos"]:
            partes_og.append(f'${fmt_ar(og["monto_pesos"])} en pesos')
        if og["usd"]:
            etiqueta_fecha = (
                f'última cotización disponible, {og["fecha_rate"]} — el mes todavía no cerró'
                if og["aprox"] else f'cotización al {og["fecha_rate"]}'
            )
            partes_og.append(
                f'USD {fmt_ar(og["usd"])} × ${fmt_ar(og["ars_por_usd"])} ({etiqueta_fecha}) '
                f'= ${fmt_ar(og["usd"] * og["ars_por_usd"])}'
            )
        detalle_og = " + ".join(partes_og) if partes_og else "$0"
        fuentes["Otros Gastos"] = (
            f'Total de facturas del diario "Purchases": {detalle_og} = ${fmt_ar(og["monto"])} — '
            "clic para ver cada factura"
        )
    else:
        fuentes["Otros Gastos"] = (
            'Total de facturas del diario "Purchases" (pesos sumados directo, '
            "dólares convertidos a la cotización de fin de mes)"
        )

    if mes in retenciones_f2051:
        fuentes["Retenciones"] = (
            f'F.2051 (DJ IVA Simple) período {mes} — "Total de retenciones, percepciones y pagos a cuenta '
            'neto de restituciones" (nota: este monto también está descontado dentro de VEP IVA, se suma '
            'acá aparte a pedido explícito del usuario)'
        )
    else:
        fuentes["Retenciones"] = "F.2051 (DJ IVA Simple) de ese período -- todavía no está cargado en retenciones_f2051.json"

    return fuentes


def cargar_impuestos_debito_credito() -> dict:
    return db.cargar_impuestos_debito_credito_por_mes()


def cargar_ingresos_de_flujo_dinero(ciclo: str) -> dict:
    datos = db.cargar_snapshot("flujo", ciclo)
    if datos is None:
        raise SystemExit(
            f"No hay snapshot 'flujo' para el ciclo {ciclo} -- correr tablero_flujo_caja.py antes."
        )
    return {mes: info["ingreso"] for mes, info in datos["meses"].items()}


def cargar_vep_iva_f2051() -> dict:
    """{mes: monto} tomado del F.2051 de cada período -- ver docstring del
    módulo. Pisa el VEP IVA que saldría del diario Impuestos de Odoo."""
    return {k: v for k, v in db.cargar_vep_iva_f2051().items() if PERIODO_VALIDO.match(k)}


def cargar_retenciones_f2051() -> dict:
    """{mes: monto} -- "Total de retenciones, percepciones y pagos a cuenta
    neto de restituciones" del F.2051 de cada período. Solo informativo,
    ver docstring del módulo (no participa de Total Egresos)."""
    return {k: v for k, v in db.cargar_retenciones_f2051().items() if PERIODO_VALIDO.match(k)}


USD_CURRENCY_ID = 1


def traer_otros_gastos(execute, fecha_desde: str) -> dict:
    """{mes: {"monto": ARS total, "monto_pesos": ARS de facturas en pesos,
    "usd": USD de facturas en dólares (positivo), "ars_por_usd": cotización
    usada para esa porción, "fecha_rate": "YYYY-MM-DD", "aprox": bool,
    "items": [...]}} -- total en pesos de TODAS las facturas del diario
    "Purchases" de cada mes (cambio 2026-12-28, ver docstring del módulo):
    las facturas en pesos se suman directo (`amount_total_signed`, ya en
    moneda de la compañía); las facturas en USD (la única otra moneda que
    aparece en ese diario) se convierten con la cotización de
    `res.currency.rate` vigente al último día de ese mes. `aprox`=True
    cuando ese mes todavía no cerró y se usó la cotización más reciente
    disponible en lugar de la del último día calendario (si ese mes no
    tiene ninguna factura en USD, `usd`/`ars_por_usd`/`fecha_rate` quedan
    en 0/None y `aprox` en False -- no hay nada que convertir). `items` es
    el detalle factura por factura (mismo formato que los eventos de
    `tablero_flujo_caja.traer_cash_directo`, ver JS `renderItemRow`) --
    cada ítem en USD trae además su monto en dólares bajo `"usd"`.

    Hasta 2026-12-28 esta función (entonces `traer_otros_gastos_usd`) solo
    tomaba las facturas en USD y excluía las de Tipo de Comprobante
    "Factura A" -- ver docstring del módulo, esa distinción dejó de
    aplicar a pedido del usuario.
    """
    domain = [
        ["state", "in", ["posted", "draft"]],
        ["date", ">=", fecha_desde],
        ["journal_id.name", "=", "Purchases"],
    ]
    campos = ["date", "amount_total_signed", "amount_total_in_currency_signed", "currency_id",
              "partner_id", "ref", "name", "state"]
    moves = execute("account.move", "search_read", [domain], {"fields": campos})
    por_mes = {}
    for m in moves:
        mes = m["date"][:7]
        por_mes.setdefault(mes, []).append(m)

    rates_raw = execute(
        "res.currency.rate", "search_read",
        [[["currency_id", "=", USD_CURRENCY_ID]]],
        {"fields": ["name", "rate"], "order": "name asc"},
    )
    rates = [(r["name"], r["rate"]) for r in rates_raw]

    resultado = {}
    for mes, moves_mes in por_mes.items():
        anio, mes_num = int(mes[:4]), int(mes[5:7])
        ultimo_dia = calendar.monthrange(anio, mes_num)[1]
        limite = f"{anio:04d}-{mes_num:02d}-{ultimo_dia:02d}"
        candidatos = [(n, r) for n, r in rates if n <= limite]
        fecha_rate, ars_por_usd = (None, None)
        if candidatos:
            fecha_rate, rate = candidatos[-1]
            ars_por_usd = 1 / rate

        total_pesos = 0.0
        total_usd = 0.0
        items = []
        for m in moves_mes:
            es_usd = bool(m["currency_id"]) and m["currency_id"][0] == USD_CURRENCY_ID
            if es_usd:
                if ars_por_usd is None:
                    continue  # sin cotización disponible para este mes -- no debería pasar
                usd_item = m["amount_total_in_currency_signed"]
                monto_item = usd_item * ars_por_usd
                total_usd += usd_item
            else:
                monto_item = m["amount_total_signed"]
                total_pesos += monto_item
            items.append({
                "fecha": m["date"],
                "mes": mes,
                "monto": abs(monto_item),
                **({"usd": abs(usd_item)} if es_usd else {}),
                "categoria": "Otros Gastos",
                "sub_categoria": None,
                "descripcion": tfc.descripcion_de_move(m),
                "partner": tfc.partner_de_move(m),
                "journal": "Purchases",
                "id": m["id"],
                "confirmado": m["state"] == "posted",
            })

        resultado[mes] = {
            "monto": abs(total_pesos + total_usd * (ars_por_usd or 0)),
            "monto_pesos": abs(total_pesos),
            "usd": abs(total_usd),
            "ars_por_usd": ars_por_usd,
            "fecha_rate": fecha_rate,
            "aprox": fecha_rate is not None and fecha_rate != limite,
            "items": items,
        }
    return resultado


def traer_sueldos_primer_renglon(execute, fecha_desde: str) -> list:
    """Diario Otros Gastos- Dirección, Sub Tipo Costo Sueldos, solo 1er renglón.

    El resto de las líneas de cada asiento son reintegros/"Adicional" que
    no son sueldo real -- ver docstring del módulo. Devuelve el detalle
    ítem por ítem (un ítem por asiento, con el nombre del empleado
    extraído del `ref` vía `tfc.partner_de_move`) para poder sumarlo por
    mes y también mostrar/filtrar por empleado en el drilldown del
    dashboard (cambio 2026-12-25, ver `[[item-level-trend]]`)."""
    domain = [
        ["state", "in", ["posted", "draft"]],
        ["date", ">=", fecha_desde],
        ["journal_id.name", "=", "Otros Gastos- Dirección"],
    ]
    campos = ["date", "x_studio_sub_tipo_costo_1", "ref", "partner_id", "name", "state"]
    moves_all = execute("account.move", "search_read", [domain], {"fields": campos})
    moves = [m for m in moves_all if m["x_studio_sub_tipo_costo_1"] and m["x_studio_sub_tipo_costo_1"][1] == "Sueldos"]
    move_ids = [m["id"] for m in moves]
    if not move_ids:
        return []

    lineas = execute("account.move.line", "search_read", [[["move_id", "in", move_ids]]],
                      {"fields": ["move_id", "debit", "credit"], "order": "move_id, id"})
    primera_por_move = {}
    for l in lineas:
        mid = l["move_id"][0]
        if mid not in primera_por_move:
            primera_por_move[mid] = l["debit"] - l["credit"]

    items = []
    for m in moves:
        mes = m["date"][:7]
        items.append({
            "fecha": m["date"],
            "mes": mes,
            "monto": primera_por_move.get(m["id"], 0),
            "categoria": "Sueldos",
            "sub_categoria": None,
            "descripcion": tfc.descripcion_de_move(m),
            "partner": tfc.partner_de_move(m),
            "journal": "Otros Gastos- Dirección",
            "id": m["id"],
            "confirmado": m["state"] == "posted",
        })
    return items


def mes_del_vep(m: dict, fecha_desde_mes: str):
    """Mes real del VEP: x_studio_periodo_fiscal si es válido.

    Si ese período es anterior al inicio del ciclo vigente, el VEP
    pertenece a un ciclo/período anterior y se excluye (return None) --
    a diferencia de "Flujo de Dinero" (que imputa la fecha del asiento
    para no "desaparecer" el evento, porque ahí importa el movimiento de
    caja), Contabilidad se organiza por período fiscal del VEP, no por
    fecha de pago. Imputarlo igual al primer mes del ciclo inflaría ese
    mes con un impuesto que no le corresponde (bug reportado 2026-12-09:
    IIBB de septiembre incluía el VEP de IIBB período 2026-08, pagado en
    septiembre pero perteneciente al ciclo anterior).

    Si no hay período válido (ningún "YYYY-MM"), se usa la fecha del
    asiento como mejor estimación -- ahí sí corresponde, porque el
    asiento ya está filtrado por `date >= fecha_desde` (dentro del ciclo).
    """
    periodo = m.get("x_studio_periodo_fiscal")
    if periodo and PERIODO_VALIDO.match(periodo):
        if periodo < fecha_desde_mes:
            return None
        return periodo
    return m["date"][:7]


def traer_impuestos_por_categoria(execute, fecha_desde: str):
    """({categoria_contabilidad: {mes: monto}}, [items]) para las 5 categorías
    de diario Impuestos. `items` trae el detalle asiento por asiento (una
    entrada por categoría de Contabilidad, no por Sub Tipo Costo de Odoo)
    para el drilldown del dashboard -- ver `[[item-level-trend]]`. Estos
    asientos en general no tienen `partner_id` (es un pago de impuesto, no
    a un proveedor puntual), así que el frontend cae a mostrar la
    descripción completa de cada uno en vez de agruparlos por entidad."""
    domain = [
        ["state", "in", ["posted", "draft"]],
        ["date", ">=", fecha_desde],
        ["journal_id.name", "=", "Impuestos"],
    ]
    campos = ["date", "amount_total_signed", "move_type", "x_studio_sub_tipo_costo_1", "x_studio_periodo_fiscal",
              "ref", "partner_id", "name", "state"]
    moves = execute("account.move", "search_read", [domain], {"fields": campos})

    fecha_desde_mes = fecha_desde[:7]
    resultado = {cat: {} for cat in IMPUESTOS_SUB_TIPO}
    sub_a_categoria = {sub: cat for cat, sub in IMPUESTOS_SUB_TIPO.items()}
    items = []

    for m in moves:
        sub = m["x_studio_sub_tipo_costo_1"][1] if m["x_studio_sub_tipo_costo_1"] else None
        cat = sub_a_categoria.get(sub)
        if cat is None:
            continue
        monto = abs(m["amount_total_signed"])
        if m["move_type"] in ("in_refund", "out_refund"):
            monto = -monto
        mes = mes_del_vep(m, fecha_desde_mes)
        if mes is None:
            continue
        resultado[cat][mes] = resultado[cat].get(mes, 0) + monto
        items.append({
            "fecha": m["date"],
            "mes": mes,
            "monto": monto,
            "categoria": cat,
            "sub_categoria": None,
            "descripcion": tfc.descripcion_de_move(m),
            "partner": tfc.partner_de_move(m),
            "journal": "Impuestos",
            "id": m["id"],
            "confirmado": m["state"] == "posted",
        })
    return resultado, items


def traer_prestamos(execute, fecha_desde: str):
    """Diario Prestamos -- reusa traer_cash_directo (ya excluye traspasos de
    pasivo). Devuelve ({mes: monto}, [items]) -- `items` son los mismos
    eventos ya armados por `traer_cash_directo` (con partner/descripción),
    solo re-etiquetados con la categoría de Contabilidad ("Prestamos") en
    vez de la de "Flujo de Dinero" (ahí cae dentro de "Costos
    Financieros")."""
    eventos = tfc.traer_cash_directo(execute, fecha_desde)
    por_mes = {}
    items = []
    for ev in eventos:
        if ev["journal"] != "Prestamos":
            continue
        mes = ev["fecha"][:7]
        por_mes[mes] = por_mes.get(mes, 0) + ev["monto"]
        items.append({**ev, "mes": mes, "categoria": "Prestamos"})
    return por_mes, items


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ciclo", help="Forzar un ciclo fiscal puntual, ej. 2025-2026")
    args = parser.parse_args()

    ciclo = args.ciclo or tfc.ciclo_fiscal_actual()
    fecha_desde = tfc.inicio_de_ciclo(ciclo)
    print(f"[info] Ciclo fiscal: {ciclo} (desde {fecha_desde})")

    execute, odoo_url = tfc.conectar()

    impuestos_debito_credito = cargar_impuestos_debito_credito()
    detalle_manual = {"Impuestos al Debito y Credito": db.cargar_impuestos_debito_credito_detalle()}
    ingresos = cargar_ingresos_de_flujo_dinero(ciclo)
    saldo_inicial, saldo_fecha = tfc.cargar_saldo_inicial(ciclo)
    if saldo_inicial is None:
        raise SystemExit(
            f"No hay saldo inicial cargado para el ciclo {ciclo} -- cargarlo en el tablero antes de correr esto."
        )

    otros_gastos = traer_otros_gastos(execute, fecha_desde)
    sueldos_items = traer_sueldos_primer_renglon(execute, fecha_desde)
    sueldos_por_mes = {}
    for it in sueldos_items:
        sueldos_por_mes[it["mes"]] = sueldos_por_mes.get(it["mes"], 0) + it["monto"]
    impuestos_por_categoria, impuestos_items = traer_impuestos_por_categoria(execute, fecha_desde)
    prestamos_por_mes, prestamos_items = traer_prestamos(execute, fecha_desde)

    por_categoria = {
        "Otros Gastos": {mes: v["monto"] for mes, v in otros_gastos.items()},
        "Sueldos": sueldos_por_mes,
        "Impuestos al Debito y Credito": impuestos_debito_credito,
        "Prestamos": prestamos_por_mes,
    }
    por_categoria.update(impuestos_por_categoria)
    detalle_contabilidad = (
        [it for v in otros_gastos.values() for it in v["items"]]
        + sueldos_items
        + prestamos_items
        + impuestos_items
    )
    vep_iva_f2051 = cargar_vep_iva_f2051()
    if vep_iva_f2051:
        por_categoria["VEP IVA"] = {**por_categoria["VEP IVA"], **vep_iva_f2051}
    retenciones_f2051 = cargar_retenciones_f2051()
    por_categoria["Retenciones"] = retenciones_f2051

    meses = tfc.meses_del_ciclo(fecha_desde)
    hoy_mes = datetime.date.today().strftime("%Y-%m")
    resultado = {
        "ciclo_fiscal": ciclo,
        "fecha_desde": fecha_desde,
        "generado": datetime.datetime.now().isoformat(timespec="seconds"),
        "categorias_orden": CATEGORIAS_ORDEN,
        "categorias_manuales": ["Impuestos al Debito y Credito", "Retenciones"],
        "odoo_url": odoo_url,
        "saldo_inicial": {"valor": saldo_inicial, "fecha": saldo_fecha},
        "detalle": detalle_contabilidad,
        "meses": {},
    }

    print(f"\n{'Mes':<8} {'Ingreso':>14} {'Egresos':>14} {'Neto':>14} {'Saldo':>14}  ")
    print(f"{'(inicial)':<8} {'':>14} {'':>14} {'':>14} {saldo_inicial:>14,.0f}")
    saldo_acumulado = saldo_inicial
    saldo_disponible = True
    for mes in meses:
        proyectado = mes > hoy_mes
        ingreso = ingresos.get(mes)

        if proyectado:
            # Contabilidad todavía no tiene mecanismo de proyección propio
            # (a diferencia de "Flujo de Dinero") -- un mes futuro no tiene
            # egresos reales ni cargados a mano, así que mostrar un saldo
            # acumulado ahí sería inventar precisión que no existe. Se
            # reusa el ingreso ya proyectado de "Flujo de Dinero" (pedido
            # explícito del usuario) pero egresos/total/neto/saldo quedan
            # en None -- "sin dato" en el dashboard.
            egresos = {cat: None for cat in CATEGORIAS_ORDEN}
            manual_sin_dato = {cat: True for cat in resultado["categorias_manuales"]}
            total_egresos = None
            neto = None
            saldo_disponible = False
            saldo_mes = None
        else:
            egresos = {cat: por_categoria[cat].get(mes, 0) for cat in CATEGORIAS_ORDEN}
            manual_sin_dato = {
                cat: mes not in por_categoria[cat]
                for cat in resultado["categorias_manuales"]
            }
            total_egresos = sum(egresos.values())
            neto = (ingreso - total_egresos) if ingreso is not None else None
            if neto is None:
                saldo_disponible = False
            if saldo_disponible:
                saldo_acumulado += neto
                saldo_mes = saldo_acumulado
            else:
                saldo_mes = None

        fuentes = None
        ingreso_fuente_texto = None
        if not proyectado:
            fuentes = construir_fuentes_mes(mes, vep_iva_f2051, detalle_manual, otros_gastos, retenciones_f2051)
            if ingreso is not None:
                ingreso_fuente_texto = 'Igual que "Flujo de Dinero" (ingreso operativo + extraordinarios del mes, ver esa pestaña para el detalle)'

        resultado["meses"][mes] = {
            "ingreso": ingreso,
            "ingreso_fuente_texto": ingreso_fuente_texto,
            "egresos": egresos,
            "fuentes": fuentes,
            "manual_sin_dato": manual_sin_dato,
            "total_egresos": total_egresos,
            "neto": neto,
            "saldo": saldo_mes,
            "proyectado": proyectado,
        }

        ingreso_str = f"{ingreso:,.0f}" if ingreso is not None else "sin dato"
        egresos_str = f"{total_egresos:,.0f}" if total_egresos is not None else "sin dato"
        neto_str = f"{neto:,.0f}" if neto is not None else "--"
        saldo_str = f"{saldo_mes:,.0f}" if saldo_mes is not None else "sin dato"
        marca = " [sin proyección en Contabilidad]" if proyectado else ""
        print(f"{mes:<8} {ingreso_str:>14} {egresos_str:>14} {neto_str:>14} {saldo_str:>14}{marca}")

    db.guardar_snapshot("contabilidad", ciclo, resultado["generado"], resultado)
    print(f"\n[info] Datos escritos en la base (snapshot 'contabilidad', ciclo {ciclo})")


if __name__ == "__main__":
    db.init_db()
    try:
        main()
    except Exception as exc:
        db.registrar_sync("contabilidad", "error", str(exc))
        raise
    else:
        db.registrar_sync("contabilidad", "ok")
