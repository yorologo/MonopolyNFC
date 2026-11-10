# Matriz de conformidad DEMO y cierre de causas reincidentes

**Versión de software:** 0.11.1 · **Rama:** develop · **Fecha:** 2026-11-09.
**Ámbito:** `DEMO_US_CLASSIC` (`status=DRAFT`). Esta matriz **no**
constituye certificación del Monopoly físico ni habilita `OFFICIAL_STRICT`.

## Reglas de aceptación

Una suite verde exige tres partidas completas **y** la aprobación de los
escenarios dirigidos. Finalizar una partida no prueba una regla que nunca se
ejercitó. Cada grupo de casos verifica estado, propietarios, dinero,
inventario, errores esperados y persistencia en SQLite independiente.
Si se alcanza el presupuesto de pasos con la partida `ACTIVE`, se reporta
**INCONCLUSA POR HORIZONTE**, incluso si no hay bloqueos ni errores
contables: no se inventa un ganador y el caso no cuenta como `FINISHED`.
No se introducen turnos máximos ficticios en el motor para satisfacer el QA.

| Familia | Escenario obligatorio | Evidencia ejecutable | Criterio |
|---|---|---|---|
| Deuda | Pago directo con efectivo y libro mayor | `test_debt_flows.py` | PAID, asientos compensados |
| Deuda | Quiebra con banco, hipotecas y carta retenida | `test_classic_regressions.py` | Títulos al banco, cartas devueltas, ganador si resta 1 |
| Deuda | Quiebra ante otro jugador e interés hipotecario | `test_classic_regressions.py` | Título transferido, interés al banco/deuda creada si procede |
| Deuda | Acreedores diferentes, **cero activos** | `test_legacy_parallel_creditors_never_lose_debt_on_bankruptcy` | Rechaza sin consentimiento; registra cada saldo impagado si se confirma |
| Deuda | Acreedores diferentes, **con activos** | `test_legacy_multi_creditor_with_assets_remains_fail_closed` | No adjudica títulos arbitrariamente ni cancela obligaciones |
| Deuda | Bancarrota multiparte en modo NFC | `test_multi_creditor_no_assets_nfc_requires_all_creditors` | Requiere tarjeta deudora y tarjetas de cada acreedor |
| Deuda | `PAY_EACH` entre 3 jugadores, primer pago impagable | `test_card_pay_each_sequential_bankruptcy_has_no_parallel_creditors` | Solo primera deuda OPEN; siguiente pago pendiente, registro explícito de omisión tras la quiebra |
| Deuda | `PAY_EACH` parcialmente pagada antes de quiebra | `test_card_pay_each_partially_paid_then_insolvency` | Se conservan pagos anteriores, acreedor del siguiente cobro, saldo restante |
| Deuda | Venta privada para pagar una deuda | `test_debt_sale_can_rescue_debtor_without_deleting_obligation` | Recibe fondos, título cambia de dueño y la deuda solo desaparece tras PAY_DEBT |
| Deuda | Venta hipotecada para pagar una deuda | `test_debt_sale_of_mortgaged_title_pays_bank_interest` | Comprador paga interés bancario; vendedor recibe el precio |
| Deuda | Rescate NFC J+J+P | `test_debt_sale_nfc_requires_both_cards_and_title` + `tests/browser_e2e.py` | No se procesa sin las tres lecturas |
| Deuda | `COLLECT_EACH` multiparte con NFC | `test_nfc_collect_each_card_requires_each_payer_card` | Presentación J del obligado en cada cobro, no todos por adelantado |
| Escasez | Sin competencia real | `test_shortage_no_competition_with_two_pieces` | Compra a precio del título tras confirmación |
| Subastas | Casa con ofertas por debajo del costo de construcción | `test_house_auction_accepts_bids_below_printed_build_cost` | $1, $10 y $49 aceptados según mínimo DEMO; $1 repetido rechazado |
| Subastas | Rival con solo $1 disponible | `test_house_auction_low_cash_bid_can_win_at_minimum` | Puede solicitar, ofertar y recibir la casa; balance final $0 |
| Subastas | Mínimo e incremento específicos del perfil | `test_auction_start_and_step_apply_to_both_auction_types`, `test_house_auction_respects_configured_step` | Mismo inicio e incremento en subastas de títulos y casas |
| Subastas | Solicitud que no puede pagarse a precio fijo | `test_low_cash_request_can_be_withdrawn_without_frozen_state` | Se rechaza la compra fija y permite retirar la solicitud sin perder inventario |
| NFC | Retirada de una solicitud de edificio | `test_withdraw_request_requires_player_and_property_nfc` | Exige tarjeta J del solicitante y etiqueta P cuando existe; rechaza credenciales equivocadas |
| Escasez | 2 jugadores / 1 casa | `test_last_house_competition_auction_uses_winners_street` | Única casa subastada al mejor postor |
| Escasez | 3 jugadores / 2 casas | `test_shortage_matrix_three_buyers_two_houses` | Dos adjudicaciones sucesivas, ningún inventario negativo |
| Escasez | **2 jugadores / 3 piezas pedidas / 2 casas** | `test_two_players_three_requested_units_two_available` | Compiten dos compras de un participante y una de otro; solo se entregan dos casas |
| Escasez | Estado pendiente heredado de 0.7.0 | `test_shortage_pending_from_v07_can_resume` | Recupera solicitudes y subastas antiguas sin pérdida ni migración |
| Escasez | Mismo jugador gana dos unidades | `test_same_buyer_can_win_two_houses_with_separate_bids` | Revalida niveles y saldo entre las dos subastas |
| Escasez | 4 jugadores / 2 casas | `test_shortage_matrix_four_buyers_two_houses` | Dos subastas sucesivas con rivalidad real |
| Escasez | 2 solicitudes / 2 casas | `test_shortage_declared_demand_not_more_than_two_pieces` | Dos ventas confirmadas sin subasta ni cambio arbitrario de solicitante |
| Escasez | Variante por edición `LAST_PIECE` | `test_shortage_policy_last_piece_retains_old_rule` | No se inventa una regla universal |
| Escasez | 2 jugadores / 1 hotel | `test_last_hotel_one_piece_two_eligible_players` | Hotel único, 4 casas restituidas, pago al banco |
| Fiscal | Impuesto fijo DEMO | `test_game_engine.py`, simulaciones largas | Casilla 4 cobra $200 sin selección |
| Fiscal | Política opcional: fijo o 10% | `test_income_tax_choice_*` | Se elige **antes** de calcular patrimonio; sin políticas desconocidas |
| Fiscal | Redondeo porcentual no documentado | `test_income_tax_choice_fixed_and_noninteger_fail_closed` | `TAX_ROUNDING_UNVERIFIED`; opción fija disponible |
| Cartas | Carta de cárcel retenida por ejemplar | `test_single_held_jail_card_cannot_duplicate_and_returns_to_its_deck` | Una copia por mazo, se devuelve al reutilizar |
| Cartas | Venta de carta a otro jugador | `test_jail_card_sale_keeps_exactly_one_physical_copy` | Cambia de dueño una sola vez, cobra y actualiza contadores |
| Cartas | Transferencia entre tarjetas NFC | `test_jail_card_sale_nfc_needs_both_cards` | Exige ambas J, nunca acepta tarjeta equivocada |
| Propiedades | Hipotecas y compras entre jugadores | `test_mortgaged_trade_*` | Intereses y capital correctos, transacción atómica |
| Persistencia | Copia de seguridad y reinicio de servicio | `tests/browser_e2e.py` | Estado SQLite recuperado, sin excepciones JS |
| Aceptación | 2, 4 y 6 participantes a ganador | `tests/test_complete_games.py` | FINISHED, un vencedor, libro mayor e inventario correctos |
| UI/NFC | Compra con J+P, intercambio J+J+P y subasta | `tests/browser_e2e.py` | Autorización contextual y saldo correcto |
| UI/NFC | Cancelar consulta con HTTP pendiente | `tests/browser_e2e.py` | Respuesta tardía de `nfc/resolve` se ignora; no reabre una ficha abandonada |
| UI/NFC | Cancelar alta de J durante consulta pendiente | `tests/browser_e2e.py` | Lectura cancelada no asigna tarjeta ni habilita JOIN; botón visible detiene NFC |
| UI/NFC | Cancelar autorización económica durante respuesta pendiente | `tests/browser_e2e.py` | Ningún token tardío continúa J/J/P ni altera saldo |
| UI | Intercambio con diálogo HTML nativo | `tests/browser_e2e.py` | Selector de comprador, consentimientos separados; cancelar no modifica DB |
| UI | Hipoteca en negociación | `tests/browser_e2e.py` | Muestra interés, capital, total y evita cambios al cancelar |
| UI | Venta durante deuda | `tests/browser_e2e.py` | Mínimo positivo en diálogo, J/J/P y deuda pagada después |
| UI/NFC | Autorizar J/J/P en sesión continua | `tests/browser_e2e.py` | Una activación de lector; las otras tarjetas se leen consecutivamente y se confirma solo al final |
| UI/NFC | Etiqueta errónea en autorización | `tests/browser_e2e.py` | Rechazo sin cargo; lector continúa esperando tarjeta correcta |
| UI/NFC | Consultar directamente J o P | `tests/browser_e2e.py` | J consulta saldo y títulos; P abre la ficha; NFC desconocida falla sin navegar |
| UI/NFC | Alta con lectura J incorrecta | `tests/browser_e2e.py` | P errónea seguida de J correcta en una sesión |
| UX | Historial entendible | `tests/browser_e2e.py` | Etiquetas en español, actor y cantidad; JSON técnico plegado |
| UX | Indicador conectado | `tests/browser_e2e.py` | Falla a desconectado tras error de red, sin falso online por CSRF anterior |
| UI/NFC | Precio mínimo e incremento del perfil | `tests/browser_e2e.py` | Inicio $1 y siguiente oferta $81 tras puja de $80, sin mínimo oculto del edificio |
| UI/NFC | Varias unidades y rescate de deuda | `tests/browser_e2e.py` | Dos subastas consecutivas y venta J+J+P seguida de pago correcto |
| UI/NFC | Carta única negociada e impuesto configurable | `tests/browser_e2e.py` | Doble lectura J y elección verificada en backend |

