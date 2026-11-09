# MonopolyNFC

Banca virtual local para un **Monopoly físico**: el tablero, los dados, las fichas,
las cartas y las piezas siguen sobre la mesa. El teléfono Android administra
dinero **ficticio**, turnos, títulos, construcciones y un historial verificable.

**Estado actual: versión DEMO jugable, no versión oficial certificada.** El
perfil incluido es un ejemplo estructurado del tablero tradicional de EE. UU.,
con números y cartas de referencia: no debe confundirse con la caja física del
usuario. No está validado contra su manual y tampoco se ha demostrado con una
etiqueta NFC física la escritura/lectura/relectura Web NFC.

## Iniciar en el teléfono (Termux + Chrome)

La instalación ya está preparada en el proyecto MCP-Pi, `termux-main`.
La aplicación activa se abre en Chrome **del mismo dispositivo**, sin internet:

**http://localhost:8080**

Si el proceso se detiene o reinicias Termux, ejecuta desde la raíz del proyecto:


~~~bash
bash scripts/start_app.sh --port 8080
~~~


### Preparar una instalación nueva

Requiere Python 3.11+, `Flask==3.1.3` y `waitress==3.0.2`.
La instalación no requiere root ni servicios cloud:


~~~bash
python -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python scripts/manage.py init-db
.venv/bin/python scripts/manage.py check
bash scripts/start_app.sh --port 8080
~~~


Si la base SQLite ya existía en una versión anterior, **no** se migra
automáticamente ni se recrea:


~~~bash
# Detén primero el servidor.
.venv/bin/python scripts/manage.py upgrade-db
.venv/bin/python scripts/manage.py check
~~~


El comando `upgrade-db` valida el esquema anterior, hace primero una
copia consistente mediante la API de SQLite y aplica las migraciones nuevas.
Si los checksums o el esquema son inesperados, falla sin sobrescribirlos.

## Instalar un wheel fuera del proyecto

El paquete incluye la interfaz, el catálogo DEMO, las migraciones y el
ensayo NFC. No necesita el checkout ni `PYTHONPATH` una vez instalado.
Para construir el wheel desde la raíz del proyecto:

~~~bash
python -m pip wheel . --wheel-dir dist
~~~

En otra carpeta, crea un entorno e instala el wheel generado. Si se
copió también el resto de `dist/`, la instalación puede ser sin red:

~~~bash
python -m venv .venv
.venv/bin/python -m pip install --no-index --find-links /ruta/absoluta/dist monopoly-nfc
.venv/bin/monopoly-nfc init-db
.venv/bin/monopoly-nfc check
.venv/bin/monopoly-nfc serve --port 8080
~~~

Los datos de una instalación wheel se guardan en `~/.monopoly-nfc/`,
fuera del entorno virtual y de `site-packages`; permanecen al cambiar de
carpeta o reiniciar el servidor. La instalación editable y el wrapper
`scripts/manage.py` conservan el `instance/` del checkout actual. No se
copian ni se migran datos existentes al instalar el paquete.

Para elegir otra instancia, exporta una **ruta absoluta**, con su directorio
padre existente, antes de ejecutar cualquier comando o arrancar el servidor:

~~~bash
export MONOPOLY_NFC_INSTANCE="/ruta/privada/monopoly-instance"
.venv/bin/monopoly-nfc init-db
.venv/bin/monopoly-nfc check
.venv/bin/monopoly-nfc serve --port 8080
~~~

`init-db` crea únicamente la carpeta final con permisos 0700 y la BD con
0600. Una carpeta o BD existente con permisos amplios se rechaza. La misma
variable debe mantenerse para `check`, `backup`, `upgrade-db`, `restore-db`
y `serve`; el lock del servidor también corresponde a esa instancia.
Las migraciones siguen siendo explícitas: detén el servidor y ejecuta
`monopoly-nfc upgrade-db` antes de servir una base de una versión anterior.
El servidor escucha exclusivamente en `127.0.0.1`, tanto en el checkout
como en el wheel.

Los recursos canónicos se mantienen bajo `src/monopoly_nfc/`:
`editions/`, `migrations/`, `diagnostic/`, `templates/` y `static/`.
Para comprobar el artefacto instalado en un entorno virtual nuevo, desde
fuera del checkout y tras reiniciar un servidor de prueba:

