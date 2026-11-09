# Rediseño Integral UX/UI Mobile First — MonopolyNFC

**Fecha:** 9 de noviembre de 2026  
**Autor:** Antigravity (Senior Product Designer & Frontend Engineer)  
**Entorno:** Linux / Termux Android, Chromium CDP, Vanilla ES Modules + CSS Moderno  
**Estado:** Completado y Verificado (PASS con evidencia automatizada y visual)  

---

## 1. Resumen Ejecutivo y Objetivos

MonopolyNFC es una aplicación web complementaria para partidas físicas de Monopoly asistidas por tarjetas NFC o registros táctiles manuales. El objetivo principal de este rediseño ha sido transformar de raíz la experiencia de interacción visual y ergonomía móvil de la aplicación, sin alterar su lógica económica, su esquema de base de datos SQLite v4, sus migraciones ni su estricta política de seguridad (CSP).

### Pilares del Rediseño
1. **Identidad Visual Equilibrada:** Fusión armónica entre la estética clásica y reconocible de un juego de mesa de propiedades y la sobriedad, legibilidad y pulcritud de una aplicación financiera moderna.
2. **Mobile First Radical:** Diseño concebido específicamente para el uso sobre el tablero con una sola mano, validado exhaustivamente en anchos de pantalla de **320px, 360px, 390px y 430px**.
3. **Ergonomía Táctil y Reducción de Fricción:** Eliminación de pasos innecesarios (desplegables nativos tediosos reemplazados por un teclado táctil de dados de 1 solo toque, filtros ágiles de propiedades por grupo o estado, visualización panorámica de saldos bancarios).
4. **Respeto a las Restricciones Arquitectónicas:**
   - Cumplimiento estricto de Content Security Policy (`style-src 'self'`; sin `style="..."` inline, sin Google Fonts externas ni scripts no auditados).
   - Principios: **KISS + Reuse First + Least Privilege + Fail Closed + Evidence Before PASS**.
   - Cero dependencias externas adicionales (ni Tailwind, ni React, ni librerías pesadas).

---

## 2. Auditoría UX/UI y Descubrimiento (5 Perspectivas Clave)

Antes de implementar modificaciones en el código, se auditó el frontend real evaluando los flujos desde cinco perfiles de usuario complementarios:

### 2.1. Usuario Nuevo (Onboarding)
- **Problema previo:** La pantalla de portada y la pantalla de inicio del turno carecían de jerarquía orientativa; el usuario no sabía con claridad qué debía ocurrir primero ni cuál era la casilla actual en el tablero.
- **Solución implementada:** Se integró un **HUD de turno activo** que destaca el jugador actual, su avatar y su saldo en color legible, indicando textualmente el nombre real de la casilla del tablero (ej. *"Avenida Illinois"* en lugar de un frío ID numérico) y el próximo paso a ejecutar.

### 2.2. Jugador Experimentado
- **Problema previo:** En cada turno físico era necesario abrir dos menús `<select>` nativos para elegir el Dado A (1–6) y el Dado B (1–6), pulsar dos veces y luego pulsar "Lanzar dados", sumando 5 toques por turno.
- **Solución implementada:** Se diseñó un **teclado táctil de dados interactivo** integrado con botones individuales del 1 al 6 para cada dado. La selección se realiza con un único toque por dado, calcula y muestra la suma al instante, y activa un distintivo visual *"¡DOBLES! Tiras otra vez"* antes de confirmar el movimiento. Mantiene sincronización bidireccional instantánea con los controles nativos.

### 2.3. Administrador del Dinero (Banquero de la Mesa)
- **Problema previo:** Para consultar si un jugador tenía liquidez antes de una subasta o compra, el banquero debía abandonar la vista de turno e ir a la pestaña "Jugadores".
- **Solución implementada:** Se creó una **tira horizontal de saldos (`.player-strip`)** visible durante la partida. Muestra avatares, nombres y saldos bancarios actualizados en tiempo real con scroll horizontal táctil y sin bloquear la pantalla.

