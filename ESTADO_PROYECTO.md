# Estado del proyecto — Tablero de flujo de caja mensual (Odoo AllTrack SA)

> Este archivo es el punto de partida para retomar el trabajo en cualquier PC.
> Leerlo al inicio de una sesión nueva antes de pedirle contexto al usuario.
> Actualizarlo (sobre todo "Historial" y "Próximos pasos") cada vez que se
> hace un cambio relevante.

## Qué es esto

El Artifact (dashboard HTML) tiene **dos pestañas**, cada una un tablero
mensual distinto, para no mezclarlos:

1. **"Flujo de Dinero"** (nombre fijado por el usuario, cambio 2026-12-04;
   antes no tenía nombre propio, era simplemente "el tablero/dashboard") —
   entrada de dinero vs. salida de dinero, con la salida discriminada por
   **Tipo de Costo** (Costo Directo, Costos Operativos, Sueldos, Proyectos,
   Bienes de Uso, Impuestos, Costos Financieros, Costos Extraordinarios),
   más saldo acumulado y proyección a fin de ciclo. Es el tablero original,
   descripto en el resto de este documento salvo que se diga lo contrario.
2. **"Contabilidad"** (agregado 2026-12-04, ver sección dedicada más abajo)
   — otra vista mensual, con categorías de egreso distintas (más orientadas
   a impuestos/cargas que a Tipo de Costo de Odoo). Por ahora es solo
   estructura, sin datos reales.

Ambas pestañas viven en el **mismo Artifact publicado** (mismo link) — no
son dos artifacts separados, es navegación por pestañas dentro de la misma
página.

El tablero "Flujo de Dinero" es: entrada de dinero vs. salida de dinero,
con la salida discriminada por **Tipo de Costo** (Costo Directo,
Costos Operativos, Sueldos, Proyectos, Bienes de Uso, Impuestos, Costos
Financieros, Costos Extraordinarios). El **mes** de cada asiento es siempre
la fecha del documento en Odoo (fecha de la factura/asiento), nunca la
fecha en que se terminó de pagar (ver "Fecha de factura vs. fecha de pago"
más abajo); el **monto** es lo efectivamente pagado hasta hoy, no lo
facturado (ver "Base caja vs. facturado"). Arranca siempre en el inicio
del **ciclo fiscal vigente** de la empresa (01/09–31/08) — un documento
con fecha anterior a eso queda afuera aunque se termine de pagar dentro
del ciclo vigente.

Decisión del usuario (sesión 2026-11-26): el tablero vive **fuera de Odoo**,
como script Python que se conecta por XML-RPC (mismo patrón que
`../impuestos/cargar_veps.py`) y vuelca el resultado a un dashboard HTML
(Artifact de Claude). No se tocó nada en Odoo — es 100% lectura.

### Base caja vs. facturado (cambio 2026-11-26)

La primera versión usaba `amount_total` de cada asiento tipado, lo cual para
las facturas de **Compras** es lo FACTURADO, no lo pagado. El usuario
preguntó explícitamente por este punto y se verificó contra datos reales:
sobre 320 facturas tipadas del ciclo, 30 no tenían ningún pago y 6 estaban
pagadas solo parcialmente — con la versión vieja, una factura de $694.237 con
apenas $3.977 pagados se contaba **entera** como salida del mes de la
factura.

Se cambió a **base caja real**:
- Diarios Impuestos / Préstamos / Otros Gastos-Dirección: el asiento ya ES
  el pago (ambas líneas tocan banco/caja) — se sigue usando la fecha y
  monto del asiento tal cual.
- Diario Purchases (facturas/NC de proveedor): el monto es
  `amount_total_signed - amount_residual_signed` (lo pagado hasta hoy). Una
  factura sin pagos no aporta nada todavía.

