# Estabilización diferencial de MonopolyNFC 0.11.0

## Estado recuperado y protección de datos

Inicio: `develop`, HEAD `3fc3ce6`, 0.10.0, SQLite v4. CSS y JavaScript de
Gemini modificados sin confirmar; informe Mobile First sin seguimiento.
Se preservaron bytes y hashes en `instance/audits/stabilization-20261109/`.
La base real contiene una sola partida REGISTERING, versión 0, sin jugadores
ni etiquetas registradas. Respaldo verificado antes de cualquier cambio:
`backup-20261109T143137Z-48042897.sqlite3`.

Base actual verificada: 142 pruebas Python, 8 JavaScript y recorrido Chromium
con cero excepciones JS. Se registra el rediseño en un commit independiente,
sin reinterpretar sus afirmaciones de validación física como evidencia nueva.

## Diseño y plan

Autorización: ejecución autónoma solicitada por el usuario. Conservar reglas
DEMO DRAFT, diseño Gemini, loopback, PIN, NFC contextual, ledger e idempotencia.

1. [x] Recuperar contexto y validar/preservar el rediseño y estado real.
2. [x] Recuperación económica: compensar **la última operación compatible**
   con el mismo motor transaccional y libro mayor. Guardar únicamente los
   cambios de estado necesarios en `audit_log`, sin borrar eventos, recibos,
   transacciones ni asientos originales. Bloquear ante acciones posteriores
   dependientes, estado divergente, operación ya revertida o no soportada.
   Usar PIN de banquero y las tarjetas J/P afectadas en modo NFC. Mostrar
   vista previa y reconciliación física explícita reutilizando componentes.
3. [x] Deudas: reproducir diferencialmente colas, subastas e insolvencias.
   Corregir pérdida de contexto dentro de reglas actuales; conservar bloqueos
   de reparto entre acreedores no definido. No establecer prelaciones nuevas.
4. [x] Distribución: recursos en el paquete y CLI nativa setuptools, sin
   dependencias nuevas. Instalar wheel en entorno aislado fuera del checkout,
   iniciar, crear/migrar base, abrir UI/diagnóstico y comprobar reinicio.
5. [x] Validar regresiones afectadas, NFC simulado, móviles 320/360/390/430,
   persistencia y datos reales intactos; revisión de código y commits cohesivos.

### Decisiones de recuperación

Se descarta restaurar una copia SQLite para corregir una jugada: también
eliminaría acciones posteriores, inventario NFC e información ajena.
Se descarta un sistema general de eventos/replay. La corrección acotada
usa el `BEGIN IMMEDIATE`, versionado, recibos, `_transfer`, `_physical` y
`audit_log` existentes. La versión del estado y la historia siempre avanzan.
Se permite confirmar material y pausar/reanudar mientras se decide corregir;
otras acciones posteriores bloquean la corrección para no interpretar sus
dependencias. No se revierte una bancarrota ni se infiere el estado anterior
de operaciones antiguas que no hayan guardado el contexto necesario.

### Verificaciones previstas

- Dinero/activos antes y después de compra, renta, pago de deuda, trato,
  construcción/venta e hipotecas; compensación atómica y única.
- Doble solicitud, versión desactualizada, NFC ausente/equivocado, divergencia,
  lectura tras reinicio y confirmación material pendiente.
- Deudas heredadas con acreedores distintos: solventes y sin activos frente
  a reparto ambiguo de activos; colas después de quiebras encadenadas.
- Wheel sin checkout ni PYTHONPATH, recursos y checksum de migraciones,
  permisos, instancia persistente e interfaz y NFC diagnóstico accesibles.

## Hallazgos y evidencia