## Mantenimiento y recuperación de instancia (0.11.1)

La conformidad operativa exige distinguir el estado HTTP y la integridad del
esquema de las pruebas económicas y de hardware. Las siguientes regresiones
ejecutan SQLite **temporal** y no alteran la instancia del jugador.

| Área | Evidencia automatizada | Condición para PASS |
|---|---|---|
| Bootstrap | `test_bootstrap.py`: `test_failed_bootstrap_does_not_publish_partial_db` | Nunca publicar una base parcial; reintento inicializa |
| Salud | `test_bootstrap.py`: `test_incomplete_schema_never_reports_ready` | Tabla faltante provoca error y HTTP 503 |
| Índices | `test_bootstrap.py`: `test_missing_index_never_reports_ready` | Índice necesario ausente rechaza check |
| Migración atómica | `test_migration.py`: `test_failing_later_migration_keeps_original_schema` | Falla en staging; versión viva no cambia; backup existe |
| Rollback de versión | `test_migration.py`: `test_rollback_backup_requires_compatible_software` | CLI nueva rechaza esquema viejo sin sobrescribir datos |
| Backup incompleto | `test_restore.py`: `test_failed_backup_leaves_no_published_or_temporary_file` | Fallo no publica respaldo incompleto |
| Restauración válida/corrupta | `test_restore.py` | Staging verificado; no sustituir una base válida por copia corrupta |
| Paquete instalado | `test_distribution.py` | Wheel independiente conserva recursos, versión y datos |