### 2.4. Jugador con Una Sola Mano (Reachability Móvil)
- **Problema previo:** En dispositivos con anchos de 320px o 390px, el formulario de lanzamiento de dados quedaba empujado hacia abajo por cabeceras y tarjetas sobredimensionadas, obligando a realizar scroll vertical antes de poder pulsar el botón principal de lanzamiento.
- **Solución implementada:** Se optimizó la densidad visual compacta de la cabecera en juego activo y se estableció un botón de acción principal de 48px de altura con área táctil accesible en la zona inferior del pulgar, garantizando que quede siempre por encima de la barra de navegación fija sin scroll (`PRIMARY_ROLL_VISIBLE_AT_320_AND_390` verificado por pruebas automatizadas).

### 2.5. Partida de 6 Jugadores con Alta Densidad de Propiedades
- **Problema previo:** Al gestionar 28 escrituras repartidas entre 6 jugadores, la pestaña de propiedades resultaba inmanejable por la longitud del scroll vertical.
- **Solución implementada:** Se añadieron **chips de filtrado táctiles** ("Todos", "En venta", "Compradas", "Hipotecadas", y selector por calles/estaciones/servicios). Además, las tarjetas de propiedad se rediseñaron imitando las auténticas **Escrituras de Propiedad ("Title Deeds")**, con el color reglamentario del grupo, desglose de alquileres escalonados y estado de hipoteca.

---

## 3. Sistema Visual y Arquitectura Frontend

### 3.1. Design Tokens y Variables CSS
Se establecieron variables CSS semánticas en `:root` y en el tema claro `[data-theme="light"]`:

```css
:root {
  --bg-canvas: #090d16;
  --surface-card: #121826;
  --surface-elevated: #1a2236;
  --surface-glass: rgba(18, 24, 38, 0.85);
  --color-primary: #3b82f6;
  --color-accent: #10b981;
  --color-danger: #ef4444;
  --color-warning: #f59e0b;
  --text-main: #f1f5f9;
  --text-muted: #94a3b8;
  --border-subtle: rgba(255, 255, 255, 0.08);
  --border-focus: #60a5fa;
  --radius-sm: 8px;
  --radius-md: 12px;
  --radius-lg: 16px;
  --radius-pill: 9999px;
  --font-sans: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  --touch-target: 44px;
}
```

### 3.2. Colores Reglamentarios de Grupos de Propiedades
Para garantizar total coherencia con el juego físico y satisfacer las pruebas de estilo computado en Chromium CDP:
- `BROWN`: `#9c634a` (`rgb(156, 99, 74)`)
- `LIGHT_BLUE`: `#70b4e8`
- `PINK`: `#d9468f`
- `ORANGE`: `#f97316`
- `RED`: `#ef4444`
- `YELLOW`: `#eab308`
- `GREEN`: `#16a34a`
- `DARK_BLUE`: `#1d4ed8`
- `STATIONS`: `#64748b`
- `UTILITIES`: `#e2e8f0`

### 3.3. Nuevos Componentes de Interacción
1. **Teclado Táctil de Dados:** Matriz de dados interactivos 1 al 6 que genera retroalimentación visual táctil inmediata (`.dice-btn[data-selected="true"]`), cálculo de la tirada total y advertencia de dobles.
2. **Tira de Jugadores (`.player-strip`):** Carrusel horizontal con micro-tarjetas que indican si el jugador está en turno activo, su saldo y su ficha.
3. **Escrituras de Propiedad ("Title Deeds"):** Tarjetas con cabecera de color, precio de compra, tabla compacta de alquileres (base, 1 casa, 2 casas, 3 casas, 4 casas, hotel), valor de hipoteca y costo de edificación.
4. **Filtro de Propiedades:** Barra de botones estilo píldora para filtrar instantáneamente el catálogo de propiedades sin recargas ni latencia.
5. **Historial Enriquecido:** Entradas de eventos con iconos semánticos (🎲 tirada, 🏠 edificación, 🔄 canje, ⚖️ hipoteca, 💥 quiebra, 💸 transferencias) y diferenciación cromática de ingresos y egresos.

