# Correcciones de la segunda auditoría — MonopolyNFC 0.6.0

**Fecha:** 8 de noviembre de 2026. **Rama:** `develop`.
**Perfil:** `DEMO_US_CLASSIC` (`DRAFT`, no edición física certificada).
**Evidencia de partida anterior:** `instance/audits/independent-report-20261108.md`
(excluida de Git).

## Cambios justificados

| Prioridad | Problema demostrado | Corrección localizada | Evidencia reproducible |
|---|---|---|---|
| P1 | `BANKRUPTCY` marcaba todas las deudas como resueltas aunque varios jugadores fueran acreedores, adjudicando bienes solo al primero | La quiebra con acreedores distintos ahora devuelve `MULTIPLE_CREDITORS_UNRESOLVED` antes de tocar saldos, propiedades o deudas. Si las obligaciones corresponden al mismo acreedor, el motor contrasta la capacidad total de pago antes de decidir insolvencia | `test_bankruptcy_two_creditors_fails_closed_with_no_state_changes` |
| P2 | La última casa podía venderse a precio fijo mientras había otro propietario elegible | Si solo queda una pieza y existe otro propietario elegible, la primera petición abre `BUILDING_SHORTAGE`. Los interesados declaran casilla y tarjeta; sin segundo interesado se requiere confirmación explícita del banquero; si hay varios, se usa la tabla y acciones de subasta existentes. El adjudicatario recibe el edificio en **su** título y se registra el importe de la puja en el libro mayor | `test_last_house_*` y `BUILDING_SHORTAGE_AUCTION_BROWSER_NFC` |
| P2 | Imposible transferir títulos hipotecados o sin contraprestación monetaria | `TRADE` acepta importe cero o positivo y títulos hipotecados. El adquirente abona el interés de hipoteca inmediatamente, y opcionalmente el capital para levantarla. El débito al banco y la contraprestación al vendedor se confirman atómicamente, previa validación de fondos y consentimiento de ambas partes | `test_mortgaged_trade_*`, prueba de interfaz de negociación y validaciones NFC |
| P2 | No hay un único reglamento físico identificado | Se mantiene `DEMO_US_CLASSIC` explícitamente `DRAFT`. No se finge que `NEXT_ROLL`, impuestos o pujas corresponden a todas las cajas. No se habilita `OFFICIAL_STRICT` sin cotejar el manual y los 28 títulos / 32 cartas | Perfil `data/editions/demo_us_classic.json`, `docs/estado_implementacion.md` |
| P3 | `END_TURN` comprobaba dos veces la misma lista de jugadores activos y el estado de victoria | Se conserva una sola ruta de finalización con `GAME_FINISHED` y `winner_id` | `test_complete_games.py` |

## Diseño y seguridad

No se han creado tablas SQLite ni migraciones adicionales. Se reutilizan
`games.pending_json`, `auctions`, `auction_bids`, el mismo flujo transaccional
`execute` con `BEGIN IMMEDIATE`, el libro mayor y los recibos idempotentes.

**Escasez real:** `BUY_BUILDING` conserva la compra directa cuando no hay
competencia plausible. Solo cuando la banca tiene su última pieza y un rival
es elegible se solicita confirmación de demanda. La participación efectiva
requiere una solicitud identificada. No se descuenta inventario antes de
adjudicar; si nadie puja, se devuelve el control sin crear piezas ficticias.
Se comprueba la etiqueta NFC J de quien solicita y, cuando existe, la P del
título; el ganador debe presentar su tarjeta J y la etiqueta P de **su
propiedad** al liquidar la subasta.

**Quiebra con acreedores diferentes:** se aplica `fail closed`. Un reparto
arbitrario habría destruido los derechos del acreedor omitido. No se
implementó una regla de prelación inventada: la operación se rechaza antes de
mutar balances o títulos. Este estado **sigue siendo un límite funcional**
hasta documentar y probar una política propia de la edición.

**Traspasos:** solo se admiten propiedades sin construcciones en su grupo.
La operación entre jugadores exige consentimiento explícito; en modo NFC
solicita tarjetas J de vendedor/comprador y etiqueta P del título cuando
esté registrada. No se implementaron pactos multicarta o multipropiedad
sin soporte para confirmación bilateral de todos sus activos.

## Cómo repetir

```bash
python -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/*.test.mjs
python tests/browser_e2e.py
python scripts/manage.py check
git diff --check
```

Las pruebas usan SQLite temporal y eventos Web NFC simulados; no demuestran
lectura/escritura de etiquetas físicas ni identidad criptográfica.

## Manuales para contrastar tras identificar la caja

- Hasbro, *Monopoly — Parker Brothers*: https://www.hasbro.com/common/instruct/Monopoly.pdf
- Hasbro, *Monopoly Classic*: https://www.hasbro.com/common/instruct/monins.pdf

La asignación de varias deudas simultáneas a diferentes acreedores,
los intercambios multicarta, y las reglas particulares de impuestos y
vencimiento de renta siguen sujetos a verificación reglamentaria.
