"""
App web del tablero de flujo de caja (AllTrack SA).

Sirve el dashboard (antes un Artifact de Claude reconstruido a mano) leyendo
los snapshots de `db.py`, con login propio y botones reales para lo que
antes era "pedile a Claude que edite el JSON a mano": carga de ingreso
mensual, saldo inicial, ingresos extraordinarios, salida proyectada
("comprometido") y las categorías manuales de Contabilidad (retenciones,
VEP IVA F.2051, Impuestos al Débito y Crédito por banco). También dispara
los dos scripts de sync con Odoo a pedido ("Recalcular ahora"), además del
cron automático.

Variables de entorno requeridas:
    TABLERO_SECRET_KEY   -- clave para firmar la cookie de sesión de Flask.
"""
import calendar
import functools
import os
import subprocess
import sys

from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import db
import tablero_flujo_caja as tfc

CARPETA = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(CARPETA, ".env"))
CATEGORIAS_FLUJO = tfc.CATEGORIAS_ORDEN

app = Flask(__name__)
app.secret_key = os.environ["TABLERO_SECRET_KEY"]

db.init_db()


# ---- auth -------------------------------------------------------------

def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("username"):
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


@app.get("/login")
def login():
    return render_template("login.html", error=None)


@app.post("/login")
def login_post():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    user = db.obtener_usuario(username)

    if not user or db.usuario_bloqueado(username):
        error = "Usuario bloqueado temporalmente por demasiados intentos fallidos." if user else "Usuario o contraseña incorrectos."
        return render_template("login.html", error=error), 401

    if check_password_hash(user["password_hash"], password):
        db.registrar_intento_login(username, exito=True)
        session.clear()
        session["username"] = username
        session.permanent = True
        return redirect(request.args.get("next") or url_for("dashboard"))

    db.registrar_intento_login(username, exito=False)
    return render_template("login.html", error="Usuario o contraseña incorrectos."), 401


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---- dashboard ----------------------------------------------------------

@app.get("/")
@login_required
def dashboard():
    ciclo = tfc.ciclo_fiscal_actual()
    datos_flujo = db.cargar_snapshot("flujo", ciclo)
    datos_contabilidad = db.cargar_snapshot("contabilidad", ciclo)

    saldo_inicial_valor, saldo_inicial_fecha = db.cargar_saldo_inicial(ciclo)

    fecha_desde = tfc.inicio_de_ciclo(ciclo)
    ultimo_mes = tfc.meses_del_ciclo(fecha_desde)[-1]
    anio_fin, mes_fin = int(ultimo_mes[:4]), int(ultimo_mes[5:7])
    fecha_hasta = f"{anio_fin:04d}-{mes_fin:02d}-{calendar.monthrange(anio_fin, mes_fin)[1]:02d}"

    return render_template(
        "dashboard.html",
        ciclo=ciclo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        datos_flujo=datos_flujo,
        datos_contabilidad=datos_contabilidad,
        sin_datos=datos_flujo is None or datos_contabilidad is None,
        ultimos_sync=db.ultimos_sync(5),
        saldo_inicial_valor=saldo_inicial_valor,
        saldo_inicial_fecha=saldo_inicial_fecha,
        retenciones_f2051=sorted(db.cargar_retenciones_f2051().items()),
        vep_iva_f2051=sorted(db.cargar_vep_iva_f2051().items()),
        impuestos_debito_credito=db.cargar_impuestos_debito_credito_detalle(),
    )


@app.post("/sync")
@login_required
def sync():
    """Corre los dos scripts de sync con Odoo, igual que el cron, a pedido."""
    python = sys.executable
    for script in ("tablero_flujo_caja.py", "contabilidad.py"):
        resultado = subprocess.run(
            [python, script], cwd=CARPETA, capture_output=True, text=True, timeout=120,
        )
        if resultado.returncode != 0:
            flash(f"Error corriendo {script}: {resultado.stderr[-500:]}", "error")
            return redirect(url_for("dashboard"))
    flash("Tablero recalculado con los datos más recientes de Odoo.", "ok")
    return redirect(url_for("dashboard"))


# ---- carga manual: ingreso mensual / saldo inicial -----------------------

@app.post("/manual/ingreso_mensual")
@login_required
def manual_ingreso_mensual():
    mes = request.form["mes"]
    monto = float(request.form["monto"])
    db.guardar_ingreso_manual(mes, monto)
    flash(f"Ingreso de {mes} guardado. Tocá \"Recalcular ahora\" para verlo reflejado.", "ok")
    return redirect(url_for("dashboard"))


@app.post("/manual/saldo_inicial")
@login_required
def manual_saldo_inicial():
    ciclo = tfc.ciclo_fiscal_actual()
    fecha = request.form["fecha"]
    monto = float(request.form["monto"])
    db.guardar_saldo_inicial(ciclo, fecha, monto)
    flash(f"Saldo inicial del ciclo {ciclo} guardado.", "ok")
    return redirect(url_for("dashboard"))


# ---- carga manual: Contabilidad (retenciones / VEP IVA / débito-crédito) --

@app.post("/manual/retenciones_f2051")
@login_required
def manual_retenciones_f2051():
    mes = request.form["mes"]
    monto = float(request.form["monto"])
    db.guardar_retencion_f2051(mes, monto)
    flash(f"Retenciones F.2051 de {mes} guardadas.", "ok")
    return redirect(url_for("dashboard"))