(La primera versión de este cambio reparte cada factura pago por pago,
siguiendo `account.partial.reconcile`, e imputaba cada pago al mes real en
que salió la plata. Se simplificó más tarde — ver "Fecha de factura vs.
fecha de pago" — a un solo evento por factura, en el mes de la factura.)

### Fecha de factura vs. fecha de pago (cambio 2026-11-26, cuarta ronda)

El usuario detectó que una factura de $33.300 ("Internet Oficina 1",
Cooperativa Regional de Electricidad de General Pico) aparecía en el
tablero fechada 2026-10-09 — que no es la fecha de la factura. Se
investigó por RPC: esa factura real (`FA-A 00100-00121476`, id 1595) tiene
`date = 2026-08-04`; lo que el tablero mostraba era el asiento del banco
(`PBNK2/26-27/0008`, id 2208, fecha 2026-10-09) que Odoo generó al
reconciliar el pago — correcto según la lógica de esa versión (imputar al
mes del pago), pero no lo que el usuario quiere ver.

Decisión: el **mes** de un asiento/factura es siempre la fecha del
documento (`date` en `account.move`), nunca la fecha del pago. Esto
simplificó mucho `traer_pagos_de_facturas`: ya no hace falta leer
`account.move.line` ni `account.partial.reconcile` — solo se necesita
`amount_total_signed`/`amount_residual_signed` de la factura y su propia
fecha. Efecto secundario correcto: la factura del ejemplo (fecha agosto)
ahora queda **afuera** del tablero del ciclo 2026-2027 porque agosto es
anterior al inicio del ciclo (01/09), aunque se haya terminado de pagar en
octubre — es exactamente la regla "la contabilidad arranca cuando inicia
el ciclo vigente" aplicada a la fecha de la factura, no a la del pago.

**Bug encontrado y corregido en el mismo cambio:** ~20% de las facturas de
Compras están en **USD** (proveedores de importación, prefijo `FA-I`).
`amount_total`/`amount_residual` vienen en la moneda de la factura (USD), no
en pesos — la versión vieja sumaba el número en dólares como si fuera
pesos. Se corrigió usando siempre `amount_total_signed` /
`amount_residual_signed` (valor absoluto), que Odoo computa en moneda de
la compañía (ARS) sea cual sea la moneda de la factura original.

### Saldo de caja acumulado (cambio 2026-11-27)

El usuario pidió un "flujo de dinero" real: arrancar de un saldo inicial e
ir sumando/restando el neto (ingreso - salida) de cada mes.

- `saldo_inicial.json` — nuevo archivo, mismo patrón que
  `ingresos_manuales.json` (valor a mano, persistente). Guarda el saldo de
  caja/banco al inicio del ciclo fiscal vigente.
- El script calcula, mes a mes en orden: `saldo = saldo_anterior + (ingreso
  - salida)`. Si un mes no tiene ingreso cargado todavía ("sin dato"), el
  saldo de ese mes **y de todos los siguientes** queda en `null` — no tiene
  sentido seguir acumulando un saldo salteándose un mes desconocido. Esto
  se guarda en `resultado["meses"][mes]["saldo"]` (y también se agregó
  `"neto"` explícito, que antes solo se calculaba al imprimir).
- Dashboard: tarjeta nueva "Flujo de caja acumulado" arriba de todo (antes
  del gráfico de salida por categoría), con un gráfico de línea/área SVG
  hecho a mano (sin librerías) que corta la línea en los meses sin dato y
  muestra un aviso explicando por qué. Se agregó una 4ª stat tile "Saldo
  actual" y una columna "Saldo" en la tabla de detalle.
- Hoy (27/11) el saldo sale "sin dato" en todos los meses porque todavía no
  se cargó ningún ingreso real en `ingresos_manuales.json` — es el
  comportamiento esperado, no un bug.

El mismo 27/11 el usuario cargó el ingreso real de sep/oct/nov en
`ingresos_manuales.json` (editado a mano, con errores de sintaxis JSON —
claves sin comillas y comas en vez de `:` — que se corrigieron manteniendo
los valores) y el saldo inicial real ($226.574.862) en
`saldo_inicial.json`. Con eso el saldo acumulado a fin de noviembre dio
$327.642.825 (antes de cargar ingresos extraordinarios).

### Ingresos extraordinarios (cambio 2026-11-27, misma sesión)

El usuario pidió un lugar para registrar entradas de dinero puntuales que
no son ingreso operativo normal (ejemplo: un crédito otorgado).

- `ingresos_extraordinarios.json` — nuevo archivo, lista de
  `{"fecha", "descripcion", "monto"}` (a diferencia de
  `ingresos_manuales.json`/`saldo_inicial.json` que son un valor único, acá
  son varios eventos con su propia fecha). Vacío por default.
- Cada entrada se suma al ingreso del mes de su fecha
  (`ingreso = ingreso_operativo + ingreso_extra`). **Importante:** si el
  mes no tiene ingreso operativo cargado todavía, el ingreso total de ese
  mes sigue siendo "sin dato" aunque haya extraordinarios cargados — no
  "completan" el ingreso por sí solos, para no mostrar un número parcial
  como si fuera el total real.
- `resultado["meses"][mes]` ahora también guarda `ingreso_operativo` e
  `ingreso_extra` por separado (antes solo había `ingreso`).
- Dashboard: tarjeta nueva "Ingresos extraordinarios" (tabla simple
  fecha/descripción/monto + total + instructivo para cargar uno nuevo),
  ubicada entre el gráfico de saldo acumulado y el de salida por
  categoría. La stat tile "Ingreso total del ciclo" muestra aparte cuánto
  de eso es extraordinario cuando corresponde. A diferencia del resto del
  dashboard, estos ítems no tienen asiento en Odoo (son 100% manuales), así
  que no usan el mecanismo de desglose a pantalla completa ni el link "Ver
  en Odoo" — es una tabla simple.
- Probado con una entrada de prueba temporal (sin tocar el archivo real)
  antes de confirmar: el monto se sumó correctamente al mes de su fecha y
  el saldo se propagó bien en los meses siguientes.

### Formato: pantalla completa, 12 meses, sin gráfico de saldo (cambio 2026-11-27)

Pedido de formato del usuario, cuatro cambios:

- **Pantalla completa:** `.wrap` pasó de `max-width: 1080px` a `2200px` con
  padding responsivo (`clamp`), en vez de la franja centrada angosta de
  antes.
- **Tarjetas de resumen renombradas:** "Salida total del ciclo" →
  **"Liquidez inicio de ciclo"** (ahora muestra `saldo_inicial`, no la
  salida); "Ingreso total del ciclo" → **"Facturación total del ciclo"**
  (mismo valor, solo cambió la etiqueta). "Neto del ciclo" y "Saldo
  actual" quedaron igual.
- **Se eliminó la tarjeta/gráfico "Flujo de caja acumulado"** (el SVG de
  línea) por completo — HTML, CSS y el IIFE `buildSaldoChart` se borraron.
  El dato de saldo acumulado **no se perdió**: sigue calculándose en
  Python igual que antes y se ve en la tarjeta "Saldo actual" y en la
  columna "Saldo" de la tabla de detalle.
- **"Detalle mes a mes" ahora siempre muestra los 12 meses del ciclo**
  fiscal (sep a ago), no solo los que tienen movimientos. Se agregó
  `meses_del_ciclo(fecha_desde)` en Python que genera la lista fija de 12
  meses; `main()` itera sobre esa lista en vez de
  `set(por_mes) | set(ingresos_manuales) | ...`. (Nota: al momento de
  escribir esto el gráfico de barras todavía no se extendía a los meses
  futuros — eso cambió más tarde, ver "Proyección a fin de ciclo" abajo.)

## Proyección a fin de ciclo (cambio 2026-11-27, quinta ronda)

El usuario pidió proyectar el flujo hacia los meses futuros del ciclo
(los que vienen después del mes actual), combinando valores ya
comprometidos con una simulación del resto. Se le presentaron opciones en
el chat (de dónde salen los comprometidos, método de simulación,
granularidad) y eligió: **comprometidos a mano + promedio de los últimos
3 meses reales + posibilidad de ajustar a mano + categoría por
categoría**.

### Cómo funciona

- **Un mes es "proyectado" si `mes > hoy_mes`** (mes actual en formato
  `YYYY-MM`). Los meses ya transcurridos (incluido el mes actual, aunque
  esté incompleto) siguen usando los datos reales de Odoo, sin ningún
  cambio de comportamiento.
- Para cada mes proyectado y cada una de las 8 categorías de Tipo de
  Costo: si hay una entrada en **`salida_proyectada.json`** para esa
  combinación mes+categoría, se usa ese monto ("comprometido" — sirve
  tanto para algo ya pactado, ej. una cuota de préstamo, como para
  corregir a mano la simulación). Si no, se usa el **promedio de esa
  categoría en los últimos 3 meses reales** (`MESES_PROMEDIO_PROYECCION`
  en el código) — fuente "simulado".
- El **ingreso operativo** proyectado sale de `ingresos_manuales.json` si
  ya se cargó un supuesto para ese mes futuro (fuente "manual"), si no,
  del promedio del ingreso operativo de los últimos 3 meses reales
  (fuente "simulado"). Los **ingresos extraordinarios** futuros siguen
  saliendo únicamente de `ingresos_extraordinarios.json` con fecha futura
  — nunca se simulan.
- El saldo acumulado ahora puede llegar hasta agosto 2027 (fin de ciclo)
  en vez de cortarse en "sin dato" apenas faltaba un mes.
- Cada mes guarda `"proyectado": true/false` y, si es proyectado,
  `"categorias_fuente"` (comprometido/simulado por categoría) y
  `"ingreso_fuente"`, para que el dashboard lo distinga visualmente.

### Dashboard

- Las **stat tiles de arriba** (Facturación, Neto, Saldo actual) siguen
  calculándose **solo sobre meses reales** (`mesesReales` en JS) — no se
  mezclan con la proyección, para no hacer parecer "real" algo simulado.
- El **gráfico de barras** ahora sí muestra los 12 meses: las barras
  proyectadas tienen una textura rayada + opacidad reducida
  (`.seg-proyectado`, `repeating-linear-gradient`) y no son clickeables
  (no hay asientos reales que mostrar) — el tooltip indica "Proyectado
  (simulado)" o "Proyectado (comprometido)".
- La **tabla** marca las filas proyectadas en cursiva con fondo gris
  (`.projected-row`) y el mes con un asterisco; la fila "Total ciclo \*"
  sí suma real + proyectado (con su propio asterisco aclaratorio, son
  totales distintos de las stat tiles de arriba).
- Pie de página nuevo explicando el mecanismo y una advertencia
  específica: **si una categoría tuvo un mes en $0 por una demora de
  carga (no porque el gasto no exista), el promedio sale más bajo que el
  real** — se detectó este caso concreto con "Sueldos" en noviembre 2026
  (ver más abajo) y conviene revisarlo con `salida_proyectada.json` si
  pasa.

### Verificado

Se probó en vivo con una entrada temporal en `salida_proyectada.json`
(Costos Financieros, diciembre, $3.700.000) sin tocar el archivo real:
el promedio simulado de esa categoría/mes se reemplazó correctamente por
el valor comprometido, sin afectar otros meses ni categorías. Se verificó
en el navegador (Chrome vía MCP, con un artifact de prueba con `<title>`
bien distinto esta vez) que el gráfico, la tabla y el desglose por
Sub Tipo de Costo de los meses reales siguen funcionando sin errores de
consola.

### Caveat detectado: promedio puede subestimar por demoras de carga

Al calcular el promedio de "Sueldos" sobre sep/oct/nov, noviembre dio $0
en esa categoría (no porque no hubiera sueldos ese mes, sino porque
todavía no se habían cargado en Odoo al momento de generar el tablero) —
esto bajó el promedio simulado de Sueldos de ~$23M a ~$15,5M. Es un
comportamiento esperado de "promedio simple de los últimos 3 meses"
(literal, sin heurística de relleno), pero vale la pena que el usuario lo
sepa: si ve un promedio que no le cierra, puede corregirlo a mano en
`salida_proyectada.json`.

## Simulación de escenarios en el navegador (cambio 2026-11-27, sexta y séptima ronda)

El usuario pidió una hoja editable para probar escenarios de forma ágil
(sin tener que editar `salida_proyectada.json` y pedirle a Claude que
regenere el tablero cada vez).

**Versión inicial (sexta ronda):** solo los meses futuros eran editables;
los meses ya transcurridos se mostraban bloqueados (🔒, texto plano).

**Cambio de paradigma (séptima ronda, mismo día):** el usuario pidió
poder editar **todas** las celdas, de cualquier mes — su ejemplo
concreto: noviembre ya pasó, pero el Sub Tipo "Sueldos" de noviembre
todavía no se cargó en Odoo (ver el caveat documentado más arriba), y
necesitaba poder simular ese número YA, sin esperar a que se cargue en
Odoo. La distinción real nunca fue "mes pasado vs. futuro" sino **"esta
celda puntual ya tiene un dato real de Odoo, o no"** — eso es lo que hay
que diferenciar visualmente, no bloquear.

Diseño final:

- **Todas** las celdas (8 categorías + ingreso, los 12 meses) son
  `<input type="number">`, sin excepción.
- Por cada celda se calculan dos cosas en JS al construir la tabla:
  `defaults[mes]` (valor de partida: el real de Odoo si el mes ya pasó y
  esa categoría puntual tiene algo cargado — aunque sea en un mes
  transcurrido; si no, el valor proyectado/simulado de siempre) y
  `esReal[mes]` (si ese default es honestamente un dato que Odoo ya trajo
  — `!info.proyectado && valor > 0` — o si es simulado/vacío). Un mes
  proyectado nunca es "real" porque ahí nunca hubo un asiento.
- Clase `.real-data` (fondo gris, texto apagado) quien el input todavía
  no se tocó y su default es real. Clase `.edited` (fondo acento,
  negrita) en cuanto el valor difiere del default, sin importar si el
  default era real o simulado — una vez que el usuario lo pisa, deja de
  importar de dónde venía.
- El recálculo en cascada ahora arranca siempre de `saldoInicialVal` y
  recorre los **12 meses** (antes arrancaba de `ultimoSaldoConocido` y
  solo recorría los futuros) — si el usuario edita un mes real, el saldo
  de ESE mes en adelante también se recalcula con el valor editado.
- `localStorage` (clave `flujo_caja_sim_<ciclo>`), botón de reset y el
  resto del mecanismo (ver abajo) no cambiaron de lógica, solo se
  extendieron a los 12 meses en vez de solo los futuros.
- Se sacaron las clases ya no usadas (`sim-locked-row`, `sim-row-future`,
  el 🔒 por fila) — ya no hay filas de solo-lectura, todo es uniforme.

Deliberadamente **no** usa ninguna capability de Claude (`db`, etc.) ni
modifica archivos del proyecto — es un bloc de notas rápido en el
navegador del usuario, explicado así en el pie de la tarjeta. Si un
escenario le convence y lo quiere "oficial" (que se vea igual en
cualquier PC/sesión), el camino sigue siendo pedirle a Claude que lo
cargue en `salida_proyectada.json`/`ingresos_manuales.json` y regenere.

Probado en el navegador ambas veces (artifacts de prueba con título bien
distinto cada vez, para no repetir el incidente de la ronda 4): primero
edité Sueldos de diciembre (mes futuro) y confirmé la cascada; después,
con el nuevo paradigma, edité Sueldos de **noviembre** (mes real, celda
en blanco porque Odoo no tiene nada ahí todavía) y confirmé que
Salida/Neto/Saldo de noviembre **y de todos los meses posteriores**
recalculan correctamente, y que "Restablecer" vuelve esa celda a $0 en
blanco. Sin errores de consola en ningún caso.

## Pestaña "Contabilidad" (agregado 2026-12-04, con datos reales desde la misma sesión)

El usuario pidió un segundo tablero mensual, dentro del mismo Artifact
(como pestaña nueva, no un artifact aparte, para no mezclar la navegación
con "Flujo de Dinero") — la idea es llevar la contabilidad de la empresa
con otro recorte de categorías, más pegado a impuestos/cargas que al
"Tipo de Costo" de Odoo que usa "Flujo de Dinero".

Primero se armó solo la estructura (a pedido explícito del usuario:
"armemos primero la estructura"), y en la misma sesión, más tarde, el
usuario dio las fuentes de cada columna y se implementó completo.

Columnas de la tabla "Contabilidad" (una fila por cada uno de los 12 meses
del ciclo fiscal vigente, mismo ciclo que "Flujo de Dinero") y su fuente:

- **Ingresos** — el mismo dato que "Flujo de Dinero" (`datos_tablero.json`,
  campo `ingreso` por mes, incluye el extraordinario y, en meses futuros,
  la proyección ya simulada de ese tablero).
- **Egresos**, desglosado en 9 columnas:
  - **Gastos + Percepciones** — carga manual (`contabilidad_manual.json`).
  - **Sueldos** — diario "Otros Gastos- Dirección", Sub Tipo Costo
    "Sueldos", tomando **solo la primera línea** de cada asiento (el resto
    son "Adicional"/reintegros que no son sueldo real — verificado por RPC,
    patrón 100% consistente en los 27 asientos del ciclo: la primera línea
    por orden de creación siempre es la que dice "Sueldo <nombre>").
  - **Cargas Sociales** — diario "Impuestos", Sub Tipo Costo exacto
    "Cargas Sociales Empleadores SICOSS".
  - **VEP IVA** — diario "Impuestos", Sub Tipo Costo exacto "IVA".
  - **VEP IIBB** — diario "Impuestos", Sub Tipo Costo exacto
    "Ingresos Brutos".
  - **VEP Ganancias** — diario "Impuestos", Sub Tipo Costo exacto
    "Ganancias" (el de la EMPRESA).
  - **VEP Adelanto Ganancias** — diario "Impuestos", Sub Tipo Costo exacto
    "Anticipo de Ganancias" (empresa).
  - **Impuestos al Débito y Crédito** — sin fuente confiable en Odoo hoy
    (no hay `account.bank.statement` cargado — 0 en toda la base — y solo
    existe una línea suelta de $570,13 en todo el ciclo). Carga manual por
    ahora (`contabilidad_manual.json`), mismo mecanismo que
    "Gastos + Percepciones".
  - **Préstamos** — diario "Prestamos", reusando `traer_cash_directo` de
    `tablero_flujo_caja.py` (ya excluye el traspaso de pasivo id 3340, ver
    bug corregido arriba).
- **Total Egresos** (suma de las 9 columnas) y **Neto**
  (Ingresos − Total Egresos) — calculadas, no cargadas a mano.
- **Saldo** — arranca del mismo `saldo_inicial.json` que usa "Flujo de
  Dinero" (mismo concepto: caja/banco al inicio del ciclo) y acumula mes a
  mes igual que el otro tablero. Stat tiles "Liquidez inicio de ciclo" y
  "Saldo actual (Contabilidad)" arriba de la tabla.

### Para "Ganancias": Sub Tipo Costo ya distingue empresa vs. personal

Se verificó por RPC que no hace falta ningún filtro adicional (por
partner, por texto de descripción, etc.): las cargas **personales** de
Leandro (Ganancias, Bienes Personales, Autónomos) usan Sub Tipo Costo
**completamente distintos** — `"Ganancias y Bienes Pesonales"` (sic, typo
real en el catálogo) y `"Autónomos"` — de los de la empresa (`"Ganancias"`,
`"Anticipo de Ganancias"`). Filtrar por el nombre EXACTO del Sub Tipo Costo
ya separa limpio una cosa de la otra.

### Mes real del VEP, no mes en que se pagó

Se usa `x_studio_periodo_fiscal` (campo agregado en `../impuestos/`) como
mes de imputación cuando es un `"YYYY-MM"` válido — el VEP de un impuesto
casi siempre se paga 1-2 meses después del período que corresponde (ej.
IVA de julio pagado recién en septiembre), así que la fecha del asiento NO
es el mes correcto para esta pestaña (a diferencia de "Flujo de Dinero",
que sí usa la fecha del asiento a propósito). **Guard**: si el período
cae ANTES del inicio del ciclo vigente (pasa seguido — ej. IVA/IIBB de
julio/agosto imputándose a un ciclo que arranca en septiembre), se usa la
fecha del asiento en su lugar para no hacer "desaparecer" el evento fuera
de los 12 meses mostrados (mismo patrón que el guard de cheques anterior
al ciclo en "Flujo de Dinero"). Verificado con datos reales: el IVA
imputado a septiembre 2026 combina dos asientos con fechas de asiento
distintas (30/09 y 30/11) porque ambos tienen período real septiembre o
anterior al ciclo.

### Meses proyectados: sin inventar precisión

"Contabilidad" todavía no tiene mecanismo de proyección propio (a
diferencia de "Flujo de Dinero", que sí promedia/compromete meses
futuros). Un mes `> hoy_mes` muestra el Ingreso ya proyectado por "Flujo
de Dinero" (pedido explícito: "tomamos el dato del tablero de Flujo de
Dinero"), pero Egresos/Total/Neto/Saldo quedan en `null` ("sin dato")
en vez de mostrar `$0` — mostrar saldo acumulado ahí sería engañoso
(un ciclo entero "sin gastos" a partir de enero no es real, es que
todavía no hay mecanismo de proyección para estas 9 categorías).

### Celdas manuales sin cargar: "sin dato", no $0

`contabilidad_manual.json` arranca vacío (`{}` para ambas categorías
manuales). Cada mes guarda `manual_sin_dato: {categoria: true/false}` para
que el dashboard muestre "sin dato" (gris) en vez de "$0" cuando todavía
no se cargó nada a mano — mismo criterio que ya usa `ingresos_manuales.json`
en "Flujo de Dinero" (un mes sin dato no es lo mismo que un mes en cero).

Implementación: pestañas controladas por `switchTab(nombre)` en JS, que
alterna la clase `.hidden` entre `#tab-flujo-dinero` y `#tab-contabilidad`
(mismo mecanismo que ya usaba `#view-detail` para el drilldown) y marca
`.active` en el botón correspondiente. Todo el contenido que ya existía
(stat tiles, gráfico, ingresos extraordinarios, detalle mes a mes,
simulador, pie de página, vista de drilldown) quedó intacto dentro de
`#tab-flujo-dinero` — no se tocó su lógica ni el `DATA` embebido. Los datos
de "Contabilidad" se embeben en una constante separada,
`const DATA_CONTABILIDAD = {...}` (misma técnica que `DATA`), generada por
`contabilidad.py` → `datos_contabilidad.json`.

### Verificado

Corrido `contabilidad.py` contra producción (solo lectura) y verificado a
mano, mes por mes, que el Total Egresos de setiembre ($44.025.037) es
exactamente la suma de las 9 categorías esa fila, y que el IVA/IIBB de
setiembre combinan correctamente eventos de distintas fechas de asiento
vía `x_studio_periodo_fiscal`. Probado en el navegador (Chrome vía MCP):
ambas pestañas renderizan con datos reales, sin errores de consola de la
página (el único mensaje de consola es ruido genérico de una extensión de
Chrome, no del script), "Flujo de Dinero" sigue funcionando igual que
antes.

## Cómo está armado

- `config.local.json` — URL/DB/usuario de Odoo (sin API key).
- `tablero_flujo_caja.py` — se conecta, calcula el ciclo fiscal vigente,
  trae los asientos posteados con "Tipo de Costo" seteado desde el inicio
  del ciclo, agrupa por mes y categoría, y escribe `datos_tablero.json`.
- `ingresos_manuales.json` — **ingreso mensual a mano**, persistente
  (clave `"YYYY-MM"` → monto). Hasta que se resuelva cómo traer el ingreso
  real desde el sistema de gestión de AllTrack, este archivo es la única
  fuente de ingresos. Un mes sin entrada se muestra como "sin dato", no
  como 0.
- `saldo_inicial.json` — **saldo de caja/banco al inicio del ciclo**, a
  mano, persistente. Punto de partida del flujo acumulado (ver sección
  dedicada arriba).
- `ingresos_extraordinarios.json` — **lista de entradas de dinero
  puntuales** (créditos, aportes, etc.), a mano, persistente. Ver sección
  dedicada arriba.
- `salida_proyectada.json` — **gastos futuros comprometidos o ajustes
  manuales a la proyección**, por mes+categoría, a mano, persistente. Ver
  sección "Proyección a fin de ciclo" arriba.
- `datos_tablero.json` — salida del script (gitignored, se regenera).
- `contabilidad.py` — segundo script, pestaña "Contabilidad" (ver sección
  dedicada arriba). Reusa `conectar`/`meses_del_ciclo`/`cargar_saldo_inicial`
  de `tablero_flujo_caja.py` (import directo del módulo) y lee
  `datos_tablero.json` ya generado para el Ingreso. **Hay que correr
  `tablero_flujo_caja.py` antes** (o ya tener `datos_tablero.json` al día).
- `contabilidad_manual.json` — carga manual de "Gastos + Percepciones" e
  "Impuestos al Débito y Crédito" (clave `"YYYY-MM"` → monto por cada una).
  Arranca vacío.
- `datos_contabilidad.json` — salida de `contabilidad.py` (gitignored, se
  regenera).
- El dashboard HTML (Artifact) se reconstruye a partir de `datos_tablero.json`
  y `datos_contabilidad.json` cada vez que se le pide a Claude "actualizar
  el tablero" — no es un link que se auto-refresca solo, porque el
  navegador no puede llegar al servidor de Odoo (IP privada + requiere API
  key).

## Decisiones clave (por qué está hecho así)

1. **Por qué el campo "Tipo de Costo" (`x_studio_costo_tipo`) alcanza como
   filtro de "qué es gasto":** se verificó por RPC que ese campo **solo**
   se completa en asientos de gasto real (diarios Purchases, Impuestos,
   Préstamos, Otros Gastos-Dirección) — los movimientos de banco/caja/
   tarjeta normales (conciliaciones, transferencias) nunca lo tienen
   seteado. Filtrar por `x_studio_costo_tipo != False` separa limpio gasto
   categorizado de ruido bancario, sin tener que adivinar qué cuentas son
   "de gasto" (lo cual no funcionaría bien acá: ver punto 3).

2. **Por qué el monto usado es `amount_total_signed` del asiento, no
   `amount_total` (actualizado 2026-11-26):** en los 3 diarios "cash
   directo" (Impuestos/Préstamos/Otros Gastos-Dirección) ambos equivalen
   (= suma de débitos = suma de créditos, siempre en ARS). En Purchases
   NO son equivalentes: `amount_total` viene en la moneda de la factura
   (hay facturas en USD), mientras que `amount_total_signed` siempre está
   en moneda de la compañía (ARS). Se usa valor absoluto de
   `amount_total_signed`/`amount_residual_signed` en todos los casos.

3. **Por qué no se filtró por tipo de cuenta contable (banco/caja vs.
   gasto):** las cuentas de banco reales (BBVA, ICBC, Banco de La Pampa,
   Mercado Pago) están tipadas `asset_current` en el plan de cuentas, no
   `asset_cash` — y varios asientos de Impuestos/Préstamos tienen las DOS
   líneas sobre cuentas de banco/caja (nunca tocan una cuenta de gasto
   "de verdad"). Intentar excluir "cuentas de banco" por tipo de cuenta
   hubiera dado resultados incorrectos. Por eso el filtro es por el campo
   de negocio (`x_studio_costo_tipo`), no por naturaleza contable de la
   cuenta.

4. **"Sueldos" se separa de "Costos Operativos"** (de donde normalmente
   cuelga como Sub Tipo Costo, id 16) porque el usuario lo quiere ver como
   categoría propia — matchea con que existe un diario dedicado
   (`Otros Gastos- Dirección`, id 21, ver `../sueldos/`). La separación se
   hace por **Sub Tipo Costo = "Sueldos"**, no por diario, porque ese
   diario en la práctica ya mezcla algún gasto no salarial ("Adicional"
   en efectivo) — Sub Tipo Costo es la señal más precisa.

5. **Ingreso = placeholder manual persistente, a propósito.** El usuario
   todavía no resolvió cómo traer los ingresos reales desde "el sistema
   de gestión" (no es Odoo). Se decidió explícitamente no aproximar con
   cobros bancarios de Odoo para no mostrar un número que parezca real
   sin serlo.

6. **Por qué se avisan los borradores pendientes:** al momento de esta
   sesión había 43 asientos en borrador con Tipo de Costo asignado
   (~$47,6M) sin publicar, sobre todo en Purchases — si no se muestra ese
   aviso, el tablero puede parecer "bajo" en el mes en curso solo porque
   falta publicar facturas ya cargadas, no porque haya menos gasto real.

## Catálogo de Tipo de Costo / Sub Tipo Costo (verificado por RPC, 2026-11-26)

Las 7 categorías de Tipo de Costo en Odoo son exactamente las que pidió el
usuario (ids 1–7: Costo Directo, Costos Operativos, Bienes de Uso, Costos
Extraordinarios, Costos Financieros, Impuestos, Proyectos). El catálogo
completo de Sub Tipo Costo (75 opciones a esa fecha) no se duplica aquí —
consultarlo por RPC (`x_costo_sub_categoria`, campo
`x_studio_categoria_de_sub_categoria`) si se necesita el detalle fino.

## Migración a app web propia + SQLite (2026-12-22)

El tablero dejó de ser "script a mano + Artifact de Claude reconstruido
por sesión". Ahora es una app Flask propia, en producción en
**https://tablero.alltrack.com.ar** (servidor `136.80.75.170`, el mismo de
`C:\Proyectos\MIGRACION_SERVIDOR.md`), con login y botones reales para lo
que antes era "pedirle a Claude que edite el JSON a mano".