~~~bash
python -m unittest discover -s tests -p test_distribution.py -v
~~~

Esta prueba usa únicamente directorios y bases temporales; necesita
`pip`, `setuptools>=70` y acceso al índice de paquetes o su caché para
preparar los wheels de las dependencias. La instalación de prueba se
realiza después sin índice. No valida etiquetas NFC físicas.

## Cómo empezar una DEMO

1. Abre `http://localhost:8080` y elige **Crear partida DEMO sin NFC**
   o **Crear partida con tarjetas NFC**. Esta última requiere al menos dos
   tarjetas de jugador preparadas y verificadas previamente en **Más**.
2. Decidan el primer turno lanzando dados físicos y registra entre **2 y 6 participantes**
   en el orden establecido, con fichas diferentes. Los $1,500 iniciales
   se acreditan una vez por registro.
3. Lanza los **dos dados físicos** e introduce sus resultados. Mueve la ficha
   a la posición indicada y confirma el movimiento. Si capturaste mal los
   dados, abre **Corregir dados antes de mover** en la vista previa. Reemplaza
   esa tirada sin abonar dinero ni mover la posición hasta confirmar; también
   se recalculan los dobles. Disponible para tiradas normales registradas
   desde 0.10.0, antes de confirmar su movimiento.
4. Resuelve la casilla: compra/subasta, renta, carta, impuesto o cárcel.
   Los títulos deben entregarse físicamente cuando el sistema lo indique.
5. Consulta **Títulos** para construir, vender edificios, hipotecar o
   negociar; **Historial** para consultar eventos; **Más** para NFC y
   administración.

Los cobros se confirman desde acciones contextualizadas, nunca por acercar
una etiqueta accidentalmente. La aplicación no detecta por sí sola los dados,
la carta robada ni el movimiento real de las piezas.

### Alta guiada de títulos y tarjetas NFC

En **Más → Identificación NFC**, elige **Título de propiedad** para ver
los 28 títulos del perfil de edición. Cada fila muestra el nombre, número
de casilla, grupo y una pequeña franja de color; el catálogo indica qué
etiquetas ya están registradas.

Selecciona el título, pulsa **Preparar etiqueta de este título** y después
**Escribir y verificar NFC**. Chrome espera a que acerques una etiqueta
NDEF vacía y escribe su identificador con `overwrite: false` para no borrar
datos existentes. Al terminar, retira y vuelve a acercar la etiqueta:
**solo después de releer el mismo identificador y obtener confirmación del
servidor** aparece «Etiqueta NFC guardada», con el nombre del título.
Si la lectura no coincide o se interrumpe, la reserva se conserva para
reintentar la verificación; nunca se indica éxito sin evidencia.

Puedes elegir **Tarjeta NFC de jugador** en el mismo selector: se registra
una tarjeta reutilizable sin asociarla permanentemente a una persona.
El registro está permitido **antes de comenzar la partida y durante
REGISTERING**, pero bloqueado en ACTIVE/PAUSED. Las pruebas de escritura y
lectura hasta ahora son simuladas en Chromium; falta validarlas físicamente
en Chrome Android.

### Tarjetas permanentes, participantes temporales

Una tarjeta **J** es una tarjeta física reutilizable del juego, no una identidad
personal ni una cuenta bancaria permanente. El usuario elige una **ficha de
Monopoly** y escanea una **tarjeta J** en el registro de **cada partida**. Al
terminar la partida, la misma tarjeta queda disponible para otro participante
en la siguiente, sin arrastrar saldos, títulos o nombres.

- Permanecen entre partidas: tokens J/P, vinculación de etiqueta P a la casilla
  del catálogo y valores reglamentarios del perfil de edición.
- Pertenecen a cada partida (`game_id`): nombres de participantes, ficha
  elegida, tarjeta J asignada, dinero, propietarios, construcciones y eventos.
