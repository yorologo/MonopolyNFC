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

## Cómo empezar una DEMO

1. Abre `http://localhost:8080` y pulsa **Crear partida DEMO**.
2. Registra entre **2 y 6 participantes** con fichas diferentes. Los $1,500
   iniciales se acreditan una vez por registro.
3. Lanza los **dos dados físicos** e introduce sus resultados. Mueve la ficha
   a la posición indicada y confirma el movimiento.
4. Resuelve la casilla: compra/subasta, renta, carta, impuesto o cárcel.
   Los títulos deben entregarse físicamente cuando el sistema lo indique.
5. Consulta **Títulos** para construir, vender edificios, hipotecar o
   negociar; **Historial** para consultar eventos; **Más** para NFC y
   administración.

Los cobros se confirman desde acciones contextualizadas, nunca por acercar
una etiqueta accidentalmente. La aplicación no detecta por sí sola los dados,
la carta robada ni el movimiento real de las piezas.

Las tarjetas J NDEF pueden vincularse voluntariamente al registrar un jugador,
pero el modo DEMO también funciona sin NFC. Los pagos DEMO no exigen NFC:
el uso de etiquetas no es prueba criptográfica de identidad.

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

## NFC y diagnóstico

El ensayo de lectura/escritura/relectura de NDEF está accesible en
**http://localhost:8080/diagnostics/nfc**. Se requiere Chrome Android,
permiso NFC y una etiqueta **vacía y regrabable**. No se utiliza el UID del
tag como identidad ni se reescribe una propiedad entre partidas.

Para usar etiquetas de jugador/título, abre **Más**. La reserva es persistida,
la escritura se confirma por relectura y el sistema bloquea la preparación
normal durante una partida abierta. Ver
[guía de prueba NFC](docs/nfc-smoke-test.md).

## Verificar cambios


~~~bash
python -m unittest discover -s tests -p "test_*.py" -v
node --test tests/*.test.mjs
python -m compileall -q src scripts tests
node --check src/monopoly_nfc/static/app.mjs
# Prueba opcional con Chromium REAL, contra una SQLite temporal:
# Requiere chromium-browser, requests y websockets en Termux.
python tests/browser_e2e.py
python scripts/manage.py check
git status --short
~~~


Las pruebas cubren reglas puras, SQLite, API, concurrencia, recibos, reinicios,
backups, NFC simulado y simulaciones reproducibles con 2, 4 y 6 jugadores.
**No** sustituyen el cotejo reglamentario de la caja real, ni una partida física.

## Fuentes y límites de entrega

- [Especificación íntegra v2.0](docs/especificacion_v2.md).
- [Estado de implementación, cobertura y bloqueos](docs/estado_implementacion.md).
- [Prueba NFC física](docs/nfc-smoke-test.md).

Quedan pendientes para un modo `OFFICIAL_STRICT` real: identificar la
edición exacta, contrastar 28 títulos y 32 cartas físicas, validar los
casos de reglamento aún no modelados, comprobar NFC con hardware y ejecutar
partidas completas sobre la mesa. Las reglas ambiguas deben bloquearse con
`RULE_NOT_VERIFIED`, no resolverse inventando montos.

## Git

`develop` es la rama de trabajo; `main` no se modifica en ciclos de
desarrollo. No hay remoto configurado por diseño.