- **Persistencia:** todos los JSON de carga manual (`ingresos_manuales.json`,
  `ingresos_extraordinarios.json`, `saldo_inicial.json`,
  `salida_proyectada.json`, `contabilidad_manual.json`,
  `retenciones_f2051.json`, `vep_iva_f2051.json`) pasaron a tablas SQLite
  (`db.py`, archivo `data/tablero.db`, gitignored). Los JSON originales
  quedan en el repo como referencia histórica pero **ya no los lee ningún
  script** — la lógica de negocio de `tablero_flujo_caja.py`/`contabilidad.py`
  no cambió, solo la capa de persistencia. `datos_tablero.json`/
  `datos_contabilidad.json` tampoco se escriben más: el resultado de cada
  corrida se guarda como snapshot en la tabla `snapshots`.
- **App web (`app.py`):** sirve el dashboard (`templates/dashboard.html`,
  portado 1:1 del Artifact que existía hasta esa fecha) leyendo los
  snapshots, con login propio (bloqueo tras 5 intentos fallidos), botón
  "Recalcular ahora" (corre los dos scripts bajo demanda) y formularios
  reales para toda la carga manual. Las dos colecciones que antes vivían en
  la DB del Artifact (`desglose_proyectado`, `contabilidad_manual_items`)
  ahora son tablas propias (`desglose_proyectado_items`,
  `contabilidad_manual_items`), servidas por una API chica (`/api/...`).
