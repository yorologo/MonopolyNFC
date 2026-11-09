# Estado de implementación de MonopolyNFC

Actualización 0.11.0: la distribución wheel independiente y la corrección
acotada de operaciones confirmadas están implementadas. El detalle de
alcance, evidencia y límites vigentes está en
[estabilización final](estabilizacion_final_2026-11-09.md). Las auditorías
anteriores se conservan como registros históricos, incluidos sus pendientes
al momento de ejecución. NFC físico y certificación de edición siguen
requiriendo evidencia externa.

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
- Compras, subastas de propiedades y escasez de edificios con solicitantes
  explícitos, rentas optativas y su caducidad, construcción/venta uniforme,
  hoteles, inventario, hipotecas, levantamiento, traspaso de títulos
  hipotecados y obligaciones por deudas.
- Bancarrota DEMO ante banco u otro jugador, incluidas transferencias de
  hipotecas, intereses de títulos heredados, cartas de cárcel y subastas
  obligatorias si quedan dos o más participantes; turno del eliminado omitido.
  Acciones físicas pendientes siguen requiriendo confirmación.
- Alta guiada NFC desde Más: catálogo de los 28 títulos con franja de color,
  estado registrado/pendiente, protección contra sobrescritura y diálogo de
  éxito únicamente después de verificar la relectura. Compatible con
  preparación de partida (REGISTERING); bloqueado durante juego activo.
- NFC NDEF J y P permanentes: reserva/activación mediante relectura y
  consulta. La tarjeta J identifica material físico, no a una persona; se
  asigna temporalmente a un participante y ficha en cada partida. El modo NFC
  exige una J única por participante, lecturas contextuales para operaciones
  económicas y las P cuando estén vinculadas. La DEMO sin tarjetas se conserva.
  En 0.9.0 la autorización J/J/P recorre todas las tarjetas en una sola
  sesión NFC y admite reintentos sin cancelar la operación. Una consulta
  J muestra saldo y títulos; P abre la ficha de la casilla, sin transferir.
  El historial es legible y mantiene JSON técnico bajo un desplegable.
  El indicador de conexión solo muestra ONLINE después de respuestas HTTP.
  En 0.9.1 se descartan resultados de NFC que llegan después de detener
  el lector, navegar o reanudar otra sesión, sin alterar la partida.
  La autorización enseña instrucciones desde la primera tarjeta y ofrece
  cancelación visible. Los intercambios de títulos y cartas reutilizan
  un formulario nativo HTML `dialog` con selector de comprador,
  precio e intereses de hipoteca, dos consentimientos explícitos y
  cancelación segura; se eliminaron los prompts de nombre exacto.
- SQLite con FK, WAL, 4 migraciones comprobadas, inventario por ejemplar de
  cartas de cárcel retenidas, libro mayor de dos
  asientos, clave causal, versionado optimista, idempotencia, API y
  recuperación, backups online verificados y restauración offline con staging.
- Servidor Waitress loopback, control de Origin/Host/CSRF, cookie y PIN
  local para administración.

**Importante:** se han completado tres partidas **simuladas** con ganador
(2, 4 y 6 participantes), además de recorridos de Chromium headless con NFC
simulado. No acreditan una partida completa con piezas reales ni la lectura
Web NFC física en Chrome Android.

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
3. Resolver contra la edición física las reglas que continúan no verificadas:
   distribución de **activos** entre acreedores concurrentes heredados
   (el caso sin bienes se resuelve registrando cada saldo impagado con
   confirmación), prelación oficial (el DEMO procesa cartas multiparte
   por orden de turno), acuerdos compuestos de varios títulos/cartas
   y variantes de subastas, rentas e impuestos.
4. Completar pruebas de hardware y definir el nivel de confianza NFC
   requerido: la presencia de un token NDEF clonable no constituye
   autenticación criptográfica de la persona ni prueba infalsificable de lectura.
5. Cotejar 32 cartas, sin asumir que los efectos DEMO corresponden exactamente.
6. Probar etiquetas físicas en Chrome Android (escribir, leer, reabrir,
   releer), reconectar Termux y jugar partidas de 2, 4 y 6 personas
   cuando el tablero lo permita.
7. Revisar accesibilidad con lector de pantalla y contraste real,
   tolerancia a recuperación física y pruebas de seguridad de navegador.

## Cambios posteriores a la segunda auditoría

La escasez real de casas y hoteles se resuelve mediante solicitudes
explícitas y la infraestructura existente de subastas; la compra no resta
piezas hasta ser pagada. Los títulos hipotecados pueden transferirse entre
jugadores con el interés obligatorio y levantamiento opcional. Frente a
acreedores distintos, la bancarrota rechaza resoluciones sin soporte
reglamentario y conserva todas las deudas y propiedades. La UI y la API
aplican las verificaciones contextuales de tarjetas J y etiquetas P.
La referencia detallada está en
[correcciones de la segunda auditoría](correcciones_segunda_auditoria_2026-11-08.md).

## Matriz de regresión y políticas de edición (0.9.1)

Las obligaciones de cartas a múltiples jugadores se procesan de forma
secuencial y auditable, sin crear deudas a varios acreedores simultáneamente.
La demanda de edificios superior al inventario se adjudica mediante
subastas sucesivas, probadas con 3/2, 4/2, 2/1 y hoteles. Ahora cada
solicitud representa **una unidad**, de modo que dos jugadores pueden
competir por tres casas cuando el banco solo tiene dos. Se comprueba
cada solicitud proyectando las construcciones uniformes y el
presupuesto para la puja mínima. La misma regla de
`auction_start`/`auction_step` se usa en subastas de títulos y edificios.
El precio fijo de construcción sigue vigente cuando no hay competencia,
con retirada explícita de solicitudes que no puedan pagarlo.
Un título sin construcciones también puede venderse durante una deuda
sin cancelar ni alterar esa obligación; el comprador y el vendedor
se verifican con sus tarjetas NFC.
La quiebra heredada con varios acreedores **sin activos** exige confirmación
y registra los importes impagados; con activos mantiene el rechazo seguro.
Las cartas físicas de cárcel pueden negociarse sin duplicación.
La política fiscal por defecto del DEMO sigue fija; la opción porcentual
solo aparece en perfiles que la habilitan expresamente y cuya exactitud
de redondeo pueda verificarse. La lista de pruebas y límites se conserva en
[matriz de conformidad DEMO](matriz_conformidad_demo.md).

## Garantías y límites

Las transacciones confirmadas por el motor se registran en SQLite. El
backend revalida fondos, propietario, versión y piezas al confirmar. El
estado puede guardarse y reanudarse; un error de integridad debe bloquear el
commit, no corregir balances silenciosamente.

No es una plataforma de pagos. Todos los importes representan unidades de
Monopoly ficticias y ningún escaneo solitario modifica dinero.

## Correcciones posteriores a la auditoría

El [informe inicial](auditoria_tres_partidas_2026-11-08.md) queda conservado
como evidencia histórica. La implementación y sus pruebas posteriores están
en [correcciones de la auditoría](correcciones_auditoria_2026-11-08.md).
El perfil permanece expresamente en modo **DEMO**, no OFFICIAL_STRICT.

**Clasificación de entrega:** aplicación DEMO ejecutable / software
experimental funcional; **no release oficial final ni certificación NFC**.
