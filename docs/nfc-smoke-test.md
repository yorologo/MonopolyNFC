# Prueba física NFC — Fase 0

Esta prueba **no** emite tokens de jugador, modifica saldos ni cambia títulos.
Los registros `MNPTEST:1:…` se usan exclusivamente para verificar NFC y se almacenan
en el propio navegador para repetir la comparación después de abrir Chrome
de nuevo. No se envían al servidor.

## Procedimiento

1. En el POCO con Termux, inicia la aplicación principal y ejecuta
   `bash scripts/start_app.sh --port 8080` desde la raíz del repositorio.
2. En Chrome del **mismo Android**, abre <http://localhost:8080/diagnostics/nfc>.
   Comprueba «Origen seguro: Sí» y «API Web NFC: Disponible». NFC debe estar
   encendido. Si la API no aparece, no se puede certificar compatibilidad.
3. Con una etiqueta **vacía, NDEF regrabable y exclusiva para esta prueba**,
   marca la autorización y pulsa «Escribir token». Acerca la etiqueta y espera
   el mensaje de escritura confirmada. No uses una etiqueta con datos previos:
   se aplica `overwrite:false`.
4. Retira la etiqueta y pulsa «Leer y comparar». Acércala de nuevo, obteniendo
   una lectura coincidente independiente. `scan()` solo indica que se
   programó la escucha; se requiere un evento `reading` auténtico.
5. **Cierra Chrome y vuelve a abrirlo** en la misma URL. Marca la casilla de
   reinicio (declaración manual), pulsa «Leer y comparar» y acerca la etiqueta
   para una segunda lectura coincidente.
6. Exporta el diagnóstico JSON. Confirma que existen marcas para escritura,
   primera relectura y segunda relectura, y revisa errores registrados. El JSON
   no contiene el token NFC.

Si interrumpiste la escritura y no sabes si terminó, **primero intenta leer
y verificar el token guardado**. No escribas de nuevo sobre una etiqueta con
información. Si deseas iniciar otro token, usa una **nueva etiqueta vacía**.

## Interpretación

- **PASS de software:** tests Python/Node, servidor HTTP y políticas de
  seguridad verificadas.
- **PASS de hardware:** escritura confirmada por Chrome, lectura posterior
  coincidente y relectura tras cierre/reapertura declarado, con evidencia del
  dispositivo real. La confirmación del reinicio es humana, no prueba automática
  de que el proceso de Chrome haya terminado.
- **Pendiente:** sin etiqueta, NFC apagado, navegador incompatible, permiso
  denegado, lectura no coincidente, escritura inconclusa u otra evidencia faltante.
- El diagnóstico exportado es evidencia operativa; las tarjetas NDEF económicas
  **no** proveen autenticidad criptográfica.

## Seguridad y mantenimiento

- Servidor limitado a `127.0.0.1` (no expone LAN), únicamente rutas GET/HEAD
  permitidas y sin endpoints mutables.
- La app funciona sin CDNs, cookies, dependencias JS ni conectividad externa.
- No se deben usar tarjetas EMV/bancarias, ni etiquetas que contengan datos
  personales o de otra aplicación.
- Para detener: `Ctrl+C` en el terminal, o cerrar la sesión controlada.
- Si aparece «NFC no compatible», revisa Chrome, NFC y permisos del SO;
  no lo sustituyas por simulación como prueba de hardware.

El resto del sistema (Flask, SQLite y reglamento oficial) está **fuera del alcance
de esta fase**. La guía de implementación continúa en la
[especificación v2.0](especificacion_v2.md).
