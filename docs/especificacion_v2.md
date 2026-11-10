# Monopoly NFC — Especificación funcional, reglamentaria y técnica integral
> **DOCUMENTO HISTÓRICO (7 de noviembre de 2026).** Esta especificación
> se redactó **antes** de la implementación de MonopolyNFC. Sus árboles de
> archivos, comandos de instalación, Tailwind y afirmaciones de que «no existe
> código» describen aquella fase y **no son instrucciones vigentes**.
> La implementación actual usa Flask + Waitress + SQLite + CSS propio, con
> `pyproject.toml`, la CLI `monopoly-nfc` y un perfil `DEMO_ONLY`.
> Para operar usa [README](../README.md), para limitaciones vigentes
> [estado de implementación](estado_implementacion.md) y para verificación
> [matriz de conformidad](matriz_conformidad_demo.md).
>

> **Versión:** 2.0 · **Revisión:** 7 de noviembre de 2026 · **Idioma:** es-MX  
> **Origen:** revisión crítica de `Monopoly_NFC_Especificacion_Tecnica.md` (v1.0).  
> **Estado real:** **documentación revisada; NO es una aplicación terminada, ni se ejecutó código del proyecto, ni se comprobó hardware NFC**. El material proporcionado es un documento Markdown, no un repositorio con implementación.  
> **Plataforma de referencia:** teléfono Android con NFC y Chrome, interfaz Web NFC, servidor Flask y SQLite ejecutados localmente en Termux, interfaz Tailwind compilada sin CDN.  
> **Juego físico:** tablero, fichas, dos dados, cartas, títulos, 32 casas y 12 hoteles; **dinero exclusivamente virtual del juego**.  
> **Participantes:** **2–6** por partida en el diseño revisado, sujeto a que la edición física admita ese número. Mínimo seis tarjetas NFC genéricas de jugador para partidas de seis personas y 28 etiquetas de propiedad para un tablero clásico de 40 casillas.  
> **Reglamento:** definido por **edición + revisión del manual**; las reglas familiares no se mezclan silenciosamente con las oficiales.

---

## Índice