| Prioridad | Pendiente o reproducción | Causa y resolución |
|---|---|---|
| P1 | Una quiebra deja otra deuda insolvente abierta sin pendiente: `END_TURN` bloquea y no se puede declarar la siguiente quiebra | Las ramas de finalización ignoraban otras deudas abiertas. `_continue_obligations` conserva el mismo orden de selección existente y reanuda la siguiente obligación antes de continuar. |
| P1 | Deuda de tercer intento de cárcel junto con otras deudas pierde dados/movimiento, según qué deuda se pague primero | Se guardaban `jail_dice` solo en el primer pendiente y se aplicaba la salida solo si la última deuda pagada era la multa. Se conserva `jail_move={debt_id,dice}` y se ejecuta el movimiento verificado al completar las obligaciones. Contexto ausente o mezclado ambiguamente se rechaza antes de transferir. |
| P2 | Multa `jailpay:` pagada antes de otra deuda deja al jugador en cárcel | La salida dependía de no tener más deudas. Se libera al pagar esa multa y se mantiene el bloqueo económico restante. |
| P2 | CH-11, dos quiebras por intereses heredados y dos títulos hipotecados pierden `card_queue` al pasar por las subastas del banco | Se conserva la cola en `BANK_AUCTION_QUEUE`, `NEXT_BANK_AUCTION` y todas las liquidaciones. Se registran ambos pagos omitidos por eliminación; no se inventan transferencias. La interfaz explica ahora la omisión sin pedir dinero al eliminado. |
| P2 | No existe corrección económica después del commit | Nueva corrección acotada dentro del motor existente: diferencias mínimas en `audit_log`, huella del estado, compensación de cada transferencia y restauración atómica de estados. Historial y ledger originales intactos; versión creciente, PIN, NFC J/P y reconciliación física. |
| P2 | Corregir y volver a cobrar una renta/deuda o cerrar la misma subasta choca con la causa única original | El identificador de obligación sigue siendo el mismo, aunque el pago anterior haya sido compensado. `_transfer` recorre una cadena de causas explícitas: cada pago anterior debe tener su transferencia compensatoria antes de admitir otra aplicación. Un pago vigente sigue impidiendo duplicados. |
| P2 | Wheel 0.10.0 sin HTML/JS/CSS, edición, migraciones, diagnóstico ni CLI; instancia calculada dentro del venv | Recursos canónicos bajo el paquete, `setuptools.package-data`, entrada `monopoly-nfc` y CLI compartida con wrapper compatible. Checkout conserva `instance/`; instalación usa `~/.monopoly-nfc/` o variable absoluta. Nueve recursos trasladados sin alterar un byte, sin dependencias nuevas ni duplicados editables. |
| P2 | `upgrade-db` en una instancia inexistente lanza traceback; una instancia simbólica recibe un lock antes de rechazarse | Se valida con `_db_path` antes de abrir el lock, se rechazan enlaces y se usa `O_NOFOLLOW` cuando está disponible. La CLI devuelve error controlado sin crear datos en rutas rechazadas. |

No se reprodujeron defectos P0. Cada corrección se verificó con reproducción
RED → GREEN. Las deudas entre varios acreedores que pueden pagarse completamente
ya funcionaban: hipotecar Baltic y pagar 10 y 20 deja saldos `[0,1510,1520]`.
Se añadió una regresión, sin reimplementar ese comportamiento. La liquidación
con patrimonio a repartir entre distintos acreedores sigue bloqueada por
falta de una política verificada; no se trató como un fallo a ocultar.

### Recuperación y trazabilidad

Se cubren compras, negociaciones, hipotecas, edificios, subastas, rentas,
deudas, cartas, impuestos, movimientos y decisiones de cárcel compatibles.
Solo se conservan las filas que cambiaron, su estado anterior/posterior y los
identificadores de transferencias; no hay replay ni segunda historia de juego.
Los saldos se restauran exclusivamente mediante `_transfer`, nunca con un
`UPDATE balance` de recuperación. Las obligaciones pendientes creadas por error
pueden retirarse conservando sus eventos y datos originales en la evidencia
de auditoría. Los asientos, transacciones, recibos y eventos no se eliminan.

Se conserva la autorización J/P originalmente exigida y se añaden todos los
participantes afectados. El endpoint exige sesión de banquero además de
Host/Origin/CSRF. La interfaz permite volver a autorizar tras caducar el PIN.
Una compensación ya realizada, una petición desactualizada, un cambio de estado
o acciones posteriores dependientes se rechazan. Un fallo provocado después
de compensar las dos patas de un trato deja dinero, activos y auditoría
exactamente como antes: el rollback abarca toda la corrección.

### Validación final

- **172 pruebas Python aprobadas**, 90.918 s, incluyendo 17 de recuperación,
  7 de continuidad de deudas, 5 de distribución y las regresiones existentes.
  La suite existente de partidas programáticas de 2/4/6 jugadores llegó de
  nuevo a ganador: 615/753/1083 operaciones. Se ejecutó por los cambios en
  `_transfer`; no se repitieron las cinco partidas masivas de Chromium.
- **8 pruebas JavaScript aprobadas** tras cambiar únicamente las rutas de
  los módulos de diagnóstico movidos. Compilación Python, sintaxis JS y
  `git diff --check` aprobados.
- **Chromium existente aprobado**, cero excepciones JavaScript: escritura y
  relectura NDEF simuladas, consultas, cancelación, respuestas tardías,
  J/J/P, hipotecas, tratos, cárcel, deuda y recuperación tras reinicio.
- **Chromium focalizado aprobado**: toque emulado de dados y selección/suma
  coherentes; vista previa de corrección en 320/360/390/430; cancelar sin
  cambios; PIN caducado y reautorización; reembolso, recarga, recompra y bloqueo
  por operaciones posteriores. En modo NFC: J equivocada, cancelación y
  corrección con J/P, sin dinero antes de completar la autorización.
- **Cadena compleja por UI aprobada** con fixtures temporales declarados:
  cuatro jugadores, dos quiebras, dos títulos hipotecados, dos subastas,
  dos omisiones registradas sin cobro y turno legítimo del jugador siguiente.