- **Server:** `systemd` (`tablero.service`, Flask+waitress en
  `127.0.0.1:8000`) + `nginx` + certificado real de Let's Encrypt
  (`certbot --nginx`, autorenovable) + `ufw` (solo 22/80/443 abiertos). Cron
  propio cada 2hs en horario laboral (lun-vie 8-20hs) corriendo los dos
  scripts en secuencia. Repo: `Alltrack-LV/tablero-flujo-caja` (antes este
  proyecto no tenía repo git). Detalle completo del deploy en `DEPLOY.md`.
- El Artifact de Claude que existía hasta esta migración queda tal cual,
  sin borrar, pero **deja de ser la fuente oficial** — el tablero real está
  en el link de arriba.

## Cómo correrlo (local, para desarrollo)

```
cd C:\Proyectos\odoo\tablero
python tablero_flujo_caja.py
python contabilidad.py
```

Necesita la variable de entorno `ODOO_API_KEY`. Si no está seteada, reusa
automáticamente la key que ya existe en `../impuestos/config.local.json`
(misma cuenta, `leandro.velasco@alltrack.com.ar` — ver nota de seguridad
sobre esa key en `../impuestos/ESTADO_PROYECTO.md`). En el servidor de
producción la variable viene de `.env` (ver `DEPLOY.md`), no de ese archivo
vecino (no existe ahí).

