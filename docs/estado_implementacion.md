# Estado de implementación de MonopolyNFC

## Modalidades

**DEMO_US_CLASSIC (DRAFT):** catálogo de demostración de 40 casillas,
28 propiedades y dos conjuntos de 16 efectos de carta. Las cantidades son
referencias de un tablero estadounidense histórico; los textos de las cartas
no constituyen una transcripción ni una certificación de ninguna edición.

**OFFICIAL_STRICT:** deliberadamente rechazado hasta contar con perfil
`VERIFIED` respaldado por manual, títulos físicos y cartas. La mera
existencia de datos en JSON no autoriza una partida reglamentaria real.

## Implementado y probado en software

- Interfaz móvil offline, temas claro/oscuro/sistema, navegación de
  partida, títulos, historial y controles de banquero.
- Registro de 2 a 6 jugadores, saldo inicial y estados de partida.
- Tiradas físicas introducidas por usuarios, dobles, SALIDA, casillas,
  movimientos guiados, cárcel y selección de efectos de cartas DEMO.
- Compras, subastas, rentas optativas y su caducidad, construcción/venta
  uniforme, hoteles, inventario, hipotecas, levantamiento, negociación
  simple y obligaciones por deudas.
- Insolvencia asistida DEMO y cola de subastas al banco en determinadas
  condiciones; acciones físicas pendientes y confirmadas.
- NFC NDEF J y P permanentes: reserva/activación mediante relectura y
  consulta. La tarjeta J identifica material físico, no a una persona; se
  asigna temporalmente a un participante y ficha en cada partida. El modo NFC
  exige una tarjeta J única por participante; la DEMO sin tarjetas se conserva.
- SQLite con FK, WAL, 3 migraciones comprobadas, libro mayor de dos
  asientos, clave causal, versionado optimista, idempotencia, API y
  recuperación, backups online verificados y restauración offline con staging.
- Servidor Waitress loopback, control de Origin/Host/CSRF, cookie y PIN
  local para administración.

**Importante:** estas pruebas incluyen simulación de acciones y API, pero no
acreditan una partida completa con piezas ni comprobación de Web NFC físico.

## Modelo de identidad y material NFC (8 de noviembre de 2026)

La fuente de verdad permanente es el inventario `nfc_tags`, junto con
`property_tag_links` y el catálogo de edición versionado. Una tarjeta NFC
J es un **objeto reutilizable del Monopoly**, no un usuario ni un monedero
con dinero independiente. `game_players` conserva `game_id`, ficha, nombre
local, `nfc_tag_id` opcional o exigido y el saldo de `accounts`; los títulos
`game_properties` también son propios de `game_id`. No hay perfiles
personales globales.

La tercera migración incorpora `games.require_player_cards`: 0 permite
DEMO sin NFC y mantiene partidas existentes; 1 obliga a vincular tarjetas
J activas, distintas por partida, antes de iniciar. Los identificadores
permanentes se reutilizan al finalizar una partida, pero se crean nuevos
participantes y saldos. La API de inventario no devuelve el texto NDEF.

Regresiones: cambio de participante y ficha utilizando las mismas dos tarjetas
entre dos partidas, rechazo de tarjeta duplicada dentro de una partida,
impedimento de iniciar sin tarjetas, preservación del catálogo P, copia
consistente y migración de v2 a v3. El recorrido Chromium reproduce dos
participantes con tarjetas **NFC simuladas**, sin alegar contacto físico.

## QA autónoma del 8 de noviembre de 2026

Se comprobó el estado inicial en `termux-main`: `develop` limpio,
Waitress en `localhost:8080` y SQLite íntegra. La base real contenía una
partida en registro, por lo que **todas las operaciones mutantes de QA** se
hicieron con bases SQLite independientes en un directorio temporal; no se
reinició ni se canceló la partida real.

**Hallazgo corregido:** el indicador global de solicitud ocupada deshabilitaba
los botones de navegación, pero no los restablecía después de recibir una
respuesta. La prueba Chromium descubrió que no se podían abrir Títulos,
Historial ni Más después de una compra. El control ahora recuerda y restablece
únicamente los botones deshabilitados por la operación, sin habilitar opciones
ilegales. Está cubierto por el recorrido end-to-end.

**Pruebas de navegador real (Chromium headless de Termux):** arranque JS,
ancho móvil de 390 px sin desplazamiento horizontal, partida de dos jugadores,
registro, dados, movimiento, compra y confirmación física simulada, fin del
turno, navegación, hipoteca/levantamiento, historial, temas claro/oscuro,
PIN de banquero, respaldo SQLite, rechazo de preparación NFC con una partida
abierta, recarga del documento y reinicio completo de Waitress. Se contrasta
el estado persistido y se exige ausencia de excepciones JavaScript.

Comando reproducible: `python tests/browser_e2e.py`. Levanta un servidor
Waitress y Chromium aislados, y destruye únicamente sus archivos temporales;
requiere `requests`, `websockets` y `chromium-browser` como utilidades
**opcionales de QA**, no como dependencias de producción.

Se mantienen además las suites Python y Node de reglas, de seguridad HTTP,
de backups/restauración, de concurrencia y de simulación con 2, 4 y 6
jugadores. El ensayo del navegador **no** controla Chrome Android real ni
contacta un tag NDEF físico: esa evidencia sigue pendiente.

## Limitaciones y requisitos antes de una versión oficial

1. Obtener la caja exacta, SKU/revisión del manual, 28 tarjetas de título,
   dos barajas físicas y políticas de hipoteca/impuestos/subasta/vencimiento.
2. Validar y revisar la totalidad de la matriz T-001..T-110 de
   [especificación v2.0](especificacion_v2.md). Las pruebas automatizadas
   existentes no equivalen a aprobar esa matriz completa.
3. Implementar y verificar los casos reglamentarios que siguen bloqueados,
   particularmente subastas de edificios escasos, acuerdos con múltiples
   títulos/cartas, transferencia de hipotecas y reglas de insolvencia de
   la edición; la DEMO no debe interpretarse como una implementación universal.
4. Completar contexto NFC de todas las transacciones oficiales. La
   lectura NDEF por sí misma no autentica a su poseedor.
5. Cotejar 32 cartas, sin asumir que los efectos DEMO corresponden exactamente.
6. Probar etiquetas físicas en Chrome Android (escribir, leer, reabrir,
   releer), reconectar Termux y jugar partidas de 2, 4 y 6 personas
   cuando el tablero lo permita.
7. Revisar accesibilidad con lector de pantalla y contraste real,
   tolerancia a recuperación física y pruebas de seguridad de navegador.

## Garantías y límites

Las transacciones confirmadas por el motor se registran en SQLite. El
backend revalida fondos, propietario, versión y piezas al confirmar. El
estado puede guardarse y reanudarse; un error de integridad debe bloquear el
commit, no corregir balances silenciosamente.

No es una plataforma de pagos. Todos los importes representan unidades de
Monopoly ficticias y ningún escaneo solitario modifica dinero.

**Clasificación de entrega:** aplicación DEMO ejecutable / software
experimental funcional; **no release oficial final ni certificación NFC**.
