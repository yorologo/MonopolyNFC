# Auditoría iterativa de mesa — MonopolyNFC 0.10.0

Alcance: acompañante de tablero físico, perfil DEMO_US_CLASSIC DRAFT.
Trabajar sobre `develop`, sin remoto, sin modificar la instancia real.
Autorización: petición de ejecución autónoma y cambios seguros reversibles.

## Diseño y plan de validación

Se conservan Flask, SQLite, las transacciones, recibos, controles NFC y la
interfaz sin framework. No se añaden dependencias ni migraciones. Las pruebas
usan bases temporales. La guía de diseño es la solicitud del usuario: KISS,
Reuse First, Least Privilege, Fail Closed y Evidence Before PASS.

1. [x] Conservar la fase del turno cuando una deuda o escasez interrumpe
   acciones entre tiradas. Guardarla dentro de `pending_json`, propagarla por
   las colas y restaurarla solo si el jugador del turno sigue activo. Un
   eliminado debe poder terminar su turno. Regresión en
   `tests/test_classic_regressions.py` y reproducción en Chromium.
2. [x] Reproducir pérdida de nombre/ficha durante el registro NFC. Conservar
   el formulario del mismo participante al redibujar; limpiarlo tras el alta.
   Reutilizar `tests/browser_e2e.py`, verificando cancelación y reintento.
3. [x] Evaluar la corrección de dados antes de confirmar movimiento. Si se
   demuestra el bloqueo, permitir reemplazar solo esa tirada pendiente,
   conservando los dobles anteriores, sin cambiar dinero ni casilla hasta
   confirmar. Validar límites, tercer doble, NFC y estado antiguo.
4. [x] Completar partidas mediante controles reales de Chromium para 2–6
   participantes, distinguirlas de simulaciones directas del motor, comprobar
   ancho móvil, historial, persistencia, acciones repetidas y cancelaciones.
5. [x] Reejecutar suites, compilación, diagnóstico de la instancia en solo
   lectura, revisar diff y registrar resultados y límites aquí.
6. [x] Revaluar Títulos como usuario nuevo: ocultar acciones imposibles por
   grupo, nivel, existencias o saldo y mostrar sus importes antes de pulsar.
7. [x] Inspeccionar capturas y colores calculados bajo la CSP real; trasladar
   la paleta a CSS sin permitir estilos en línea.
8. [x] Comprobar la acción principal visible a 320 y 390 px. Reducir únicamente
   los contadores secundarios si ocultan el botón de registrar dados.

Focos adicionales: deuda reclamada al inicio del turno siguiente; quiebra del
jugador anterior; escasez retirada/sin ofertas/con ganador; doble corregido
a normal y viceversa; alta NFC después de escribir nombre y ficha.

## Hallazgos iniciales

| Prioridad | Evidencia | Impacto y causa raíz |
|---|---|---|
| P1 | Cinco regresiones nuevas fallan con `READY_END != AWAITING_ROLL`: pago/quiebra de renta tardía y escasez retirada, comprada o subastada | Se salta una tirada legítima. `_pending` descarta el contexto anterior y usa `READY_END` al cerrar la interrupción. |
| P1 | Revisión independiente: dos quiebras fuera del turno, intereses heredados y `NEXT_BANK_AUCTION` dejan al siguiente jugador sin tirar | Un `UPDATE pending_json` manual omitía el contexto conservado por `_pending`. Se reutiliza `_pending` y el identificador devuelto por `_open_auction`. |
| P2 | Chromium pierde nombre y ficha al pulsar «Escanear tarjeta» después de escribirlos | `render()` reemplaza el formulario completo. Se conserva el borrador solo para la misma partida y número de participantes; el alta exitosa lo limpia. |
| P2 | No existe corrección de dados en MOVE_CONFIRM; la nueva prueba de navegador falla al buscarla | Una captura errónea obliga a confirmar un destino incorrecto. `CORRECT_ROLL` reemplaza únicamente la vista previa de una tirada normal/tercer doble con contexto conocido. |
| P2 | Chromium móvil: pantalla física de 320 px, `innerWidth=scrollWidth=688` al mostrar una deuda de un nombre de 40 caracteres sin espacios | Texto indivisible dentro de filas flex. Salto de texto y redistribución de las tarjetas de deuda; se comprueba contra `screen.width` para evitar un falso aprobado por expansión del viewport. |
| P2 | Chromium ofrece «+ Edificio» después de comprar solo Baltic y sin poseer Mediterranean | La interfaz evaluaba solo el tipo STREET. Ahora evalúa grupo, hipotecas, niveles, inventario y saldo para presentar acciones, conservando toda validación y autoridad del servidor. Los botones indican importes. |
| P2 | La captura de Títulos muestra franjas grises; el color calculado del catálogo NFC no es marrón aunque `getAttribute('style')` sí lo contenga | La CSP `style-src 'self'` bloquea los estilos en línea. Se usa una sola paleta en CSS con atributos de grupo para ambos catálogos. Se comprueba el color realmente pintado, sin relajar la CSP. |
| P2 | A 320×844, el botón «Registrar tirada» termina en y=814.625 y la barra inferior comienza en y=770; a 390 px sí cabe | Tres cajas grandes de contadores ocupan el espacio de la operación más frecuente. Casas y hoteles pasan a una línea; el número de turno ya aparece en la cabecera. Se eliminan las reglas CSS de las cajas retiradas. |
| P3 | ResourceWarning de conexiones SQLite durante la suite inicial | Ocho fixtures usaban el gestor transaccional de SQLite como si cerrara la conexión. Se conserva ese gestor y se añade `contextlib.closing`. |
| P3, fuera del arranque soportado | El wheel se genera, pero su comprobación de recursos autónomos falla | El proyecto depende del checkout para HTML/JS, edición, migraciones y diagnóstico; README documenta instalación editable. No se publica ni entrega ese wheel incompleto. Convertirlo en distribución independiente queda fuera de este ciclo de banca local. |

