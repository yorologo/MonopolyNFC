# MonopolyNFC

Banca virtual **local y de dinero ficticio** para Monopoly físico: los dados,
cartas, fichas, títulos y piezas siguen sobre la mesa. Termux ejecuta Flask,
SQLite y Waitress; Chrome Android muestra la interfaz y, opcionalmente, usa NFC.

**0.11.1 — DEMO jugable, no versión reglamentaria certificada.** El perfil
`DEMO_US_CLASSIC` es un ejemplo de tablero estadounidense, no cotejado con
la caja real. No se ha demostrado lectura/escritura de etiquetas NFC reales
en Chrome Android; los ensayos simulados no sustituyen la prueba física.

## 1. Instalar y comprobar (Termux)

Se requiere Python 3.11+ con `venv`/`pip`, una copia autorizada del repositorio
y Chrome Android. No se necesita root, Node para producción ni servicios cloud.
**No hay remoto Git configurado**: el proyecto no ofrece un `git clone` público.

Desde la raíz del repositorio:

~~~sh
python -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/monopoly-nfc init-db
.venv/bin/monopoly-nfc check
.venv/bin/monopoly-nfc serve --port 8080
~~~

Desde otro terminal, verifica:

~~~sh
curl -fsS http://127.0.0.1:8080/api/v1/health
~~~

Resultado esperado: HTTP 200, `"status":"ready"`, `"schema_ready":true`
y `"mode":"DEMO_ONLY"`. Después abre **http://localhost:8080** en Chrome
**del mismo teléfono**. La salud HTTP valida servicio y esquema, **no**
certifica hardware NFC, reglas de una edición ni partidas reales.

Para iniciar de nuevo usa `.venv/bin/monopoly-nfc serve --port 8080`.
`bash scripts/start_app.sh --port 8080` es un acceso directo desde el checkout:
exige el entorno instalado y nunca cambia silenciosamente al Python global.
`scripts/manage.py` se conserva solo por compatibilidad con herramientas.

**Parar:** `Ctrl+C` en la consola. **Reiniciar:** esperar a que el servidor
termine y volver a ejecutar `serve`. El bloqueo de instancia rechaza un
segundo servidor. Android puede suspender Termux; el estado de la partida
persiste en SQLite.

## 2. Primera partida DEMO

1. Elige **Crear partida DEMO sin NFC** o **Crear partida con tarjetas NFC**
   (requiere tarjetas J preparadas).
2. Determina el orden inicial con los dados físicos y registra en ese orden
   **2–6 jugadores**, usando fichas distintas. Cada uno recibe $1,500 ficticios.
3. Lanza ambos dados físicamente, registra resultados, mueve la ficha y
   confirma. Se permite corregir dados compatibles **antes** de mover.
4. Resuelve compras, rentas, subastas, cartas, impuestos, cárcel, deudas,
   hipotecas y piezas; entrega títulos y construcciones reales cuando se pida.
5. **Títulos** administra inmuebles y tratos; **Historial** contiene recibos
   y corrección de última operación; **Más** gestiona PIN, NFC y respaldos.

La aplicación **no** detecta dados, fichas ni cartas físicas. El escaneo
aislado de una tarjeta nunca carga ni transfiere dinero.

### NFC reutilizable

**Más → Identificación NFC:** prepara tarjetas **J** para participantes y
etiquetas **P** para los 28 títulos. Selecciona cada elemento, escribe sobre
un tag NDEF **vacío**, retíralo y vuelve a acercarlo para verificar. No se
sobrescriben etiquetas. La preparación se permite antes de iniciar o durante
`REGISTERING`, no en `ACTIVE`/`PAUSED`.

Una J identifica el objeto físico reutilizable, no una persona ni una cuenta
permanente. Los nombres, saldos, títulos y fichas pertenecen a cada partida.
El modo NFC exige J de los actores y P vinculadas según la operación. Las
lecturas se realizan en contexto y pueden reintentarse, pero nunca ejecutan
por sí solas una transacción. Consultar J/P es siempre de **solo lectura**.
NDEF estático no ofrece autenticidad criptográfica.

Para la verificación física usa [guía NFC](docs/nfc-smoke-test.md)
y `http://localhost:8080/diagnostics/nfc`. La prueba no altera la banca.

### Límites económicos y correcciones

La DEMO incluye escasez y subasta de edificios, tratos de títulos hipotecados
y cartas de cárcel retenidas. Los pagos multipartes de cartas se confirman
uno a uno. Una deuda se liquida explícitamente incluso después de vender un
título. Los bienes ante **varios acreedores concurrentes** sin política
verificada continúan bloqueados antes de adjudicar activos arbitrariamente.
`OFFICIAL_STRICT` no está disponible hasta verificar manual, títulos y cartas.

Desde **Historial → Corregir última operación**, el PIN de banquero autoriza
una compensación **acotada** de operaciones compatibles registradas desde
0.11.0; en modo NFC se exigen las tarjetas/etiquetas afectadas. Se preservan
los asientos originales y se concilian piezas físicas. No se revierten
bancarrotas ni operaciones cuyo contexto anterior sea desconocido.
Restaurar toda la base es una operación distinta.

## 3. Configuración y distribución

El checkout editable usa `instance/monopoly.sqlite3`; un wheel fuera del
checkout usa `~/.monopoly-nfc/`. **Son instancias distintas**: cambiar de
modalidad no mueve ni recupera automáticamente partidas.

