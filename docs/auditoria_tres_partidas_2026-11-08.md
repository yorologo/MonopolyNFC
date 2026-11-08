# Auditoría reproducible — 3 partidas MonopolyNFC

**Fecha:** 2026-11-08. **Branch:** develop. **Commit base:** f1ab48d.
**Alcance:** tres partidas sobre SQLite temporal, 2, 4 y 6 jugadores, reglas de
Monopoly clásico como referencia, motor DEMO_US_CLASSIC (DRAFT). No se certifica
que los importes/cartas de este DEMO reproduzcan una caja física determinada.
**Producción:** instance/monopoly.sqlite3 no se modificó ni se abrió a escrituras.

## Método

Ejecutar desde la raíz: **python tests/audit_three_games.py instance/audits/three-games.json**.
La ruta instance/ está excluida de Git y contiene la evidencia JSON completa.

El simulador crea para cada partida un perfil y un historial independiente:
dados seudoaleatorios con semillas fijas, dos dados de seis caras, mazos
físicos simulados en orden mezclado (una carta «salir de la cárcel» retenida no
vuelve al mazo), compras con fondos, subastas, negociaciones aceptadas entre
jugadores, construcciones uniformes, pagos de renta reclamados, hipotecas,
venta de edificios y bancarrota. Solo se usan acciones normales del motor
para las tres partidas; no se inyectan datos en SQLite. Los siete escenarios
dirigidos están separados y **algunos declaran expresamente un fixture** para
forzar precondiciones difíciles de alcanzar de forma determinista.

Referencias oficiales: manual Parker Brothers / Hasbro clásico (42749, 2005):
https://www.hasbro.com/common/instruct/Monopoly_Vintage.pdf ; manual Hasbro
clásico C1009: https://www.hasbro.com/common/documents/dad288661c4311ddbd0b0800200c9a66/97DF546B6BF64A70A2A759D3FA5BD804.pdf .
Las variantes de manual prevalecen sobre cualquier suposición del DEMO.

## Resultados de las tres partidas

| Jugadores | Semilla | Acciones confirmadas | Tiradas | Turnos | Estado | Motivo de interrupción |
|---|---:|---:|---:|---:|---|---|
| 2 | 20261108 | 814 | 179 | 153 | ACTIVE | RULE_NOT_VERIFIED: quiebra con hipotecas |
| 4 | 20261109 | 461 | 96 | 82 | ACTIVE | RULE_NOT_VERIFIED: quiebra con hipotecas |
| 6 | 20261110 | 928 | 210 | 171 | ACTIVE | RULE_NOT_VERIFIED: quiebra con hipotecas |

**Total:** 2,203 acciones y 485 tiradas. Ninguna partida llegó a FINISHED;
**no es correcto afirmar 3/3 PASS**. Los recibos contabilizados fueron
817, 466 y 935, incluyendo START/JOIN. El simulador confirma 0 transacciones
desequilibradas, suma de saldos de cuentas igual a 0, integridad SQLite
PASS y existencia legal de 32 casas y 12 hoteles (descontando las piezas en
el tablero). Se ejercitaron compras, rentas, cárcel, dobles, subastas,
negociaciones, construcción y pagos.

## Hallazgos respaldados por evidencia (priorizados)