`--ciclo 2025-2026` fuerza un ciclo fiscal distinto al vigente (debug/
histórico). El resultado queda en la tabla `snapshots` de
`data/tablero.db` — para verlo, levantar la app local
(`venv/bin/python wsgi.py` o `flask --app app run`) o mirar directo en
producción después de "Recalcular ahora".

## Para actualizar el ingreso mensual

Desde el 2026-12-22: formulario "Carga manual — Ingreso mensual y saldo
inicial" en el tablero (pestaña "Flujo de Dinero"), no más editar JSON a
mano.

### Asientos sin confirmar (cambio 2026-11-26, más tarde)

El usuario pidió explícitamente incluir en los totales las facturas/asientos
que todavía están en **borrador** (sin publicar) en Odoo — antes quedaban
afuera con solo un aviso. Cada evento del detalle ahora lleva un flag
`"confirmado": true/false`:

- Impuestos/Préstamos/Otros Gastos-Dirección en borrador: se suman igual
  que los publicados (fecha + monto del asiento), vía `traer_cash_directo`
  (ahora trae `state in ['posted','draft']`).
- Facturas de Compras en borrador: no tienen conciliación posible (Odoo no
  permite registrar un pago contra un borrador), así que se suma el monto
  total de la factura tal cual, vía `traer_facturas_sin_confirmar` — a
  diferencia de una factura ya publicada pero sin pagar, que correctamente
  sigue aportando $0 hasta que se pague.

El dashboard marca cada ítem "sin confirmar" con una etiqueta visible en el
desglose, y el aviso superior pasó de "no están incluidos, hay que
publicarlos" a "están incluidos, pero conviene publicarlos".

## Pago con echeq a fecha futura (cambio 2026-11-30)

El usuario pidió que, cuando una factura se paga con un echeq (cheque
propio o de terceros) cuya fecha de pago es posterior, el movimiento de
caja se impute al mes de la **fecha del cheque**, no al mes de la factura
-- ejemplo: factura pagada hoy con un cheque con vencimiento 12/01/2028,
el movimiento tiene que aparecer en enero 2028, no en el mes de la
factura ni en el de hoy.

Esto es una excepción puntual a la decisión de la sección "Fecha de
factura vs. fecha de pago" (que sigue vigente para todo lo demás): la
plata de un echeq a fecha realmente sale de la cuenta ese día, a veces
meses después de la factura, así que conviene verla en ese mes.

### Cómo se resolvió por RPC

Se investigó el modelo de echeqs de esta instancia (localización
argentina de Odoo):

- `l10n_latam.check` es el modelo de cada cheque individual, con
  `payment_date` (la fecha de pago/vencimiento del cheque) y `amount`.
- `account.payment` cuelga de ahí dos campos: `l10n_latam_new_check_ids`
  (cheques PROPIOS que emitimos para pagar, ej. un echeq a 30/60/90 días)
  y `l10n_latam_move_check_ids` (cheques DE TERCEROS que ya teníamos en
  cartera y usamos para pagarle a un proveedor, ej. un echeq que nos dio
  un cliente y se lo endosamos a otro). Importante: para los cheques de
  terceros, el campo `l10n_latam.check.payment_id` apunta al pago
  ORIGINAL en que se recibió el cheque, no al pago en que se usó para
  pagar -- por eso hay que leer los cheques por id (los ids que cuelgan
  del `account.payment`), nunca buscando por `payment_id`.
- `account.move` (la factura) tiene `invoice_payments_widget`, un campo
  calculado con el desglose exacto de cuánto se aplicó a ESA factura por
  cada pago (`account_payment_id` + `amount`) -- ya en moneda de la
  compañía. Esto evita tener que leer `account.partial.reconcile` a mano:
  si un pago cubre 2 facturas a la vez, este campo ya dice cuánto de ese
  pago fue para cada una.

### Implementación

En `tablero_flujo_caja.py`, dentro de `traer_pagos_de_facturas`:

1. `checks_de_pagos` junta, para cada `account.payment` involucrado en
   las facturas del ciclo, los cheques colgados (propios + de terceros)
   con su `payment_date`.
2. `partes_por_fecha` reparte el monto pagado de cada factura entre
   {fecha: monto}: la porción pagada con cheque se imputa a la fecha de
   pago de ese cheque (prorrateada si el pago tiene varios cheques); el
   resto (transferencia, efectivo, cheques sin fecha propia) se imputa a
   la fecha de la factura, como siempre.
3. Cada factura puede generar ahora más de un evento (antes siempre uno
   solo) -- cada porción con su propia fecha, categoría y descripción
   (la porción movida por cheque indica `"(pagado con cheque, vto. ...)"`
   en la descripción para poder distinguirla en el desglose).

### Guard importante: cheques con fecha ANTERIOR al inicio del ciclo

`meses_del_ciclo` solo genera los 12 meses del ciclo vigente hacia
adelante desde `fecha_desde`, nunca hacia atrás. Se encontraron casos
reales de facturas del ciclo pagadas en parte con un cheque de terceros
cuya fecha de pago es anterior al inicio del ciclo vigente (ej. un cheque
recibido meses atrás y usado ahora para pagar una factura nueva). Si esa
porción se imputara a la fecha real del cheque, quedaría fuera de los 12
meses mostrados y **desaparecería silenciosamente** de los totales (a
diferencia del caso simétrico hacia adelante -- cheque con vencimiento
más allá del fin del ciclo -- que queda "inerte" en `detalle` igual que
las cuotas de préstamo ya cargadas para el próximo ciclo, sin perderse,
porque ese mes sí va a existir cuando llegue). Se agregó un guard en
`partes_por_fecha`: un cheque con `payment_date < fecha_desde` NO se usa
para mover la fecha -- esa porción queda en la fecha de la factura, como
si no tuviera cheque asociado.

### Por qué la proyección de meses futuros NO usa estos eventos reales

Al principio se probó sumar estos eventos reales (echeq a fecha futura)
dentro del cálculo de meses "proyectados" (reemplazando el promedio de
`salida_proyectada.json`/promedio histórico). Se descartó: ese dato real
es apenas un piso PARCIAL (solo lo que ya tiene un cheque asignado hasta
hoy, nunca el total del mes, que todavía va a sumar facturas que ni
existen todavía) -- reemplazar el promedio por ese piso parcial hizo que
diciembre 2026 se viera **más bajo** de lo esperado (94,7M a 58,5M en la
prueba) en vez de más preciso. Se mantiene el comportamiento de siempre
para meses proyectados (comprometido > promedio); el evento real igual
queda en `detalle` sin perderse, y se va a sumar solo, correctamente, el
día que ese mes deje de ser "proyectado".