No se observaron hallazgos P0. Las prioridades se basan en reproducciones,
no en la mera posibilidad de cambiar el diseño.

Base inicial: 129 pruebas Python y 8 JavaScript aprobadas; recorrido Chromium
existente aprobado, sin excepciones JavaScript. Las partidas programáticas
de 2/4/6 jugadores llegaron a ganador con 615/753/1083 acciones.

## Resultados por iteración

1. **Continuidad:** cinco regresiones RED → GREEN. Se amplió a escasez sin
   ofertas, doble pendiente y pausa/reapertura. La ampliación detectó que
   el tercer intento de cárcel con deuda debía consumir su tirada después
   de pagar y mover; prueba RED → GREEN y descarte del contexto al iniciar
   el movimiento. La revisión independiente detectó la cadena de dos quiebras
   y subasta del banco; otra prueba RED → GREEN cubre la ruta completa.
2. **Alta NFC:** prueba real de Chromium RED → GREEN escribiendo antes de
   escanear, cancelando una respuesta HTTP en vuelo y reintentando. Nombre y
   ficha sobreviven; no se arrastran al siguiente participante.
3. **Recuperación de captura:** pruebas RED → GREEN de corrección de dados,
   reversión de dobles/tercer doble, recarga, cantidades inválidas, estados
   antiguos y abono de SALIDA exactamente al confirmar con NFC.
4. **Teléfono:** caso de deuda a 320 px RED → GREEN. Se mantienen los temas,
   controles táctiles y navegación existentes. La prueba especializada
   reproduce renta tardía, hipoteca, pausa/reapertura, pago, retirada de
   solicitud y compra de última casa sin consumir la tirada del acreedor.
5. **Títulos y validación ampliada:** prueba RED → GREEN de construcción sin
   monopolio, importe de hipoteca visible y opciones coherentes con niveles.
   El motor conserva las últimas validaciones ante solicitudes directas.
6. **Inspección visual final:** prueba de color calculado RED → GREEN bajo
   las cabeceras CSP reales. Se elimina la paleta duplicada en JavaScript y
   los atributos `style`, conservando los colores de cada grupo en CSS.
7. **Acción frecuente a una mano:** prueba inicial de geometría aprobada a
   390 px y fallida a 320 px. Se compacta el inventario secundario del banco
   para que registrar dados quede por encima de la navegación sin desplazar.

El controlador Chromium usa clics con coordenadas y desplazamiento hacia
controles visibles. Los formularios usan valores y eventos DOM y
`requestSubmit`; las decisiones son automáticas. Los ensayos NFC simulan
eventos NDEF. Las partidas completas no fabrican dinero, posiciones ni
propietarios; solo el escenario especializado declara fixtures temporales.

## Evidencia final

**Resultado: PASS_WITH_NOTES para los flujos DEMO evaluados.** No quedan
hallazgos P0/P1 pendientes en esos flujos. Siete iteraciones con ampliación
de escenarios, sin añadir dependencias ni cambiar el esquema SQLite.

| Participantes | Operaciones de juego | Tiradas | Turno final | Resultado |
|---|---:|---:|---:|---|
| 2 | 615 | 112 | 93 | FINISHED, un ganador |
| 3 | 975 | 165 | 140 | FINISHED, un ganador |
| 4 | 1,251 | 223 | 183 | FINISHED, un ganador |
| 5 | 2,151 | 488 | 406 | FINISHED, un ganador |
| 6 | 879 | 152 | 134 | FINISHED, un ganador |

