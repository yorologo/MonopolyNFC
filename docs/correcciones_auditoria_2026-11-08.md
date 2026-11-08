# Correcciones de la auditoría de tres partidas

**Fecha:** 8 de noviembre de 2026. **Rama:** develop.
**Perfil:** DEMO_US_CLASSIC (DRAFT, no edición física certificada).
**Auditoría anterior:** docs/auditoria_tres_partidas_2026-11-08.md

## Principios y referencias

Se corrigieron únicamente hallazgos respaldados por las tres partidas de
2/4/6 participantes y siete reproducciones dirigidas. Se reutilizan Flask,
SQLite, Waitress, el libro mayor, idempotencia, la UI local y las tarjetas
reutilizables; no se agregaron dependencias de producción ni permisos de red.

Reglas verificadas contra Hasbro (bancarrota, edificios, intereses):
https://hasbro-lam.custhelp.com/app/answers/detail/a_id/451/
y el manual clásico:
https://www.hasbro.com/common/instruct/monins.pdf

## Matriz de correcciones

| Prioridad | Problema verificado | Corrección mantenible | Regresión |
|---|---|---|---|
| P1 | Bancarrotas con hipotecas y dobles bloquearon 3/3 juegos | Resolución de deuda frente a banco/jugador, títulos/hipotecas/intereses, cartas retenidas, subastas y salto del jugador eliminado; pantalla de quiebra; victoria al quedar uno | test_debt_flows, test_classic_regressions, test_complete_games |
| P1 | Puja de 999999999 con sólo 1500 impide cerrar subasta | Rechazo de puja superior al efectivo; invalidación trazable de ofertas posteriormente insolventes; nuevo líder debe autorizar adjudicación | test_high_bid_rejected_before_settlement; test_bid_invalidated_if_cash_spent_after_offer |
| P1 | Compras sin tarjeta en modo NFC | Autorización J del actor y, si se vinculó, P del título; renta exige credor/deudor, trato exige ambas J+P; multiparte exige cada J pagadora, quiebra exige sus tarjetas contextuales | test_classic_regressions; browser_e2e |
| P2 | Renta siguió reclamable después de una nueva tirada doble | En NEXT_ROLL caduca antes de cada nueva tirada, aunque el turno no cambie | test_rent_expires_before_same_players_extra_roll |
| P2 | La misma carta libre de cárcel podía contabilizarse dos veces | Inventario persistente por mazo y ejemplar, no solo contador; devolver al mazo, transferir o devolver en bancarrota | test_single_held_jail_card_cannot_duplicate_and_returns_to_its_deck |
| P2 | Carta de utilidad sin dueño pedía dados de renta | Sólo se lanzan dados adicionales si el servicio tiene propietario ajeno y está sin hipotecar | test_chance_unowned_utility_is_purchase_decision |
| P2 | Simulaciones daban PASS sin verificar ganador | Aceptación exige FINISHED, 1 ganador, N-1 eliminados, contabilidad equilibrada y stock legal para 2/4/6 jugadores | test_complete_games |
| P3 | Orden inicial equivale al de registro | Se indica decidir previamente mediante dados físicos y registrar en ese orden, sin estado artificial | Interfaz móvil |

## Persistencia y seguridad

La migración 0004_held_jail_cards.sql añade exclusivamente el inventario de
cartas retenidas. Para una base v3, la actualización es explícita y requiere
detener el servidor. El comando upgrade-db hace un respaldo SQLite consistente
antes de aplicar el cambio. Si existe un contador legado no asociable a
una carta/mazo físico, la migración falla y conserva el estado previo; no
se inventa su identidad. Esto está probado en test_migration.

El modo NFC verifica el token de cada tarjeta en la transacción del servidor,
con FK y estado de partida, y solicita escaneos independientes en Chrome.
Las liquidaciones de grupos exigen todas las etiquetas P vinculadas; los
pagos de deuda entre jugadores exigen tarjetas J del deudor y del acreedor.
La quiebra ante otro jugador exige la J del acreedor antes de traspasar
sus activos.
El escaneo aislado jamás realiza una operación económica. Los tokens NDEF son
clonables y no prueban presencia física infalsificable; no se afirman
garantías criptográficas inexistentes.

## Cómo repetir

~~~bash
python -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/*.test.mjs
python tests/browser_e2e.py
python tests/audit_three_games.py instance/audits/three-games-v4.json
python scripts/manage.py check
git status --short
~~~

Las pruebas construyen bases temporales independientes. La evidencia JSON
privada se guarda en instance/audits/ y no se incluye en Git. El navegador
Chromium usa eventos NFC **simulados**, pero ejecuta el backend y SQLite reales.

## Pendientes fuera del alcance verificado

- OFFICIAL_STRICT permanece deshabilitado hasta cotejar la edición exacta,
  sus títulos, cartas y manual.
- Validación real de etiquetas NFC en Chrome Android y partida física.
- Subastas de edificios escasos, tratos de múltiples títulos/cartas,
  e intercambios voluntarios de títulos hipotecados (diferentes de
  hipotecas heredadas por bancarrota) requieren trabajo reglamentario.
- Un NDEF estático no autentica criptográficamente a un poseedor.

La auditoría inicial permanece como evidencia histórica, sin reescribirse
para presentar falsamente sus fallos originales como PASS.