Los resultados solo cuentan como PASS cuando se ejecutan con código de salida
cero y evidencia de las condiciones, no por la presencia de un test.

## Políticas reales y reglas DEMO

**Secuencia de obligaciones de carta.** La elección de carta **no realiza
ningún cargo al resto de jugadores**: crea la cola y el siguiente pago se
autoriza en una acción propia con la tarjeta J del pagador. El juego usa
`card_payment_order=TURN_ORDER_DEMO`: el orden físico de registro/turno
determina el orden de liquidación de cada obligación individual. El usuario
debe confirmar continuar tras cada pago; si el obligado quiebra se registra
expresamente el pago siguiente que no puede ejecutarse. No se generan varias
deudas simultáneas con distintos destinatarios durante una misma elección de
carta. Este orden **no** está avalado como prelación oficial de Hasbro. Deudas
simultáneas preexistentes creadas por versiones antiguas conservan
`MULTIPLE_CREDITORS_UNRESOLVED` **si existen bienes para repartir**.
Si no quedan efectivo, títulos ni cartas, una confirmación explícita permite
retirar al deudor y registra `BANKRUPTCY_UNPAID` para cada acreedor,
con importe y destinatario. No se inventa dinero ni prioridad reglamentaria.
En modo NFC se leen las tarjetas de todos los acreedores.