- **Con tarjetas NFC**: cada participante debe tener una tarjeta J activa y
  exclusiva en esa partida; no se puede iniciar sin las vinculaciones.
  Para confirmar movimientos y operaciones económicas, se escanea la tarjeta
  J del participante correspondiente. Las rentas requieren las tarjetas del
  propietario y del deudor; las negociaciones requieren ambas tarjetas.
  Cuando un título tiene etiqueta P vinculada, se exige su lectura para
  compras, cobros, hipotecas y otras transferencias de ese título. Si una
  liquidación afecta varias propiedades, se verifican todas las etiquetas P
  vinculadas; en pagos de deudas entre jugadores se comprueban las tarjetas
  tanto del deudor como del acreedor. El lector
  solicita J/J/P por orden en **una sesión NFC continua**: después
  de la primera lectura no es necesario pulsar de nuevo para la
  siguiente. Una etiqueta equivocada no cancela la operación; puedes
  acercar la correcta al mismo lector. Cambiar de sección descarta las
  autorizaciones parciales. El commit sigue siendo atómico y escanear
  una tarjeta **nunca** mueve dinero por sí solo.
- **Sin NFC**: sigue disponible una DEMO para probar la banca aun sin etiquetas.
- No se guarda ningún registro de personas persistente entre partidas.

Las lecturas Web NFC se han probado mediante **simulaciones de eventos NDEF
con Chromium**, incluyendo compras con J+P y tratos con J+J+P, pero todavía
**falta validación de escritura/lectura y escaneo físico real en Chrome Android**.
El token NDEF almacenado no es un secreto criptográfico resistente a clonación;
la autorización contextual evita operaciones accidentales o tarjetas equivocadas,
pero no acredita la presencia física irrefutable del portador.

## Seguridad y recuperación

- Servidor WSGI Waitress, enlazado únicamente a `127.0.0.1`.
- Cookies de sesión locales, comprobación de Host, Origin y CSRF en mutaciones.
- Todas las cantidades son enteros. Jugadores sin saldo negativo; el banco
  virtual puede emitir dinero y mantiene libro mayor de doble entrada.
- SQLite privado en `instance/monopoly.sqlite3` (directorio 0700, BD 0600),
  WAL, migraciones versionadas, FK, versionado de partida y validación de
  integridad. `instance/` está excluido de Git.
- Cada operación económica usa causa e idempotencia, recibo y commit atómico.
  Un reintento no debe duplicar dinero. Las instrucciones de piezas pendientes
  se conservan hasta ser confirmadas.
- Un solo juego abierto a la vez; el resto permanece como histórico.
- PIN de banquero: establecer en **Más**. Se guarda derivado con salt,
  nunca en texto plano, con limitación de intentos.
- Backups mediante la API de SQLite: interfaz de banquero o CLI. Restaurar
  únicamente con el servidor **detenido** y el nombre exacto de la copia:


~~~bash
# Con servidor detenido:
.venv/bin/python scripts/manage.py backup
.venv/bin/python scripts/manage.py restore-db backup-AAAA...sqlite3 --confirm RESTAURAR
~~~


El proceso de restauración utiliza staging, valida integridad, esquemas y
partidas, y genera un respaldo del estado previo antes del reemplazo.

## Corregir una operación confirmada (0.11.0)

En **Historial → Corregir última operación**, revisa quién recuperará o
devolverá dinero y cómo deben quedar los títulos y las piezas. Se requiere
el PIN del banquero; en modo NFC también se solicitan las tarjetas de todos
los participantes afectados y las etiquetas de propiedad correspondientes.
Cancelar no modifica la partida. Después de confirmar, reconcilia el
material físico antes de continuar.

Se corrige únicamente la última operación compatible registrada desde esta
versión: compras, rentas, deudas, negociaciones, construcción/venta, hipotecas,
adjudicaciones, cartas, impuestos y movimientos. El movimiento del tercer
intento de cárcel también conserva su tirada conocida. Confirmar piezas o
pausar/reanudar permite seguir revisando la corrección; otras acciones
posteriores la bloquean para no invalidar sus consecuencias.

Las operaciones originales, recibos y asientos se conservan. La compensación
se añade al mismo libro mayor, de forma atómica, y no puede aplicarse dos
veces. Una renta o deuda corregida puede volver a pagarse: el motor exige que
cada pago anterior esté explícitamente compensado. El estado y el historial
siempre avanzan; no se restaura una copia completa para corregir una jugada.
Las bancarrotas y las operaciones antiguas sin contexto verificable no se
revierten. Los respaldos siguen siendo recuperación completa y offline.