| Prioridad | Área | Hallazgo | Evidencia reproducida | Impacto | Causa raíz | Mejora mínima justificada |
|---|---|---|---|---|---|---|
| **P1** | Quiebra y cambio de turno | La resolución de insolvencia es incompleta, incluso para finalizar una partida. | Las 3 partidas quedaron bloqueadas con RULE_NOT_VERIFIED por títulos hipotecados; además, la prueba bankrupt_player_double_endturn deja un eliminado con extra_roll y END_TURN devuelve NOT_FOUND. La interfaz de deuda no ofrece acción de quiebra: static/app.mjs, pendingPanel. | No se puede terminar el juego ni declarar ganador; bloqueo persistente. | La transición de deuda a BANKRUPT, traspaso de hipotecas, fin del turno y controles UI no forman una secuencia completa. | Integrar un camino único de quiebra por acreedor (banco/jugador), intereses, títulos, cartas y cola de subastas; limpiar doble y omitir eliminado; exponer el control en la UI; aprobar partida hasta FINISHED. |
| **P1** | Subastas | Se acepta una puja que el postor no puede liquidar y no hay recuperación. | unpayable_auction_bid: se acepta 999999999 con 1500; CLOSE_AUCTION→AUCTION_SETTLEMENT_REQUIRED; otro BID igual→LOW_BID; pending=AUCTION. Engine: BID/CLOSE_AUCTION. | Subasta irreversiblemente bloqueada, título no adjudicado. | Verificación de fondos postergada hasta la adjudicación; faltan retirada e invalidación de pujas. | Validar capacidad de pago al pujar, proteger la adjudicación y definir una resolución si cambia la liquidez, sin borrar el historial. |
| **P1** | NFC de banca | En una partida configurada con tarjeta obligatoria, el escaneo solo es requisito para JOIN; los pagos y compras no requieren escaneo. | card_required_game_payment_without_scan: BUY sin token ni evidencia de lectura cambia saldo de 1500 a 1440 y adjudica propiedad. Engine: JOIN/START/BUY. | La experiencia «usar tarjeta para manejar efectivo y títulos» no está implementada en las operaciones, aunque la UI indique modo NFC. | require_player_cards se comprueba solo al crear participantes. | Vincular la autorización contextual de cada operación a la tarjeta J asignada y a la P si aplica, con confirmación, idempotencia y límite de reuso. NDEF genérico no es autenticación antifalsificación. |
| **P2** | Vencimiento de renta | Una renta sigue reclamable después de la siguiente tirada de dados dobles. | rent_expires_at_next_throw: propiedad 12 de rival por fixture; se crea reclamación en doble 6+6, luego se tira 1+1; claimable_after_next_roll=true. Engine: _expired_rents usa turn_number y filtra debtor_id. | Permite solicitar y cobrar rentas fuera del plazo del perfil NEXT_ROLL. | El sistema confunde número de turno con número de tirada, y excluye al mismo deudor de la caducidad. | Contar tiradas con secuencia monótona; caducar dentro de cada acción de tirada, incluida tirada extra y cárcel, según el perfil. |
| **P2** | Cartas físicas | Una misma tarjeta «salir de la cárcel» retenida puede contabilizarse dos veces. | same_held_jail_card_drawn_twice: CC-05 retenida, se vuelve a elegir sin devolverla; held_jail_cards pasa de 1 a 2. Se fuerza solo el regreso a SALIDA mediante fixture; el mazo no cambia. | Permite gastar dos veces una tarjeta física de la que solo hay una copia. | Se conserva únicamente el contador por jugador; no se registra ejemplar único/estado de retención por mazo. | Persistir el estado de cada ejemplar de carta de cárcel y bloquear volver a elegirla mientras está retenida. |
| **P2** | Cartas y servicios públicos | Se pide una tirada para calcular renta sobre una empresa de servicios que no tiene dueño. | nearest_unowned_utility_card: desde CHANCE 7, CH-04 lleva a Electric Company 12 sin dueño, pero queda bloqueado en RENT_DICE, no en PURCHASE_DECISION. | Paso físico innecesario; se aplica una regla fuera de contexto. | _finish_move comprueba utility_multiplier antes de consultar propietario/hipoteca. | Resolver dueño y compra primero; solicitar dados extra exclusivamente para renta exigible de tercero. |
| **P2** | QA / falsos positivos | La prueba de simulación existente no exige que ninguna partida termine. | tests/test_simulations.py limita a 250 pasos y solo comprueba versión >60 y stock de casas/hoteles; pasa mientras las tres nuevas pruebas detienen el avance por quiebra. | Una suite totalmente verde puede ocultar bloqueos que impiden ganar. | Los tests de recorrido miden actividad e invariantes, no liveness/estado final. | Añadir 2/4/6 escenarios de cierre que exijan FINISHED o un bloqueo explícitamente esperado, cubriendo deuda hipotecaria y turno de jugador eliminado. |
| **P3** | Configuración de inicio | La primera ficha juega por orden de registro; no se recoge la tirada inicial más alta que exige el reglamento clásico. | Engine: START fija turn_order=0; las tres partidas comienzan con el primer participante registrado. Manual Hasbro 42749, «Starting with the Banker ... highest total». | Puede alterarse el orden justo de salida si el usuario no realiza una tirada y registro manual previos. | El registro y orden inicial se tratan como equivalentes sin explicar el supuesto. | Para mantener KISS, documentar que primero se decide el orden con dados físicos y se registra en ese orden; automatizar desempates solo si la UX lo necesita. |

**P0:** no se observó ningún hallazgo que cumpla el umbral de crítico;
**P3:** únicamente la desviación menor de preparación inicial anterior.
No se propone reconstruir la arquitectura, duplicar catálogos en tablas ni
ampliar permisos por el simple hecho de que sea posible.

## Evidencia y limitaciones

- El archivo JSON local contiene totales de eventos, saldos, posesión,
  mensajes de error, últimas versiones y resultados de siete pruebas dirigidas.
- Las partidas usan el mismo motor y la misma base de reglas que la API; no
  prueban que el navegador detecte correctamente objetos o piezas reales.
- Los probes de vencimiento, insolvencia y duplicación de carta declaran
  explícitamente sus fixtures para separar la causa de la precondición.
- Sin vídeo de una partida física, sin etiquetas NFC reales y sin edición
  física comprobada, el cumplimiento oficial continúa PENDING.
- El estado de la partida y las tarjetas reales no se alteraron.
- Informe de auditoría: **FAIL_FUNCTIONAL**, con **PASS** de invariantes
  contables y del respaldo de la SQLite real. No se realizaron cambios de
  producción para disimular los defectos durante el diagnóstico.
