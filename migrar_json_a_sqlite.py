"""
Migración one-off: carga en data/tablero.db lo que hoy está en los JSON de
carga manual, para no perder nada de lo ya cargado a mano al pasar a SQLite.

No toca `datos_tablero.json`/`datos_contabilidad.json` (son cache
regenerado, los primeros `tablero_flujo_caja.py`/`contabilidad.py` que
corran contra la DB nueva los reemplazan por su propio snapshot).

Idempotente: usa upsert para las tablas con PK natural (mes, ciclo, etc.) y
no duplica `ingresos_extraordinarios`/`salida_proyectada` si ya se corrió
antes (se fija si la tabla ya tiene filas).

Uso:
    python migrar_json_a_sqlite.py
"""
import json
import os

import db

CARPETA = os.path.dirname(os.path.abspath(__file__))


def _leer(nombre):
    ruta = os.path.join(CARPETA, nombre)
    if not os.path.exists(ruta):
        print(f"[aviso] {nombre} no existe, se omite.")
        return None
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def migrar_ingresos_manuales():
    data = _leer("ingresos_manuales.json")
    if not data:
        return
    for mes, monto in data["ingresos"].items():
        db.guardar_ingreso_manual(mes, monto)
    print(f"[ok] ingresos_manuales: {len(data['ingresos'])} meses cargados.")


def migrar_ingresos_extraordinarios():
    data = _leer("ingresos_extraordinarios.json")
    if not data:
        return
    if db.cargar_ingresos_extraordinarios():
        print("[skip] ingresos_extraordinarios: la tabla ya tiene filas, no se duplica.")
        return
    for e in data["entradas"]:
        db.agregar_ingreso_extraordinario(e["fecha"], e.get("descripcion", ""), e["monto"])
    print(f"[ok] ingresos_extraordinarios: {len(data['entradas'])} entradas cargadas.")


def migrar_saldo_inicial(ciclo_fiscal: str):
    data = _leer("saldo_inicial.json")
    if not data:
        return
    db.guardar_saldo_inicial(ciclo_fiscal, data.get("fecha"), data["saldo_inicial"])
    print(f"[ok] saldo_inicial: ${data['saldo_inicial']:,.0f} cargado para el ciclo {ciclo_fiscal}.")


def migrar_salida_proyectada():
    data = _leer("salida_proyectada.json")
    if not data:
        return
    if db.cargar_salida_proyectada():
        print("[skip] salida_proyectada: la tabla ya tiene filas, no se duplica.")
        return
    for e in data["entradas"]:
        db.agregar_salida_proyectada(e["mes"], e["categoria"], e.get("descripcion", ""), e["monto"])
    print(f"[ok] salida_proyectada: {len(data['entradas'])} entradas cargadas.")


def migrar_contabilidad_manual():
    data = _leer("contabilidad_manual.json")
    if not data:
        return
    gastos = data.get("Gastos", {})
    if gastos:
        if db.cargar_contabilidad_manual_items(categoria="Gastos"):
            print("[skip] contabilidad_manual_items (Gastos): la tabla ya tiene filas, no se duplica.")
        else:
            for mes, monto in gastos.items():
                db.agregar_contabilidad_manual_item(mes, "Gastos", "Migrado desde contabilidad_manual.json", monto)
            print(f"[ok] contabilidad_manual_items (Gastos): {len(gastos)} meses migrados como 1 ítem c/u.")
    else:
        print("[info] contabilidad_manual.json: 'Gastos' está vacío, nada que migrar.")

    detalle_bancos = data.get("detalle", {}).get("Impuestos al Debito y Credito", {})
    if detalle_bancos:
        n = 0
        for mes, bancos in detalle_bancos.items():
            for banco, monto in bancos.items():
                db.guardar_impuesto_debito_credito(mes, banco, monto)
                n += 1
        print(f"[ok] impuestos_debito_credito_manual: {n} filas (mes+banco) cargadas.")
    else:
        # sin detalle por banco -- cargar el total directo bajo banco "Total"
        total = data.get("Impuestos al Debito y Credito", {})
        for mes, monto in total.items():
            db.guardar_impuesto_debito_credito(mes, "Total", monto)
        if total:
            print(f"[ok] impuestos_debito_credito_manual: {len(total)} meses cargados (sin desglose por banco).")


def migrar_retenciones_f2051():
    data = _leer("retenciones_f2051.json")
    if not data:
        return
    n = 0
    for mes, monto in data.items():
        if mes == "_nota":
            continue
        db.guardar_retencion_f2051(mes, monto)
        n += 1
    print(f"[ok] retenciones_f2051: {n} meses cargados.")


def migrar_vep_iva_f2051():
    data = _leer("vep_iva_f2051.json")
    if not data:
        return
    n = 0
    for mes, monto in data.items():
        if mes == "_nota":
            continue
        db.guardar_vep_iva_f2051(mes, monto)
        n += 1
    print(f"[ok] vep_iva_f2051: {n} meses cargados.")


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--ciclo", required=True,
        help="Ciclo fiscal al que corresponde el saldo_inicial.json actual, ej. 2026-2027",
    )
    args = parser.parse_args()

    db.init_db()
    migrar_ingresos_manuales()
    migrar_ingresos_extraordinarios()
    migrar_saldo_inicial(args.ciclo)
    migrar_salida_proyectada()
    migrar_contabilidad_manual()
    migrar_retenciones_f2051()
    migrar_vep_iva_f2051()
    print("\n[info] Migración terminada.")


if __name__ == "__main__":
    main()