- **Distribución aprobada** en venv nuevo sin checkout ni PYTHONPATH, con
  instalación sin índice desde wheels de dependencias preparados antes.
  Waitress real sirve UI, módulos, estilos, diagnóstico y edición. Tras
  reiniciar conserva una compra y permite compensarla. Migración instalada
  v1→v4 conserva datos de prueba y produce backup 0600. Directorio 0700,
  SQLite 0600, rutas inválidas rechazadas antes del lock y loopback preservado.
- **Revisión independiente completada**: 17 pruebas de recuperación, 7 de
  continuidad y casos adicionales de cartas/movimiento/subasta/reaplicación
  aprobados, sin hallazgos P0–P3 reproducibles. Comparación de recursos y CSS
  idéntica a la base Gemini. El primer intento se interrumpió por cuota del
  servicio; el reintento completó la revisión. No se atribuye hardware ni
  suite masiva independiente a esa revisión.

Una ejecución temprana de suite coincidió con el traslado de recursos y falló
por rutas cargadas previamente. Fue invalidada y sustituida por las ejecuciones
con rutas estables; los resultados anteriores no se presentan como aprobados.
Una última repetición focalizada completó los tres escenarios pero falló al
eliminar el perfil temporal de Chromium. Se identificó una carrera en el
cierre del ensayo: ahora solicita `Browser.close` y espera la salida antes
de limpiar el directorio. La repetición completa terminó con código 0.

### Instancia real y entrega

El servidor de `localhost:8080` responde con **0.11.0** y recursos de interfaz
y diagnóstico accesibles. Antes de reiniciar se creó otro respaldo consistente:
`backup-20261109T194126Z-41fa467d.sqlite3`. La comparación de **todas las tablas**
antes/después fue idéntica: una partida REGISTERING, versión 0, sin jugadores
ni etiquetas NFC. Se mantiene SQLite v4, sin migraciones de esquema nuevas.
Todos los ensayos mutantes se hicieron sobre bases temporales.

Gemini se preservó en `1ebf4d1` antes de comenzar el trabajo propio. El CSS y
su informe mantienen exactamente los hashes iniciales. Los cambios de JS
añaden la recuperación y mensajes justificados, sin reemplazar dados, filtros,
carrusel, tarjetas, temas ni navegación. `develop` sigue siendo integración;
`main` no se modifica y no hay publicación remota.

Artefacto verificado:
`instance/audits/stabilization-20261109/dist/monopoly_nfc-0.11.0-py3-none-any.whl`

SHA-256: `876198865fe007066ee6199ce4d53d27203db22c54a877b1e42e6df50225298e`.
Sus módulos y recursos coinciden con el código final. No incluye instancia,
SQLite, claves ni datos reales. Registros, manifest y capturas quedan en
`instance/audits/stabilization-20261109/`, excluidos de Git.

### Archivos y mecanismos reutilizados

- Motor: `engine.py` y nuevo `recovery.py`; se reutilizan transacción,
  invariantes, asientos, recibos, auditoría, validación J/P y acciones físicas.
- Interfaz/API: `__init__.py`, `static/app.mjs`, `templates/index.html`;
  se reutilizan diálogo, estilos Gemini, aviso, estado ocupado y lector continuo.
- Distribución: `pyproject.toml`, `db.py`, `catalog.py`, nuevo `cli.py`,
  wrappers/servidor de diagnóstico y recursos canónicos movidos; `.gitignore`
  excluye únicamente productos de construcción habituales adicionales.
- Pruebas: `test_economic_recovery.py`, `test_debt_queue_recovery.py`,
  `test_distribution.py`, `browser_recovery.py`, cierre de `browser_e2e.py`,
  caso API y rutas de pruebas JS.
- Documentación actualizada: README, estado de implementación y este informe;
  los informes históricos y el documento Gemini se conservan.

## Resultado y límites

**PASS_WITH_NOTES** para los pendientes técnicamente verificables del alcance.
No quedan defectos conocidos P0/P1 en los flujos evaluados. No se habilita
reparto ambiguo de patrimonio entre acreedores ni se infiere el estado previo
de operaciones antiguas sin contexto suficiente. Las bancarrotas no se
revierten. El perfil permanece DEMO DRAFT: la edición oficial exige manual,
tablero, títulos y cartas cotejados. La distribución se verificó en el entorno
POSIX/Termux disponible, sin afirmar compatibilidad con sistemas no ensayados.

## Hardware

ADB instalado pero `adb devices -l` no muestra dispositivos conectados.
Existe `termux-nfc`, pero no hay etiquetas físicas registradas ni disponibles
para un ensayo asistido. No se activan escrituras NFC sobre material real.
Las pruebas de toque son eventos emulados de Chromium; no acreditan teclado
Android, gestos del sistema ni lectura/escritura NFC físicos.