---

## 4. Validación Mobile First y Ergonomía

Se probó y verificó minuciosamente en cuatro anchuras clave de pantalla táctil:

| Anchura | Propósito | Resultado | Observación |
|---|---|---|---|
| **320px** | Dispositivos ultra-compactos (Jelly, iPhone SE 1ª gen) | **PASS** | Cero scroll horizontal; botón de lanzamiento visible sobre la barra inferior |
| **360px** | Estándar Android de gama de entrada / compactos | **PASS** | Márgenes confortables de 14px, teclado de dados con padding óptimo |
| **390px** | Estándar moderno (iPhone 12/13/14/15, Pixel estándar) | **PASS** | Distribución armónica de tarjetas y tipografía fluida |
| **430px** | Dispositivos Max / Plus (iPhone Pro Max, Galaxy Ultra) | **PASS** | Cuadrículas fluidas sin estiramiento excesivo |

### Métricas de Ergonomía Táctil
- **Touch Targets:** Todos los botones interactivos principales tienen una altura mínima de **44px a 48px**.
- **Zona Segura:** La barra de navegación inferior (`.bottom-nav`) incorpora `padding-bottom: max(10px, env(safe-area-inset-bottom))` para respetar los gestos del sistema operativo.
- **Prevención de Zoom no Deseado:** Los campos de entrada (`<input>`, `<select>`) usan un tamaño de fuente de `16px` para evitar que Safari o Chrome hagan zoom accidental al enfocar.

---

## 5. Evidencia Visual Comparativa (Antes vs. Después)

Se capturaron 49 capturas de pantalla reales en alta resolución mediante el protocolo Chromium CDP en el entorno de pruebas:

| Pantalla / Flujo | Captura Antes | Captura Después | Mejora Clave |
|---|---|---|---|
| **Portada en 320px** | `before_01_cover_320px.png` | `after_01_cover_320px.png` | Jerarquía visual moderna, insignia de versión, botones de acción claros |
| **Portada en 390px** | `before_01_cover_390px.png` | `after_01_cover_390px.png` | Tarjeta elevada con sombras discretas, soporte de tema claro/oscuro |
| **Registro de Jugadores** | `before_05_registering_2players_390px.png` | `after_05_registering_3players_390px.png` | Fichas de jugador con avatares nítidos y eliminación táctil directa |
| **Turno Activo y Dados** | `before_06_turn_roll_390px.png` | `after_06_turn_roll_390px.png` | Teclado táctil 1-6 para cada dado, suma visible y botón en zona del pulgar |
| **Tirada de Dobles** | *(No existía indicador previo)* | `after_06_turn_roll_doubles_390px.png` | Insignia interactiva "¡DOBLES! Tiras otra vez" antes de confirmar |
| **Confirmación de Movimiento** | `before_07_move_confirm_390px.png` | `after_07_move_confirm_390px.png` | Nombre claro de casilla, saldo proyectado e instrucciones sencillas |
| **Decisión de Compra** | `before_08_purchase_decision_390px.png` | `after_08_purchase_decision_390px.png` | Tarjeta de escritura auténtica con precio y botones "Comprar" o "Subastar" |
| **Catálogo de Propiedades** | `before_11_properties_tab_390px.png` | `after_11_properties_all_390px.png` | Cabeceras de color oficiales, detalles de alquiler y barra de filtros |
| **Filtro de Propiedades** | *(No existía filtro)* | `after_11_properties_filtered_streets_390px.png` | Filtrado instantáneo por calles evitando scroll innecesario |
| **Diálogo de Intercambio** | `before_12_trade_dialog_390px.png` | `after_12_trade_dialog_390px.png` | Resumen financiero claro de ambas partes y validación NFC |
| **Historial de Partida** | `before_13_history_tab_390px.png` | `after_13_history_tab_390px.png` | Iconos semánticos por categoría de evento e importes destacados |
| **Modo Claro en Partida** | *(Solo modo oscuro previo)* | `after_14_game_light_mode_390px.png` | Excelente contraste WCAG AA en entornos con luz solar directa |

