# Estado de implementación de MonopolyNFC

**Versión vigente:** 0.11.1 · **Rama:** develop · **Modalidad:** `DEMO_ONLY`
(`DEMO_US_CLASSIC` con `status=DRAFT`). La implementación usa Python 3.11+,
Flask, Waitress, SQLite local y frontend HTML/CSS/JS sin framework. Los datos
de cada partida y el inventario NFC se guardan privadamente en SQLite.

Este documento describe el **estado actual del software**; la
[especificación v2](especificacion_v2.md) es un antecedente funcional y las
auditorías previas son registros históricos, no pasos vigentes de instalación.
Los procedimientos se mantienen solo en el [README](../README.md).

## Capacidades implementadas

- Un banco ficticio local en Android/Termux, servidor `127.0.0.1` y UI móvil
  offline en Chrome del propio teléfono. Temas claro, oscuro y automático;
  filtros de títulos, teclado táctil de dados, historial legible y PIN local.
- Partidas `2–6` participantes, partidas nuevas/históricas, $1,500 iniciales,
  dados físicos introducidos manualmente, dobles, cárcel, SALIDA y
  corrección de dados antes de confirmar movimiento compatible.
- 40 casillas y 28 títulos del perfil DEMO; compra, renta optativa,
  subasta de títulos, escasez y subasta de edificios, inventario de casas y
  hoteles, hipotecas, traspasos, construcciones y venta uniforme.
- Deudas, pagos de cartas a varios participantes con secuencia explícita,
  negociación de títulos hipotecados, venta de activos para pagar deuda,
  bancarrota en las situaciones verificadas y condición de victoria.
- Tarjetas J reutilizables entre partidas, etiquetas P vinculadas a títulos,
  preparación NDEF protegida contra sobrescritura, relectura/verificación,
  consulta NFC de solo lectura y autorización contextual de J/P en modo NFC.
- Libro mayor de doble entrada, operaciones atómicas e idempotentes,
  recibos, claves causales, versiones de partida y auditoría; corrección
  compensatoria **limitada a la última operación compatible** con PIN y
  confirmación física, sin borrar las operaciones originales.
- Cuatro migraciones SQL versionadas y verificadas, WAL, backup online con
  API SQLite, restauración offline con staging y respaldo del estado previo,
  lock de instancia, CLI instalada y distribución wheel autónoma.

La versión 0.11.1 usa `src/monopoly_nfc/editions/demo_us_classic.json` como
catálogo empaquetado y `src/monopoly_nfc/migrations/` como fuente de verdad
de estructura. `pyproject.toml` define dependencias y versión de distribución.
`src/monopoly_nfc/static/app.css` contiene tokens visuales reales.

### Garantías operativas incorporadas

- `init-db` crea y valida en staging y publica una sola SQLite completa;
  rechaza rutas inseguras o instancias ya incompatibles. No hace migraciones
  implícitas.
- `check` valida integridad básica, claves foráneas, historial y checksums,
  además de la estructura esperada derivada de las migraciones (objetos,
  columnas, índices y claves foráneas). Si falta una tabla esencial no devuelve
  falso `ready`.
- `backup` escribe/verifica la copia en staging y la publica únicamente al
  terminar; un fallo no deja un `backup-*.sqlite3` aparentemente válido.
- `upgrade-db` requiere servidor detenido, crea respaldo, copia el estado
  a staging, aplica allí las migraciones completas y publica el resultado
  solamente tras verificar. Un fallo no deja una versión parcial en la base viva.
- `restore-db` requiere servidor detenido, mismo esquema, validación staging
  e invariantes de partidas, respaldo previo y comprobación de resultado;
  no elimina manualmente archivos WAL que pudieran pertenecer a otra conexión.
- `serve` usa Waitress en loopback, verifica base actual, bloquea un segundo
  servidor y devuelve errores explícitos. El script de inicio exige el
  entorno virtual instalado.
- La CLI del wheel y la del checkout comparten implementación; por defecto
  sus instancias son distintas, tal como documenta README.

**Alcance de las garantías:** `check` no representa una certificación de
partidas físicas, ni una validación de reglas de ediciones reales, ni la
inspección de todos los invariantes económicos históricos. Una restauración
puede rechazarse si el esquema no coincide. Para volver a esquema anterior
se exige **también software compatible**, no una reversión automática
inventada. La copia previa se conserva para recuperación manual controlada.

## Límites y pendientes reales

1. Identificar la edición física exacta, revisión del manual, 28 títulos
   y 32 cartas; contrastar los efectos y políticas antes de habilitar
   `OFFICIAL_STRICT`. El catálogo incluido es `DRAFT`.
2. Verificar sobre hardware real la escritura, lectura y relectura Web NFC
   en Chrome Android y repetir partidas físicas. NDEF es clonable: no hay
   autenticación criptográfica del portador.
3. Resolver conforme a reglamento verificado la distribución de **activos**
   en insolvencia heredada con varios acreedores, así como acuerdos
   multicarta/multipropiedad aún no implementados.
4. Validar comportamiento con lector de pantalla, interacción alrededor de
   una mesa real y revisiones específicas de seguridad y accesibilidad.
5. Antes de un release formal: ejecución completa de pruebas, instalación
   aislada wheel, evidencia sobre una edición real, validación de hardware y
   publicación aprobada. No hay remoto ni tags configurados.

## Pruebas y evidencia

Las pruebas Python de reglas, concurrencia, API, recuperación, migraciones,
backups, distribución y NFC simulado están en `tests/`. La
[matriz de conformidad](matriz_conformidad_demo.md) asocia escenarios y pruebas.
Los recorridos Chromium se hacen con bases temporales y pueden usar eventos
NDEF simulados. Los informes anteriores incluyen partidas simuladas con
ganador (2, 4 y 6 jugadores) y recorridos Chromium de 2–6 participantes;
**no** son evidencia de partidas físicas ni hardware NFC certificado.

La auditoría operativa posterior añadió regresiones para estructura ausente,
índices omitidos, fallo de bootstrap, fallo de una migración posterior,
restauración con esquema incompatible y copia incompleta. El resultado de
cada ejecución se debe verificar de nuevo en su commit; los recuentos
históricos no sustituyen una corrida vigente.

### Registro histórico recuperable mediante Git

| Fecha / versión | Informe original | Commit |
|---|---|---|
| 2026-11-08, auditoría inicial | `docs/auditoria_tres_partidas_2026-11-08.md` | `9a4641e` |
| 2026-11-08, primeras correcciones | `docs/correcciones_auditoria_2026-11-08.md` | `144d7a1` |
| 2026-11-08, segunda auditoría | `docs/correcciones_segunda_auditoria_2026-11-08.md` | `6f8ecbd` |
| 2026-11-09, 0.10.0 | `docs/auditoria_iterativa_2026-11-09.md` | `3fc3ce6` |
| 2026-11-09, rediseño | `docs/rediseño_ux_ui_mobile_first_2026-11-09.md` | `1ebf4d1` |
| 2026-11-09, 0.11.0 | `docs/estabilizacion_final_2026-11-09.md` | `b7d5ecf` |

Los documentos retirados del árbol activo siguen recuperables en el historial
local, por ejemplo con `git show COMMIT:ruta/del/informe.md`. Esta decisión
evita presentar resultados históricos y problemas ya corregidos como
instrucciones vigentes. El historial de Git se preserva sin reescrituras.

**Clasificación:** aplicación experimental DEMO funcional; no versión
reglamentaria oficial, no servicio de pagos y no certificación NFC física.