Total: **5,871 operaciones y 1,140 tiradas por la interfaz**. Se comprobaron
29 negociaciones, 207 compras de construcciones y 319 rentas reclamadas.
Cada partida terminó con n−1 eliminados, sin bloqueo ni errores inesperados,
saldo agregado de cuentas cero y ninguna transferencia desequilibrada.
Las casas y hoteles quedaron dentro de las existencias regladas del DEMO.
Las recargas periódicas conservaron versión y progreso. La última repetición
de dos jugadores se hizo con clics enviados por Chromium y el formulario de
Títulos revisado; las otras cuatro partidas amplían la cobertura de mesa.

- **142 pruebas Python aprobadas**, incluidas 13 nuevas regresiones; última
  ejecución: 61.424 s, sin ResourceWarning. Incluye partidas programáticas
  adicionales de 2/4/6 jugadores, concurrencia, recibos, backups/restauración,
  migraciones, API, insolvencia y NFC simulado.
- **8 pruebas JavaScript aprobadas**. Compilación Python, sintaxis de módulos
  JavaScript y `git diff --check` aprobados.
- **Chromium completo aprobado**, cero excepciones JavaScript: registro,
  corrección de dados, compra, hipoteca/levantamiento, intercambios y
  cancelación, historial, tema, PIN/respaldo, reinicio del servidor,
  autorización NFC J/J/P, etiquetas equivocadas, respuestas tardías,
  escasez, cartas e impuestos DEMO, venta para pagar deudas y caída de red.
- **Móvil:** 320×844 y 390×844, sin expansión horizontal en los escenarios
  comprobados; botón de registrar tirada por encima de la navegación en ambos
  anchos. Deuda con nombre sin espacios de 40 caracteres, franjas realmente
  pintadas bajo CSP y controles de construcción coherentes con el grupo.
- **Revisión independiente de código:** encontró y reprodujo la ruta de
  quiebras/subasta que perdía contexto; corregida con regresión RED → GREEN.
  La revisión no identificó otro bloqueante en continuidad, dados y NFC.
  Las mejoras posteriores de Títulos/CSS se revisaron y probaron aquí.

Los resultados JSON, registros y capturas quedan en
`instance/audits/iterative-20261109/` (excluidos de Git), especialmente
`browser-games-final.json`, `python-tests.txt`, `browser-nfc.txt`,
`browser-interruptions.txt` y `final-pointer/`.

Comandos para repetir desde el checkout preparado:

```sh
python -m unittest discover -s tests -p 'test_*.py'
node --test tests/*.test.mjs
python tests/browser_e2e.py
python tests/browser_table_games.py
python tests/browser_table_games.py --only-interruptions
python -m compileall -q src scripts tests
node --check src/monopoly_nfc/static/app.mjs
python scripts/manage.py check
git diff --check
```

Se actualizó el servidor loopback a 0.10.0 tras crear un backup consistente.
La comparación del estado completo antes/después del reinicio fue idéntica:
partida real REGISTERING, versión de estado 0. No se jugaron operaciones de
QA contra esa base. SQLite conserva sus cuatro migraciones e integridad `ok`.
La interfaz de `localhost:8080` también se abrió con Chromium en consulta:
mostró el registro de participantes y no alteró el estado guardado.

## Límites y decisiones de alcance

- El perfil sigue DRAFT DEMO; no se certifica ninguna caja física.
- Falta prueba de NFC con etiquetas y Chrome Android físicos, y ergonomía
  alrededor de una mesa real. Chromium no acredita esos hechos.
- No se implementa deshacer efectos económicos confirmados. La nueva
  corrección abarca únicamente tiradas normales aún sin movimiento confirmado;
  no inventa el contexto de vistas previas creadas por versiones antiguas.
- Los pendientes antiguos sin `resume_turn_state` conservan su compatibilidad
  histórica; no se reconstruye una fase perdida mediante conjeturas.
- Las deudas heredadas ante varios acreedores con activos siguen bloqueadas
  hasta definir una política verificada; este límite preexistente se mantiene.
- Instalación y arranque validados desde el checkout editable. La distribución
  wheel autónoma queda pendiente; no se cambia el empaquetado para ampliar
  el alcance ni se publica un artefacto incompleto.
- Se conserva `develop` conforme al procedimiento del repositorio. No hay
  remoto ni publicación externa. No se añade una rama ni un worktree
  innecesarios en este checkout inicialmente limpio.