@app.post("/manual/vep_iva_f2051")
@login_required
def manual_vep_iva_f2051():
    mes = request.form["mes"]
    monto = float(request.form["monto"])
    db.guardar_vep_iva_f2051(mes, monto)
    flash(f"VEP IVA F.2051 de {mes} guardado.", "ok")
    return redirect(url_for("dashboard"))


@app.post("/manual/impuesto_debito_credito")
@login_required
def manual_impuesto_debito_credito():
    mes = request.form["mes"]
    banco = request.form["banco"].strip()
    monto = float(request.form["monto"])
    db.guardar_impuesto_debito_credito(mes, banco, monto)
    flash(f"Impuesto al Débito y Crédito ({banco}, {mes}) guardado.", "ok")
    return redirect(url_for("dashboard"))


@app.post("/manual/impuesto_debito_credito/eliminar")
@login_required
def manual_impuesto_debito_credito_eliminar():
    mes = request.form["mes"]
    banco = request.form["banco"]
    db.eliminar_impuesto_debito_credito(mes, banco)
    flash("Fila de Impuesto al Débito y Crédito eliminada.", "ok")
    return redirect(url_for("dashboard"))


# ---- API usada por el JS del dashboard (reemplaza la DB del Artifact) ----

def _item_a_dict(item):
    return {"id": item["id"], "mes": item["mes"], "categoria": item["categoria"],
            "descripcion": item["descripcion"], "monto": item["monto"]}


@app.get("/api/desglose_proyectado")
@login_required
def api_desglose_proyectado_get():
    items = db.cargar_desglose_proyectado(request.args.get("mes"), request.args.get("categoria"))
    return [_item_a_dict(it) for it in items]


@app.post("/api/desglose_proyectado")
@login_required
def api_desglose_proyectado_post():
    data = request.get_json(force=True)
    id_ = db.agregar_desglose_proyectado(data["mes"], data["categoria"], data.get("descripcion", ""), float(data["monto"]))
    return {"id": id_}, 201


@app.delete("/api/desglose_proyectado/<int:id_>")
@login_required
def api_desglose_proyectado_delete(id_):
    db.eliminar_desglose_proyectado(id_)
    return "", 204


# ---- API: carga manual de Contabilidad (hoy solo "Otros Gastos") --------

CATEGORIAS_CONTABILIDAD_MANUAL = ["Otros Gastos"]


@app.get("/api/contabilidad_manual")
@login_required
def api_contabilidad_manual_get():
    items = db.cargar_contabilidad_manual_items(request.args.get("mes"), request.args.get("categoria"))
    return [_item_a_dict(it) for it in items]


@app.post("/api/contabilidad_manual")
@login_required
def api_contabilidad_manual_post():
    data = request.get_json(force=True)
    categoria = data["categoria"]
    if categoria not in CATEGORIAS_CONTABILIDAD_MANUAL:
        abort(400)
    id_ = db.agregar_contabilidad_manual_item(data["mes"], categoria, data.get("descripcion", ""), float(data["monto"]))
    return {"id": id_}, 201


@app.delete("/api/contabilidad_manual/<int:id_>")
@login_required
def api_contabilidad_manual_delete(id_):
    db.eliminar_contabilidad_manual_item(id_)
    return "", 204


@app.get("/api/ingreso_extra")
@login_required
def api_ingreso_extra_get():
    items = db.cargar_ingresos_extraordinarios()
    mes = request.args.get("mes")
    if mes:
        items = [it for it in items if it["fecha"][:7] == mes]
    return items


@app.post("/api/ingreso_extra")
@login_required
def api_ingreso_extra_post():
    data = request.get_json(force=True)
    id_ = db.agregar_ingreso_extraordinario(data["fecha"], data.get("descripcion", ""), float(data["monto"]))
    return {"id": id_}, 201


@app.delete("/api/ingreso_extra/<int:id_>")
@login_required
def api_ingreso_extra_delete(id_):
    db.eliminar_ingreso_extraordinario(id_)
    return "", 204


@app.get("/api/salida_proyectada")
@login_required
def api_salida_proyectada_get():
    items = db.cargar_salida_proyectada(request.args.get("mes"), request.args.get("categoria"))
    return [_item_a_dict(it) for it in items]


@app.post("/api/salida_proyectada")
@login_required
def api_salida_proyectada_post():
    data = request.get_json(force=True)
    categoria = data["categoria"]
    if categoria not in CATEGORIAS_FLUJO:
        abort(400)
    id_ = db.agregar_salida_proyectada(data["mes"], categoria, data.get("descripcion", ""), float(data["monto"]))
    return {"id": id_}, 201


@app.put("/api/salida_proyectada/<int:id_>")
@login_required
def api_salida_proyectada_put(id_):
    data = request.get_json(force=True)
    categoria = data["categoria"]
    if categoria not in CATEGORIAS_FLUJO:
        abort(400)
    db.editar_salida_proyectada(id_, data["mes"], categoria, data.get("descripcion", ""), float(data["monto"]))
    return "", 204


@app.delete("/api/salida_proyectada/<int:id_>")
@login_required
def api_salida_proyectada_delete(id_):
    db.eliminar_salida_proyectada(id_)
    return "", 204


if __name__ == "__main__":
    app.run(debug=True)