1. [Alcance, metodología y certeza de las conclusiones](#1-alcance-metodología-y-certeza-de-las-conclusiones)
2. [Auditoría y cuatro iteraciones de mejora](#2-auditoría-y-cuatro-iteraciones-de-mejora)
3. [Objetivo del producto y decisiones](#3-objetivo-del-producto-y-decisiones)
4. [Monopoly clásico: reglas fundamentales](#4-monopoly-clásico-reglas-fundamentales)
5. [Tablero clásico de 40 casillas y catálogo de propiedades](#5-tablero-clásico-de-40-casillas-y-catálogo-de-propiedades)
6. [Perfiles de edición: discrepancias y reglas configurables](#6-perfiles-de-edición-discrepancias-y-reglas-configurables)
7. [Ciclo de vida de partida y registro NFC de jugadores](#7-ciclo-de-vida-de-partida-y-registro-nfc-de-jugadores)
8. [Turnos, dados, desplazamientos y SALIDA](#8-turnos-dados-desplazamientos-y-salida)
9. [Casillas, cartas y efectos encadenados](#9-casillas-cartas-y-efectos-encadenados)
10. [Compras, subastas y alquileres](#10-compras-subastas-y-alquileres)
11. [Casas, hoteles, inventarios y escasez](#11-casas-hoteles-inventarios-y-escasez)
12. [Hipotecas, ventas y negociaciones](#12-hipotecas-ventas-y-negociaciones)
13. [Cárcel, deudas, bancarrota y victoria](#13-cárcel-deudas-bancarrota-y-victoria)
14. [Contrato de identificación y operaciones NFC](#14-contrato-de-identificación-y-operaciones-nfc)
15. [Interfaz, navegación, estados y accesibilidad](#15-interfaz-navegación-estados-y-accesibilidad)
16. [Arquitectura, compatibilidad y entorno Termux](#16-arquitectura-compatibilidad-y-entorno-termux)
17. [Máquinas de estado y motor determinista](#17-máquinas-de-estado-y-motor-determinista)
18. [Modelo de datos y restricciones SQL](#18-modelo-de-datos-y-restricciones-sql)
19. [Libro mayor, obligaciones e idempotencia](#19-libro-mayor-obligaciones-e-idempotencia)
20. [API REST, ejemplos y tratamiento de errores](#20-api-rest-ejemplos-y-tratamiento-de-errores)
21. [Seguridad, administración y recuperación](#21-seguridad-administración-y-recuperación)
22. [Estructura de repositorio e implementación](#22-estructura-de-repositorio-e-implementación)
23. [Pruebas, invariantes y casos límite](#23-pruebas-invariantes-y-casos-límite)
24. [Plan de trabajo y criterios de aceptación](#24-plan-de-trabajo-y-criterios-de-aceptación)
25. [Riesgos, decisiones abiertas y limitaciones](#25-riesgos-decisiones-abiertas-y-limitaciones)
26. [Fuentes y trazabilidad](#26-fuentes-y-trazabilidad)
27. [Anexos: flujos detallados, contratos y checklists](#27-anexos-flujos-detallados-contratos-y-checklists)

---

## 1. Alcance, metodología y certeza de las conclusiones

### 1.1 Qué se revisó

Se examinó la especificación v1.0 facilitada por el usuario (1,759 líneas). Se contrastaron los aspectos reglamentarios con manuales **primarios de Hasbro/Parker Brothers**, incluidos el material 00009 de la web de Hasbro México, el clásico estadounidense tradicional y la ficha G0009 (edición moderna); se consultaron referencias de Web NFC (Chrome/MDN), documentación de SQLite y la aclaración de Hasbro sobre venta de hoteles sin casas disponibles.

**Jerarquía de fuentes para las decisiones:**

1. Manual físico que acompaña **la caja concreta del usuario**, incluyendo tarjetas de título y cartas: determina nombres, cantidades y reglas de esa partida.
2. Manual original de Hasbro de **la misma referencia y revisión**: alternativa de referencia si el manual físico falta.
3. Otros manuales de Hasbro, con **edición declarada**: sirven para identificar variantes, no para sobrescribir la edición seleccionada.
4. Artículos y tablas de terceros: referencias auxiliares, **nunca prueba definitiva** para modificar la partida.
5. Decisiones técnicas del proyecto: no constituyen reglas de Monopoly y se marcan como `APP`, `PREFERENCIA` o `CASERA`.

### 1.2 Hechos confirmados y límites

- Varios Monopoly clásicos admiten **2–6 jugadores**; una referencia C1009 publicada en determinados mercados permite otras cantidades, razón adicional para parametrizar el máximo. **La app se diseña para 2–6** como requisito propio; no declara que todas las cajas admiten seis.
- El juego tradicional físico utiliza **40 casillas**, **28 títulos** (22 calles, cuatro ferrocarriles/estaciones y dos compañías de servicios), **32 casas**, **12 hoteles**, **dos dados** y, en las ediciones estándar consultadas, **$1,500 iniciales** por jugador.
- El instructivo descargable 00009 del sitio **es-MX** contiene ejemplos de calles de España (p. ej., «Calle Cea Bermúdez»). **La URL mexicana no es prueba de que los títulos correspondan a un tablero mexicano**.
- El manual Parker Brothers tradicional permite un plazo para reclamar renta distinto del usado en manuales actuales. Las subastas y ciertos cargos al transferir hipotecas también presentan diferencias históricas.
- Web NFC solo lee/escribe **NDEF** y su compatibilidad real depende de navegador, dispositivo, permisos, visibilidad y soporte de hardware.

### 1.3 Lo que NO se verificó

No se aportaron el código de Flask, HTML/JavaScript, esquema de BD real, archivos APK, tests, etiquetas de prueba, fotografías del tablero ni el manual físico específico. Por ello **no existe certificación funcional**; se proporcionan especificaciones, ejemplos y pruebas pendientes. Tampoco se transcriben en esta entrega las 32 cartas de una edición particular ni se declara correcto un catálogo mexicano sin revisar los componentes físicos.

### 1.4 Etiquetas de evidencia del documento

- `OFICIAL`: contenido comprobable en manual oficial de la edición indicada.
- `VARIABLE`: depende del manual/cartas/edición.
- `DISEÑO`: elección de implementación de Monopoly NFC.
- `EJEMPLO`: importe, nombre o JSON demostrativo, no resultado económico oficial general.
- `PENDIENTE`: requiere comprobación de dispositivo físico, artefacto o código.

## 2. Auditoría y cuatro iteraciones de mejora

### 2.1 Iteraciones realizadas sobre la especificación

| Iteración | Revisión | Cambios integrados en v2.0 | Resultado documental |
|---|---|---|---|
| **I. Reglas** | Manuales Hasbro y variantes | 2–6 jugadores, perfiles versionados, subastas, alquileres y caducidad, impuestos, cárcel, cartas, hoteles, hipotecas y bancarrota | Reglas separadas por edición |
| **II. Lógica y flujos** | Secuencias completas, concurrencia y dinero | Flujo de turno con reclamaciones no bloqueantes, eventos padre/hijos, transacciones obligatorias y cancelaciones seguras | Máquina de estados coherente y sin cobros automáticos por escaneo |
| **III. Implementación y protección** | Arquitectura, NFC, SQLite, API, amenazas y apagones | Contratos de identidad contextual, control de sesión local, protección contra reenvío, snapshots, validación cruzada y recuperación física | Riesgos identificados y mitigaciones definidas |
| **IV. QA y entrega** | Invariantes, escenarios extremos, trazabilidad de fuente, pruebas de aceptación | Matriz de pruebas, contadores de fichas/casas, planes de recuperación, puertas de salida y restricciones de edición | Documento auditable; **tests de app y hardware aún pendientes** |

Estas iteraciones se aplicaron **a la especificación**, no a código ausente. «Completo» significará que un escenario reglamentario conocido está definido o bloqueado de manera explícita, **no que la implementación haya pasado pruebas**.

### 2.2 Hallazgos y correcciones de mayor impacto

| ID | Prioridad | Hallazgo v1 | Corrección obligatoria v2 |
|---|---|---|---|
| A-01 | Crítica | Límite 2–4 pese a que la experiencia solicitada puede llegar a seis y múltiples cajas oficiales admiten 2–6 | Diseñar **2–6**, incluidas tarjetas, índices de turnos, UI, pruebas y estados |
| A-02 | Crítica | Manual de Hasbro es-MX tomado como posible catálogo local | Separar **idioma del PDF**, **SKU de la caja** y **región/nombres del tablero** |
| A-03 | Crítica | «Transferencia libre» de dinero en modo oficial | Solo pagos procedentes de **evento o negociación permitidos**; regalos/préstamos únicamente modo casero segregado |
| A-04 | Crítica | Renta pendiente podría bloquear siguiente tirada hasta confirmarse | Una reclamación **optativa no impide avanzar**; si vence por la tirada reglamentaria se descarta sin cargo |
| A-05 | Crítica | El pago por SALIDA exige NFC incluso tras haber identificado al jugador en el mismo evento | Escaneo ligado al **contexto de turno**; no pedir segunda lectura cuando el rol ya se verificó válidamente en esa operación |
| A-06 | Alta | Tarifa/prazo de alquiler sujetos a cambios mientras se reclama | Crear **instantánea inmutable de derecho, importe, acreedor y vencimiento** al aterrizar; validar su elegibilidad antes del cobro |
| A-07 | Alta | Confusión potencial entre coste del hotel y valor de venta en casos de escasez | Hotel es un **nivel 5**; compra: cuatro casas ya pagadas + coste de hotel; downgrade/venta según reglamento y stock físico |
| A-08 | Alta | Hotel sin cuatro casas disponibles puede dejar a un jugador bloqueado permanentemente | Incorporar aclaración oficial Hasbro de **liquidación uniforme del grupo** y un subflujo guiado |
| A-09 | Alta | Hipotecas transferidas simplificadas como 10 % universal | Perfil con acciones inmediatas y **política exacta de interés del manual**; no cobrar dos veces |
| A-10 | Alta | Subasta podía confundirse con venta privada fuera del aterrizaje | Subasta vinculada a **evento reglamentario** o inventario escaso; oferentes y ganador identificados; pago antes de adjudicar |
| A-11 | Alta | No quedaba resuelto el orden de cartas encadenadas con dobles y cárcel | Cola **determinista** de efectos con `effect_instance_id`, prioridad y límites contra ciclos ilegítimos |
| A-12 | Alta | Solicitud de «cobrar renta» podía congelar juego aun sin petición del propietario | Dos estados: `RENT_CLAIMABLE` (no bloqueante) y `DEBT_DUE` (bloqueante solo tras reclamo válido) |
| A-13 | Alta | Ejemplo de restricción SQL `turn_order BETWEEN 0 AND 3` | `0..5` para seis jugadores; índices compuestos que eviten asignaciones entre partidas |
| A-14 | Alta | Suma doble contable, propietario e inventario solo prometidos | Definir transacción única y verificadores postcommit con pruebas de propiedad |
| A-15 | Alta | «Escaneada» tomada como identidad incuestionable | Tokens NDEF **clonables y reproducibles por HTTP**; no afirmar autorización fuerte |
| A-16 | Alta | No estaba completamente definido el desfase físico al fallar después de mover piezas | Registrar `PHYSICAL_CONFIRMATION_PENDING` y asistente de **reconciliación después de interrupción** |
| A-17 | Alta | Catálogo de cartas incompleto antes de admitir partidas | Exigir **32 cartas estructuradas verificadas**, sus efectos y correspondencia física para modo asistido completo |
| A-18 | Media | Dado rápido aparece en algunos manuales y no estaba delimitado | **Excluido de v1 oficial estándar**; perfil opcional avanzado independiente, nunca implícito |
| A-19 | Media | Falta de definición de primeros jugadores empatados | Desempate solo entre los empatados con tirada nueva; sin movimiento de ficha |
| A-20 | Media | `COMMITTING` usado como estado recuperable tras caída | El estado efectivo es lo que diga la **BD**, y una operación se recupera por consulta de recibo o rollback, no por suposición del cliente |
| A-21 | Alta | Acciones administrativas podrían usarse como atajo de reglas | Roles especiales con PIN, motivo, confirmaciones y **asiento compensatorio**; nunca borrar historial |
| A-22 | Alta | Reglas de vivienda/hotel basadas en `min/max` sin tratar hoteles correctamente | Normalizar niveles `0..5`, exigir requisitos previos y equilibrar en compra/venta |
| A-23 | Media | Tarifas de impuestos antiguos podían mezclarse con el estándar | Política `FIXED` para manuales modernos verificados y `CHOICE_200_OR_10_PERCENT` **solo** cuando lo indique el manual |
| A-24 | Alta | Copias de BD WAL expuestas a corrupción si se copian archivos vivos | Backup mediante **API SQLite** y restauración en staging, comprobación de integridad y manifiesto |
| A-25 | Alta | Estado de una partida a medias antes de comenzar poco claro | Estados `REGISTERING`, `READY` y `ACTIVE`; registros iniciales reversibles por abandono sin afectar etiquetas |

### 2.3 Principio de cierre de vacíos

Si una carta, edición o combinación física no está documentada de manera fiable, el motor debe devolver `RULE_NOT_VERIFIED` y ofrecer **revisión controlada**. Es preferible detener una operación concreta a **inventar una regla o modificar dinero silenciosamente**.

### 2.4 Controles estáticos efectuados sobre esta versión

En la revisión documental final se verificó que el archivo Markdown se puede leer como UTF-8, que contiene **27 secciones principales** y que los **52 delimitadores de bloques de código** están emparejados. La numeración de los **110 casos T-001 a T-110** está completa y sin duplicados; el listado del tablero cubre de forma única las **40 posiciones 0–39**.

El **bloque SQL del esquema principal en §18.3 se ejecutó en SQLite con `PRAGMA foreign_keys=ON` sin errores de sintaxis**. El bloque de índices de §18.4 es **un fragmento de migración**: requiere crear primero la tabla `property_tag_links`, que deberá definirse en la implementación. Estas comprobaciones solo validan **estructura y sintaxis de una muestra técnica**, no pruebas del producto, de las reglas ejecutables ni del comportamiento NFC real.

## 3. Objetivo del producto y decisiones

### 3.1 Objetivo

**Monopoly NFC es un asistente de administración del juego físico**, no un Monopoly digital que simula el tablero. Una sola aplicación en el teléfono lleva la banca virtual, reglas, historial y propiedades. Los usuarios siguen tirando dados, moviendo fichas y tomando cartas físicas. Tarjetas/etiquetas NFC identifican jugadores y 28 títulos, **sin reprogramar propiedades entre partidas**.

### 3.2 Decisiones de arquitectura

| Clave | Decisión |
|---|---|
| D-01 | Plataforma: Android + Termux + Flask + SQLite + Chrome Web NFC; no requiere root. |
| D-02 | Un teléfono opera la banca, servidor, pantalla y lector NFC; no hay cuentas en línea. |
| D-03 | Máximo seis participantes activos; fichas distintas elegidas por jugador, tarjetas NFC **genéricas reutilizables**. |
| D-04 | Etiquetas de propiedades preparadas permanentemente y vinculadas a perfil de tablero físico. |
| D-05 | **Ningún escaneo solitario mueve dinero**; crea/llena contexto de lectura. |
| D-06 | Toda operación económica tiene causa reglamentaria, vista previa y confirmación; excepciones con PIN y auditoría. |
| D-07 | Modo `OFICIAL_ESTRICTO` predeterminado; reglas caseras aisladas en otro perfil y mostradas en pantalla. |
| D-08 | Solo una partida sin cerrar por dispositivo; históricos ilimitados y respaldos independientes. |
| D-09 | UI en español, estilo móvil, claro/oscuro/automático, offline, recursos locales. |
| D-10 | Banco virtual ilimitado; todas las entradas/salidas representadas en libro mayor de doble entrada. |
| D-11 | Arquitectura orientada a eventos, reglas puras y persistencia transaccional. |
| D-12 | Piezas físicas y estado digital deben conciliarse; NFC no detecta ni cuenta dados, casas u hoteles. |

### 3.3 Instrucciones físicas siempre visibles

Cada cambio confirmado de propiedad, carta retenida o edificio genera una instrucción accionable: «Entrega la tarjeta de título a Gato», «Retira cuatro casas y coloca un hotel», «Devuelve la carta de cárcel al mazo de Fortuna». La UI nunca afirma que un movimiento físico ocurrió porque la BD haya cambiado: registra la confirmación del usuario.

### 3.4 Exclusiones explícitas

Dinero real, banca bancaria, pagos NFC, juegos de apuestas, cartas bancarias EMV, NFC seguro criptográfico, juego remoto, sensores automáticos para dados o fichas, clonación de arte protegido y modo de dados rápidos **en la primera entrega estable**. Un futuro frontend Android nativo puede reutilizar el backend, pero **no sustituye silenciosamente** la arquitectura especificada.

## 4. Monopoly clásico: reglas fundamentales

### 4.1 Preparar la mesa

1. Comprobar edición física, tablero y manual: no usar una edición traducida distinta por coincidencia de idioma.
2. Elegir un **banquero**, que puede jugar y debe mantener separadas sus cuentas de las del banco (en la app se hace automáticamente).
3. Preparar las **32 casas, 12 hoteles, 28 títulos, dados, fichas y mazos**; mezclar por separado Fortuna/Suerte y Arca/Caja de Comunidad.
4. Cada participante recibe **$1,500** de dinero virtual mediante registro NFC **una sola vez**; el banco retiene títulos sin dueño y edificios no vendidos.
5. Elegir fichas distintas, colocar todas en SALIDA y asociar una tarjeta NFC genérica a cada participante.
6. Para elegir quién comienza, cada uno lanza dos dados; comienza la mayor suma y, si hay empate por el primer lugar, desempatar solo entre quienes empataron. Luego se juega en orden circular hacia la izquierda.
7. Los participantes eliminados se omiten sin alterar la secuencia relativa.

**No existen sueldos ni bonificaciones especiales por completar una ronda**. El dinero por pasar SALIDA se paga por movimientos válidos, no por contar rondas.

### 4.2 Resumen de reglas del turno

1. Si el jugador está preso, resolver primero su elección de salida de cárcel.
2. Si está libre, introducir ambos resultados de los dados (cada uno entre 1 y 6).
3. En la **tercera tirada doble consecutiva del mismo turno**, ir directamente a prisión **sin mover por esa tirada ni resolver aterrizaje**.
4. En otros casos, mover tantas casillas como indique la suma, confirmar movimiento físico y ejecutar la casilla de destino.
5. Si se sacó doble y no se fue a prisión, una vez resueltos los efectos se concede otra tirada **en el mismo turno**.
6. Sin doble o si fue a prisión, termina turno al resolver obligaciones que bloquean; pasa al siguiente jugador no quebrado.

### 4.3 Principios económicos oficiales

- Un título sin dueño que recibe aterrizaje válido puede comprarse al **precio impreso**; si el jugador no lo compra, **se subasta**, incluso si su motivo es insuficiencia de liquidez.
- El declinante **sí puede ofertar**; si nadie puja, el banco conserva el título.
- Renta **no automática**: el dueño debe reclamar dentro del plazo de la edición. El propietario del título hipotecado no puede cobrar renta por ese título.
- Al poseer un grupo de color completo, se **duplica la renta básica de calles sin edificios** que no estén hipotecadas, sujeto al perfil. Las tarifas con casas/hotel proceden de la tarjeta.
- Una casilla de **Estacionamiento Gratis** no entrega dinero en modo oficial.
- **No hay préstamos privados, regalos gratuitos de efectivo como operación autónoma ni acuerdos de inmunidad de renta** en modo oficial. Los acuerdos válidos pueden intercambiar dinero por propiedades o cartas retenidas.
- Los impuestos y multas se pagan al banco; no forman una «bolsa» en el centro.
- El banco nunca quiebra. Un jugador con $0 **no** quiebra por ese mero hecho, sino al no cubrir una deuda exigible después de las liquidaciones válidas.

### 4.4 Sueldo, prisión y edificios

- Al **pasar o caer en SALIDA** mediante desplazamiento ordinario permitido, cobrar $200 en el estándar consultado.
- Envíos directos a cárcel **no** pagan SALIDA por atravesar virtualmente el tablero.
- Se ingresa a cárcel por casilla «Ir a la cárcel», carta correspondiente o tres dobles consecutivos.
- Una persona en cárcel puede gestionar propiedades, rentas, subastas y construcciones.
- Construcción solo tras completar el grupo de color, uniformemente, máximo **cuatro casas** antes de hotel y máximo **un hotel** por calle.
- Hay **inventario físico finito**: 32 casas y 12 hoteles. No se crean piezas virtuales sustitutivas.

### 4.5 Variantes NO automáticas

| Práctica común | Modo oficial | Alternativa separada |
|---|---|---|
| Cobrar impuestos acumulados al caer en Estacionamiento Gratis | No | `HOUSE_RULE_FREE_PARKING` |
| Cobrar $400 por caer exactamente en SALIDA | No; se pagan $200 | `HOUSE_RULE_DOUBLE_GO` |
| Entregar propiedades libremente sin subasta | No tras rechazar compra | `HOUSE_RULE_NO_AUCTIONS` |
| Préstamos entre jugadores | No | `HOUSE_RULE_PRIVATE_LOANS`, fuera de estándar |
| Perdonar rentas por tratos | No | Modo casero, visible |
| Usar dado rápido rojo | No en perfil de **dos dados** | Perfil **Speed Die** verificado aparte |

## 5. Tablero clásico de 40 casillas y catálogo de propiedades

### 5.1 Recuento y estructura

- 40 posiciones, índice de software **0–39**, comenzando en SALIDA.
- 22 calles en **ocho** grupos de color de tamaños `[2,3,3,3,3,3,3,2]`.
- Cuatro estaciones/ferrocarriles (precios de $200 cada una en el tablero tradicional de EE. UU.).
- Dos servicios públicos (precios de $150 cada uno en la referencia estadounidense).
- Tres casillas Fortuna/Suerte, tres de Arca/Caja de Comunidad, dos impuestos y cuatro esquinas.
- Solo **28** de las 40 casillas admiten títulos adquiribles.

### 5.2 Mapa de posiciones de referencia estadounidense tradicional

**Advertencia:** esta tabla es un **ejemplo estructural estadounidense tradicional**, NO un catálogo verificado de la caja mexicana ni una copia exacta de G0009 2025. Por ejemplo, la casilla 6 aparece como «Oriental Avenue» en referencias tradicionales y como «Rhode Island Avenue» en la edición G0009 indicada por una fuente secundaria. **Usar `board_position` como identidad estable del mapa y `edition_property_id` para el título real**.

| Índice | Casilla de referencia (EE. UU.) | Tipo / grupo | Compra |
|---:|---|---|---:|
| 0 | GO / SALIDA | SALIDA | — |
| 1 | Mediterranean Avenue | MARRÓN | $60 |
| 2 | Community Chest | ARCA | — |
| 3 | Baltic Avenue | MARRÓN | $60 |
| 4 | Income Tax | IMPUESTO | — |
| 5 | Reading Railroad | FERROCARRIL | $200 |
| 6 | Oriental Avenue *(tradicional)* | AZUL CLARO | $100 |
| 7 | Chance | FORTUNA | — |
| 8 | Vermont Avenue | AZUL CLARO | $100 |
| 9 | Connecticut Avenue | AZUL CLARO | $120 |
| 10 | Jail / Just Visiting | CÁRCEL | — |
| 11 | St. Charles Place | ROSA | $140 |
| 12 | Electric Company | SERVICIO | $150 |
| 13 | States Avenue | ROSA | $140 |
| 14 | Virginia Avenue | ROSA | $160 |
| 15 | Pennsylvania Railroad | FERROCARRIL | $200 |
| 16 | St. James Place | NARANJA | $180 |
| 17 | Community Chest | ARCA | — |
| 18 | Tennessee Avenue | NARANJA | $180 |
| 19 | New York Avenue | NARANJA | $200 |
| 20 | Free Parking | GRATIS | — |
| 21 | Kentucky Avenue | ROJO | $220 |
| 22 | Chance | FORTUNA | — |
| 23 | Indiana Avenue | ROJO | $220 |
| 24 | Illinois Avenue | ROJO | $240 |
| 25 | B. & O. Railroad | FERROCARRIL | $200 |
| 26 | Atlantic Avenue | AMARILLO | $260 |
| 27 | Ventnor Avenue | AMARILLO | $260 |
| 28 | Water Works | SERVICIO | $150 |
| 29 | Marvin Gardens | AMARILLO | $280 |
| 30 | Go to Jail | IR A CÁRCEL | — |
| 31 | Pacific Avenue | VERDE | $300 |
| 32 | North Carolina Avenue | VERDE | $300 |
| 33 | Community Chest | ARCA | — |
| 34 | Pennsylvania Avenue | VERDE | $320 |
| 35 | Short Line | FERROCARRIL | $200 |
| 36 | Chance | FORTUNA | — |
| 37 | Park Place | AZUL OSCURO | $350 |
| 38 | Luxury Tax | IMPUESTO LUJO | — |
| 39 | Boardwalk | AZUL OSCURO | $400 |

Fuente auxiliar: [mapa de 40 casillas, MonopolyClub](https://monopolyclub.com/es/reglas/tablero-40-casillas); las reglas de funcionamiento se contrastaron con Hasbro. Los precios y nombres de una **partida real** se importan únicamente tras verificar el tablero y sus títulos.

### 5.3 Propiedades, precios y tarifas

Cada **calle** de una edición debe definir **o validar**: `property_id`, `board_position`, `name`, `color_group`, `price`, `mortgage_value`, `house_cost`, `hotel_cost`, `base_rent`, rentas con 1/2/3/4 casas y renta de hotel. El motor calcula la renta básica duplicada **derivándola del monopolio**, no duplicando permanentemente una cifra almacenada.

Cada **ferrocarril/estación** debe definir renta de 1/2/3/4 títulos del mismo dueño; en el clásico estadounidense `25/50/100/200`. Cada **servicio público** aplica `4 × suma de dados` si el dueño posee uno y `10 × suma de dados` si posee ambos, salvo carta especial o perfil. **Las propiedades hipotecadas continúan contando como propiedad del dueño para determinar el número poseído**, pero ese mismo título hipotecado no cobra renta, conforme a los manuales consultados.

**Importante:** no calcular tarifas de casas/hoteles a partir del **precio de compra** del título. Las rentas son valores **discretos impresos**, diferentes por calle, y deben importarse o revisarse una por una.

### 5.4 Validación del catálogo antes de aceptar el modo completo

La importación del perfil falla si: no tiene 40 casillas únicas; no hay exactamente 28 títulos activos del tablero clásico; se repiten posiciones; el conteo 22/4/2 es inválido; los grupos de color no tienen 2 o 3 integrantes; falta cualquier renta/tarifa/costo positivo requerido; la casilla 0 no es SALIDA; los tipos de casillas contradictorios no concuerdan con el tablero; o existe una carta que referencia una posición inexistente. Un perfil que no supera validación permanece `DRAFT`, no `VERIFIED`.

## 6. Perfiles de edición: discrepancias y reglas configurables

### 6.1 Identificación y versionado

Una edición queda representada por `edition_id`, `publisher`, `product_code`, `region`, `language`, `printing_or_year`, `manual_url_or_reference`, `manual_sha256`, `profile_version`, `status` y `profile_sha256`. Se distingue el **país de la web que sirve el PDF** del **tablero que aparece en las piezas físicas**. Los estados son `DRAFT`, `REVIEWED`, `VERIFIED` y `RETIRED`. Solo `VERIFIED` se puede utilizar para una partida completa en modo estricto.

Cuando se inicia un juego se guarda una **copia inmutable** del perfil: nombres, tipos, precios, rentas, construcciones, cartas, política de subastas, tasas y vencimientos. Una actualización posterior del catálogo no cambia partidas anteriores ni sus registros de auditoría.

### 6.2 Matriz de variantes verificables

| Política | Tradicional Parker Brothers (documento histórico) | Ejemplo Hasbro 00009 descargado en es-MX (material español 2013) | Requisito del motor |
|---|---|---|---|
| Dinero inicial | $1,500 | 1,500 unidades del juego | Importar del manual |
| Pago SALIDA | $200 | 200 unidades | `go_salary` |
| Subasta por rechazo | Obligatoria | Obligatoria | `auction_required=true` |
| Oferta inicial | Puede comenzar en cualquier monto | Comienza en 10, aumentos desde 1 | `auction_start`, `auction_step` |
| Reclamación de renta | Antes de la tirada del **segundo jugador siguiente** | Antes de la **siguiente tirada** | `rent_claim_expiry_rule` |
| Impuesto de ingresos | Elegir $200 o 10% del patrimonio **antes del cálculo** | Importe fijo indicado en tablero | `income_tax_kind` |
| Hipotecas recibidas por otro jugador | Cobros/recargos de interés descritos en su manual | Levantar inmediatamente o pagar 10% para mantenerla | `mortgage_transfer_policy` |
| Dado rápido | No es parte del juego tradicional de dos dados | Variante avanzada explícita en folleto | `speed_die_enabled=false` por defecto |
| Nombres de calles | EE. UU. tradicional | Ejemplos de calles españolas | Datos del tablero real |

El manual moderno estadounidense G0009 incorpora también un tratamiento de hipotecas a revisar **por su propio folleto**, no mediante inferencias de versiones antiguas. En caso de discrepancia prevalece el perfil exacto del juego físico.

### 6.3 Esquema JSON de configuración (ejemplo técnico NO listo para jugar)

```json
{
  "id": "EXAMPLE_CLASSIC_TWO_DICE",
  "status": "DRAFT",
  "source": {
    "product_code": "PENDING_PHYSICAL_CHECK",
    "region": "PENDING",
    "manual_sha256": "PENDING"
  },
  "version": 1,
  "max_players": 6,
  "starting_cash": 1500,
  "go_salary": 200,
  "jail_fine": 50,
  "houses_supply": 32,
  "hotels_supply": 12,
  "auction": {
    "mandatory_on_decline": true,
    "starting_bid": 10,
    "min_increment": 1,
    "allow_decliner": true
  },
  "rent_claim_expiry_rule": "NEXT_PLAYER_ROLL",
  "income_tax": { "kind": "FIXED_FROM_BOARD" },
  "mortgage_transfer_policy": "MANUAL_SPECIFIC",
  "dice_mode": "TWO_DICE",
  "free_parking_reward": 0,
  "physical_card_mode": true,
  "board": [],
  "properties": [],
  "chance_cards": [],
  "community_cards": []
}
```

**NO** activar ese JSON incompleto. Las colecciones se rellenan y certifican con la caja real. Las cantidades se almacenan como **enteros** en unidades de la banca ficticia, nunca como `float` ni cantidades monetarias MXN reales.

### 6.4 Modos de juego

- `OFFICIAL_STRICT`: exige perfil verificado, cartas físicas registradas y eventos válidos; no admite regalos, multas arbitrarias ni cambios de estado manuales.
- `OFFICIAL_ASSISTED`: mismo reglamento, pero ofrece asistencia administrativa ante discrepancias físicas o reglas insuficientemente modeladas; cualquier intervención se audita y aparece en el historial.
- `HOUSE_RULES`: separado y anunciado a todos los jugadores. Cada regla casera tiene identificador, explicación, versión y efecto sobre el motor. **Nunca se activa sin consentimiento explícito antes de iniciar**.
- `DEMO`: trabaja con eventos/etiquetas simulados; **no conserva la apariencia de una partida real** ni afecta las partidas oficiales.

## 7. Ciclo de vida de partida y registro NFC de jugadores

### 7.1 Estados de partida

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> REGISTERING
    REGISTERING --> READY: N participantes válidos
    READY --> ACTIVE: orden definido y perfil verificado
    ACTIVE --> PAUSED: pausa guardada
    PAUSED --> ACTIVE: reanudar
    ACTIVE --> FINISHED: un jugador activo
    CREATED --> ABANDONED
    REGISTERING --> ABANDONED
    READY --> ABANDONED
    ACTIVE --> ABANDONED: PIN y confirmación
    PAUSED --> ABANDONED: PIN y confirmación
```

- `CREATED`: edición elegida e instancia temporal.
- `REGISTERING`: tarjetas y fichas se vinculan; puede haber fondos iniciales registrados idempotentemente, pero el juego aún no ha comenzado.
- `READY`: participantes completos; tiradas de orden en progreso o finalizadas.
- `ACTIVE`: turnos y operaciones permitidos.
- `PAUSED`: partida y operaciones pendientes persistidas; ninguna operación mutante hasta reanudar.
- `FINISHED`: victoria natural; histórico cerrado, solo lectura.
- `ABANDONED`: partida cancelada por banquero, con historial guardado.

**Solo una partida `CREATED|REGISTERING|READY|ACTIVE|PAUSED` a la vez**. El servidor debe imponerlo con transacción/índice parcial, no solo con botones ocultos.

### 7.2 Registro de seis jugadores potenciales

1. Elegir edición verificada y número **2–6**, limitado además por las fichas físicamente disponibles en el perfil.
2. Seleccionar una ficha libre y escanear **tarjeta genérica NDEF activa**.
3. Comprobar que la tarjeta no está asignada ya en esa partida, que la ficha no se repite y que el token corresponde a `PLAYER`.
4. En **una sola transacción**, crear `game_participant`, `account`, evento `INITIAL_FUNDS`, asiento `BANK −1500 / PLAYER +1500` y clave de registro idempotente.
5. Confirmar ficha y saldo inicial; pasar al siguiente registro sin que un escaneo accidental registre dos personas.
6. Registrar lanzamientos iniciales para establecer orden. Desempatar tiradas máximas; todos comienzan en posición 0.
7. Inicializar **28 propiedades del juego** como `owner_id=NULL` (banco), sin edificios ni hipotecas; cargar stock físico 32/12 y mazos. Iniciar turno del primer jugador.

**Regla de reparación:** un intento de registro repetido con el mismo `registration_key` y misma tarjeta devuelve el registro previo sin $1,500 adicionales. Si el servidor se cae a mitad del proceso, la transacción entera se revierte.

### 7.3 Nuevo juego, continuidad y reemplazos

Cada nueva partida reutiliza los **vínculos permanentes NFC**, pero crea participantes, cuentas, propiedades, cartas, inventario y turnos **nuevos**; el saldo de partidas anteriores nunca se arrastra. Una tarjeta previamente utilizada puede representar una ficha distinta en una partida nueva. El módulo de preparación NFC normal se bloquea desde `CREATED` hasta `PAUSED`, inclusive; la reposición urgente de etiqueta/tarjeta es una **excepción administrativa**, no una preparación silenciosa.

### 7.4 Terminar o abandonar

La victoria requiere **un solo jugador no eliminado** y ninguna obligación reglamentaria o subasta obligatoria que pueda modificar ese resultado pendiente de resolver. El cierre manual/temprano **no** se registra como victoria oficial: usar `ABANDONED` o un modo alternativo de final previamente pactado.

## 8. Turnos, dados, desplazamientos y SALIDA

### 8.1 Modelo de turno

`turn_id`, `game_id`, `participant_id`, `ordinal`, `state`, `consecutive_doubles`, `roll_count`, `opened_at`, `closed_at`. Subestados:

- `JAIL_DECISION` cuando procede.
- `AWAITING_ROLL` antes de una tirada ordinaria.
- `PHYSICAL_MOVE_PENDING` después de calcular destino y antes de confirmar que la ficha se movió.
- `RESOLVE_LANDING` para interpretar casilla.
- `BLOCKING_EVENT` solo si hay una compra/subasta obligatoria en curso, deuda exigible u otro evento que realmente impida el turno.
- `EXTRA_ROLL` después de un doble válido y todas sus consecuencias.
- `TURN_COMPLETE` cuando se cumplen condiciones de cierre.

### 8.2 Orden de procesamiento de una tirada

```text
registrar dados físicos (1..6, 1..6)
  -> validar turno activo, identidad/contexto e idempotencia
  -> ¿tercer doble consecutivo?
       sí -> marcar tirada -> enviar a cárcel -> no mover -> cerrar turno
       no -> calcular ruta y cruces legítimos de SALIDA
             -> registrar movimiento lógico + obligación de sueldo
             -> solicitar confirmación del movimiento físico
             -> resolver destino y efectos encadenados
             -> liquidar obligaciones bloqueantes
             -> ¿doble y no cárcel? sí: otra tirada del mismo jugador
             -> si no: avanzar al siguiente jugador no eliminado
```

Al inicio de un nuevo turno, `consecutive_doubles=0`. Si se saca doble en una tirada empleada **para salir de cárcel**, esa tirada mueve, pero **no** habilita otra tirada. Una carta que exige lanzar dados **para calcular renta** nunca aumenta el contador de dobles de movimiento.

### 8.3 Ruta y sueldo

Para avance ordinario: `destino = (origen + dado_a + dado_b) % 40`. Guardar **origen, destino, dirección, distancia, casillas recorridas, causa y secuencia**. El sueldo por SALIDA se emite **por cruce o aterrizaje legítimo**, no porque `destino < origen` sin evaluar la ruta: esa simplificación falla en movimientos por carta, retrocesos y traslados.

Casos:

- `39 + 2 -> 1`: cruza SALIDA, un abono de $200.
- `38 + 2 -> 0`: aterriza exactamente en SALIDA, un abono de $200.
- Ir a cárcel desde 30 o carta: **traslado directo**, no da sueldo por SALIDA.
- Retroceder tres casillas por carta: se registran como `MOVE_BACK`; **no** pagan SALIDA por avanzar hacia atrás.
- Avanzar a SALIDA por carta: se acredita conforme al efecto del manual y su propio `effect_instance_id`, incluso si ese turno ya se había pasado antes por SALIDA por otra causa legítima.

Una única tirada puede activar una cadena de efectos, pero cada derecho de cobro tiene **clave única derivada del evento**; no se puede pulsar «Cobrar SALIDA» fuera de ese flujo.

### 8.4 Caducidad de rentas pendientes sin bloqueo artificial

Al registrar la tirada de otro jugador que cierra la ventana de reclamación según perfil, el backend realiza, **dentro de la misma transacción**, lo siguiente: identificar derechos `RENT_CLAIMABLE` aún no reclamados, marcarlos `EXPIRED`, guardar evento `RENT_EXPIRED` y **solo entonces** registrar la nueva tirada. **No se impide lanzar por una renta aún no reclamada.**

Una renta ya **reclamada antes del vencimiento** deja de ser optativa: crea una obligación `DEBT_DUE` y debe resolverse antes de permitir avanzar una acción incompatible. Este diseño corrige la contradicción de «todas las rentas pendientes bloquean el juego».

### 8.5 Orden del juego y operaciones fuera de turno

Durante su turno, el jugador puede tomar las decisiones obligatorias del tablero. Construcciones, hipotecas y negociaciones pueden realizarse **entre turnos**, según el manual, salvo que haya un bloqueo de deuda o subasta que deba resolverse primero. La app gestiona un solo escritor por partida y **serializa commits**; no permite que un diálogo de venta invalide silenciosamente el título sobre el que se reclama renta. El banquero puede estar jugando: la entidad `BANK` siempre está separada de su cuenta de jugador.

## 9. Casillas, cartas y efectos encadenados

### 9.1 Tipos de casilla y efecto

| Casilla | Obligación / evento |
|---|---|
| SALIDA | Cobro $200 si el movimiento concede el derecho; sin premio extra por permanecer allí. |
| Calle sin dueño | Elegir compra **o subasta**; escaneo de etiqueta coincidente. |
| Calle ajena | Renta **reclamable** por dueño, si título no hipotecado. |
| Calle propia | No paga renta. |
| Estación/ferrocarril sin dueño | Compra o subasta. |
| Estación/ferrocarril ajeno | Renta por cantidad poseída, ajustada por carta si procede. |
| Servicio público sin dueño | Compra o subasta. |
| Servicio público ajeno | Renta con tirada válida y multiplicador del perfil/carta. |
| Impuesto | Pago al banco según importe/política del tablero. |
| Fortuna/Suerte | Robar carta física, seleccionar su identificador y ejecutar su efecto. |
| Arca/Caja de Comunidad | Igual, mazo distinto. |
| Estacionamiento Gratis | Sin efecto en modo oficial. |
| Cárcel (visita) | Ninguna penalización; situar en zona «De visita». |
| Ir a cárcel | Traslado directo a casilla 10, estado preso, fin de turno. |

### 9.2 Gestión de mazos físicos

**La carta se roba físicamente.** La app no simula un barajado aleatorio por defecto. Se registra `deck_id`, `card_id`, `card_occurrence_id`, `turn_id`, `source_position`, `status`. Las cartas deben cargarse en el catálogo de la **edición seleccionada**, 16 por mazo en los materiales clásicos consultados; cualquier variación es explícita.

**Medida de consistencia:** al seleccionar la carta, la app solicita confirmar que **corresponde al texto/efecto de la carta física**. El uso repetido de una carta de idéntico texto en un momento posterior es legítimo y debe recibir un `card_occurrence_id` diferente. Reintentar la **misma ocurrencia** no debe aplicar dos veces sus efectos.

- Cartas ordinarias: seguir instrucciones y devolver físicamente bajo el mazo correspondiente.
- Tarjeta de salir gratis: se retiene y se registra en el inventario físico y digital del jugador; puede transferirse si permite el manual. Una carta concreta no puede estar retenida por dos jugadores simultáneamente.
- Si el usuario elige carta errónea **antes de un commit**, puede corregirla. Tras efectos confirmados, no se borra el historial: usar compensación guiada.
- La aplicación no promete controlar la mezcla real ni el orden de las cartas desde el hardware; su consistencia depende de confirmaciones humanas.

### 9.3 Tipos de efecto estructurados

`CREDIT_FROM_BANK`, `DEBIT_TO_BANK`, `CREDIT_FROM_EACH_PLAYER`, `PAY_EACH_PLAYER`, `MOVE_TO_POSITION`, `MOVE_TO_NEAREST_KIND`, `MOVE_BACK`, `GO_TO_JAIL`, `GET_OUT_OF_JAIL_FREE`, `REPAIRS_PER_HOUSE_HOTEL`, `RENT_MULTIPLIER`, `RENT_CUSTOM_DICE`, `COLLECT_GO_IF_ALLOWED`.

Un efecto tiene `kind`, `parameters`, `source_card_id`, `effect_instance_id`, `parent_event_id`, `status`, `ordering_index`, `created_state_version`, `resolution`. **Nunca almacenar ni evaluar código arbitrario introducido en JSON de cartas**. El ejecutor usa lista cerrada de funciones puras y esquema validado.

### 9.4 Ejemplos de efectos difíciles

- **«Avanza hasta el ferrocarril más cercano»**: buscar hacia adelante circularmente la primera casilla del tipo correspondiente; si cruza SALIDA cobrar sueldo si el manual lo autoriza; al aterrizar aplicar compra/subasta/renta. Algunas cartas exigen **renta duplicada**: conservar multiplicador solo para ese aterrizaje, no alterar tarifas globales.
- **«Avanza al servicio público más cercano»**: localizar posición y, si tiene dueño, aplicar el método de tirada/multiplicador específico de la carta (puede ser distinto del cálculo ordinario). La tirada para renta es `RENT_ONLY`, no mueve ficha.
- **«Retrocede tres espacios»**: movimiento `BACKWARD` sin sueldo por SALIDA; al llegar generar nuevo evento de casilla (que podría ser otra carta, impuesto o propiedad).
- **«Todos te pagan»** o **«paga a cada uno»**: crear una obligación hija **por cada jugador activo** al iniciar el efecto; resolver en un orden estable. Si alguien quiebra, registrar su resolución y continuar con el resto conforme al manual.
- **Reparaciones**: calcular usando el número de casas **físicas sobre propiedades** y hoteles, cada categoría con tarifa separada; las cuatro casas ya canjeadas por un hotel **no** se cuentan adicionalmente como casas actuales.
- **«Ir a cárcel»**: evento inmediato que cancela cualquier tirada adicional por dobles y no paga SALIDA por traslado directo.

### 9.5 Cola de efectos y protección contra bucles

Los eventos se resuelven **en orden determinista**. El motor guarda el árbol `roll → movement → landing → card → secondary movement → secondary landing → obligation`, con un `event_id` único por nodo. No se aceptan nuevas cartas ni nuevas tiradas si existe un subevento obligatorio sin resolver. Fijar límites técnicos de profundidad y generar `NEEDS_ADMIN_REVIEW` ante un ciclo imposible de catálogo, **sin borrar pagos legítimos ya confirmados**.

## 10. Compras, subastas y alquileres

### 10.1 Compra de propiedad sin dueño

1. El aterrizaje confirmado abre `PURCHASE_DECISION` para `property_id` sin propietario.
2. El servidor pide tarjeta `J` del jugador activo y etiqueta `P` del título, **salvo roles ya validados en la misma operación**.
3. Comprueba que la etiqueta de propiedad coincide **exactamente** con la casilla calculada y edición.
4. Mostrar precio impreso, saldo disponible y dos acciones reglamentarias: **Comprar** o **Subastar**.
5. Comprar: revalidar fondos, estado del título, evento no consumido y versión; commit atómico `J→BANK` + cambio de propietario + recibo.
6. Rechazar/no poder comprar: inicia **subasta obligatoria**. No se crea una deuda por un intento de compra voluntaria fallido.
7. Instrucción física: entregar título; no abrir siguiente aterrizaje hasta resolver compra/subasta.

### 10.2 Subasta de propiedad

- Se convoca **a todos los jugadores activos**, incluido el jugador que declinó comprar y quien hace de banquero si también juega.
- La edición define oferta inicial y salto mínimo. En un perfil 00009 como el folleto localizado, empieza en 10 con incrementos desde 1; en el manual tradicional Parker Brothers la oferta puede comenzar en cualquier importe.
- **Cada puja** requiere `J postor`; vincular `bid_id`, `auction_id`, monto y versión de oferta. Los botones de aumentar montos son accesos rápidos, no sustitutos de validación.
- Una misma puja repetida por red devuelve el mismo resultado; una puja empatada no desplaza la vigente.
- El postor ganador debe **liquidar el importe** antes de que el banco entregue el título. Puede hipotecar u obtener liquidez lícitamente según el manual; no se le adjudica gratis ni se permite un saldo negativo.
- Si no hay postores, **la propiedad sigue sin dueño**, y se cierra la subasta sin pago.
- **Si un ganador no puede pagar:** el contrato deberá indicar resolución segura y asistencia de banquero; **no inventar** la penalización, abandono de oferta o adjudicación al segundo postor si no figura en el manual. Mantener `AWAITING_SETTLEMENT/NEEDS_ADMIN_REVIEW` con estado reproducible.

### 10.3 Renta: derecho, reclamación y deuda

**Separar tres conceptos:**

1. `RENT_CLAIMABLE`: derecho opcional generado por aterrizaje legítimo en propiedad ajena no hipotecada. Guarda **identidad del propietario en el momento del aterrizaje**, título, importe calculado, datos de cálculo, tirada, modificador de carta, turno y evento límite.
2. `RENT_CLAIMED`: el propietario identifica su tarjeta NFC y **reclama a tiempo**; la app valida y genera obligación exigible. La reclamación se persiste antes de continuar con pagos.
3. `DEBT_DUE/PAID`: la renta reclamada se paga o se tramita insolvencia/bancarrota; impide continuar con acciones incompatibles hasta su resolución.

El estado `RENT_CLAIMABLE` **no bloquea** la siguiente tirada y, si vence, pasa a `EXPIRED` sin dinero. No permitir reclamar después de esa tirada. La reclamación hecha a tiempo sobrevive al vencimiento posterior, pero debe liquidarse. **No recalcular retroactivamente** la deuda por cambios posteriores en la casa o hipoteca: se usa el snapshot del hecho gravado y sus verificaciones de integridad.

### 10.4 Fórmulas

**Calles**:

```text
Si mortgaged:             renta = 0
Si owner == landing_user: renta = 0
Si hotel:                 renta = título.rent_hotel
Si houses in 1..4:        renta = título.rent_houses[houses]
Si houses == 0:
    renta = título.base_rent × (2 si grupo completo y regla aplica; si no 1)
```

**Estaciones/ferrocarriles:** usar `[25, 50, 100, 200][n_titulos_del_dueño - 1]` en el perfil estadounidense estándar, respetando modificación particular de carta y sin cobrar si la **estación de aterrizaje** está hipotecada.

**Servicios públicos:** en perfil clásico, `suma_dados_renta × (4 si dueño posee 1, o 10 si posee 2)`; una carta puede sustituir tirada y multiplicador. No reutilizar automáticamente la tirada de movimiento cuando la carta exige **volver a lanzar**. `RENT_ONLY` no genera dobles de movimiento.

### 10.5 Excepciones

- Caer en propiedad propia: no hay renta.
- Caer en título hipotecado: no hay renta por él, incluso si otros del grupo no están hipotecados.
- Propietario preso: **puede reclamar renta**.
- Propietario eliminado: no debe aparecer como titular válido de una propiedad activa después de la bancarrota finalizada.
- Dos intentos sobre `rent_claim_id`: uno solo puede causar pago.
- Transferencia de propiedad durante una reclamación: **el derecho de esa llegada sigue vinculado a su acreedor del snapshot**, o se aplica una política explícita de edición si se documenta diferente. No atribuir la renta al comprador posterior por simple consulta del propietario actual.

## 11. Casas, hoteles, inventarios y escasez

### 11.1 Reglas base

- Comprar casas solo si el jugador posee **todo el grupo de color** y **ninguna de las calles del grupo está hipotecada**.
- Solo se construye con efectivo suficiente y piezas físicas disponibles en el banco.
- Distribución equilibrada: antes de comprar la siguiente casa deben mantenerse los niveles de las calles sin diferencias reglamentariamente prohibidas. Entre **casas puras**, `max(houses) - min(houses) <= 1`.
- Hasta cuatro casas por calle. Hotel solo después de tener cuatro casas **en todas las calles del grupo** (regla corroborada por manuales Hasbro tradicional y C1009); al subir una calle a hotel, se pagan el **costo adicional de hotel** y se devuelven **las cuatro casas de esa calle** al banco.
- No comprar edificios artificiales ni moverlos como fichas entre jugadores.
- Venta de casas **uniforme** y por **la mitad del precio de adquisición de la casa**.
- Un grupo con edificios no puede vender/intercambiar/hipotecar una calle de ese grupo hasta liquidar edificios del grupo conforme al manual.

### 11.2 Nivel uniforme, con hoteles

Normalizar cada calle a `level = 0..5`, donde `0..4` son casas y `5` es hotel. La conversión de la **primera** calle de `4` a `5` está permitida si el resto del grupo sigue en `4` y las reglas lo autorizan; luego se pueden adquirir hoteles en las restantes. En operaciones de **venta de hotel**, se aplica la misma uniformidad en sentido inverso. No basta con validar solo `houses` después de una compra: un hotel equivaldría erróneamente a cero.

### 11.3 Movimientos físicos y contables del inventario

| Operación | Banco: casas | Banco: hoteles | Calle | Efectivo |
|---|---:|---:|---|---|
| Comprar 1 casa | −1 | 0 | casas +1 | jugador paga `house_cost` |
| Vender 1 casa | +1 | 0 | casas −1 | banco paga `house_cost / 2` según política de redondeo de edición |
| Comprar hotel desde 4 casas | +4 | −1 | casas 4→0, hotel 0→1 | jugador paga `hotel_cost` adicional |
| Vender hotel y volver a cuatro casas | −4 | +1 | hotel 1→0, casas 0→4 | banco paga el valor de venta de hotel reglamentario |
| Liquidar hotel sin casas disponibles | Depende del **plan de liquidación de grupo** | +hoteles vendidos | redistribución uniforme posible | banco paga valores por componente liquidado |

**Invariantes físicos:** `houses_bank + SUM(houses_on_board) = 32`; `hotels_bank + SUM(hotels_on_board) = 12`. Las **casas pagadas en el pasado y cambiadas por hotel no están actualmente sobre el tablero**: no contarlas en los 32.

### 11.4 Escasez y subasta de edificios

Si no quedan casas/hoteles, no pueden comprarse hasta que otro jugador devuelva piezas. Si **varios** quieren comprar la última casa/hotel o hay menos piezas que compradores interesados, el banquero realiza subasta del inventario según la edición. No subastar edificios que nadie puede colocar legalmente. Antes de registrar el precio final y descontar inventario, revalidar que el ganador aún posee el grupo, el nivel permite construir, no hay hipotecas, tiene efectivo y la pieza sigue disponible.

### 11.5 Vender hotel con menos de cuatro casas en el banco: caso crítico

La venta ordinaria de un hotel implica recibir el valor de venta de hotel y **cuatro casas** del banco. **Si no están disponibles**, la app **no inventa casas** ni permite un downgrade físicamente imposible.

Una **aclaración oficial publicada por Hasbro** indica que, ante ausencia de suficientes casas para desmontar uniformemente un grupo, un jugador con, por ejemplo, tres hoteles puede verse obligado a **vender los tres hoteles** y utilizar las casas que realmente haya disponibles de forma equilibrada. El motor implementará `GROUP_HOTEL_LIQUIDATION` con:

1. Análisis de todos los hoteles/casas del mismo grupo.
2. Disponibilidad física y combinaciones de venta válidas.
3. Plan de conversión/liquidación uniforme completo, incluyendo caja recibida por **cada edificio**.
4. Vista previa y confirmación total del banquero/jugador.
5. Transacción económica e inventario atómicos, con conciliación física posterior.

**No implementar una regla simplista «si banco tiene menos de cuatro casas, prohibir toda venta y declarar bancarrota»**; puede contradecir la aclaración de Hasbro. Tampoco repartir casas arbitrariamente sin modelo de uniformidad y fuente de regla. Referencia: [FAQ de Hasbro sobre hotel sin casas disponibles](https://hasbro-new.custhelp.com/app/answers/detail_uk/a_id/68/kw/house).

### 11.6 Ejemplo de distribución

Grupo de tres calles con `[2,1,1]`: **válido** (comprar una casa en una calle que actualmente tenga 1). `[3,1,1]`: **inválido**. `[4,4,4]` permite convertir a `[5,4,4]` comprando un hotel. `[5,4,3]` es **inválido** como estado ordinario final si las reglas exigen desarrollo uniforme. Un plan de liquidación bajo escasez debe generar estados finales permitidos y auditar pasos físicos.

## 12. Hipotecas, ventas y negociaciones

### 12.1 Hipotecar título

`J propietario → P título` (omitir lecturas ya cubiertas en la misma operación): confirmar dueño, propiedad no hipotecada y, si es calle de color, **cero edificios en TODO el grupo**. Si hay edificios, elaborar y completar un plan reglamentario de venta de edificios antes. Acreditar valor hipotecario impreso desde banco y marcar `mortgaged=true` **atómicamente**; el título no cambia de dueño. El banco no cobra intereses mensuales: los intereses son los que define el manual para el levantamiento/transferencia, no una tasa temporal arbitraria.

### 12.2 Levantar hipoteca

El jugador paga el **valor hipotecario** más el costo de levantamiento del perfil; el tradicional consultado normalmente es un 10% adicional. La **política de redondeo** se define por la edición con unidades enteras. Una hipoteca no se levanta parcialmente; no sirve como deuda personal sin título.

### 12.3 Transferir propiedad hipotecada

No asumir una única regla histórica. Registrar `mortgage_principal`, `origin_profile`, `transferred_mortgaged`, `acquisition_interest_paid`, `transfer_policy`, `lift_interest_due`. En manuales como el Hasbro 00009 mostrado en es-MX, el nuevo dueño elige **levantar inmediatamente** o **pagar ahora el 10% para mantenerla hipotecada**; el costo futuro de levantar se calcula conforme al manual. En otra edición el cargo inmediato puede variar. **Nunca cobrar 10% de adquisición y otro 10% al cierre de forma inadvertida**.

### 12.4 Venta privada y negociación completa

- Un jugador puede **vender o intercambiar** títulos sin edificios, incluso hipotecados con consecuencias reglamentarias.
- Para vender una calle, **todas las construcciones del grupo de color deben liquidarse** primero (no solo las de esa calle).
- Un trato puede combinar dinero, títulos y tarjetas de salir gratis, con valores acordados libremente.
- **No** comerciar casas/hoteles individualmente, dinero prestado, promesas de no cobrar renta ni activos futuros como si fueran propiedad actual.
- Identificar `J parte A → J parte B → P cada título`, guardar dirección de cada activo, precio/compensación y **aceptación visible de ambas partes**.
- Previsualizar estado posterior; revalidar fondos, dueños, hipotecas, inventario y versiones; transferir **todo o nada** en un único commit. Si el nuevo dueño recibe hipoteca, registrar las obligaciones hacia el banco en el mismo plan de liquidación.

### 12.5 Transferencias monetarias sin activo

En `OFFICIAL_STRICT`, una **transferencia monetaria libre y sin causa** no existe en el menú principal. Solo se permite `PAY_RENT`, `CARD_PAYMENT`, `PROPERTY_TRADE`, `DEBT_SETTLEMENT`, `AUCTION_PAYMENT`, `BANK_PAYMENT` u otras causas autorizadas por la edición. La transferencia arbitraria de la v1 se conserva, si se desea, **exclusivamente en HOUSE_RULES** bajo categoría `VOLUNTARY_TRANSFER`, diferenciada visualmente del reglamento oficial. Si una operación genuina requiere dinero sin título, documentar la **causa exacta** antes de habilitarla.

## 13. Cárcel, deudas, bancarrota y victoria

### 13.1 Entrar a cárcel

Motivos: casilla 30, carta o **tercer doble consecutivo**. Registrar `jail_reason`, `jail_turn_attempts=0`, `position=10`, `in_jail=true`; no cobrar sueldo SALIDA por el traslado. Si se va a la cárcel, termina la tirada/turno y se cancelan beneficios de dobles pendientes. Visitar cárcel normalmente conserva `in_jail=false`.

### 13.2 Salir de cárcel

Al comienzo de un turno preso, opciones según perfil:

1. **Pagar $50 antes de tirar**: `J → banco`; luego tirada normal, con dobles ordinarios si las reglas lo permiten.
2. **Usar carta de salir gratis**: consumir/retornar la carta física a su mazo y luego tirada normal.
3. **Intentar sacar dobles**: registrar los dos dados. Si obtiene dobles, salir y mover esa suma **sin tirada extra**. Si falla, permanece preso y pasa turno; al **tercer fallo**, pagar $50 obligatorios y moverse con la tirada fallida.

El sistema registra **intentos de turno**, no tres tiradas consecutivas dentro de un mismo turno. Puede cobrar renta y realizar otras acciones permitidas mientras está preso. Si no puede pagar la multa obligatoria, abrir liquidación de deuda antes del movimiento correspondiente.

### 13.3 Tipos de obligación

- **Voluntaria** (compra, puja aún no adjudicada, construcción, oferta): sin fondos → rechazar/cancelar la opción, no inventar deuda de renta.
- **Exigible** (renta reclamada, impuesto, multa, carta, cargo hipotecario obligatorio): sin fondos → crear `debt` pendiente, bloquear acciones incompatibles, ofrecer vías legales de obtención de efectivo.
- **Multiparte** (cartas): una obligación hija por contraparte; pagos anteriores se conservan si otro jugador quiebra más adelante; no se hace rollback de operaciones ya confirmadas.

No se permite **saldo negativo** al jugador. El banco sí puede tener saldo contable negativo porque su capacidad de pago es ilimitada.

### 13.4 Obtener liquidez y resolver deuda

Asistente muestra **cantidad exacta pendiente**, efectivo y activos liquidables. Permite, cuando las reglas lo autoricen: vender edificios uniformemente, hipotecar títulos, realizar tratos legítimos con otros jugadores y pagar obligación. Las acciones pueden elevar liquidez, pero **no cancelan la deuda automáticamente** hasta que exista un `PAY_DEBT` válido, salvo que un plan compuesto lo incorpore explícitamente.

Si no existen medios reglamentarios suficientes y el deudor **no puede cubrir** la obligación completa, abrir `BANKRUPTCY_PREVIEW`. Ninguna operación voluntaria desvía fondos o activos comprometidos en un plan de deuda activo. En caso de múltiples acreedores en una misma carta, el orden y destino de pagos procede del perfil o se eleva a revisión; no se inventa prorrateo.

### 13.5 Bancarrota frente a otro jugador

- Identificar deudor y acreedor por tarjetas NFC; comparar con `debt.creditor_id`.
- Elaborar **inventario preliquidación**: efectivo, títulos, hipotecas, edificios y tarjetas retenidas.
- Vender edificios al banco según las reglas de liquidación, incluyendo hoteles y escasez; incluir efectivo obtenido.
- Transferir activos correspondientes al acreedor **sin conservar dos propietarios simultáneos**. Aplicar cargos/elecciones de hipotecas adquiridas según el manual.
- Marcar deudor `BANKRUPT` y retirarlo de turnos y subastas **solo al cerrar la liquidación completa**; conservar su ficha e historia como dato histórico.

### 13.6 Bancarrota frente al banco

Devolver títulos al banco, cancelar hipotecas según perfil, devolver cartas de cárcel al mazo apropiado, liberar inventario físico y abrir **cola de subastas inmediatas de cada título recuperado**. Los nuevos propietarios no reciben títulos gratis. La cola de subastas bloquea continuar el juego mientras existan subastas obligatorias inconclusas. Conservar recibos y movimiento de cada título.

### 13.7 Fin de juego

La victoria estándar ocurre cuando **queda un solo jugador activo** y el motor ha terminado liquidaciones y subastas obligatorias pertinentes. Mostrar ficha ganadora, cuenta final, títulos, casas/hoteles, número de turnos, estadísticas y cronología. Registrar `FINISHED` sin borrar etiquetas ni el histórico. Opciones de fin anticipado por tiempo o riqueza son **variantes pactadas**, no victoria estándar por bancarrota.

## 14. Contrato de identificación y operaciones NFC

### 14.1 NFC no es banca sin contacto

El teléfono **lee identificadores de juego escritos en tags NFC NDEF**, NO datos bancarios ni tarjetas de pago. Cada lectura aporta un **rol solicitado por una operación** y resuelve una identidad en la base. La lectura **nunca** autoriza de forma criptográfica a su supuesto dueño ni modifica dinero por sí sola.

**Formato del payload de texto NDEF (v1 de las etiquetas):**

```text
MNP:1:J:4c8e709f27ab40b89a38fd1168b23b2c
MNP:1:P:ce287e3deceb422b9acd46a5488aa0ad
```

- `MNP`: prefijo del proyecto; `1`: versión de formato; `J`/`P`: jugador/título; último componente: **token aleatorio de 128 bits en hex**.
- Generar token con CSPRNG (`secrets.token_hex(16)`), comprobar unicidad en BD y **nunca reutilizar tokens revocados**.
- El tag **NO contiene dinero, dueño actual, nombre de ficha, precio, hipoteca, PIN ni identificador de partida**.
- No usar UID del tag (`serialNumber`) como identidad obligatoria: puede no exponerse, variar o ser replicable.
- Web NFC no ofrece autenticación robusta frente a copia de NDEF: un usuario puede copiar el payload o reproducirlo por una solicitud HTTP. **Todas las operaciones requieren contexto y confirmación**.

### 14.2 Preparación permanente

`PENDING_RESERVATION → RESERVED → WRITING → VERIFYING → ACTIVE` con rutas `ERROR_RECOVERABLE`, `REVOKED`, `REPLACED`.

1. Fuera de partida abierta, el usuario elige preparar `PLAYER` genérico o `PROPERTY` para un título de una edición.
2. Backend reserva **una vez** token y `preparation_id`, con `intended_entity_id`, tipo y estado `RESERVED`.
3. Botón explícito «Escribir»: `NDEFReader.write()` con NDEF de texto; verificar condiciones y tamaño/compatibilidad.
4. Tras escritura, **releer físicamente** la etiqueta y comparar el token exacto con la reserva persistida; no aceptar solo el resultado de `write()`.
5. Activar el vínculo permanente y generar auditoría. Si se corta entre escritura y verificación, recuperar reserva **sin generar otro token**.
6. Probar consulta `P`/`J` desde la pantalla de lectura. El registro de título debe imponer **una etiqueta activa por título y una asignación activa por etiqueta**.

**Preparación de propiedades:** una vez asociadas las 28 etiquetas a las posiciones correctas del tablero físico, **no se graban de nuevo cuando cambia el propietario o inicia otra partida**. Si el usuario cambia a otro tablero físico, se gestiona un perfil/vinculación distinto, verificado.

### 14.3 Detección y ciclo de vida del lector

Estados UI: `UNSUPPORTED`, `NFC_DISABLED_OR_UNAVAILABLE`, `INACTIVE`, `REQUESTING_PERMISSION`, `SCANNING`, `READING`, `VALIDATING`, `WAITING_CONFIRMATION`, `WRITING`, `VERIFYING`, `ERROR_RECOVERABLE`.

- En **Chrome Android compatible**, el mismo teléfono abre `http://localhost:8080` o `http://127.0.0.1:8080`, orígenes considerados confiables para estas APIs en navegadores compatibles; **probar en hardware real**.
- La lectura necesita página visible, teléfono desbloqueado y permisos. El soporte de `window.NDEFReader` **no demuestra que NFC esté encendido**.
- `scan()` **resuelve su promesa cuando la escucha queda programada**, no cuando se ha leído una tarjeta; el evento `reading` aporta los datos. Manejar `readingerror`, abortos y pérdida de primer plano.
- Un **solo lector NFC activo**; al cambiar contexto desregistrar listeners y cancelar escucha anterior con `AbortController` cuando proceda. Nunca conectar varios asistentes que acepten el mismo tag para acciones distintas.
- Al recibir tag incorrecto para el rol actual, conservar operación pendiente y pedir el tipo correcto. Agrupar lecturas repetidas a nivel UI, pero la **idempotencia definitiva** está en el servidor.
- Si la página pierde visibilidad, **no asumir** que sigue escaneando; al volver presentar botón «Reactivar NFC» si hace falta.

### 14.4 Plan de escaneo por operación

El servidor entrega una lista de roles y tipos permitidos; el cliente no decide a quién va un pago:

```json
{
  "operation_id": "op-4832",
  "type": "PROPERTY_TRADE",
  "scan_plan": [
    { "role": "seller", "type": "PLAYER", "state": "PENDING" },
    { "role": "property", "type": "PROPERTY", "state": "PENDING" },
    { "role": "buyer", "type": "PLAYER", "state": "PENDING" }
  ],
  "expected_game_version": 17,
  "next_prompt": "Acerca la tarjeta del vendedor"
}
```

Reglas del orquestador:

- Los tags `J`/`P` se resuelven **siempre en servidor**, no según etiquetas visuales pasadas por frontend.
- La asignación de una lectura al rol es válida **solo para `operation_id` y versión actual**, y caduca al cancelar/terminar la operación.
- Si una lectura ya verificó el mismo rol **dentro de esa misma operación**, no repetirla por rutina.
- **La tarjeta no es una credencial de acceso.** En operaciones con dos partes, mostrar vista previa y pedir que ambas acepten la propuesta en pantalla (política opcional de volver a presentar tarjetas).
- Cuando un jugador está fuera de turno pero necesita cobrar renta, se presenta su tarjeta para **reclamar**, no para crear una deuda retroactiva fuera del plazo.
- Los pagos por SALIDA y cartas conocen el jugador del turno; si hace falta identificación se usa `J` y se vincula a ese evento, jamás a un botón libre de abono.

### 14.5 Matriz de operaciones y lecturas obligatorias

Convención: `J` = tarjeta de jugador; `P` = etiqueta de título; `B` = banco **virtual sin tarjeta**. `*` indica que puede omitirse la lectura **solo si ese rol ya quedó verificado dentro de la misma operación y versión**.

| Acción | Plan de NFC | Causa/validación | Efecto |
|---|---|---|---|
| Iniciar jugador | `J` | Registro, ficha libre, cupo 2–6 | +$1,500 una vez |
| Consultar cuenta | `J` | Solo lectura | Saldo e historial |
| Consultar título | `P` | Solo lectura | Propietario y tarifas |
| Cobrar SALIDA | `J*` | Movimiento que concede sueldo | `B→J` |
| Premio del banco | `J*` | Carta/evento | `B→J` |
| Impuesto/multa | `J*` | Casilla/carta | `J→B` o deuda |
| Comprar título | `J*→P` | Aterrizaje en título libre | `J→B`, cambia dueño |
| Rechazar compra | `J*→P*` | Aterrizaje | Subasta obligatoria |
| Abrir subasta | `P*` | Evento válido | Crea subasta |
| Ofertar | `J` por **cada oferta** | Puja válida | Registra bid; no adjudica |
| Cerrar subasta | `J` ganador, `P*` | Oferta ganadora y pago | `J→B`, cambia dueño |
| Reclamar renta | `J` dueño + `P*` si se necesita verificar título | Derecho vigente | Crea obligación sin debitar aún |
| Pagar renta | `J` deudor, `J*` dueño y `P*` | Reclamo ya vigente | `J→J` |
| Construir casa/hotel | `J→P` | Monopolio, equilibrio, stock | `J→B`, piezas |
| Vender edificios | `J→P` | Distribución y stock | `B→J`, piezas |
| Hipotecar | `J→P` | Título propio, grupo sin construcciones | `B→J`, hipoteca |
| Levantar hipoteca | `J→P` | Costo exacto | `J→B`, renta restituida |
| Venta privada | `J vendedor→P→J comprador` | Grupo sin edificios | Título + contraprestación |
| Negociación | `J parte A→J parte B→P` por título | Ambos aceptan; todos los activos válidos | Transferencia atómica |
| Carta paga/recibe de todos | `J` de cada rol según subobligación | Carta física seleccionada | Pagos secuenciales |
| Tarjeta salir cárcel | `J` tenedor | Carta retenida válida | Consumo/transferencia |
| Liberación pagando multa | `J` preso | Opción cárcel y cuota | `J→B` |
| Pago de deuda | `J` deudor y `J*` acreedor si aplica | Obligación abierta | Pago y cierre |
| Bancarrota ante jugador | `J` deudor + `J` acreedor | Insolvencia validada | Liquidación de activos |
| Bancarrota ante banco | `J` deudor | Insolvencia ante B | Cola de subastas |
| Reponer tarjeta | PIN + `J` nueva | Tarjeta antigua revocada | Misma persona, misma cuenta |
| Reponer etiqueta | PIN + `P` nueva | Misma identidad de título | Vínculo nuevo, historia intacta |
| Corrección auditada | PIN + roles afectados cuando proceda | Referencia, motivo y validación | Compensación, no borrado |
| Transferencia libre | **No se ofrece en modo oficial** | Solo `HOUSE_RULES` explícito | Sujeta a reglas caseras |

### 14.6 Escaneos exploratorios y excepciones

Escaneo sin operación activa abre **solo consulta** de tarjeta/título, nunca compra, alquiler o cobro. Tag desconocido → `UNKNOWN_TAG`. Tipo diferente → `WRONG_CARD_TYPE`. Tag revocado → `REVOKED_TAG`. Título de otro tablero → `WRONG_EDITION`. Scan `P` equivocado para aterrizaje → `WRONG_PROPERTY`. Tarjeta ya asignada → `PLAYER_CARD_IN_USE`. Todos muestran instrucciones precisas, sin mutar dinero.

## 15. Interfaz, navegación, estados y accesibilidad

### 15.1 Mapa de navegación

```mermaid
flowchart TD
    HOME[Inicio] --> GAME[Continuar partida]
    HOME --> NEW[Nueva partida]
    HOME --> NFC[Preparar NFC]
    HOME --> SETTINGS[Preferencias]
    NEW --> EDITION[Seleccionar edición verificada]
    EDITION --> COUNT[Elegir 2 a 6]
    COUNT --> REGISTER[Ficha y tarjeta de cada jugador]
    REGISTER --> ORDER[Tiradas para ordenar]
    ORDER --> GAME
    GAME --> TURN[Turno y casilla]
    GAME --> BANK[Banca y deudas]
    GAME --> PROPS[Títulos y construcciones]
    GAME --> HISTORY[Historial y ajustes]
```

Secciones de barra inferior: **Partida**, **Banca**, **Propiedades**, **Más**. Escáner contextual en una única instancia. Pantalla de inicio muestra continuación si hay partida activa o suspendida. Preparación de tarjetas y reconfiguración de edición solo cuando no hay partida abierta.

### 15.2 Pantalla «Partida»

- Nombre/ícono de **ficha del jugador actual**, turno y casilla, indicadores de cárcel y dinero disponible.
- Acción principal dependiente del estado: «Tirar dados», «Mover ficha», «Acerca tarjeta», «Elegir comprar o subastar», «Resolver deuda», «Continuar con doble» o «Terminar turno».
- Mostrar **desglose del movimiento** y eventos de SALIDA/fortuna/propiedad.
- Reclamaciones de renta que aún son **optativas** en aviso pequeño, sin bloquear siguiente tirada; deudas **ya reclamadas** en estado destacado y bloqueante.
- Acceso rápido a «¿Por qué?» para restricciones (hipoteca, construcción desequilibrada, renta vencida, tarjeta equivocada).

### 15.3 Experiencia de una operación

`Iniciar → identificar roles → elegir/importar datos → generar vista previa → confirmar → commit del servidor → confirmar acción física → mostrar recibo`. Las acciones físicas que deban completarse antes del commit se modelan explícitamente con comprobación humana. Cuando hay pasos independientes ya confirmados, la UI **no** promete que pulsar «Cancelar» revertirá mágicamente esos pasos.

Las ventanas simples usan hoja inferior (`bottom sheet`); procesos multietapa (compraventa, subastas, bancarrota, hotel escaso) usan asistente persistido con indicador de pasos. Ningún botón de compra o confirmación debe dispararse por contacto de NFC accidental.

### 15.4 Temas, idioma y componentes

- `lang="es-MX"`, moneda visual como **$ Monopoly** para que no se confunda con pesos mexicanos.
- Temas `light`, `dark`, `system`, guardando solo preferencia visual local. Paleta contrastada, etiquetas de estado en texto; no depender solo del verde/rojo.
- Interfaz táctil en Android: controles al menos **44×44 CSS px**, margen suficiente, posición de foco/teclado, ayudas para errores de lectura, texto ajustable y orientación vertical/horizontal.
- Estado NFC anunciado mediante `aria-live`; mensajes urgentes mediante `role="alert"`; control de foco en diálogos, botones accesibles y texto alternativo a íconos.
- Componentes: `AppShell`, `BottomNav`, `TurnPanel`, `DiceInput`, `MovementConfirmation`, `NfcPrompt`, `PropertySheet`, `MoneyReceipt`, `AuctionBoard`, `RentClaimNotice`, `DebtWizard`, `BuildingGroupGrid`, `MortgageWizard`, `TradeWizard`, `HistoryTimeline`, `OfflineBanner`, `AdminPinDialog` y `PhysicalReconciliationWizard`.
- Recursos **100 % locales** (Tailwind compilado, íconos, JavaScript y fuentes libres) sin dependencia de red en partida. Una mascota o sonido ornamental opcionales no deben alterar estados, dinero ni accesibilidad.

### 15.5 Mensajes de error accionables

| Problema | Texto sugerido |
|---|---|
| No hay lector | «Este navegador o teléfono no permite leer etiquetas NDEF. Abre Chrome en el teléfono con NFC». |
| NFC apagado | «Activa NFC en los ajustes del teléfono y vuelve a pulsar Activar lector». |
| Tag incorrecto | «Esperaba una propiedad. Acerca la etiqueta del título indicado». |
| Aterrizaje discordante | «El título leído no corresponde a la casilla donde quedó tu ficha». |
| Falta dinero | «Faltan $X Monopoly. Puedes vender edificios o hipotecar antes de pagar esta obligación». |
| No se puede construir | «Esta calle no puede recibir otra casa: el grupo debe mantenerse equilibrado». |
| Renta vencida | «Ya comenzó la tirada que cerró el plazo para reclamar este alquiler». |
| Banco desconectado | «No hay conexión con el servidor local. No se efectuó un nuevo movimiento económico». |
| Estado incierto | «Consulta el último recibo antes de intentar de nuevo». |
| Edición incompleta | «Faltan cartas o precios de tu tablero. Termina de verificarlos antes de iniciar». |

## 16. Arquitectura, compatibilidad y entorno Termux

### 16.1 Capas

```mermaid
flowchart TB
    NFC[Tarjetas de jugador y etiquetas de título NDEF] <--> BROWSER[Chrome Android: Web NFC + JS + HTML y Tailwind local]
    BROWSER <--> API[API Flask HTTP 127.0.0.1:8080]
    API --> ORCH[Orquestador de operaciones y máquina de estados]
    ORCH --> RULES[Motor puro de reglas y cálculos por edición]
    ORCH --> DB[(SQLite: eventos, título, cuentas, auditoría, NFC)]
    API --> BACKUP[Servicio de respaldo y restauración]
```

**Una sola fuente de verdad:** SQLite y reglas del backend. El cliente no puede modificar saldos, dueños, renta o turnos por un cálculo propio. JavaScript solo gestiona visualización, captura de dados/cartas e identificación NFC de la operación activa.

### 16.2 Compatibilidad Web NFC: condiciones exactas

1. `window.isSecureContext === true` y `"NDEFReader" in window`.
2. Chrome Android que implemente la API; **Web NFC no es Baseline** y puede faltar en otros navegadores.
3. NFC real y encendido, permisos aceptados, tag NDEF compatible y página en primer plano.
4. El servidor y el navegador trabajan en **el mismo teléfono** para este despliegue; un visitante desde otro móvil no toma prestado el lector NFC del servidor.
5. Dirección predeterminada `http://localhost:8080`. Un `http://192.168.x.x` remoto **no** se considera automáticamente contexto seguro; no se habilita acceso LAN en esta v1.
6. Probar lectura, escritura y **relectura** de tag real antes de comprar 28 etiquetas.

**Prueba de viabilidad irrenunciable:** lectura/escritura NDEF desde Chrome real; descartar `NotSupportedError`, `NotAllowedError`, `InvalidStateError` y `AbortError` con mensajes correctos. La API puede resolver `scan()` y luego no leer nada hasta acercar la etiqueta, lo cual es **comportamiento normal**.

### 16.3 Plataforma y dependencias

- Python 3 en Termux, Flask, motor de dominio desacoplado, SQLite estándar. Para servir en uso real, **Waitress** o WSGI probado; servidor de desarrollo Flask exclusivamente para desarrollo.
- Tailwind CSS **compilado antes de jugar**, sin CDN. Comprobar la compatibilidad de CLI/binarios nativos con Android ARM64; si falla, construir CSS en otro entorno y distribuir resultado estático reproducible.
- JavaScript modular sin necesidad de SPA pesada; Jinja2 para shell HTML y fetch JSON para operaciones.
- Directorio `~/monopoly-nfc/instance` para BD privada de Termux; **no BD viva en `/sdcard`**.
- Fijar versiones de paquetes, probar migraciones y carga sin conexión.
- Usar `tmux` opcional para mantener la consola, exclusión de optimización de batería cuando sea necesaria y `termux-wake-lock` con cuidado del consumo.

### 16.4 Conexión y apagones

Al perder comunicación con Flask, la UI **no** permite confirmar operaciones mutables; presenta un enlace de estado `offline` y explica cómo restablecer el servidor. El cliente guarda `operation_id`/clave de reintento suficiente para preguntar por la operación previa; **no encola pagos offline en el navegador** ni intenta recalcular saldos.

### 16.5 Código ilustrativo del lector (no producción)

```js
function createNfcSession(onText) {
  if (!window.isSecureContext || !("NDEFReader" in window)) {
    throw new Error("WEB_NFC_UNAVAILABLE");
  }
  const controller = new AbortController();
  const reader = new NDEFReader();
  reader.addEventListener("reading", (event) => {
    for (const record of event.message.records) {
      if (record.recordType !== "text") continue;
      const text = new TextDecoder(record.encoding || "utf-8")
        .decode(record.data);
      onText(text); // SOLO identificación. NO ejecutar cobros aquí.
      break;
    }
  });
  reader.addEventListener("readingerror", () => {
    // Mostrar error recuperable y conservar operación pendiente.
  });
  return {
    start: () => reader.scan({ signal: controller.signal }),
    stop: () => controller.abort()
  };
}
```

Es un ejemplo deliberadamente parcial: el frontend final debe integrar permisos, listener único, estado de visibilidad, `try/catch`, validación de `MNP:1`, control del contexto, escritura/verificación, bloqueo de tags duplicados y limpieza de recursos.

## 17. Máquinas de estado y motor determinista

### 17.1 Estados de operación

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> WAITING_SCAN
    WAITING_SCAN --> WAITING_INPUT: lecturas completas
    WAITING_INPUT --> PREVIEW: datos completos
    PREVIEW --> WAITING_CONFIRMATION: reglas válidas
    WAITING_CONFIRMATION --> COMMITTING: confirmación
    WAITING_CONFIRMATION --> CANCELLED: cancelación válida
    COMMITTING --> COMPLETED: commit de BD
    COMMITTING --> FAILED_RECOVERABLE: transacción revertida
    FAILED_RECOVERABLE --> PREVIEW: recalcular
    COMPLETED --> PHYSICAL_CONFIRMATION_PENDING: si aplica
    PHYSICAL_CONFIRMATION_PENDING --> CLOSED: piezas conciliadas
    COMPLETED --> CLOSED: sin acción física adicional
    CANCELLED --> [*]
    CLOSED --> [*]
```

Si Flask termina abruptamente durante `COMMITTING`, **no se confía en un estado in-memory**. Al reabrir, el cliente consulta `operation_id` y `idempotency_key`: si existe transacción comprometida, se muestra recibo y se completan las acciones físicas; si fue revertida, se repite vista previa bajo versión actual. No duplicar un commit ya grabado.

### 17.2 Tipos de evento y dependencias

- `INITIAL_FUNDS`, `TURN_STARTED`, `DICE_ROLLED`, `MOVEMENT_STARTED`, `PHYSICAL_MOVE_CONFIRMED`, `GO_CREDIT`, `LANDING`, `CARD_DRAWN`, `CARD_EFFECT`, `PURCHASE_DECISION`, `AUCTION`, `BID`, `RENT_CLAIMABLE`, `RENT_CLAIMED`, `RENT_EXPIRED`, `DEBT_CREATED`, `DEBT_PAID`, `HOUSE_BOUGHT`, `HOTEL_BOUGHT`, `BUILDING_SOLD`, `MORTGAGE_CREATED`, `MORTGAGE_LIFTED`, `PROPERTY_TRANSFERRED`, `BANKRUPTCY`, `TURN_ENDED`, `GAME_FINISHED`, `CORRECTION`.
- Las dependencias se representan por `parent_event_id` y, en operaciones económicas, `causal_event_id` y `effect_instance_id`.
- Un evento puede crear **hijos**; no ejecutar hermanos pendientes en orden arbitrario, especialmente si hay pagos a todos y bancarrotas.

### 17.3 Reglas de atomicidad

| Unidad | Todo ocurre o nada ocurre |
|---|---|
| Registrar participante | Ficha, tarjeta, cuenta, $1,500 y evento inicial |
| Comprar título | Pago banco, cambio de dueño, evento/recibo |
| Pagar renta | Debitar deudor, acreditar acreedor, cerrar deuda, recibo |
| Construir | Pago, inventario físico lógico, edificio, auditoría |
| Hipotecar | Crédito banco, hipoteca y suspender renta |
| Levantar | Cargo exacto, cancelar hipoteca, restaurar cobro |
| Negociar | Todas las contrapartidas de efectivo, títulos y cartas, aceptaciones |
| Bancarrota | Plan de activos/transacciones coherente, deudor eliminado al terminar |
| Reposición tarjeta | Revocar token viejo, activar nuevo, mantener participante |

Una **carta a varios jugadores** se modela como **evento padre con obligaciones hijas**, no como una sola transacción irreversible que mágicamente abarca todo el turno. Cada hija es atómica; si hay interrupción, las ya completadas quedan pagadas y las restantes se recuperan.

### 17.4 Versionado y competencia por recursos

`game_state_version` aumenta en cada commit mutante. El frontend envía `expected_version` de su vista previa. Si otro evento cambió los saldos, títulos, inventario o deudas, devolver `409 OUTDATED_PREVIEW`, **recalcular y pedir una confirmación nueva**, nunca aplicar precio anterior al nuevo estado. Usar `BEGIN IMMEDIATE`, tiempo de espera limitado y transacciones cortas; `SQLITE_BUSY` se trata con reintento controlado.

### 17.5 Confirmaciones físicas y conciliación

Todo cambio que requiere acción física guarda `physical_action` y estado `PENDING|CONFIRMED|DISPUTED`. Por ejemplo, tras comprar título digitalmente se solicita entregar la tarjeta de papel. Si Chrome se cierra **después del commit pero antes de entregar físicamente el título**, la aplicación reabre mostrando **«Acción física pendiente: entrega el título»**. Si alguien ya movió piezas pero cayó la app antes del commit, el **asistente de reconciliación** pregunta qué ocurrió realmente, consulta recibos confirmados y ofrece completar o compensar con PIN, sin aplicar dos veces el dinero.

## 18. Modelo de datos y restricciones SQL

### 18.1 Estrategia de almacenamiento

- SQLite en `~/monopoly-nfc/instance/monopoly.sqlite3`, dentro del espacio privado de Termux.
- `PRAGMA foreign_keys=ON` **por cada conexión**; `journal_mode=WAL`; `busy_timeout` razonable; `synchronous=FULL` cuando la durabilidad en el dispositivo tenga prioridad, con medición de rendimiento.
- Dinero como `INTEGER` en unidades Monopoly. Se prohíben números negativos en cuentas de jugadores **después de cada commit**, no en el saldo del banco.
- UTC ISO 8601 para timestamps, monotonic `ordinal` por evento si se necesita orden exacto. No basar vencimientos de renta en reloj de pared: usar **secuencia de tiradas de otros jugadores**.
- IDs opacos y claves únicas; no aceptar IDs de cliente para obtener privilegios.
- Migraciones versionadas y verificación previa; nunca recrear BD ni borrar filas por actualización de código.

### 18.2 Tablas principales

| Tabla | Entidades y claves | Protección esencial |
|---|---|---|
| `editions` | Perfil, versión, fuente, SHA256, estado | Inmutable desde uso en partida |
| `edition_board_spaces` | 40 posiciones/tipos | `UNIQUE(edition_id, position)` |
| `edition_properties` | 28 títulos, tarifas y grupos | `UNIQUE(edition_id, position)`; validación catálogo |
| `edition_cards` | 16/16 cartas según edición | Tipo/efecto/esquema sin código ejecutable |
| `nfc_cards` | token aleatorio, tipo, estado | `UNIQUE(token)`, revocación sin eliminación |
| `property_tag_links` | título ↔ tag | Un vínculo activo por título y tag |
| `nfc_preparations` | reserva, escritura, relectura | Reintento con mismo token |
| `games` | instancia, revisión de reglas, estado y versión | Una abierta por dispositivo |
| `game_participants` | ficha, tarjeta, turno, posición, cárcel, estado | `UNIQUE(game_id, token/ficha/turn_order)` |
| `game_properties` | título, propietario, casas, hotel, hipoteca | Un título por juego; mismo `game_id` del propietario |
| `game_decks` / `game_cards` | mazos físicos y tarjetas retenidas | Una carta física retenida una sola vez |
| `game_turns` / `dice_rolls` | orden y tiradas físicas | `die_a/die_b BETWEEN 1 AND 6` |
| `game_events` | hechos/efectos enlazados | IDs y ocurrencias únicas |
| `operations` | tipo, estado, lecturas, preview, versión | Un commit máximo por operación |
| `physical_actions` | instrucciones y confirmaciones físicas | Recuperable tras interrupciones |
| `accounts` | banco y jugadores | Única cuenta de jugador por partida |
| `transactions` / `ledger_entries` | libro mayor contable | Suma deltas 0 por transacción |
| `rent_claims` | derechos, snapshot, vencimiento | Un derecho por aterrizaje |
| `debts` | obligaciones exigibles | No cerrar como pagada sin recibo |
| `auctions` / `bids` | subasta, activo, ofertas, ganador | Ganador adjudicado solo tras pagar |
| `trades` / `trade_items` | oferta bilateral y activos | Todo o nada; aceptaciones persistidas |
| `held_cards` | cartas físicas de salir gratis | Tenedor único |
| `audit_log` | actor, motivo, evento, before/after | Append-only |
| `backups` | manifiesto, checksum, validación | Recuperación trazable |

### 18.3 SQL implementable de restricciones clave (fragmento)

**Fragmento ilustrativo para una migración, no esquema completo**. Las operaciones de dominio deben añadir validación cruzada y todas las tablas del inventario anterior.

```sql
PRAGMA foreign_keys=ON;
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;

CREATE TABLE IF NOT EXISTS games (
  id TEXT PRIMARY KEY,
  edition_snapshot_json TEXT NOT NULL CHECK (json_valid(edition_snapshot_json)),
  edition_checksum TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN
    ('CREATED','REGISTERING','READY','ACTIVE','PAUSED','FINISHED','ABANDONED')),
  state_version INTEGER NOT NULL DEFAULT 0 CHECK (state_version >= 0),
  created_at TEXT NOT NULL,
  closed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uix_only_one_unfinished_game
ON games ((1)) WHERE status IN ('CREATED','REGISTERING','READY','ACTIVE','PAUSED');

CREATE TABLE IF NOT EXISTS nfc_cards (
  id TEXT PRIMARY KEY,
  token TEXT NOT NULL UNIQUE,
  type TEXT NOT NULL CHECK (type IN ('PLAYER','PROPERTY')),
  status TEXT NOT NULL CHECK (status IN ('PREPARING','ACTIVE','REVOKED')),
  alias TEXT,
  created_at TEXT NOT NULL,
  revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS game_participants (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  nfc_card_id TEXT NOT NULL REFERENCES nfc_cards(id),
  token_icon TEXT NOT NULL,
  turn_order INTEGER NOT NULL CHECK (turn_order BETWEEN 0 AND 5),
  board_position INTEGER NOT NULL DEFAULT 0
    CHECK (board_position BETWEEN 0 AND 39),
  in_jail INTEGER NOT NULL DEFAULT 0 CHECK (in_jail IN (0,1)),
  jail_attempts INTEGER NOT NULL DEFAULT 0 CHECK (jail_attempts BETWEEN 0 AND 3),
  status TEXT NOT NULL DEFAULT 'ACTIVE'
    CHECK (status IN ('ACTIVE','BANKRUPT')),
  UNIQUE (game_id, id),
  UNIQUE (game_id, nfc_card_id),
  UNIQUE (game_id, token_icon),
  UNIQUE (game_id, turn_order)
);

CREATE TABLE IF NOT EXISTS game_properties (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  edition_property_id TEXT NOT NULL,
  owner_participant_id TEXT,
  houses INTEGER NOT NULL DEFAULT 0 CHECK (houses BETWEEN 0 AND 4),
  hotel INTEGER NOT NULL DEFAULT 0 CHECK (hotel IN (0,1)),
  mortgaged INTEGER NOT NULL DEFAULT 0 CHECK (mortgaged IN (0,1)),
  UNIQUE (game_id, edition_property_id),
  CHECK (NOT (hotel=1 AND houses>0)),
  FOREIGN KEY (game_id, owner_participant_id)
    REFERENCES game_participants(game_id, id)
);

CREATE TABLE IF NOT EXISTS accounts (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  participant_id TEXT,
  kind TEXT NOT NULL CHECK (kind IN ('BANK','PLAYER')),
  balance INTEGER NOT NULL DEFAULT 0,
  UNIQUE (game_id, id),
  FOREIGN KEY (game_id, participant_id)
    REFERENCES game_participants(game_id, id),
  CHECK ((kind='BANK' AND participant_id IS NULL)
      OR (kind='PLAYER' AND participant_id IS NOT NULL AND balance >= 0))
);
CREATE UNIQUE INDEX IF NOT EXISTS uix_one_bank_per_game
ON accounts(game_id) WHERE kind='BANK';
CREATE UNIQUE INDEX IF NOT EXISTS uix_one_player_account
ON accounts(game_id,participant_id) WHERE kind='PLAYER';

CREATE TABLE IF NOT EXISTS transactions (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  operation_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  committed_at TEXT NOT NULL,
  UNIQUE (game_id, id),
  UNIQUE (game_id, idempotency_key),
  UNIQUE (operation_id)
);
CREATE TABLE IF NOT EXISTS ledger_entries (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL,
  transaction_id TEXT NOT NULL,
  account_id TEXT NOT NULL,
  delta INTEGER NOT NULL CHECK (delta <> 0),
  FOREIGN KEY (game_id,transaction_id)
    REFERENCES transactions(game_id,id),
  FOREIGN KEY (game_id,account_id)
    REFERENCES accounts(game_id,id)
);
```

**Advertencias de integridad**:

1. Un `CHECK` SQLite **no comprueba la suma de varias filas del ledger**: esa condición se valida **antes del commit** por servicio transaccional y en pruebas de reconciliación. Si se usan triggers, deben diseñarse para no rechazar estados intermedios de una transacción con dos asientos.
2. `edition_property_id` debe validarse contra la copia inmutable del perfil; idealmente usar tabla `game_edition_properties` con **FK compuesta `(game_id, property_id)`**, no confiar en un texto libre.
3. `game_participants.nfc_card_id` requiere verificar tipo `PLAYER`, estado `ACTIVE` y ausencia de duplicado; `CHECK` no puede consultar otra tabla.
4. `game_properties.owner_participant_id=NULL` significa **banco/título libre** y no evita que el banco tenga su propia cuenta financiera.
5. Los `FOREIGN KEY` compuestos impiden **transferir por accidente** a un participante de otra partida.
6. `UNIQUE(operation_id)` es correcto para operaciones económicas **de un solo commit**. Eventos de cartas con múltiples pagos deben usar **operaciones hijas distintas**, una transacción por hija.
7. `CHECK (balance>=0)` de jugadores no permite un débito temporal negativo durante `UPDATE`; el servicio verifica disponibilidad **antes** y actualiza con predicado condicional.

### 18.4 Estado del perfil y del tag

La tabla `property_tag_links` debe tener índices únicos parciales:

```sql
CREATE UNIQUE INDEX IF NOT EXISTS uix_active_tag_per_title
ON property_tag_links(edition_id, property_id) WHERE active=1;
CREATE UNIQUE INDEX IF NOT EXISTS uix_active_title_per_tag
ON property_tag_links(nfc_card_id) WHERE active=1;
```

El servicio asegura que `edition_id` corresponde al título y que el tag es `PROPERTY`; las reposiciones anulan el vínculo anterior antes de activar el nuevo **en una sola transacción**. Mantener registros históricos de reemplazo, sin `DELETE` de asociaciones relevantes a partidas.

### 18.5 `game_state_version` y snapshots

Toda operación mutante aumenta `games.state_version`; cada preview queda ligado a ese número. Las **reglas** y datos de catálogo ya no se consultan dinámicamente desde un JSON global mutable una vez creada la partida: se usan del snapshot. El historial puede reproducir los cálculos exactos aun después de actualizar un perfil.

## 19. Libro mayor, obligaciones e idempotencia

### 19.1 Doble entrada

Cada pago genera una transacción con **dos o más asientos** cuya suma de `delta` es cero. Ejemplos:

| Operación | Banco | Jugador A | Jugador B |
|---|---:|---:|---:|
| Dar $1,500 iniciales a A | −1,500 | +1,500 | 0 |
| A compra título por $200 | +200 | −200 | 0 |
| A paga renta $75 a B | 0 | −75 | +75 |
| A hipoteca por $100 | −100 | +100 | 0 |
| A levanta por $110 | +110 | −110 | 0 |

**No usar `bank.balance` para impedir pagos**: la cuenta del banco puede ser negativa. `sum(balance todas cuentas de la partida)` permanece constante cuando se lleva correctamente el libro mayor. Si se inicia todo en cero, debe seguir sumando cero; **la suma del dinero de los jugadores no es constante**.

### 19.2 Compromiso atómico de una operación

```python
def commit_operation(conn, operation_id, idem_key, expected_version):
    # Pseudocódigo: no ejecutable sin modelos, validadores y repositorios.
    conn.execute("BEGIN IMMEDIATE")
    try:
        previous = find_transaction_by_idempotency(conn, idem_key)
        if previous:
            conn.commit()
            return receipt(previous)  # misma respuesta; NO segundo cobro

        operation = load_operation(conn, operation_id)
        assert operation.state == "WAITING_CONFIRMATION"
        assert operation.expected_game_version == expected_version
        assert load_game_version(conn, operation.game_id) == expected_version
        validate_scanned_roles_and_consents(conn, operation)
        effects = evaluate_current_rule_snapshot(conn, operation)
        validate_no_negative_player_balances(conn, effects)
        validate_ownership_and_building_supply(conn, effects)
        validate_unique_causes_and_claim_expiry(conn, effects)
        transaction_id = apply_all_effects(conn, effects, idem_key)
        assert verify_transaction_sum(conn, transaction_id) == 0
        increment_game_version(conn, operation.game_id)
        finalize_operation_and_audit(conn, operation, transaction_id)
        conn.commit()
        return receipt(transaction_id)
    except Exception:
        conn.rollback()
        raise
```

- `Idempotency-Key` se asigna **una vez por intento de confirmar la operación** y persiste en reintentos del mismo intento.
- La unicidad de la **causa** (`landing_id`, `go_crossing_id`, `card_effect_instance_id`, `rent_claim_id`) impide que una nueva clave de idempotencia cobre otra vez un mismo evento.
- Se distingue entre cliente que **repite respuesta** y usuario que **inicia una operación nueva**; el backend rechaza una segunda operación sobre un evento ya consumido.
- La BD es la autoridad ante desconexiones; no asumir éxito ni fracaso únicamente por el mensaje HTTP que vio el teléfono.

### 19.3 Deudas y crédito

Una deuda tiene `origin_event_id`, `debtor_id`, `creditor_account_id`, `amount_due`, `status`, `created_at`, `settled_tx_id`, `priority_policy`, `resolution_reason`. Estados: `OPEN`, `IN_LIQUIDATION`, `PAID`, `BANKRUPTCY_RESOLVED`, `VOIDED_BY_ADMIN_CORRECTION`. Una transferencia parcial **no cambia el estado a `PAID`**. El motor puede permitir un plan de varios pasos que termina pagando la totalidad; el proyecto no admite saldos negativos como atajo.

### 19.4 Reconciliación contable

Verificar periódicamente: **(a)** cada transacción suma cero; **(b)** balance materializado coincide con suma de asientos de esa cuenta; **(c)** todas las cuentas y transacciones pertenecen al mismo juego; **(d)** `debt.status=PAID` tiene recibo y cantidad suficiente; **(e)** cada premio/cobro de evento está aplicado a lo sumo una vez; **(f)** los títulos solo pertenecen a un dueño lógico. Si falla, bloquear mutaciones y abrir modo diagnóstico en vez de corregir automáticamente valores inexplicables.

## 20. API REST, ejemplos y tratamiento de errores

### 20.1 Contratos generales

Prefijo `/api/v1`, `Content-Type: application/json`, IDs opacos. Respuestas con `request_id`, `operation_id` si existe, `game_state_version`, resultado y error `{code, message_es, details}`. Las rutas mutantes requieren control de origen y CSRF; además `Idempotency-Key` para commits. No mutar con `GET`; limitar tamaños de payload y longitud de texto de motivo.

### 20.2 Rutas clave

| Método | Ruta | Contrato |
|---|---|---|
| `GET` | `/api/v1/health` | Servidor, esquema, versión, integridad ligera |
| `GET` | `/api/v1/editions` | Perfiles y estado `DRAFT/VERIFIED` |
| `GET` | `/api/v1/editions/{edition_id}` | Perfil y checksum (sin datos ocultos) |
| `POST` | `/api/v1/nfc/preparations` | Reservar escritura permanente |
| `POST` | `/api/v1/nfc/preparations/{id}/verify` | Validar relectura y activar |
| `POST` | `/api/v1/nfc/resolve` | Resolver token en solo lectura |
| `POST` | `/api/v1/nfc/cards/{id}/replace` | Reposición autorizada |
| `POST` | `/api/v1/games` | Crear partida si no hay otra abierta |
| `POST` | `/api/v1/games/{id}/participants` | Ficha + token J + fondos iniciales idempotentes |
| `POST` | `/api/v1/games/{id}/starting-rolls` | Orden inicial con desempates |
| `POST` | `/api/v1/games/{id}/start` | Inicializar tablero/mazos/primer turno |
| `GET` | `/api/v1/games/{id}` | Estado completo visible |
| `POST` | `/api/v1/games/{id}/pause` | Pausar si no hay commit pendiente |
| `POST` | `/api/v1/games/{id}/resume` | Reanudar con operaciones pendientes |
| `POST` | `/api/v1/turns/{turn_id}/rolls` | Guardar dados y activar ruta del motor |
| `POST` | `/api/v1/game-events/{event_id}/physical-confirm` | Confirmar movimiento/entrega física |
| `POST` | `/api/v1/game-events/{event_id}/card-select` | Registrar carta física de edición |
| `POST` | `/api/v1/game-events/{event_id}/rent-claim` | Reclamar antes del vencimiento |
| `POST` | `/api/v1/turns/{turn_id}/finish` | Cierre sin deudas ni subastas bloqueantes |
| `POST` | `/api/v1/games/{id}/operations` | Crear operación y `scan_plan` |
| `POST` | `/api/v1/operations/{op_id}/scans` | Adjuntar lectura en rol esperado |
| `PATCH` | `/api/v1/operations/{op_id}/inputs` | Datos del monto o plan |
| `GET` | `/api/v1/operations/{op_id}/preview` | Cálculo y versión actual |
| `POST` | `/api/v1/operations/{op_id}/confirm` | Commit atómico/idempotente |
| `POST` | `/api/v1/operations/{op_id}/cancel` | Cancelar solo si no confirmado |
| `POST` | `/api/v1/auctions/{id}/bids` | Puja nueva ligada a tarjeta J |
| `POST` | `/api/v1/auctions/{id}/settle` | Liquidar y adjudicar |
| `GET` | `/api/v1/games/{id}/debts` | Obligaciones exigibles |
| `GET` | `/api/v1/games/{id}/history` | Recibos, turnos y eventos |
| `POST` | `/api/v1/admin/corrections` | Plan compensatorio y motivo |
| `POST` | `/api/v1/admin/backup` | Backup online consistente |
| `POST` | `/api/v1/admin/restore` | Restaurar en staging después de validar |

### 20.3 Ejemplo de registro de jugador

**Solicitud** `POST /api/v1/games/g-123/participants`:

```json
{
  "token_icon": "gato",
  "nfc_token": "MNP:1:J:4c8e709f27ab40b89a38fd1168b23b2c",
  "registration_key": "reg-g123-jugador-01"
}
```

**Respuesta** `201`:

```json
{
  "participant_id": "player-01",
  "token_icon": "gato",
  "starting_cash": 1500,
  "balance": 1500,
  "message_es": "Gato registrado con $1,500 Monopoly",
  "game_state_version": 3
}
```

**Regla:** la segunda solicitud idéntica devuelve `200` con **el mismo jugador** y su **saldo actual**, no otro crédito.

### 20.4 Ejemplo de derecho a renta

```json
{
  "landing_event_id": "landing-031",
  "rent_claim_id": "claim-031",
  "status": "CLAIMABLE",
  "property_id": "title-18",
  "debtor_id": "player-02",
  "creditor_id_at_landing": "player-03",
  "rent_snapshot": {
    "amount": 250,
    "basis": "TWO_HOUSES",
    "buildings": 2,
    "card_modifier": 1
  },
  "expires_before": "NEXT_DIFFERENT_PLAYER_ROLL",
  "is_blocking": false,
  "message_es": "Sombrero puede reclamar $250 Monopoly antes de la siguiente tirada"
}
```

**Monto de $250 puramente ilustrativo**: no es una tarifa universal. Si el dueño reclama a tiempo, se crea `DEBT_DUE` y entonces corresponde la operación de pago. Si la tirada reglamentaria ocurre primero, `claim-031` cambia a `EXPIRED` y no modifica saldos.

### 20.5 Ejemplo de confirmación

`POST /api/v1/operations/op-31/confirm` con `Idempotency-Key: commit-op-31-v1`:

```json
{
  "expected_version": 17,
  "confirmed_roles": ["debtor", "creditor"]
}
```

El servidor **no acepta roles inventados por el JSON**: verifica que cada rol se identificó anteriormente por NFC dentro de `op-31`, que la obligación existe, que el monto coincide con snapshot y que el usuario aceptó en la interfaz. Respuesta repetida debe devolver `transaction_id` original y `receipt`, sin segunda transferencia.

### 20.6 Errores

| HTTP | Código | Reacción |
|---|---|---|
| 400 | `INVALID_DICE` | Introducir dos dados 1–6 |
| 400 | `INVALID_AMOUNT` | Cantidad positiva y tipo entero |
| 400 | `WRONG_CARD_TYPE` | Solicitar J o P correcto |
| 401/403 | `ADMIN_AUTH_REQUIRED` | PIN banquero protegido |
| 403 | `ORIGIN_REJECTED` | No permitir CSRF/web externa |
| 404 | `UNKNOWN_NFC_TOKEN` | Preparación/recuperación |
| 409 | `PLAYER_CARD_IN_USE` | Escanear tarjeta distinta |
| 409 | `WRONG_PROPERTY` | Título no coincide con casilla |
| 409 | `RENT_CLAIM_EXPIRED` | Avisar: no se puede cobrar |
| 409 | `EVENT_ALREADY_CONSUMED` | Mostrar recibo/acción existente |
| 409 | `OUTDATED_PREVIEW` | Recalcular y reconfirmar |
| 409 | `BUILDING_INVENTORY_EXHAUSTED` | Esperar o abrir subasta legítima |
| 409 | `PHYSICAL_RECONCILIATION_REQUIRED` | Confirmar piezas reales |
| 409 | `GAME_LOCKED` | Partida no permite esa acción |
| 409 | `WRONG_EDITION` | Tag de otro tablero |
| 422 | `INSUFFICIENT_FUNDS` | Si voluntario: cancelar; si deuda: liquidación |
| 422 | `RULE_NOT_VERIFIED` | No inventar; revisión de perfil |
| 503 | `LOCAL_SERVER_UNAVAILABLE` | Bloquear nuevas mutaciones en UI |

## 21. Seguridad, administración y recuperación

### 21.1 Modelo de amenazas realista

Amenazas: etiquetas **clonadas**, pegatinas reemplazadas, URLs NDEF hostiles, solicitudes HTTP directas sin tocar NFC, ventanas abiertas a páginas externas, CSRF/ataques a localhost, acceso a archivos SQLite, administrador compartiendo PIN, pérdida del teléfono, cierres del sistema y corrección fraudulenta de saldo.

**No resolver con afirmaciones falsas:** Web NFC no demuestra posesión secreta ni identidad personal. El sistema garantiza **consistencia transaccional dentro del servidor de confianza**, no autenticación criptográfica de cada jugador mediante etiquetas NDEF baratas.

### 21.2 Contramedidas de servidor

- `bind=127.0.0.1`; **no** usar `0.0.0.0`, depuración Flask ni CORS `*`.
- Validar `Origin`/`Host` y tokens **CSRF** en toda mutación; protección contra DNS rebinding/hosts inesperados en lo posible.
- Cookies de sesión local `HttpOnly`, `SameSite=Strict`; evaluar `Secure` según HTTPS frente a localhost; sesión administrativa expirable.
- PIN de banquero guardado solo como **hash fuerte** (Argon2id o equivalente), con salt, limitación de intentos y audit trail.
- No incluir tokens NFC completos en vistas, logs de texto ni exportaciones públicas. Backup completo puede contenerlos y debe protegerse.
- Sanitización/escape de nombres y texto de motivo; CSP restrictiva y sin scripts de CDN.
- Bloquear rutas de administración de preparación mientras una partida está abierta, excepto **reemplazo urgente** validado.
- Validar permisos **del servidor**, nunca confiar en que un botón esté oculto en la UI.
- No permitir restauraciones ni migraciones durante `COMMITTING` o con transacciones concurrentes.

### 21.3 Correcciones auditadas y rastreables

El banquero puede proponer correcciones con PIN, motivo específico y referencia a recibo/evento. **No se editan asientos históricos**: se crean transacciones compensatorias. Cuando el error afecta título/casas, el sistema comprueba dependencias posteriores. Si una propiedad ya fue hipotecada, vendida y edificada de nuevo, una reversión simple es imposible sin afectar terceros; exigir plan asistido y aprobación explícita.

Campos de auditoría: `actor_role`, `game_id`, `action`, `reason`, `source_event_id`, `before_hash`, `after_hash`, `created_at`, `affected_entities`, `admin_session_id`. Los logs permanecen solo localmente y no deben revelar el PIN.

### 21.4 Reparación de NFC en partida

Reponer una tarjeta perdida exige PIN, motivo, tarjeta nueva y validación de que la antigua queda revocada. **Mantener `participant_id`, saldo, propiedades, turno y estado de cárcel**. Reponer etiqueta de título exige PIN y nuevo tag `PROPERTY`, pero **no cambia de propietario** ni reinicia edificios/hipoteca. Notificar la reposición a todos los jugadores. Los vínculos históricos sirven para investigar errores, pero el token revocado no se acepta de nuevo.

### 21.5 Respaldo correcto con WAL

**Nunca** copiar a ciegas el `.sqlite3` vivo dejando atrás `-wal`/`-shm`. Usar `sqlite3.Connection.backup()` (u otra API SQLite de respaldo consistente) hacia un archivo **cerrado y verificado**. Generar manifiesto con `schema_version`, versión de app, edición/checksum, fecha, conteos de filas, `sha256` y estado de última partida. Guardar opcionalmente copia terminada en almacenamiento compartido; mantener la BD viva en Termux privado.

**Restauración**: crear snapshot de seguridad del estado actual; abrir backup en `staging`; ejecutar `PRAGMA integrity_check`, migraciones necesarias y verificadores de libro mayor, tags e inventario; solo tras validar y confirmar reemplazar BD, reiniciar conexiones y mostrar resumen de cambios. Si falla, **no sobrescribir** la base funcional.

### 21.6 Matriz de recuperación de fallos

| Fallo | Estado seguro | Instrucción al usuario |
|---|---|---|
| Apagar pantalla durante lectura | Sin operación económica nueva | Volver a Chrome y reactivar NFC |
| Se cierra Chrome mientras se capturan scans | Operación incompleta persistida | Reanudar en rol faltante |
| Se cierra Chrome después de pulsar confirmar | Consultar transacción por clave | Mostrar recibo si existe; no cobrar dos veces |
| Se cae Flask antes del commit | SQLite revierte todo | Recalcular y reconfirmar |
| Se cae Flask después del commit | Recibo persistente | Recuperar confirmación y pieza física |
| Se escribió tag pero no se verificó | Reserva `PREPARING` | Releer tag y conciliar token |
| La pieza física cambió pero la app no alcanzó a confirmar | Discrepancia anotada | Asistente de reconciliación con PIN |
| Falló una subasta con puja abierta | Puja guardada/estado pendiente | Reanudar misma subasta, no reiniciar precio |
| Se rompe una copia de seguridad | BD actual intacta | Rechazar restauración y explicar falla |
| Se pierde tag de jugador/propiedad | Identidades lógicas intactas | Reposición de emergencia con revocación |

## 22. Estructura de repositorio e implementación

### 22.1 Árbol recomendado

```text
monopoly-nfc/
├── README.md
├── docs/
│   ├── especificacion_v2.md
│   ├── manual_del_jugador.md
│   ├── decisiones_de_edicion.md
│   └── threat_model.md
├── pyproject.toml
├── requirements.lock
├── package.json
├── package-lock.json
├── .env.example
├── .gitignore
├── migrations/
│   ├── 0001_initial.sql
│   └── ...
├── data/
│   └── editions/
│       ├── schema.json
│       ├── sample_draft.json
│       └── <verified_editions>.json
├── src/
│   └── monopoly_nfc/
│       ├── __init__.py
│       ├── config.py
│       ├── db.py
│       ├── api/
│       │   ├── health.py
│       │   ├── editions.py
│       │   ├── nfc.py
│       │   ├── games.py
│       │   ├── events.py
│       │   ├── operations.py
│       │   ├── auctions.py
│       │   └── admin.py
│       ├── domain/
│       │   ├── types.py
│       │   ├── states.py
│       │   ├── events.py
│       │   ├── validators.py
│       │   └── errors.py
│       ├── engines/
│       │   ├── rule_profiles.py
│       │   ├── board.py
│       │   ├── turns.py
│       │   ├── cards.py
│       │   ├── purchases.py
│       │   ├── rent.py
│       │   ├── auctions.py
│       │   ├── buildings.py
│       │   ├── mortgages.py
│       │   ├── trades.py
│       │   ├── jail.py
│       │   ├── debts.py
│       │   └── bankruptcy.py
│       ├── services/
│       │   ├── ledger.py
│       │   ├── operations.py
│       │   ├── nfc_registry.py
│       │   ├── nfc_preparation.py
│       │   ├── physical_actions.py
│       │   ├── reconciliation.py
│       │   ├── audit.py
│       │   └── backup.py
│       ├── templates/
│       │   ├── base.html
│       │   └── app.html
│       └── static/
│           ├── css/app.css
│           ├── js/
│           │   ├── app.js
│           │   ├── api-client.js
│           │   ├── nfc-reader.js
│           │   ├── nfc-writer.js
│           │   ├── nfc-orchestrator.js
│           │   ├── turn-ui.js
│           │   ├── operations-ui.js
│           │   ├── theme.js
│           │   └── components/
│           ├── icons/
│           └── fonts/
├── scripts/
│   ├── init_database.py
│   ├── validate_edition.py
│   ├── seed_edition.py
│   ├── reconcile_ledger.py
│   ├── backup_database.py
│   ├── restore_database.py
│   ├── nfc_smoke_test.html
│   └── start_termux.sh
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── property_based/
│   ├── e2e/
│   ├── security/
│   ├── hardware/
│   └── fixtures/
└── instance/
    └── .gitkeep
```

### 22.2 Instalación propuesta (cuando exista el código)

```bash
pkg update && pkg upgrade
pkg install python nodejs git tmux
cd "$HOME"
# Clonar o crear el repositorio cuando esté disponible.
cd "$HOME/monopoly-nfc"
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e .
```

**Estos comandos son una guía futura; esta entrega no incluye el repositorio ni `pyproject.toml` ejecutable.** Ajustar según versiones de Termux y dependencias reales. Para Tailwind, probar antes la cadena de build en ARM64:

```bash
npm ci
npx @tailwindcss/cli -i ./assets/css/input.css \
  -o ./src/monopoly_nfc/static/css/app.css --minify
```

Solo será válido si `package.json`, `package-lock.json` y el CSS fuente ya existen y su versión funciona. La alternativa aceptada es **compilar en PC** y copiar el CSS de salida, manteniendo una compilación reproducible y sin CDN.

### 22.3 Arranque seguro previsto

```bash
#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
cd "$HOME/monopoly-nfc"
source .venv/bin/activate
export MONOPOLY_BIND="127.0.0.1"
export MONOPOLY_PORT="8080"
exec waitress-serve --listen=127.0.0.1:8080 \
  --call monopoly_nfc:create_app
```

Antes del arranque, el script completo debe verificar entorno, migrations, integridad y directorios; `waitress` debe figurar en dependencias. Abrir `http://localhost:8080` **en el mismo teléfono NFC**. Para sesión persistente opcional: `tmux new -s monopoly`; desconectar con `Ctrl+B`, luego `D`; regresar con `tmux attach -t monopoly`.

### 22.4 Requisitos de calidad de código

- Lógica de reglas sin Flask ni objetos DOM y sin dependencia del NFC: funciones puras testeables.
- `mypy`/análisis de tipos donde aporte valor; `ruff` o herramienta equivalente; formatter y tests `pytest`.
- Validadores de esquema JSON para ediciones y API, con contratos versionados.
- Dependencias fijadas y auditorías de seguridad; secretos y `.sqlite3` ignorados en Git.
- Respuestas de error en español y códigos estables para frontend.
- Backend sin estado financiero mutable solo en memoria; SQLite siempre define la verdad.
- No introducir machine learning, cuentas cloud ni procesamiento innecesario en el flujo de pagos.

## 23. Pruebas, invariantes y casos límite

### 23.1 Estrategia de verificación

1. **Pruebas de reglas puras:** cada combinación legal/ilegal sin necesidad de NFC.
2. **Pruebas de integración SQLite/API:** transacciones, colisiones, claves foráneas, idempotencia, instantáneas.
3. **Pruebas basadas en propiedades:** secuencias aleatorias reproducibles que comprueben invariantes tras cada commit.
4. **Pruebas E2E web:** UI móvil/teclado/lector de pantalla, flujos completos y conectividad interrumpida con lector NFC simulado.
5. **Pruebas de hardware:** lectura/escritura/relectura de tags NDEF reales en Chrome/Android y Termux.
6. **Pruebas físicas de mesa:** al menos partidas completas con 2, 4 y **6 jugadores**, comparando cada valor con las piezas de la edición elegida.
7. **Pruebas de desastre y seguridad:** cierre de navegador/Termux, BD ocupada, respaldo corrupto, solicitudes HTTP directas, clonación de tag.

**Esta es una matriz de pruebas requerida, NO el reporte de ejecución**. No se dispone de pruebas aprobadas de la aplicación real.

### 23.2 Invariantes obligatorios (comprobar después de cada commit)

```text
INV-01: saldo_de_cada_jugador >= 0
INV-02: saldo_banco puede ser negativo; banco nunca quiebra
INV-03: SUM(ledger_entries.delta por transacción) == 0
INV-04: saldo_materializado == SUM(asientos de la cuenta)
INV-05: todos los asientos/referencias pertenecen al mismo game_id
INV-06: cada propiedad tiene exactamente un dueño lógico: banco o un jugador
INV-07: no hay propietarios activos quebrados tras liquidación final
INV-08: ninguna calle contiene casas y hotel al mismo tiempo
INV-09: 0 <= houses <= 4 y hotel ∈ {0,1}
INV-10: houses_bank + SUM(houses_on_board) == 32
INV-11: hotels_bank + SUM(hotels_on_board) == 12
INV-12: no se construye si un título del grupo está hipotecado
INV-13: grupos de casas y hoteles permanecen uniformes según reglas
INV-14: ningún cargo/cobro aplica dos veces sobre el mismo evento causal
INV-15: cada game tiene máximo seis tarjetas J distintas
INV-16: ficha, tarjeta y orden de turno son únicos por game
INV-17: cada propiedad de perfil tiene máximo una etiqueta P activa
INV-18: cada etiqueta NFC activa enlaza máximo a una entidad
INV-19: propiedad de un game no apunta a jugador de otro game
INV-20: partida CLOSED/FINISHED no acepta mutaciones ordinarias
INV-21: GET no tiene efectos económicos
INV-22: renta optativa no impide tirada posterior y expira correctamente
INV-23: renta reclamada tiene el mismo acreedor e importe del snapshot
INV-24: se adjudica subasta solo al ganador que efectivamente pagó
INV-25: jugadores quebrados no pueden pujar, cobrar ni tomar nuevos turnos
INV-26: total de cartas físicas retenidas no supera existencia del mazo
INV-27: no hay pago válido sin causa y confirmación explícita
INV-28: después de caída, reintentar una clave entrega el mismo recibo
INV-29: cada revisión de partida conserva su edition_snapshot_sha256
INV-30: reconciliación física no altera libro mayor sin transacción auditada
```

### 23.3 Matriz de pruebas funcionales 1–36

| ID | Escenario | Resultado esperado |
|---|---|---|
| T-001 | Registrar 2 jugadores y fichas distintas | Dos cuentas de $1,500 y un primer turno |
| T-002 | Registrar **6 jugadores** | Seis fichas/tarjetas únicas, turnos 0..5 |
| T-003 | Solicitar 7 jugadores | Rechazo por límite de app/perfil |
| T-004 | Registrar ficha ya utilizada | Rechazo sin fondos extra |
| T-005 | Escanear misma J dos veces al registrar | Un participante, un crédito |
| T-006 | Reutilizar J de partida cerrada en nueva ficha | Permitido, nuevo saldo inicial aislado |
| T-007 | Interrumpir preparación de J tras escritura | Reserva recuperable, sin segundo token |
| T-008 | Preparar 28 etiquetas P | 28 vínculos exclusivos persistentes |
| T-009 | Reutilizar P de una edición diferente | Bloqueado o reasignación administrativa explícita |
| T-010 | Escanear J en lugar de P | Tipo erróneo, sin efecto |
| T-011 | Escanear P fuera de evento | Solo consulta |
| T-012 | Consultar saldo con J | Lectura sin alterar cuenta |
| T-013 | Abandonar antes de registrar todos | Historial conserva intentos, no afecta nueva partida |
| T-014 | Inicio con empate de mayor tirada | Desempate solo de jugadores empatados |
| T-015 | Tirada ordinaria 2+5 desde 0 | Destino 7 y una resolución de carta |
| T-016 | 39+2 | Destino 1, +$200 único |
| T-017 | 38+2 | Destino SALIDA, +$200 único |
| T-018 | Carta avanza a SALIDA tras cruzarla antes | Segundo pago si ese efecto lo exige |
| T-019 | Retroceder por carta pasando 0 | Sin salario por desplazamiento inverso |
| T-020 | Ir a cárcel por casilla 30 | Posición 10, sin sueldo, fin de turno |
| T-021 | Primer doble | Extra lanzamiento tras resolver casilla |
| T-022 | Segundo doble | Extra lanzamiento tras resolver casilla |
| T-023 | Tercer doble consecutivo | Prisión inmediata; no mover por tercera tirada |
| T-024 | Caer en cárcel ordinariamente | Solo visita |
| T-025 | Tirada de cálculo de renta produce dobles | No cuenta para dobles de movimiento |
| T-026 | Jugador preso paga $50 primero | Se libera y lanza normalmente |
| T-027 | Jugador preso usa tarjeta retenida | Carta consumida, liberación correcta |
| T-028 | Dobles para salir de cárcel | Mueve, **sin** extra lanzamiento |
| T-029 | Tercer intento preso sin dobles | Paga $50 y mueve con misma tirada |
| T-030 | Preso cobra alquiler reclamado a tiempo | Permitido |
| T-031 | Parking gratuito estándar | Sin cobro ni transferencia |
| T-032 | Impuesto fijo sin saldo | Se crea deuda exigible |
| T-033 | Impuesto clásico antiguo con opción | Elegir antes de calcular patrimonio |
| T-034 | Se intenta activar dado rápido en juego estándar | No disponible sin perfil independiente |
| T-035 | Cambiar manual durante partida | No modifica snapshot en uso |
| T-036 | Perfil con 39 casillas | No habilitar partida completa |

### 23.4 Matriz de pruebas de economía 37–76

| ID | Escenario | Resultado esperado |
|---|---|---|
| T-037 | Comprar terreno con fondos | Cobra banco y cambia dueño en un commit |
| T-038 | Rechazar compra | Subasta obligatoria abierta |
| T-039 | Rechazador participa en subasta | Puja válida |
| T-040 | Subasta sin ofertantes | Propiedad queda en banco |
| T-041 | Dos pujas idénticas por HTTP | Una sola oferta |
| T-042 | Puja igual a máximo vigente | No desplaza líder |
| T-043 | Comprador intenta título de casilla diferente | Rechazo y sin cambios |
| T-044 | Ganador de subasta intenta adjudicar sin pagar | No cambia dueño |
| T-045 | Dueño de calle no hipotecada reclama renta | Se crea obligación con importe correcto |
| T-046 | Renta no reclamada y siguiente jugador lanza | Derecho expira sin cobrar ni bloquear |
| T-047 | Reclamo de renta antes de siguiente jugador | La deuda persiste hasta ser pagada |
| T-048 | Reclamo después del vencimiento | Rechazo, sin saldo cambiado |
| T-049 | Intentar cobrar dos veces misma renta | Segundo intento devuelve ya procesado |
| T-050 | Dueño cambia tras aterrizaje y antes de reclamar | Se preserva acreedor del snapshot según política |
| T-051 | Renta de calle hipotecada | No permite reclamar |
| T-052 | Renta de título propio | Cero |
| T-053 | Grupo completo y calle sin edificios | Renta básica duplicada cuando aplique |
| T-054 | Ferrocarriles 1/2/3/4 | Rentas 25/50/100/200 en perfil verificado |
| T-055 | Ferrocarril hipotecado dentro de grupo completo | No cobra él; los demás conservan nivel reglamentario |
| T-056 | Servicio con uno / dos títulos | 4x / 10x suma dados según edición |
| T-057 | Carta de servicio exige lanzar de nuevo | Cálculo con tirada independiente y multiplicador carta |
| T-058 | Carta «avanza a siguiente estación» | Movimiento exacto y modificador particular |
| T-059 | Carta «retrocede tres» desemboca en impuesto | Impuesto se genera una vez |
| T-060 | Carta de pagar a cada jugador | Subobligaciones ordenadas y no duplicadas |
| T-061 | Jugador quiebra durante pagos múltiples | Pagos previos conservados, resto se resuelve |
| T-062 | Construcción sin grupo completo | Bloqueada |
| T-063 | Construcción sobre grupo hipotecado | Bloqueada |
| T-064 | Construcción grupo `[2,1,1]` a `[2,2,1]` | Permitida con fondos y stock |
| T-065 | Construcción grupo `[2,1,1]` a `[3,1,1]` | Prohibida |
| T-066 | Comprar casa con inventario 0 | Prohibido, no inventar piezas |
| T-067 | Dos jugadores quieren última casa | Subasta de inventario, si aplica al perfil |
| T-068 | Comprar hotel desde `[4,4,4]` | Devuelve 4 casas y consume 1 hotel |
| T-069 | Intentar hotel con `[4,4,3]` | Bloqueado por requisito de cuatro en todas |
| T-070 | Vender casa | Medio costo, uniformidad, pieza devuelta |
| T-071 | Degradar hotel sin 4 casas libres | No crear 4 casas ficticias |
| T-072 | Liquidar grupo de 3 hoteles con 0 casas | Seguir caso especial de Hasbro, sin inventario negativo |
| T-073 | Hipotecar calle con edificios en grupo | Exige liquidación completa del grupo |
| T-074 | Levantar hipoteca | Paga capital e interés según edición |
| T-075 | Transferir título hipotecado | Cobro de interés de adquisición correcto |
| T-076 | Negociar múltiples títulos + carta + dinero | Todo o nada |

### 23.5 Matriz de pruebas de seguridad, bancarrota y fallos 77–110

| ID | Escenario | Resultado esperado |
|---|---|---|
| T-077 | Regalo libre de efectivo en modo oficial | Rechazado como acción independiente |
| T-078 | Préstamo privado en modo oficial | No permitido |
| T-079 | Transferencia libre en `HOUSE_RULES` | Solo tras habilitar perfil casero y confirmar |
| T-080 | Venta de un título con hotel en otra calle del grupo | Liquidar primero construcciones del grupo |
| T-081 | Deuda con dinero suficiente | Se paga una sola vez |
| T-082 | Deuda sin efectivo pero con propiedades | Ofrece hipotecar/liquidar, no quiebra prematura |
| T-083 | Jugador con saldo 0 y sin deuda | Continúa en partida |
| T-084 | Insolvencia frente a jugador | Transfiere activos según perfil y elimina deudor |
| T-085 | Insolvencia frente al banco | Cancela hipotecas y subasta títulos recuperados |
| T-086 | Quiebra del jugador 3 entre 6 | Orden omite 3 y conserva los restantes |
| T-087 | Un solo jugador activo | Victoria y cierre del juego |
| T-088 | Cierre anticipado con PIN | Se registra `ABANDONED`, no victoria normal |
| T-089 | Reintentar confirmación tras perder respuesta HTTP | Devuelve mismo recibo sin doble pago |
| T-090 | Dos compradores confirman mismo título a la vez | Una operación gana, otra conflicto 409 |
| T-091 | Dos gastos sobre mismo saldo a la vez | Uno válido; no saldo negativo |
| T-092 | POST sin CSRF desde sitio externo | Rechazado |
| T-093 | Header `Host` ajeno en localhost | Rechazado |
| T-094 | Token NFC copiado en otra etiqueta | No afirmar autenticidad, exigir contexto/consentimiento |
| T-095 | Solicitud HTTP con token sin `operation_id` válido | No ejecutar pago |
| T-096 | Tag revocado después de reemplazo | No se acepta |
| T-097 | Reponer tarjeta jugador en partida | Conserva cuenta, estado y propiedades |
| T-098 | Reponer etiqueta título | Conserva propiedad y edificios |
| T-099 | Intentar escribir NFC con partida abierta | Endpoint normal bloqueado |
| T-100 | Preparación fallida después de escribir pero antes de verificar | Reconciliación `PREPARING` |
| T-101 | Se cae Chrome tras commit y antes de acción física | Recibo intacto y aviso de entrega pendiente |
| T-102 | Se cae Termux antes del commit | Rollback y posibilidad de reintento |
| T-103 | Se cae Termux después del commit | Reanuda sin doble efecto |
| T-104 | Restaurar respaldo íntegro | Saldos, relaciones e inventario consistentes |
| T-105 | Restaurar respaldo corrupto | BD actual no se reemplaza |
| T-106 | Usar Web NFC con permiso denegado | Mensaje recuperable, sin alteración |
| T-107 | Usar otro navegador sin NDEFReader | Diagnóstico claro |
| T-108 | Ejecutar juego desconectado de internet | Todos los archivos locales, partida funcional |
| T-109 | Comprobar todos los asientos | Suma por transacción = 0 |
| T-110 | Validar físicos tras juego completo | 32 casas/12 hoteles entre banco y tablero |

### 23.6 Pruebas basadas en propiedades y modelos de referencia

Generar partidas aleatorias **válidas e inválidas** con semillas reproducibles (por ejemplo, cientos de seeds, miles de commits) y comparar `game_engine` contra un **modelo sencillo independiente**. Tras cada paso evaluar INV-01 a INV-30. Aplicar *state-machine testing* con secuencias de comprar→hipotecar→negociar→construir→vender→quiebra y reinicios aleatorios en distintos puntos. La prueba debe **minimizar** el escenario que rompe una invariantes para convertirlo en caso unitario de regresión.

**Ejemplos precisos de propiedad**:

```text
P-01  Para cada título de cada partida, ownership_count == 1 lógico.
P-02  Para cada compra abortada no hay cambio ni dinero debitado.
P-03  Para cada transferencia A→B de X, delta(A)=-X y delta(B)=+X.
P-04  Una operación repetida con misma clave no cambia el saldo de nuevo.
P-05  La venta de un hotel no puede dejar hotel=1 y casas>0.
P-06  Ningún reparto de edificios supera 32 casas/12 hoteles globales.
P-07  Ninguna compra en un grupo hipotecado termina con nivel>0 nuevo.
P-08  Renta opcional vencida genera cero deuda y cero cobro.
P-09  Un jugador quebrado no aparece como sujeto de nuevos turnos.
P-10  Reiniciar proceso entre instrucciones no duplica eventos consumidos.
```

### 23.7 Verificación de hardware real

- Probar **al menos dos tipos/lotes** de tags NDEF económicos, con escritura, lectura posterior y borrado/reprogramación cuando corresponda.
- Confirmar que las **28 etiquetas** están físicas, legibles, numeradas y correspondan a las 28 posiciones de títulos de la edición real.
- Probar seis tarjetas de jugador, escaneo contiguo, tags adyacentes, pantalla encendida/apagada, NFC deshabilitado y permisos denegados.
- Probar Chrome en la URL `localhost` y distinguir **lector disponible** de **servidor disponible**.
- Registrar modelo del teléfono, versión Android/Chrome/Termux y resultado en un **reporte firmado por fecha**; no declarar «compatible» sin esta evidencia.

## 24. Plan de trabajo y criterios de aceptación

### 24.1 Fases y puertas de salida

| Fase | Entrega técnica | Puerta de salida objetiva |
|---|---|---|
| **0. Viabilidad** | POC Web NFC/Termux/Chrome, lectura y escritura de una etiqueta | **Demostración real** antes de comprar 28 tags |
| **1. Edición** | Modelo de perfiles, validadores, 40 casillas, 28 títulos, cartas | Edición real totalmente contrastada y marcada `VERIFIED` |
| **2. Persistencia** | Migraciones, cuenta banco, ledger, operaciones idempotentes | Tests de concurrencia, integridad y reanudación |
| **3. NFC permanente** | Preparación `J`/`P`, reservas, reemplazo y consulta | Seis tarjetas y 28 títulos reutilizables sin reasignación |
| **4. Partida y turnos** | 2–6 participantes, dados, dobles, ruta, SALIDA, cárcel | Simulador pasa pruebas T-001–T-036 |
| **5. Economía** | Compra/subasta/renta, construcción, hipotecas, tratos | Tests T-037–T-076, sin saldos ni stock incoherentes |
| **6. Cartas y bancarrota** | 16+16 cartas, efectos encadenados, obligaciones y final | Partida simulada llega a victoria sin arreglos de BD |
| **7. UI y protección** | Tailwind offline, ayudas, PIN, CSRF, backups, recuperación | Tests T-077–T-110, accesibilidad y reconexión |
| **8. Validación física** | Partidas reales 2/4/6, discrepancias, ajustes y release | Cada cobro coincide con título/manual físico y ledger íntegro |

### 24.2 Criterio de terminado de una operación

Una operación está **implementada** solamente si tiene: contrato de causa; scans requeridos; precondiciones del manual; tabla de errores; vista previa; consentimiento; commit atómico; idempotencia; recibo; recuperación de interrupciones; instrucción física; casos unitarios positivos/negativos; prueba de interfaz; tratamiento de accesibilidad y constancia en el perfil de edición.

### 24.3 Criterio de versión estable v1 del software

Se considera entregable la app (no esta documentación) cuando: NFC real funciona en dispositivo destino; seis jugadores se registran sin duplicación; 28 títulos se preparan una sola vez; todos los efectos de **una edición elegida** están implementados y revisados; el motor pasa pruebas y conserva dinero/stock/titularidad; la app se utiliza offline; soporta cierre/reanudación y respaldo restaurable; no requiere root; mantiene claro/oscuro/auto; las operaciones administrativas son auditadas; y se ejecutaron partidas físicas completas sin discrepancias no justificadas.

### 24.4 Qué falta objetivamente

A fecha de esta especificación **falta construir y probar el software**. Las referencias a archivos, SQL, Flask, NDEF, tests y scripts representan el **trabajo de ingeniería especificado**; no se verificó que haya un repositorio o binario que implemente esos módulos. El catálogo exacto del tablero físico y las cartas siguen pendientes de cotejo antes de usar modo oficial completo.

## 25. Riesgos, decisiones abiertas y limitaciones

### 25.1 Registro de riesgos

| Riesgo | Severidad | Mitigación y prueba de salida |
|---|---|---|
| Dispositivo o navegador sin Web NFC operativo | Crítica | POC con lectura/escritura/relectura real |
| Perfil de tablero de otra región | Crítica | Identificador físico, checksum manual y revisión 28 títulos |
| Alquiler doble o reclamación fuera de plazo | Crítica | Snapshot, vencimiento por tirada, causalidad única, pruebas |
| Títulos duplicados o adquiridos sin pagar | Crítica | FK, transacciones atómicas, control de versión |
| Inventario de edificios inconsistente | Crítica | Reglas uniformes y pruebas de conservación 32/12 |
| Bancarrota y hotel sin casas disponibles | Alta | Implementar flujo especial y aclaración oficial Hasbro |
| Pérdida de estado durante apagón | Alta | WAL, commit atómico, reintento idempotente, recuperación física |
| NFC clonado o token enviado por HTTP | Alta | Confirmación, host/CSRF, no prometer autenticidad |
| Página externa accede a localhost | Alta | Bind privado, validar origen y CSRF, cookies seguras |
| Dependencias nativas Tailwind en Termux | Media | POC de compilación o CSS precompilado reproducible |
| Batería/Termux matados por Android | Alta | Persistencia en BD y script de reinicio, probar hardware |
| Reglamento de edición no documentado | Alta | Bloqueo `RULE_NOT_VERIFIED`, no inventar montos |
| Inconsistencia entre fichas/casas reales y BD | Alta | Acciones físicas pendientes, conciliación administrada |
| Recursos gráficos de propiedad intelectual | Media | UI original y revisión de derechos si se distribuye |

### 25.2 Decisiones abiertas antes de programar en producción

| ID | Necesidad | Decisión provisional sin inventar |
|---|---|---|
| P-01 | Identificar **caja física** (referencia, año, región, manual y 28 títulos) | Sin esto no hay perfil `VERIFIED` |
| P-02 | Obtener **las 32 cartas reales** y estructurar efectos | No habilitar modo asistido completo hasta verificar |
| P-03 | Modelo exacto de teléfono + Android + Chrome | POC real con al menos 1 tag |
| P-04 | Tipo de etiquetas/tarjetas | Probar NDEF compatibles (p. ej., NTAG213) antes de comprar lote |
| P-05 | Confirmación física de títulos/hoteles | Mostrar acción pendiente y botón «Ya lo hice» |
| P-06 | Política exacta de interés para hipotecas transferidas | Del manual concreto, no tasa universal |
| P-07 | Modo oficial o casero | Oficial estricto por defecto |
| P-08 | Regla de dado rápido | Excluida de estándar; perfil opcional posterior |
| P-09 | Redondeo de intereses y medias casas | Definir por unidad monetaria y reglas del manual |
| P-10 | Resolución ante postor ganador que no puede pagar | Guía de fuente o revisión del banquero; no penalidad inventada |
| P-11 | Fin de partida anticipado, historial y estadísticas | Fuera de victoria oficial salvo modo separado |
| P-12 | Art/logo/textos íntegros protegidos de Hasbro | No redistribuir sin revisar permisos; usar diseño propio |
| P-13 | Tiempo de bloqueo PIN admin | Configurable, con pruebas de seguridad |
| P-14 | Capacidad 6 con fichas de edición específica | Rechazar más participantes que fichas reales existentes |

### 25.3 Límites inevitables

La app no puede demostrar que una ficha se movió, un dado físico salió X, una carta determinada fue robada ni una pieza fue entregada. Tampoco puede garantizar que la persona que presentó el token NDEF es su legítima dueña. La corrección económica **requiere datos humanos veraces** y un perfil de reglas correcto. Esos límites están explicados en el producto y son parte del diseño, no errores ocultos.

## 26. Fuentes y trazabilidad

### 26.1 Reglamentos de Hasbro (prioridad primaria)

1. **Hasbro México, Monopoly Clásico, 00009** — página del manual y descarga. <https://instructions.hasbro.com/es-mx/instruction/monopoly-clasico>. **Precaución:** su PDF 00009 incluye ejemplos de tablero español. PDF directo: <https://instructions.hasbro.com/api/download/00009_es-mx_monopoly-clasico.pdf>.
2. **Hasbro México, Monopoly Game, C1009** — materiales y ficha del producto, incluidos 28 títulos, dos mazos de 16 y 32/12 edificios. <https://instructions.hasbro.com/es-mx/instruction/monopoly-game>.
3. **Hasbro EE. UU., Monopoly clásico G0009 (2025)** — ficha de edición moderna 2–6 jugadores. <https://instructions.hasbro.com/en-us/instruction/monopoly-board-game-classic-game-with-storage-tray-and-larger-tokens-family-games-8>.
4. **Hasbro/Parker Brothers, instructivo tradicional PDF** — antigua regla del segundo jugador siguiente, subastas desde cualquier precio, cartas, hipotecas y casas. <https://www.hasbro.com/common/instruct/Monopoly.pdf>.
5. **Hasbro UK, FAQ sobre desmontar hotel sin casas disponibles** — caso oficial que requiere liquidar el grupo uniformemente. <https://hasbro-new.custhelp.com/app/answers/detail_uk/a_id/68/kw/house>.
6. **Hasbro, FAQ sobre insolvencia** — venta de edificios, hipotecas, entrega al banco o a un acreedor. <https://hasbro-apac-eng.custhelp.com/app/answers/detail/a_id/1132/~/what-happens-if-a-player-owes-more-than-they-can-pay-in-monopoly%3F>.

### 26.2 Recursos secundarios: mapa y variantes

7. **MonopolyClub, mapa de 40 casillas estadounidense** — nomenclatura/precios de referencia y advertencia de cambio de nombre entre tradicional y G0009. <https://monopolyclub.com/es/reglas/tablero-40-casillas>.
8. **MonopolyClub, explicación cruzada del reglamento G0009** — consulta secundaria sobre vencimiento de rentas, casas y ediciones. <https://monopolyclub.com/rules/classic/how-to-play-monopoly>.

### 26.3 Documentación técnica

9. **Chrome for Developers, Web NFC** — `NDEFReader`, NDEF, compatibilidad Chrome Android, permisos y seguridad. <https://developer.chrome.com/docs/capabilities/nfc>.
10. **MDN, Web NFC API** — disponibilidad limitada y compatibilidad. <https://developer.mozilla.org/en-US/docs/Web/API/Web_NFC_API>.
11. **MDN, NDEFReader.scan()** — semántica de promesa y errores. <https://developer.mozilla.org/en-US/docs/Web/API/NDEFReader/scan>.
12. **MDN, NDEFReader.write()** — contrato de escritura. <https://developer.mozilla.org/en-US/docs/Web/API/NDEFReader/write>.
13. **SQLite, transacciones** — `BEGIN IMMEDIATE`, escritores, `SQLITE_BUSY`. <https://www.sqlite.org/lang_transaction.html>.
14. **SQLite, WAL** — journaling y limitaciones de copiar bases activas. <https://www.sqlite.org/wal.html>.
15. **SQLite, Online Backup** — API de copias consistentes. <https://www.sqlite.org/backup.html>.
16. **Tailwind CSS, CLI** — compilación estática sin CDN. <https://tailwindcss.com/docs/installation/tailwind-cli>.
17. **Tailwind CSS, Dark Mode** — variantes para tema claro/oscuro. <https://tailwindcss.com/docs/dark-mode>.
18. **Termux, repositorio oficial** — plataforma Android de línea de comandos. <https://github.com/termux/termux-app>.

### 26.4 Qué está fundamentado por qué fuente

| Requisito | Fuente principal | Estado |
|---|---|---|
| 2–6 jugadores en la edición G0009 | Hasbro G0009 | Confirmado para ese SKU |
| 28 títulos, 32 casas, 12 hoteles | Hasbro 00009/C1009/G0009 | Confirmado en esas referencias |
| Subasta obligatoria por no compra | Hasbro 00009 y tradicional | Confirmado |
| Plazo de renta depende de edición | Hasbro 00009 vs Parker Brothers | Confirmado como variante |
| $1,500 iniciales y $200 SALIDA | Hasbro tradicional/00009 | Confirmado para estándar citado |
| Hotel tras cuatro casas por calle del grupo | Hasbro tradicional y C1009 | Confirmado |
| Hotel con casas agotadas requiere tratamiento especial | FAQ Hasbro | Confirmado como aclaración |
| No bonificación de Parking Gratis ni préstamos | Hasbro 00009 / G0009 | Confirmado en estándar citado |
| Mapa tradicional EE. UU. con nombres/precios | Fuente auxiliar MonopolyClub | **Referencia, no perfil físico del usuario** |
| NFC NDEF limitado/compatibilidad | Chrome y MDN | Confirmado técnicamente |
| Funcionamiento en teléfono específico | **POC pendiente** | No verificado |
| SQL/API/código de aplicación funcionando | **Repositorio no proporcionado** | No verificado |

## 27. Anexos: flujos detallados, contratos y checklists

### Anexo A. Un turno completo: compra y subasta

```mermaid
flowchart TD
  A[Jugador activo lanza dados] --> B[Registrar suma y calcular destino]
  B --> C[Confirmar ficha física en destino]
  C --> D{¿Propiedad comprable sin dueño?}
  D -- No --> E[Resolver tipo de casilla]
  D -- Sí --> F[Identificar J y P válidos]
  F --> G{¿Comprar al precio impreso?}
  G -- Sí --> H{¿Fondos disponibles?}
  H -- Sí --> I[Commit pago y propietario]
  H -- No --> J[Subasta obligatoria]
  G -- No --> J
  J --> K[Escanear J en cada oferta]
  K --> L{¿Hubo ofertas?}
  L -- No --> M[Banco conserva el título]
  L -- Sí --> N[Liquidar oferta ganadora]
  N --> O[Commit y entrega del título físico]
  I --> P[Continuar turno o doble]
  M --> P
  O --> P
  E --> P
```

### Anexo B. Un turno completo: renta no reclamada

```text
Jugador Gato aterriza en propiedad de Sombrero.
Servidor registra aterrizaje y RENT_CLAIMABLE de $X a favor de Sombrero.
NO hay transferencia de dinero todavía.
Se muestra «Sombrero puede reclamar antes de la siguiente tirada».
  A) Sombrero acerca tarjeta J ANTES del siguiente turno:
     -> RECLAMADA, se crea deuda de Gato; Gato paga o liquida.
  B) Sombrero NO reclama y el siguiente jugador hace su tirada:
     -> RENT_EXPIRED, sin cambios de saldo; la tirada continúa.
Si un HTTP repite A o B, no se crea un segundo cargo ni un nuevo derecho.
```

### Anexo C. Ciclo de un conjunto de propiedades y casas

```text
1. Jugador compra todas las calles de un grupo.
2. Escanea J + P: compra una casa; grupo [1,0,0].
3. Compra otra en calle distinta: [1,1,0].
4. Compra otra: [1,1,1].
5. Continúa equilibradamente hasta [4,4,4].
6. Escanea J + P para hotel; se paga costo adicional del hotel.
7. Retira 4 casas de esa calle, coloca hotel: [5,4,4].
8. Banco recupera 4 casas y entrega 1 hotel; stock sigue conservado.
9. Para vender, requiere conversión uniforme y casas físicas disponibles.
10. Si faltan casas, abrir liquidación de grupo según aclaración Hasbro.
11. Para hipotecar o comerciar una calle, liquidar primero edificios de todo el grupo.
```

### Anexo D. Escenario de seis participantes con bancarrota

Supuestos: seis fichas y tarjetas genéricas preparadas, 28 títulos físicos etiquetados, perfil validado. **No son importes de un tablero concreto**, salvo los $1,500 estándar usados como punto de partida.

1. Registrar **Automóvil, Sombrero, Gato, Barco, Perro y Dedal** con tarjetas `J` distintas. Cada uno inicia con $1,500.
2. Determinar orden por tiradas y colocar fichas en SALIDA. Registrar todos los títulos a nombre del banco.
3. Automóvil cae sobre título disponible y lo compra escaneando `J→P`; el banco recibe precio y Automóvil obtiene título.
4. Sombrero rechaza comprar otra propiedad; se abre subasta. **Gato puede pujar** y Sombrero también; cada puja escanea su `J`. La propiedad se adjudica solo después de pagar.
5. Barco cae en propiedad de Automóvil; se crea derecho de alquiler. Automóvil escanea tarjeta **a tiempo** y cobra por operación con causa válida.
6. Perro cae en propiedad de Gato, quien **no reclama**; al siguiente jugador registrar su tirada, el derecho caduca sin débito.
7. Dedal saca dobles dos veces, resuelve ambos aterrizajes, y a la tercera tirada consecutiva vuelve a sacar dobles. Es enviado directo a cárcel, sin mover por el tercer resultado.
8. Sombrero completa grupo y compra casas equilibradamente; después de cuatro casas en cada calle puede convertir un título a hotel, devolviendo cuatro casas.
9. Perro recibe una carta que le obliga a pagar a varios. Se crean subobligaciones; si una no puede satisfacerse, obtiene liquidez o se tramita bancarrota sin deshacer pagos previos.
10. Perro quiebra ante el banco, los títulos se devuelven y subastan, y Perro sale del orden. Quedan cinco jugadores en el mismo orden circular relativo.
11. Los demás siguen hasta que queda uno activo; se muestra victoria y el juego finalizado.
12. Al crear una partida nueva, las etiquetas **NO** se reescriben y todas las cuentas/títulos/edificios de partida nueva inician desde cero/propiedad banco.

### Anexo E. Checklist de primera ejecución

- [ ] Confirmar modelo Android y Chrome con NFC activo.
- [ ] Abrir app servida en `http://localhost:8080` desde ese mismo teléfono.
- [ ] Comprobar `isSecureContext` y `NDEFReader`, y realizar lectura NFC real.
- [ ] Escribir un tag NDEF, volver a leer y comprobar que el token persiste al reiniciar navegador.
- [ ] Verificar edición física, año/referencia del manual, 40 posiciones y tarifas de las 28 propiedades.
- [ ] Verificar cartas (16/16 si corresponde), movimientos, impuestos y políticas de hipotecas.
- [ ] Preparar al menos **6 tarjetas de jugador** y 28 etiquetas de título para partidas de seis.
- [ ] Confirmar inventario físico: 32 casas y 12 hoteles.
- [ ] Definir PIN de banquero, probar exportación y restauración de respaldo.
- [ ] Iniciar partida de prueba y revisar saldo $1,500 de cada tarjeta sin repetición.
- [ ] Probar una subasta, un alquiler reclamado, un alquiler vencido y dos dobles.

### Anexo F. Checklist de aceptación antes de publicar software

- [ ] Todas las reglas del perfil de edición física están cotejadas con manual, tablero, títulos y cartas.
- [ ] Las 110 pruebas de la matriz están implementadas y aprobadas o tienen justificación formal de no aplicabilidad.
- [ ] Los 30 invariantes se evalúan en secuencias aleatorias y partidas reales.
- [ ] Ninguna lectura NFC ni solicitud repetida produce cobros duplicados.
- [ ] Las tablas de propietarios, saldos e inventario superan reconciliación automática.
- [ ] Se probó la caída del navegador y del servidor antes/después del commit.
- [ ] La base se respalda y restaura de manera consistente y verificada.
- [ ] El motor no permite regalos/préstamos como reglas oficiales.
- [ ] El sistema no inventa viviendas ni liquida un hotel de forma ilegal.
- [ ] Se jugaron partidas físicas reales con 2, 4 y 6 participantes cuando el juego físico lo admite.
- [ ] UI accesible en español, modo claro/oscuro/sistema y funcionamiento offline.
- [ ] El resultado se entrega con manual de usuario, guía de instalación, decisiones de edición y reporte de pruebas en hardware.

### Anexo G. Glosario breve

| Término | Significado en el sistema |
|---|---|
| `J` | Tag NDEF genérico de identidad de jugador, reutilizable entre partidas |
| `P` | Tag NDEF permanente asignado a título del tablero físico |
| `B` | Cuenta de banco virtual, no posee tarjeta física |
| `Operation` | Acción que recopila roles/datos, muestra preview, confirma y hace commit |
| `GameEvent` | Hecho del juego (tirada, movimiento, carta, aterrizaje, renta, etc.) |
| `RentClaim` | Derecho de alquiler opcional hasta la tirada que marca su vencimiento |
| `Debt` | Obligación exigible que debe pagarse o resolverse mediante insolvencia |
| `Ledger` | Libro de asientos dobles, fuente verificable de saldo |
| `Idempotency` | Capacidad de repetir una solicitud sin duplicar cambios |
| `Edition snapshot` | Copia inmutable de reglas, tarifas y cartas usada por una partida |
| `Physical reconciliation` | Alineación auditada entre fichas/piezas reales y BD |

---

## Resultado de la revisión v2.0

Esta versión **corrige y sustituye la especificación documental v1.0**: distingue la edición exacta del juego, amplía a 2–6 participantes, alinea compras/subastas/rentas/hipotecas/hoteles con las fuentes aplicables, separa el flujo físico de los commits digitales y define seguridad, persistencia, APIs y 110 pruebas de aceptación. **No sustituye la validación de la caja concreta ni la implementación/pruebas reales del software**. Antes de declarar «perfecto» el producto se exige completar las puertas de salida documentadas y resolver las decisiones marcadas `PENDIENTE`.

**Fin de Monopoly NFC — Especificación funcional, reglamentaria y técnica integral v2.0.**
