"""
Capa de acceso a la base de datos SQLite del tablero.

Reemplaza los JSON de carga manual (ingresos_manuales.json,
ingresos_extraordinarios.json, saldo_inicial.json, salida_proyectada.json,
contabilidad_manual.json, retenciones_f2051.json, vep_iva_f2051.json) por
tablas reales, y los JSON de salida (datos_tablero.json,
datos_contabilidad.json) por un snapshot (blob JSON) en la tabla
`snapshots` -- esos dos siguen siendo "lo último que se calculó para este
ciclo", igual que hoy, solo que el destino es la base en vez de un archivo.
No se normalizan a columnas porque nada los consulta por SQL: el dashboard
los lee enteros, igual que hoy lee el JSON.

Sin ORM a propósito -- mismo estilo que el resto del repo (scripts planos).
"""
import contextlib
import datetime
import json
import os
import sqlite3

CARPETA = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("TABLERO_DB_PATH", os.path.join(CARPETA, "data", "tablero.db"))

MAX_INTENTOS_LOGIN = 5
BLOQUEO_MINUTOS = 15

SCHEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    creado_en TEXT NOT NULL,
    intentos_fallidos INTEGER NOT NULL DEFAULT 0,
    bloqueado_hasta TEXT
);

CREATE TABLE IF NOT EXISTS ingresos_manuales (
    mes TEXT PRIMARY KEY,
    monto REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS ingresos_extraordinarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    descripcion TEXT,
    monto REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS saldo_inicial (
    ciclo_fiscal TEXT PRIMARY KEY,
    fecha TEXT,
    saldo REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS salida_proyectada (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mes TEXT NOT NULL,
    categoria TEXT NOT NULL,
    descripcion TEXT,
    monto REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS contabilidad_manual_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mes TEXT NOT NULL,
    categoria TEXT NOT NULL,
    descripcion TEXT,
    monto REAL NOT NULL,
    creado TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS desglose_proyectado_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mes TEXT NOT NULL,
    categoria TEXT NOT NULL,
    descripcion TEXT,
    monto REAL NOT NULL,
    creado TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS impuestos_debito_credito_manual (
    mes TEXT NOT NULL,
    banco TEXT NOT NULL,
    monto REAL NOT NULL,
    PRIMARY KEY (mes, banco)
);

CREATE TABLE IF NOT EXISTS retenciones_f2051 (
    mes TEXT PRIMARY KEY,
    monto REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS vep_iva_f2051 (
    mes TEXT PRIMARY KEY,
    monto REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS impuestos_manual_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mes TEXT NOT NULL,
    sub_categoria TEXT NOT NULL,
    descripcion TEXT,
    monto REAL NOT NULL,
    creado TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    origen TEXT NOT NULL,
    ciclo_fiscal TEXT NOT NULL,
    generado TEXT NOT NULL,
    data TEXT NOT NULL,
    UNIQUE (origen, ciclo_fiscal)
);

CREATE TABLE IF NOT EXISTS sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    script TEXT NOT NULL,
    status TEXT NOT NULL,
    mensaje TEXT
);
"""


def _ahora() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


@contextlib.contextmanager
def conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db():
    with conn() as c:
        c.executescript(SCHEMA)


# ---- usuarios / login ----------------------------------------------------

def crear_usuario(username: str, password_hash: str):
    with conn() as c:
        c.execute(
            "INSERT INTO usuarios (username, password_hash, creado_en) VALUES (?, ?, ?)",
            (username, password_hash, _ahora()),
        )


def obtener_usuario(username: str):
    with conn() as c:
        row = c.execute("SELECT * FROM usuarios WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None


def registrar_intento_login(username: str, exito: bool):
    """Actualiza el contador de intentos fallidos / bloqueo del usuario."""
    with conn() as c:
        if exito:
            c.execute(
                "UPDATE usuarios SET intentos_fallidos = 0, bloqueado_hasta = NULL WHERE username = ?",
                (username,),
            )
            return
        row = c.execute("SELECT intentos_fallidos FROM usuarios WHERE username = ?", (username,)).fetchone()
        if row is None:
            return
        intentos = row["intentos_fallidos"] + 1
        bloqueado_hasta = None
        if intentos >= MAX_INTENTOS_LOGIN:
            bloqueado_hasta = (
                datetime.datetime.now() + datetime.timedelta(minutes=BLOQUEO_MINUTOS)
            ).isoformat(timespec="seconds")
        c.execute(
            "UPDATE usuarios SET intentos_fallidos = ?, bloqueado_hasta = ? WHERE username = ?",
            (intentos, bloqueado_hasta, username),
        )


def usuario_bloqueado(username: str) -> bool:
    user = obtener_usuario(username)
    if not user or not user["bloqueado_hasta"]:
        return False
    return user["bloqueado_hasta"] > _ahora()


# ---- ingresos manuales -----------------------------------------------------

def cargar_ingresos_manuales() -> dict:
    with conn() as c:
        rows = c.execute("SELECT mes, monto FROM ingresos_manuales").fetchall()
        return {r["mes"]: r["monto"] for r in rows}


def guardar_ingreso_manual(mes: str, monto: float):
    with conn() as c:
        c.execute(
            "INSERT INTO ingresos_manuales (mes, monto) VALUES (?, ?) "
            "ON CONFLICT(mes) DO UPDATE SET monto = excluded.monto",
            (mes, monto),
        )


# ---- ingresos extraordinarios ----------------------------------------------

def cargar_ingresos_extraordinarios() -> list:
    with conn() as c:
        rows = c.execute(
            "SELECT id, fecha, descripcion, monto FROM ingresos_extraordinarios ORDER BY fecha"
        ).fetchall()
        return [dict(r) for r in rows]


def agregar_ingreso_extraordinario(fecha: str, descripcion: str, monto: float) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO ingresos_extraordinarios (fecha, descripcion, monto) VALUES (?, ?, ?)",
            (fecha, descripcion, monto),
        )
        return cur.lastrowid


def eliminar_ingreso_extraordinario(id_: int):
    with conn() as c:
        c.execute("DELETE FROM ingresos_extraordinarios WHERE id = ?", (id_,))


# ---- saldo inicial (por ciclo fiscal) --------------------------------------

def cargar_saldo_inicial(ciclo_fiscal: str):
    with conn() as c:
        row = c.execute(
            "SELECT fecha, saldo FROM saldo_inicial WHERE ciclo_fiscal = ?", (ciclo_fiscal,)
        ).fetchone()
        if row is None:
            return None, None
        return row["saldo"], row["fecha"]


def guardar_saldo_inicial(ciclo_fiscal: str, fecha: str, saldo: float):
    with conn() as c:
        c.execute(
            "INSERT INTO saldo_inicial (ciclo_fiscal, fecha, saldo) VALUES (?, ?, ?) "
            "ON CONFLICT(ciclo_fiscal) DO UPDATE SET fecha = excluded.fecha, saldo = excluded.saldo",
            (ciclo_fiscal, fecha, saldo),
        )


# ---- salida proyectada (gastos futuros comprometidos) ----------------------

def cargar_salida_proyectada(mes: str = None, categoria: str = None) -> list:
    query = "SELECT id, mes, categoria, descripcion, monto FROM salida_proyectada"
    condiciones, params = [], []
    if mes is not None:
        condiciones.append("mes = ?")
        params.append(mes)
    if categoria is not None:
        condiciones.append("categoria = ?")
        params.append(categoria)
    if condiciones:
        query += " WHERE " + " AND ".join(condiciones)
    query += " ORDER BY mes, categoria"
    with conn() as c:
        rows = c.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def agregar_salida_proyectada(mes: str, categoria: str, descripcion: str, monto: float) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO salida_proyectada (mes, categoria, descripcion, monto) VALUES (?, ?, ?, ?)",
            (mes, categoria, descripcion, monto),
        )
        return cur.lastrowid


def eliminar_salida_proyectada(id_: int):
    with conn() as c:
        c.execute("DELETE FROM salida_proyectada WHERE id = ?", (id_,))


def editar_salida_proyectada(id_: int, mes: str, categoria: str, descripcion: str, monto: float):
    with conn() as c:
        c.execute(
            "UPDATE salida_proyectada SET mes = ?, categoria = ?, descripcion = ?, monto = ? WHERE id = ?",
            (mes, categoria, descripcion, monto, id_),
        )


# ---- "Flujo de Dinero": ajuste manual a Impuestos (aditivo, cualquier mes) --
# A diferencia de salida_proyectada (que REEMPLAZA el promedio simulado de un
# mes futuro), esto se SUMA a lo que ya calculó tablero_flujo_caja.py para
# "Impuestos" en ese mes -- sirve tanto para meses ya cerrados (que no
# tienen otro mecanismo de carga manual) como para corregir un impuesto que
# el cálculo automático no capturó. Ver tablero_flujo_caja.cargar_impuestos_manuales.

def cargar_impuestos_manuales(mes: str = None) -> list:
    query = "SELECT id, mes, sub_categoria, descripcion, monto FROM impuestos_manual_items"
    params = []
    if mes is not None:
        query += " WHERE mes = ?"
        params.append(mes)
    query += " ORDER BY mes, id"
    with conn() as c:
        rows = c.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def agregar_impuesto_manual(mes: str, sub_categoria: str, descripcion: str, monto: float) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO impuestos_manual_items (mes, sub_categoria, descripcion, monto, creado) VALUES (?, ?, ?, ?, ?)",
            (mes, sub_categoria, descripcion, monto, _ahora()),
        )
        return cur.lastrowid


def eliminar_impuesto_manual(id_: int):
    with conn() as c:
        c.execute("DELETE FROM impuestos_manual_items WHERE id = ?", (id_,))


# ---- Contabilidad: ítems de carga manual directo en el tablero -------------
# (categoria hoy es siempre "Otros Gastos" -- CATEGORIAS_CONTABILIDAD_MANUAL
# en app.py -- pero se deja genérico por si se habilita otra categoría más
# adelante).

def cargar_contabilidad_manual_items(mes: str = None, categoria: str = None) -> list:
    query = "SELECT id, mes, categoria, descripcion, monto, creado FROM contabilidad_manual_items"
    condiciones, params = [], []
    if mes is not None:
        condiciones.append("mes = ?")
        params.append(mes)
    if categoria is not None:
        condiciones.append("categoria = ?")
        params.append(categoria)
    if condiciones:
        query += " WHERE " + " AND ".join(condiciones)
    query += " ORDER BY mes, id"
    with conn() as c:
        rows = c.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def cargar_contabilidad_manual_por_mes(categoria: str) -> dict:
    """{mes: total} para una categoría -- solo meses con al menos un ítem cargado."""
    with conn() as c:
        rows = c.execute(
            "SELECT mes, SUM(monto) AS total FROM contabilidad_manual_items WHERE categoria = ? GROUP BY mes",
            (categoria,),
        ).fetchall()
        return {r["mes"]: r["total"] for r in rows}


def agregar_contabilidad_manual_item(mes: str, categoria: str, descripcion: str, monto: float) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO contabilidad_manual_items (mes, categoria, descripcion, monto, creado) VALUES (?, ?, ?, ?, ?)",
            (mes, categoria, descripcion, monto, _ahora()),
        )
        return cur.lastrowid


def eliminar_contabilidad_manual_item(id_: int):
    with conn() as c:
        c.execute("DELETE FROM contabilidad_manual_items WHERE id = ?", (id_,))


# ---- "Flujo de Dinero": desglose de gasto proyectado (overlay del navegador) ----
# Ad hoc, por mes+categoría -- se suma en el navegador sobre el promedio
# simulado (nunca sobre un "comprometido" de `salida_proyectada`, ver
# `estaFijadoPorComprometido` en el dashboard). A propósito NO lo lee
# `tablero_flujo_caja.py` -- es solo una ayuda visual para cargar gastos
# puntuales sin tener que formalizarlos todavía como comprometidos.

def cargar_desglose_proyectado(mes: str = None, categoria: str = None) -> list:
    query = "SELECT id, mes, categoria, descripcion, monto, creado FROM desglose_proyectado_items"
    condiciones, params = [], []
    if mes is not None:
        condiciones.append("mes = ?")
        params.append(mes)
    if categoria is not None:
        condiciones.append("categoria = ?")
        params.append(categoria)
    if condiciones:
        query += " WHERE " + " AND ".join(condiciones)
    query += " ORDER BY mes, id"
    with conn() as c:
        rows = c.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def agregar_desglose_proyectado(mes: str, categoria: str, descripcion: str, monto: float) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO desglose_proyectado_items (mes, categoria, descripcion, monto, creado) VALUES (?, ?, ?, ?, ?)",
            (mes, categoria, descripcion, monto, _ahora()),
        )
        return cur.lastrowid


def eliminar_desglose_proyectado(id_: int):
    with conn() as c:
        c.execute("DELETE FROM desglose_proyectado_items WHERE id = ?", (id_,))


# ---- Contabilidad: "Impuestos al Débito y Crédito" (por banco) -------------

def cargar_impuestos_debito_credito_por_mes() -> dict:
    """{mes: total}."""
    with conn() as c:
        rows = c.execute(
            "SELECT mes, SUM(monto) AS total FROM impuestos_debito_credito_manual GROUP BY mes"
        ).fetchall()
        return {r["mes"]: r["total"] for r in rows}


def cargar_impuestos_debito_credito_detalle() -> dict:
    """{mes: {banco: monto}} -- para el tooltip."""
    with conn() as c:
        rows = c.execute(
            "SELECT mes, banco, monto FROM impuestos_debito_credito_manual ORDER BY mes, banco"
        ).fetchall()
        detalle = {}
        for r in rows:
            detalle.setdefault(r["mes"], {})[r["banco"]] = r["monto"]
        return detalle


def guardar_impuesto_debito_credito(mes: str, banco: str, monto: float):
    with conn() as c:
        c.execute(
            "INSERT INTO impuestos_debito_credito_manual (mes, banco, monto) VALUES (?, ?, ?) "
            "ON CONFLICT(mes, banco) DO UPDATE SET monto = excluded.monto",
            (mes, banco, monto),
        )


def eliminar_impuesto_debito_credito(mes: str, banco: str):
    with conn() as c:
        c.execute(
            "DELETE FROM impuestos_debito_credito_manual WHERE mes = ? AND banco = ?", (mes, banco)
        )


# ---- Contabilidad: F.2051 (VEP IVA / Retenciones) --------------------------

def cargar_retenciones_f2051() -> dict:
    with conn() as c:
        rows = c.execute("SELECT mes, monto FROM retenciones_f2051").fetchall()
        return {r["mes"]: r["monto"] for r in rows}


def guardar_retencion_f2051(mes: str, monto: float):
    with conn() as c:
        c.execute(
            "INSERT INTO retenciones_f2051 (mes, monto) VALUES (?, ?) "
            "ON CONFLICT(mes) DO UPDATE SET monto = excluded.monto",
            (mes, monto),
        )


def cargar_vep_iva_f2051() -> dict:
    with conn() as c:
        rows = c.execute("SELECT mes, monto FROM vep_iva_f2051").fetchall()
        return {r["mes"]: r["monto"] for r in rows}


def guardar_vep_iva_f2051(mes: str, monto: float):
    with conn() as c:
        c.execute(
            "INSERT INTO vep_iva_f2051 (mes, monto) VALUES (?, ?) "
            "ON CONFLICT(mes) DO UPDATE SET monto = excluded.monto",
            (mes, monto),
        )


# ---- snapshots (salida de los scripts de sync) -----------------------------

def guardar_snapshot(origen: str, ciclo_fiscal: str, generado: str, data: dict):
    with conn() as c:
        c.execute(
            "INSERT INTO snapshots (origen, ciclo_fiscal, generado, data) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(origen, ciclo_fiscal) DO UPDATE SET generado = excluded.generado, data = excluded.data",
            (origen, ciclo_fiscal, generado, json.dumps(data, ensure_ascii=False)),
        )


def cargar_snapshot(origen: str, ciclo_fiscal: str):
    with conn() as c:
        row = c.execute(
            "SELECT data FROM snapshots WHERE origen = ? AND ciclo_fiscal = ?", (origen, ciclo_fiscal)
        ).fetchone()
        return json.loads(row["data"]) if row else None


# ---- sync_log ---------------------------------------------------------------

def registrar_sync(script: str, status: str, mensaje: str = None):
    with conn() as c:
        c.execute(
            "INSERT INTO sync_log (ts, script, status, mensaje) VALUES (?, ?, ?, ?)",
            (_ahora(), script, status, mensaje),
        )


def ultimos_sync(limit: int = 10) -> list:
    with conn() as c:
        rows = c.execute(
            "SELECT ts, script, status, mensaje FROM sync_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