**Escasez.** `building_shortage_policy=EXCESS_DEMAND` registra solicitudes
antes de vender cuando la cantidad potencial de compradores supera las
existencias. Se subasta una pieza por vez; las solicitudes se registran
**por unidad, no por participante**. El mismo propietario puede pedir varias
construcciones, siempre que la planificación anticipada sea uniforme y
financiable. La lectura de estados pendientes de 0.7.0 sigue admitida,
sin depender del orden incidental de las claves JSON.
La variante `LAST_PIECE` sólo se selecciona mediante un perfil que la
declare. Los precios mínimos e incrementos de puja proceden siempre de
`auction_start` y `auction_step`; el precio fijo de la calle no se usa
como piso de subasta. El formulario recibe esos parámetros desde el
snapshot del servidor. Un comprador solvente para la puja mínima puede
solicitar un edificio incluso si no alcanza el precio fijo; si no se abre
subasta, puede retirar la solicitud. No se descuentan piezas antes de
liquidar cada subasta.

**Impuestos.** `income_tax_policy=FIXED` permanece activo en
`DEMO_US_CLASSIC`, por compatibilidad con las partidas guardadas.
`CHOICE_FIXED_OR_WORTH` se prueba únicamente sobre un snapshot aislado:
cobra el importe fijo o el 10% del efectivo, valor impreso de los títulos
(hipotecados o no) y coste original de construcciones. Si el 10% produce una
cantidad fraccionaria, el sistema no inventa una regla de redondeo y ofrece
elegir el monto fijo.

**Cartas de cárcel.** La transferencia reutiliza `game_held_jail_cards`,
el libro mayor y las dos autorizaciones J. No se agrega otra tabla, se exigen
ambos consentimientos y se confirma la entrega física.

## Fuentes de autoridad y límites

- [Hasbro — Instrucciones Monopoly (Parker Brothers)](https://www.hasbro.com/common/instruct/Monopoly.pdf):
  escasez de construcciones, valor patrimonial, impuesto y cartas negociables.
- [Hasbro — Qué hacer cuando no se puede pagar](https://hasbro-apac-eng.custhelp.com/app/answers/detail/a_id/1132/):
  levantar fondos, acreedor jugador/banco y transferencias por insolvencia.
- [SQLite — Transacciones](https://www.sqlite.org/lang_transaction.html):
  serialización de operaciones mediante `BEGIN IMMEDIATE`.
- [Documentación Python unittest](https://docs.python.org/3/library/unittest.html):
  subpruebas parametrizadas y regresiones deterministas.

**Pendiente de validación física:** identificar SKU y revisión de manual,
cotejar títulos y barajas reales, precisar prelación/insolvencias compartidas,
verificar redondeos tributarios, escaneo de J/P con Chrome Android y jugar
partidas físicas. Un token NDEF estático es clonable y no demuestra identidad
criptográfica. No declarar `OFFICIAL_STRICT` ni `HARDWARE_PASS` sin esas
pruebas.

## Cómo repetir

```bash
python -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/*.test.mjs
python tests/browser_e2e.py
python tests/audit_three_games.py instance/audits/audit-0.8.1.json
python scripts/manage.py check
git status -sb
```

La auditoría larga ejecuta tres partidas **en SQLite temporal**, sin
modificar la base principal. La auditoría de navegador utiliza **NFC
simulado** y el backend real sobre otra base temporal.