Para mantener una ubicación definida, usa una ruta **absoluta** cuyo padre
exista y **la misma variable para todos los comandos**:

~~~sh
export MONOPOLY_NFC_INSTANCE="/ruta/privada/monopoly-instance"
.venv/bin/monopoly-nfc init-db
.venv/bin/monopoly-nfc check
~~~

Directorios privados 0700; SQLite, claves y respaldos 0600. Enlaces
simbólicos y permisos inseguros se rechazan. No se versiona `instance/`.

Construcción de wheel:

~~~sh
.venv/bin/python -m pip wheel . --wheel-dir dist
~~~

Incluye HTML, CSS, JS, migraciones, edición DEMO y diagnóstico. El wheel
instalado dispone de la misma entrada `monopoly-nfc`. Para instalación
offline copia también ruedas de las dependencias y usa `pip install
--no-index --find-links /ruta/dist monopoly-nfc` en otro entorno virtual.
La validación existente corresponde a Termux/POSIX, no a todas las plataformas.

## 4. Mantener, diagnosticar, actualizar y recuperar

La interfaz canónica y única para operar es `monopoly-nfc`. Desde el
checkout usa el prefijo `.venv/bin/`.

| Operación | CLI | Restricción |
|---|---|---|
| Bootstrap | `init-db` | Idempotente; no sobrescribe SQLite existente |
| Diagnóstico | `check` | Solo verifica; nunca repara ni migra |
| Inicio | `serve --port 8080` | Únicamente loopback |
| Respaldo | `backup` | Permitido con servidor activo |
| Migraciones | `upgrade-db` | **Servidor detenido** |
| Restauración | `restore-db backup-....sqlite3 --confirm RESTAURAR` | **Servidor detenido**, mismo esquema |

Usa `monopoly-nfc --help` o `monopoly-nfc <comando> --help` para la sintaxis
exacta. `check` valida historial y hashes de migraciones, esquema esencial,
integridad básica y referencias SQLite. **No** verifica cada acción de juego
ni una prueba NFC física. Si falla, detén operaciones: no lo repares borrando
`schema_migrations`, copiando WAL activo o reinicializando la base.

Los backups usan `sqlite3.Connection.backup()`, se comprueban **antes de
publicarse** y conservan el patrón `backup-*.sqlite3`. No hay eliminación
automática de respaldos: verifica la recuperabilidad antes de borrar copias.

### Actualizar sin perder partidas

No hay remoto, `update.sh` ni releases automáticos. Obtén por un canal
autorizado la nueva versión de código o wheel. **Preserva también la versión
anterior del software**, necesaria si se revierte un esquema.

1. Identifica el checkout/wheel activo, la variable de instancia y el esquema.
2. Ejecuta `check` y `backup`; guarda el nombre de la copia y el artefacto
   de software anterior.
3. **Detén el servidor** y comprueba que ha liberado el bloqueo.
4. Instala la nueva versión sin cambiar implícitamente de instancia.
5. Ejecuta `upgrade-db`: crea un respaldo, migra en staging y publica solo
   después de verificar. No hay migración implícita durante `serve`.
6. Ejecuta `check`, inicia `serve` y vuelve a consultar `/api/v1/health`.
   Un error significa **NO PASS** y requiere diagnóstico antes de jugar.

### Restaurar o retroceder de versión

Para recuperar una copia **del mismo esquema**, con el servidor detenido,
ejecuta `restore-db NOMBRE_EXACTO --confirm RESTAURAR`. Se verifica staging,
se crea antes un respaldo del estado actual y se comprueba el resultado.
Reconcilia títulos/piezas físicas y revisa recibos antes de jugar.

Un backup anterior a una migración puede usar **otro esquema**. La CLI nueva
lo rechaza deliberadamente. Para retroceder, recupera **primero una versión de
software compatible con ese esquema** en entorno controlado; valida el
respaldo, detén cualquier servidor y utiliza esa versión para restaurarlo.
No existe un downgrade SQL genérico ni se debe inventar uno. Si el software
compatible no está disponible, conserva el backup y **no** lo restaures con
un esquema incorrecto.

## 5. Desarrollo, releases y referencias

Verificación reproducible desde el checkout:

~~~sh
.venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
node --test tests/*.test.mjs
.venv/bin/python -m compileall -q src scripts tests
node --check src/monopoly_nfc/static/app.mjs
.venv/bin/monopoly-nfc check
git diff --check
git status --short
~~~

QA opcional con Chromium real y **NFC simulado**: `tests/browser_e2e.py`,
`tests/browser_recovery.py` y `tests/browser_table_games.py`; requiere
`chromium-browser`, `requests` y `websockets`. Las pruebas mutantes usan
instancias temporales y no validan el hardware físico.

No hay tags/releases formales ni despliegue externo. Antes de publicar se
debe comprobar versión de paquete/API, wheel aislado, migraciones, restauración,
regresiones, ausencia de datos/secrets en el artefacto y límites de hardware
y de reglamento. La publicación requiere decisión explícita.

Fuentes de verdad:

- [Estado vigente y antecedentes verificables](docs/estado_implementacion.md).
- [Matriz de conformidad DEMO y pruebas](docs/matriz_conformidad_demo.md).
- [Prueba física NFC](docs/nfc-smoke-test.md).
- [Especificación inicial v2 (histórica)](docs/especificacion_v2.md).

Los informes históricos están preservados mediante Git; los commits están
enumerados en `estado_implementacion.md`. **develop** es rama de integración;
`main` permanece estable y no se ha configurado remoto.