### Verificado

Probado contra datos reales del ciclo 2026-2027 por RPC antes de tocar el
script (31 de 330 facturas con algún split real que cambia de mes) y
corriendo el script ya modificado: sin errores, sin eventos con fecha
anterior a `fecha_desde` (gracias al guard), diciembre con su valor
proyectado de siempre (no contaminado por los eventos reales de echeq).
Ejemplo real verificado: factura `00104-00008440` (fecha 2026-11-27,
COOPERATIVA REGIONAL DE ELECTRICIDAD), pagada en 10 cuotas vía cheque
entre el 10/11 y el 02/12 -- la porción del 02/12 ($888.726,55) ahora
aparece como evento de diciembre, no de noviembre.

**Nuevo valor posible en `categorias_fuente`:** aunque no se usa todavía
(ver sección anterior), queda documentado que "real" sería el nombre a
usar si en el futuro se decide mostrar ese piso parcial en el dashboard
de alguna forma (ej. como aviso aparte, no como reemplazo del promedio).

## Bug encontrado: traspaso de pasivo contado como gasto real (2026-12-04)

El riesgo documentado el 2026-11-30 (ver pendiente de abajo) se materializó:
el asiento `PRES/26-27/10/0002` (id 3340, diario Prestamos, 2026-10-20,
financiación BBVA del saldo de la factura `FA-A 00040-00000562`) apareció
con **"Tipo de Costo" = "Bienes de Uso"** seteado (antes no lo tenía). Sus
dos líneas son Débito **Suppliers** (Proveedores, cuenta 101) / Crédito
**Prestamo Prendario Banco BBVA** (cuenta 109) — un traspaso de pasivo
puro, ningún banco/caja involucrado. Con el filtro de siempre
(`x_studio_costo_tipo != False` + diario en `JOURNALS_CASH_DIRECTO`),
`traer_cash_directo` lo estaba contando como salida real de octubre 2026
por los $15.822.000,01 completos — inflando "Bienes de Uso" de ese mes de
forma ficticia (afectaba también el saldo acumulado de octubre en
adelante y, por arrastre, la proyección de meses futuros).

**Corrección implementada** (exactamente la mejora que ya estaba anotada
como posible en el pendiente del 2026-11-30): nueva función
`moves_con_linea_payable(execute, move_ids)` que lee las líneas de cada
asiento candidato y, vía `account.account.account_type`, detecta si
alguna línea toca una cuenta `liability_payable` (Proveedores). Si es así,
el asiento se excluye de `traer_cash_directo` sin importar que tenga Tipo
de Costo seteado. Verificado por RPC antes de tocar código: de todos los
asientos cash-directo del ciclo vigente, **solo** el id 3340 tiene una
línea `liability_payable` — ningún otro asiento real (Impuestos, Sueldos,
cuotas legítimas de Préstamos) se ve afectado por el filtro nuevo.

**Impacto en los números ya publicados:** octubre 2026 pasó de
$147.801.366 a $131.979.366 de salida (-$15.822.000,01 exactos), saldo a
fin de ciclo (ago-27) de $537.742.420 a $591.046.258. Se corrió
`tablero_flujo_caja.py` de nuevo y se republicó el Artifact con los datos
corregidos antes de seguir con cualquier otro cambio de esta sesión.

## Próximos pasos / pendientes

- [x] ~~Pestaña "Contabilidad" — decidir de dónde sale cada dato~~ —
  implementado 2026-12-04, ver sección dedicada arriba (`contabilidad.py`).
- [ ] **Impuestos al Débito y Crédito** sigue siendo carga manual porque no
  hay resúmenes bancarios cargados en Odoo (0 `account.bank.statement` en
  toda la base). Si en algún momento se resuelve importar los resúmenes
  reales, reemplazar la carga manual por una consulta real.
- [ ] Cargar a mano en `contabilidad_manual.json` los meses de
  "Gastos + Percepciones" e "Impuestos al Débito y Crédito" — hoy están
  vacíos, se ven como "sin dato" en toda la tabla.
- [ ] **"VEP Ganancias" (empresa) todavía no tuvo ningún asiento real este
  ciclo** (solo "Anticipo de Ganancias" sí) — columna en 0/sin dato hasta
  que exista uno con Sub Tipo Costo exacto "Ganancias".
- [ ] **Cuando arranque el ciclo 2027-2028 (01/09/2027):** `salida_proyectada.json`
  ya tiene cargadas las cuotas 10 a 18 del crédito prendario (sep-27 a
  may-28) esperando ese ciclo — no hace falta volver a pedírselas al
  usuario, van a activarse solas al correr el script con ese ciclo
  vigente. Si para entonces ya se sabe de más cuotas de Ministerio de
  Producción o Banco Pampa más allá de agosto-27, cargarlas también.
- [ ] Resolver cómo traer el ingreso real desde el sistema de gestión de
  AllTrack (no es Odoo) — hoy es 100% manual.
- [ ] Revisar y publicar los asientos en borrador (siguen entrando al
  tablero, pero quedan señalados como "sin confirmar" hasta que se
  publiquen en Odoo).
- [x] ~~Evaluar si conviene que el script corra solo (cron/tarea
  programada) en vez de a pedido~~ — implementado 2026-12-22, ver
  "Migración a app web propia + SQLite" más arriba (cron cada 2hs en
  horario laboral + botón "Recalcular ahora").
- [ ] Con fecha de factura (no de pago), una factura del ciclo anterior
  pagada dentro del ciclo vigente queda afuera del tablero (correcto según
  lo pedido, pero vale tenerlo presente si en algún momento se quiere ver
  "cuánta plata salió realmente este mes" en sentido estricto de caja en
  vez de "qué se facturó este mes y cuánto de eso ya se pagó").
- [x] ~~Decisión pendiente: proyección del flujo hacia adelante~~ —
  implementado 2026-11-27, ver sección "Proyección a fin de ciclo".
- [ ] Revisar si el promedio de "Sueldos" (u otra categoría) está
  subestimado por un mes en $0 debido a demora de carga, no a que el
  gasto no exista — corregir con `salida_proyectada.json` si hace falta
  (ver caveat en la sección de Proyección).
- [ ] Cargar en `salida_proyectada.json` las cuotas de préstamos ya
  pactadas (Préstamo BBVA, Banco Pampa, Ministerio Producción) para que
  la proyección de "Costos Financieros" sea exacta en vez de un promedio.
- [x] ~~Nuevo tipo de asiento en diario Préstamos que NO es cash directo —
  vigilar~~ — **el riesgo se materializó y se corrigió, ver sección
  dedicada "Bug encontrado: traspaso de pasivo contado como gasto real"
  más abajo (2026-12-04).**

## Historial

- **2026-11-26** — Sesión inicial. Usuario pidió un tablero de flujo de
  caja mensual con salida discriminada por Tipo de Costo + Sueldos
  aparte. Se decidió, vía preguntas al usuario: (a) script externo por
  XML-RPC en vez de dashboard nativo de Odoo, (b) ingreso solo como total
  mensual (sin desglose), (c) ingreso = placeholder manual persistente
  hasta integrar el sistema de gestión real. Se explotó por RPC el
  catálogo real de Tipo de Costo/Sub Tipo Costo (coincide con lo pedido)
  y se descubrió que el campo de categoría solo se usa en asientos de
  gasto real (nunca en movimientos bancarios), lo cual se usó como
  filtro. Se construyó `tablero_flujo_caja.py`, se corrió contra
  producción (solo lectura) trayendo datos reales del ciclo 2026-2027
  (sep–nov 2026), y se publicó un dashboard HTML (Artifact) con el
  detalle mes a mes y el aviso de borradores pendientes.
- **2026-11-26 (más tarde, misma sesión)** — Usuario pidió poder entrar a
  cada categoría y ver las facturas que la componen. Se agregó un
  detalle por asiento (fecha, proveedor/descripción, sub-tipo, monto,
  link a Odoo) y un modal de desglose clickeable desde el gráfico, la
  leyenda y la tabla. Al revisarlo, el usuario preguntó si se estaba
  usando el valor facturado o el pagado — se verificó contra datos
  reales que era lo FACTURADO, y que afectaba a 36 de 320 facturas
  (30 sin pagar + 6 parciales, ~$27M de diferencia). El usuario eligió
  pasar a **base caja real** (ver sección dedicada arriba). En el mismo
  cambio se encontró y corrigió un bug de moneda: ~20% de las facturas
  de Compras están en USD y el campo usado hasta entonces
  (`amount_total`) no convertía a pesos. Después de eso, también pidió
  que el aviso de "borradores pendientes" se pudiera desglosar al
  tocarlo (se agregó `openDrilldownItems` genérico, reusado por
  categorías y por el banner). Por último pidió incluir en los totales
  las facturas/asientos sin confirmar en Odoo (ver sección dedicada
  arriba) — se agregó el flag `confirmado` por evento y la etiqueta
  "Sin confirmar" en el desglose.