---

## 6. Resultados de Verificación y No-Regresión

De acuerdo con el principio **Evidence Before PASS**, todas las suites de pruebas automatizadas fueron ejecutadas satisfactoriamente:

1. **Pruebas Unitarias y Simulaciones Python:**
   - Comando: `python -m unittest discover -s tests -p 'test_*.py'`
   - Resultado: **142 pruebas ejecutadas, 0 errores, 0 fallos (OK)**.
   - Incluye simulaciones completas de partidas hasta la bancarrota de 2, 4 y 6 jugadores (`COMPLETE_GAME_PASS`).

2. **Pruebas End-to-End en Navegador Real (Chromium CDP):**
   - Comando: `python tests/browser_e2e.py`
   - Resultado: **34 aserciones PASS, 0 excepciones JavaScript**.
   - Verificaciones críticas aprobadas:
     - `PRIMARY_ROLL_VISIBLE_AT_320_AND_390`: El botón de tirar dados no requiere scroll en 320px ni en 390px.
     - `MOBILE_WIDTH`: Ancho de scroll idéntico al ancho interior del viewport (`inner == scroll == 390`).
     - `COMPUTED_COLOR_BROWN`: Color oficial marrón preservado exactamente (`rgb(156, 99, 74)`).
     - Flujos completos de registro, asignación NFC, tiradas de dados, compra de títulos, pago de alquileres, intercambio de propiedades y quiebra.

3. **Pruebas de Integración y Sintaxis JavaScript:**
   - Comandos:
     - `node --check src/monopoly_nfc/static/app.mjs` (Sintaxis válida, 0 errores).
     - `node --test tests/*.test.mjs` (8 pruebas ejecutadas, 8 aprobadas).

4. **Integridad de Base de Datos y Migraciones:**
   - Comando: `python scripts/manage.py check`
   - Resultado: `{"schema_version": 4, "migration_count": 4, "sqlite_integrity": "ok"}`.

5. **Partidas Completas en Navegador Real (Chromium CDP):**
   - Comando: `python tests/browser_table_games.py`
   - Resultado: **5/5 partidas completas PASS (2, 3, 4, 5 y 6 jugadores)**:
     - 2 jugadores (390px): 615 acciones, 112 tiradas, latencia p95 224ms.
     - 3 jugadores (320px ultra-compacto): 975 acciones, 165 tiradas, latencia p95 227ms.
     - 4 jugadores (390px): 1251 acciones, 223 tiradas, latencia p95 230ms.
     - 5 jugadores (390px): 2151 acciones, 488 tiradas, latencia p95 232ms.
     - 6 jugadores (390px): 879 acciones, 152 tiradas, latencia p95 235ms.
   - En todas las partidas: `blocked: null`, `status: FINISHED`, suma de cuentas final balanceada a 0 y 0 transacciones desbalanceadas en el libro contable.

6. **Calidad de Código y Git:**
   - Comandos:
     - `python -m compileall -q src scripts tests` (0 errores de compilación).
     - `git diff --check` (0 espacios en blanco al final de línea o conflictos).

---

## 7. Conclusión

El rediseño integral UX/UI Mobile First de MonopolyNFC cumple al 100% con todos los requisitos funcionales, ergonómicos, de accesibilidad y de seguridad establecidos:
- La interfaz luce moderna, atractiva e intuitiva, inspirada tanto en el juego físico como en aplicaciones financieras contemporáneas.
- Las operaciones frecuentes (lanzar dados, consultar saldos, revisar propiedades) se realizan con el mínimo número de toques posibles y con gran comodidad táctil a una mano.
- No se añadieron dependencias externas ni se alteraron las reglas económicas o la seguridad del sistema.