## NFC y diagnóstico

El ensayo de lectura/escritura/relectura de NDEF está accesible en
**http://localhost:8080/diagnostics/nfc**. Se requiere Chrome Android,
permiso NFC y una etiqueta **vacía y regrabable**. No se utiliza el UID del
tag como identidad ni se reescribe una propiedad entre partidas.

Para preparar una sola vez las tarjetas J y las etiquetas P, abre **Más**
antes de iniciar una partida o durante el registro (`REGISTERING`).
La reserva es persistente, la escritura se confirma por relectura y
la preparación de nuevas etiquetas se bloquea en una partida `ACTIVE` o
`PAUSED`. **Seleccionar y escanear una tarjeta existente sí es
posible al registrar participantes de una partida nueva.**

**Consulta rápida en la mesa (0.9.1):** en **Partida**, **Títulos** o
**Más**, pulsa **Consultar NFC**. Una tarjeta **J** muestra el saldo y
títulos del participante asignado; toca un título de la lista para ver
su ficha. Una etiqueta **P** abre directamente el título, propietario,
hipoteca y construcciones. Es una **consulta de solo lectura**:
no autoriza pagos ni traspasos. Las tarjetas no registradas o ajenas
a la partida se rechazan y se puede reintentar sin reactivar el lector.
El historial ahora presenta nombres legibles y conserva detalles
técnicos bajo un desplegable. La consulta NFC y la lectura para registrar
participantes pueden cancelarse sin procesar respuestas pendientes
de red. Un botón visible permite detener el lector y la autorización
J/J/P muestra las instrucciones desde la primera tarjeta. Ver [guía de prueba NFC](docs/nfc-smoke-test.md).

## Bancarrota, subastas de piezas y negociaciones (DEMO)

- Cuando la demanda potencial de casas u hoteles **puede superar las
  existencias**, se abre un registro de solicitudes antes de adjudicar nada.
  Desde **Partida**, cada jugador puede solicitar **varias piezas**
  en ubicaciones concretas; el motor proyecta y valida la construcción
  uniforme y los fondos. Si las unidades solicitadas exceden el inventario,
  se subastan las piezas disponibles una por una. Las solicitudes conservan
  su orden incluso cuando un jugador pide más de una unidad.
  Si no hay exceso, el banquero confirma las ventas individuales.
  Las pujas se rigen por `auction_start` y `auction_step` del perfil,
  **sin mínimo adicional ligado al precio de construcción**: en el DEMO
  comienzan en $1. El precio impreso solo se cobra en compra ordinaria.
  Un jugador con dinero para la puja mínima puede solicitar una pieza,
  aunque no alcance el precio ordinario; si al final no hay competencia,
  puede **retirar su última solicitud** sin bloquear la partida.
  El pago y el inventario solo cambian al adjudicar la pieza; los títulos
  permanecen con sus dueños. Se reutilizan el libro mayor y las subastas.
- **Negociar títulos y cartas sin escribir nombres:** desde **Títulos**
  elige **Vender / negociar** o **Negociar esta carta**. El formulario
  muestra los participantes activos en una lista, el precio en dinero
  Monopoly y dos confirmaciones separadas de vendedor/comprador.
  Los títulos hipotecados muestran el interés y el capital adicional
  para levantar la hipoteca, además del total según lo seleccionado.
  Cancelar el formulario no mueve dinero. Después se solicitan las
  tarjetas NFC J/J y, si procede, P; la operación sigue bajo el
  mismo control atómico del servidor.
- **Vender un título para pagar una deuda** es posible: en **Títulos**,
  el deudor puede vender una propiedad sin construcciones por un precio
  positivo. Se exigen consentimiento bilateral, fondos y autorización NFC
  del vendedor, comprador y etiqueta P cuando esté registrada. La deuda
  **no desaparece**: después de entregar físicamente el título se paga
  desde **Pagar**. No se permiten regalos durante una deuda.
- **Negociar un título hipotecado** está permitido sin construcciones
  en el grupo: el comprador paga inmediatamente el interés al banco y
  puede levantar la hipoteca en el mismo commit. Fuera de deudas se
  permiten transferencias por importe cero. No están implementados
  intercambios compuestos con múltiples títulos y cartas.