- **2026-11-26 (tercera ronda, misma sesión)** — Usuario pidió que el
  desglose no sea un pop-up sino una pantalla nueva, y que agrupe por
  Sub Tipo de Costo (no solo una lista plana). Se reemplazó el
  `modal-backdrop` por una segunda vista de pantalla completa
  (`#view-detail`, mismo `.wrap` que el tablero) que se muestra/oculta
  con una clase `.hidden` en vez de overlay — botón "Volver al tablero"
  + Escape para salir. `openDrilldownItems` ahora agrupa los items por
  `sub_categoria` (ordenados por subtotal descendente) y renderiza un
  bloque por sub-tipo con su propio subtotal y conteo.
- **2026-11-26 (cuarta ronda, misma sesión)** — Usuario reportó, con un
  ejemplo concreto (factura "Internet Oficina 1" de Cooperativa Regional
  de Electricidad de General Pico, $33.300), que el tablero imputaba por
  fecha de PAGO, mostrando una fecha (2026-10-09) que no correspondía a
  la factura real. Se verificó por RPC: ese 2026-10-09 era la fecha del
  asiento bancario del pago, no de la factura (fecha real 2026-08-04).
  Se preguntó cómo manejar el monto en este nuevo criterio y el usuario
  eligió: fecha de la factura + monto pagado hasta hoy (ver sección
  dedicada arriba). Se simplificó `traer_pagos_de_facturas` eliminando
  por completo la lectura de `account.move.line`/`account.partial.reconcile`
  (ya no hace falta para decidir fecha ni monto).
- **2026-11-27** — Usuario pidió agregar un "flujo de dinero": saldo
  inicial + ingreso - salida acumulado mes a mes. Se agregó
  `saldo_inicial.json` (mismo patrón que ingresos, a mano y persistente),
  el cálculo del saldo acumulado en `main()` (con corte en `null` ante el
  primer mes sin ingreso), y una tarjeta nueva "Flujo de caja acumulado"
  arriba de todo en el dashboard con un gráfico de línea/área SVG hecho a
  mano. Probado en el navegador (Chrome vía MCP): sin errores de consola,
  el gráfico muestra correctamente el único punto conocido (saldo inicial
  $0) y los 3 meses como "sin dato" con el aviso correspondiente, porque
  todavía no hay ningún ingreso cargado en `ingresos_manuales.json`.
- **2026-11-27 (más tarde, misma sesión)** — Usuario cargó a mano el
  ingreso real de sep/oct/nov en `ingresos_manuales.json` (con errores de
  sintaxis JSON, corregidos sin cambiar los valores) y pidió chequearlo;
  se verificó corriendo el script (saldo acumulado dio $101.067.963 a fin
  de noviembre). Después cargó el saldo inicial real ($226.574.862) en
  `saldo_inicial.json`. Por último pidió un lugar para registrar entradas
  de dinero puntuales (ej. un crédito otorgado) — se agregó
  `ingresos_extraordinarios.json` y la tarjeta "Ingresos extraordinarios"
  (ver sección dedicada arriba). Probado con una entrada de prueba
  temporal en el navegador antes de confirmar, sin tocar el archivo real.

  **Incidente a evitar:** para esa prueba se publicó una copia del HTML
  como Artifact aparte para verificar visualmente sin tocar el real — pero
  esa copia quedó con el mismo `<title>` ("Flujo de Caja AllTrack"), y el
  usuario terminó mirando por error esa copia vieja (con el crédito de
  prueba "Banco Prueba" $5M) pensando que era el tablero real ya
  actualizado con su crédito real ("CREDITO BP" $25M). Se corrigió
  marcando esa copia con un `<title>` y un banner rojo de advertencia
  bien visibles. **Lección:** si se necesita publicar una copia de prueba
  del dashboard para verificar algo en el navegador, usar un `<title>`
  claramente distinto (ej. "Flujo de Caja — PRUEBA") desde el principio,
  no reusar el título real.
- **2026-11-27 (cuarta vez, misma sesión)** — Usuario cargó su crédito
  real ("CREDITO BP", $25.000.000, 2026-11-25) en
  `ingresos_extraordinarios.json` (con errores de sintaxis JSON,
  corregidos) y pidió confirmarlo — se verificó contra el HTML realmente
  publicado (no el archivo local) para descartar el incidente de la copia
  de prueba de arriba. Pidió además varios cambios de formato: (a)
  pantalla completa, (b) renombrar "Salida total del ciclo" →
  "Liquidez inicio de ciclo" y "Ingreso total del ciclo" → "Facturación
  total del ciclo", (c) eliminar la tarjeta "Flujo de caja acumulado", (d)
  mostrar los 12 meses del ciclo en "Detalle mes a mes" (ver sección
  dedicada arriba para el detalle de cada uno). Por último pidió analizar
  opciones para proyectar el flujo hacia adelante (créditos ya
  comprometidos + simulación del resto) **sin implementarlo todavía**.
- **2026-11-27 (quinta ronda, misma sesión)** — El usuario eligió, entre
  las opciones presentadas: comprometidos a mano
  (`salida_proyectada.json`), simulación por promedio de los últimos 3
  meses con posibilidad de ajuste manual, y categoría por categoría. Se
  implementó completo (ver sección "Proyección a fin de ciclo" arriba):
  `meses_del_ciclo`/`promedios_por_categoria`/`promedio_ingreso_operativo`
  en Python, flag `proyectado` + `categorias_fuente` por mes, y en el
  dashboard: stats solo con meses reales, gráfico de barras extendido con
  textura rayada para lo proyectado, filas de tabla en cursiva. Se
  detectó de paso un caveat real (Sueldos subestimado por un mes en $0 en
  Odoo por demora de carga, no por ausencia real del gasto) — documentado
  como pendiente de revisión. Probado con una entrada comprometida
  temporal antes de confirmar (sin tocar el archivo real) y verificado en
  el navegador sin errores de consola, usando esta vez un `<title>` de
  prueba bien distinto para no repetir el incidente de la ronda anterior.
- **2026-11-27 (sexta ronda, misma sesión)** — Usuario pidió una hoja
  editable tipo "Detalle mes a mes" para simular escenarios de forma
  ágil, con los meses ya leídos de Odoo bloqueados y solo los futuros
  editables. Se implementó la tarjeta "Simulación de escenarios" con
  inputs por categoría+mes para los meses futuros, recálculo en cascada
  del saldo al tipear, persistencia en `localStorage` (por navegador, no
  en archivos del proyecto) y botón de reset — ver sección dedicada
  arriba. Probado en vivo: edición de una celda, recálculo correcto en
  ese mes y en todos los siguientes, y reset funcionando.
- **2026-11-27 (séptima ronda, misma sesión)** — Usuario pidió cambiar el
  paradigma: dejar editar **todas** las celdas (no solo los meses
  futuros), diferenciando con gris las que ya tienen dato real de Odoo —
  ejemplo concreto: Sueldos de noviembre (mes ya transcurrido) todavía no
  está cargado en Odoo y necesitaba simularlo. Se reescribió
  `buildSimulador`: la distinción pasó de ser por mes
  (`proyectado`/bloqueado) a ser por celda (`esReal`, calculado como
  "mes no proyectado Y valor > 0"), con clases `.real-data` (gris) y
  `.edited` (acento) mutuamente excluyentes, y el recálculo en cascada
  ahora arranca siempre de `saldoInicialVal` recorriendo los 12 meses.
  Ver sección dedicada arriba. Probado en vivo editando Sueldos de
  noviembre (celda en blanco, no gris, porque ese valor puntual no está
  en Odoo) y confirmando la cascada hacia adelante; probado también el
  reset. Sin errores de consola.
