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
- NFC NDEF J y P: reserva/activación mediante relectura, identificación
  contextual de consulta y vinculación opcional de J en registro DEMO.
- SQLite con FK, WAL, 2 migraciones comprobadas, libro mayor de dos
  asientos, clave causal, versionado optimista, idempotencia, API y
  recuperación, backups online verificados y restauración offline con staging.
- Servidor Waitress loopback, control de Origin/Host/CSRF, cookie y PIN
  local para administración.

**Importante:** estas pruebas incluyen simulación de acciones y API, pero no
acreditan una partida completa con piezas ni comprobación de Web NFC físico.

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