- Las cartas `PAY_EACH`/`COLLECT_EACH` del DEMO liquidan **un pago a la vez
  en orden de turno**, documentando cada transferencia, deuda y pago que ya
  no pueda efectuarse tras una quiebra. Una nueva acción explícita confirma
  cada pago posterior. Esto **no es una prelación oficial de acreedores**:
  si una partida heredada tiene deudas paralelas ante distintos acreedores
  **con activos que repartir**, su liquidación sigue bloqueada para evitar
  asignaciones arbitrarias. Con **cero efectivo, cero títulos y cero cartas
  retenidas**, la quiebra puede confirmarse explícitamente y registra
  el importe impagado de **cada** acreedor. En modo NFC se exigen las
  tarjetas de todos ellos.
- Las cartas físicas para salir de la cárcel pueden transferirse o venderse
  entre jugadores con consentimiento, mediante el inventario ya existente.
  No se duplican ejemplares y en modo NFC se exigen ambas tarjetas J.
- El catálogo admite `income_tax_policy`: el DEMO sigue en `FIXED` ($200
  para la casilla 4). Un perfil que indique
  `CHOICE_FIXED_OR_WORTH` ofrece elegir entre fijo y 10 % del patrimonio;
  si el resultado no fuera un importe entero, la elección porcentual se
  bloquea hasta verificar el redondeo de la edición.

Se mantiene el perfil `DEMO_US_CLASSIC` como **DRAFT**. La política de
impuestos, reclamación de rentas y subastas no se etiqueta como oficial
hasta identificar el manual exacto de la caja.

## Verificar cambios


~~~bash
python -m unittest discover -s tests -p "test_*.py" -v
node --test tests/*.test.mjs
python -m compileall -q src scripts tests
node --check src/monopoly_nfc/static/app.mjs
# Prueba opcional con Chromium REAL, contra una SQLite temporal:
# Requiere chromium-browser, requests y websockets en Termux.
python tests/browser_e2e.py
python tests/browser_recovery.py
# Partidas completas por controles de Chromium (2–6 jugadores):
python tests/browser_table_games.py
# Casos focalizados de interrupción, con fixtures temporales declarados:
python tests/browser_table_games.py --only-interruptions
python scripts/manage.py check
git status --short
~~~


Las pruebas cubren reglas puras, SQLite, API, concurrencia, recibos, reinicios,
backups, NFC simulado y **tres partidas completas con ganador** (2, 4 y 6
jugadores). También incluyen quiebra por banco/jugador, hipotecas heredadas,
subastas y cartas físicas retenidas.
**No** sustituyen el cotejo reglamentario de la caja real, ni una partida física.

## Fuentes y límites de entrega

- [Especificación íntegra v2.0](docs/especificacion_v2.md).
- [Estado de implementación, cobertura y bloqueos](docs/estado_implementacion.md).
- [Estabilización 0.11.0: correcciones económicas, deudas y distribución](docs/estabilizacion_final_2026-11-09.md).
- [Auditoría iterativa 0.10.0: continuidad, recuperación y pruebas móviles](docs/auditoria_iterativa_2026-11-09.md).
- [Correcciones verificadas tras la auditoría](docs/correcciones_auditoria_2026-11-08.md).
- [Correcciones de la segunda auditoría](docs/correcciones_segunda_auditoria_2026-11-08.md).
- [Matriz de conformidad y correcciones recurrentes](docs/matriz_conformidad_demo.md).
- [Auditoría inicial sin correcciones](docs/auditoria_tres_partidas_2026-11-08.md).
- [Prueba NFC física](docs/nfc-smoke-test.md).

Quedan pendientes para un modo `OFFICIAL_STRICT` real: identificar la
edición exacta, contrastar 28 títulos y 32 cartas físicas, validar los
casos de reglamento aún no modelados, comprobar NFC con hardware y ejecutar
partidas completas sobre la mesa. Las reglas ambiguas deben bloquearse con
`RULE_NOT_VERIFIED`, no resolverse inventando montos.

## Git

`develop` es la rama de trabajo; `main` no se modifica en ciclos de
desarrollo. No hay remoto configurado por diseño.