- **2026-11-27 (octava ronda, misma sesión)** — Usuario preguntó cómo
  cargar las cuotas de un crédito; se le explicó el formato de
  `salida_proyectada.json` (una entrada por mes, categoría "Costos
  Financieros") y se ofreció cargarlo directamente. El usuario pasó las
  9 cuotas reales del préstamo **Ministerio de Producción - Oficinas**
  (vtos. 25 de cada mes, dic-26 a ago-27, de $4.061.452,65 decreciendo a
  $3.561.688,49) — coinciden exactamente con los 9 meses proyectados del
  ciclo. Se cargaron como 9 entradas en `salida_proyectada.json`
  (categoría "Costos Financieros", fuente "comprometido"), reemplazando
  el promedio simulado de esa categoría mes a mes. De paso se corrigió
  otra vez la sintaxis de `ingresos_extraordinarios.json` (mismo patrón
  de corrupción que ya había pasado antes — comillas escapadas sueltas y
  array sin cerrar — sin perder el dato real que ya tenía cargado,
  "CREDITO BP" $25M). Verificado contra el HTML realmente publicado
  (no el archivo local) que ambos cambios están en línea.
- **2026-11-27 (novena ronda, misma sesión)** — Usuario pasó las 5 cuotas
  de un segundo préstamo, **Banco Pampa** (vtos. 24/25 de cada mes,
  dic-26 a abr-27, fijas en $4.411.846,56). Se agregaron como entradas
  nuevas en `salida_proyectada.json`, misma categoría "Costos
  Financieros". Como ya había una entrada de Ministerio de Producción en
  esos mismos 5 meses, `comprometido_por_mes_cat` las sumó correctamente
  dentro de la categoría (`+=`, no reemplaza) — ej. diciembre pasó a
  $8.473.299,21 (4.061.452,65 + 4.411.846,56). Nota para la próxima
  sesión: al verificar grep buscando los strings literales "Banco Pampa"
  / "4411846.56" en el HTML publicado, no aparecen — **es esperado, no
  un bug**: la descripción y el monto individual de cada entrada de
  `salida_proyectada.json` no se preservan en `datos_tablero.json`, solo
  la suma por categoría+mes y la fuente genérica "comprometido". Para
  verificar una carga de este tipo, chequear el **monto total
  combinado** de la categoría ese mes, no el texto de la descripción.
- **2026-11-27 (décima ronda, misma sesión)** — Usuario pasó las 18
  cuotas de un tercer préstamo, **crédito prendario** (vtos. 05 de cada
  mes, 05/12/2026 a 05/05/2028, $1.111.111,11 fijas salvo la última
  $1.111.111,14). Las primeras 9 cuotas (dic-26 a ago-27) caen dentro del
  ciclo vigente (2026-2027) y se sumaron en `salida_proyectada.json`
  junto a los otros dos préstamos — diciembre quedó en $9.584.410,32
  (Ministerio + Banco Pampa + esta). Las 9 cuotas restantes (sep-27 a
  may-28) son del **ciclo siguiente (2027-2028)**, que este tablero
  todavía no cubre (`meses_del_ciclo` solo genera los 12 meses del ciclo
  vigente) — se cargaron igual en el archivo, con la fecha real que les
  corresponde y una nota aclarando que son del próximo ciclo; quedan
  inertes (no afectan nada hoy) hasta que se corra el script con
  `--ciclo 2027-2028` o pase a ser el ciclo vigente, momento en el que se
  van a activar solas sin tocar nada más. Verificado matemáticamente
  (suma esperada vs. real) y contra el HTML publicado.
- **2026-11-30** — Usuario pidió que un pago hecho con echeq a fecha
  futura se impute al mes de la fecha de pago del cheque, no al mes de la
  factura (ver sección dedicada "Pago con echeq a fecha futura" arriba
  para el detalle completo). Se investigó por RPC el modelo de echeqs de
  la localización argentina (`l10n_latam.check`,
  `l10n_latam_new_check_ids`/`l10n_latam_move_check_ids` en
  `account.payment`, `invoice_payments_widget` en la factura) y se
  implementó `checks_de_pagos`/`partes_por_fecha` en
  `traer_pagos_de_facturas`, que ahora puede generar más de un evento por
  factura (uno por cada fecha de cheque involucrada). Se encontró y
  corrigió de paso un caso real (cheques de terceros con fecha anterior al
  inicio del ciclo) que hacía desaparecer plata de los totales sin aviso,
  y se decidió explícitamente NO usar estos eventos reales para mejorar la
  proyección de meses futuros (ver esa sección) porque empeoraba la
  estimación en vez de mejorarla. Verificado contra datos reales del ciclo
  vigente (RPC directo antes de tocar el script, y corriendo el script ya
  modificado) con un caso concreto confirmado end-to-end.
- **2026-11-30** — Desde `../Prestamos/`: se detectó un tipo de asiento
  nuevo en el diario Préstamos que rompe el supuesto de "ya es cash
  directo" — la financiación del saldo de una factura de proveedor con
  uno de estos créditos (traspaso Proveedores → Préstamo, sin tocar
  banco). Se cargó sin Tipo de Costo a propósito para que
  `traer_cash_directo` lo excluya solo (comportamiento correcto, ver
  pendiente arriba con el ejemplo concreto, asiento id 3340) — no se tocó
  código del tablero en esta sesión, queda documentado como riesgo a
  vigilar y mejora posible.
- **2026-12-04** — Usuario bautizó el tablero existente **"Flujo de
  Dinero"** y pidió un segundo tablero, **"Contabilidad"**, como pestaña
  nueva dentro del mismo Artifact (no un artifact separado) para no
  mezclar la navegación. Pidió armar primero la ESTRUCTURA (selector de
  pestañas + tabla mensual de 12 meses con columnas Ingresos / Gastos +
  Percepciones / Sueldos / Cargas Sociales / VEP IVA / VEP IIBB / VEP
  Ganancias / VEP Adelanto de Ganancias / Impuestos al Débito y Crédito /
  Préstamos / Total Egresos / Neto) sin cargar ningún dato real todavía —
  "luego veremos de dónde sale cada dato". Se agregó `switchTab()` en JS
  (mismo mecanismo `.hidden`/`.active` que ya usaba el drilldown), se
  envolvió todo el contenido existente en `#tab-flujo-dinero` sin tocar su
  lógica ni el `DATA` embebido, y se agregó `#tab-contabilidad` con la
  tabla nueva en placeholder "sin dato". Ver sección dedicada
  "Pestaña 'Contabilidad'" arriba. Probado en el navegador: ambas pestañas
  renderizan y alternan sin errores de consola, "Flujo de Dinero" sigue
  funcionando igual que antes (stat tiles, gráfico, simulador).
- **2026-12-04 (más tarde, misma sesión)** — Antes de cargar datos reales en
  "Contabilidad", se investigó por RPC de dónde sale cada columna pedida
  por el usuario (Sueldos = diario Otros Gastos-Dirección tomando solo el
  primer renglón de cada asiento; Cargas Sociales/VEP IVA/IIBB/Ganancias/
  Adelanto Ganancias = diario Impuestos por Sub Tipo Costo exacto, usando
  `x_studio_periodo_fiscal` como mes real del VEP en vez de la fecha del
  asiento; Préstamos = diario Prestamos). En el camino se encontró el bug
  de traspaso de pasivo de la sección dedicada arriba y se corrigió en
  "Flujo de Dinero" antes de seguir. Se verificó que Sub Tipo Costo ya
  distingue sola Ganancias empresa ("Ganancias"/"Anticipo de Ganancias")
  de Ganancias personales de Leandro ("Ganancias y Bienes Pesonales",
  "Autónomos") -- no hace falta parsear nombres. Se detectó que "Impuestos
  al Débito y Crédito" (Ley 25413) **no tiene fuente confiable en Odoo**:
  no hay ningún `account.bank.statement` cargado (0 en toda la base) y solo
  existe una línea suelta de $570,13 en todo el ciclo -- se decidió
  cargarlo a mano por ahora, como "Gastos + Percepciones".
- **2026-12-04 (tercera vez, misma sesión)** — Se implementó completo
  "Contabilidad" con las fuentes que dio el usuario (ver sección dedicada
  arriba para el detalle). Se creó `contabilidad.py`
  (`datos_contabilidad.json`) y `contabilidad_manual.json` (vacío,
  arranca sin datos para las 2 columnas manuales). Se embebió
  `DATA_CONTABILIDAD` en el Artifact junto al `DATA` existente, se
  reescribió `renderContabilidadTable`/se agregó `renderStatsContabilidad`
  en JS, y se agregaron 2 stat tiles ("Liquidez inicio de ciclo", "Saldo
  actual (Contabilidad)") pedidas explícitamente por el usuario ("al igual
  que el otro, el monto de dinero de inicio de ciclo"). Decisión propia
  (no pedida explícitamente, pero necesaria): los meses proyectados no
  muestran saldo acumulado en esta pestaña porque no hay mecanismo de
  proyección para estas 9 categorías todavía -- mostrarlo hubiera sido
  inventar precisión falsa. Verificado contra cálculo manual (setiembre:
  suma de las 9 categorías = Total Egresos exacto) y en el navegador
  (ambas pestañas con datos reales, sin errores de consola, "Flujo de
  Dinero" sin regresiones).
