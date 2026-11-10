# Prueba física NFC — diagnóstico independiente

Esta prueba **no** emite tokens de jugador, modifica saldos ni cambia títulos.
Los registros `MNPTEST:1:…` se usan exclusivamente para verificar NFC y se almacenan
en el propio navegador para repetir la comparación después de abrir Chrome
de nuevo. No se envían al servidor.

## Procedimiento

1. En el teléfono con Termux, inicia la aplicación principal desde el
   checkout con `.venv/bin/monopoly-nfc serve --port 8080`, una vez instalada.
   Si ya está activa, **no inicies un segundo servidor**.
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

### Ensayo aislado sin banca (opcional)

Si todavía no está instalada o inicializada la aplicación principal, la
misma página NFC puede servirse únicamente en loopback con
`python scripts/nfc_smoke_server.py --port 8081` desde el checkout.
Abre `http://localhost:8081` en Chrome del mismo teléfono. Este servidor
independiente es **solo de lectura HTTP**: no crea SQLite ni administra
dinero, y la ruta de salud `/api/v1/health` pertenece exclusivamente al
servidor principal. Los datos de prueba del navegador son distintos para
cada origen/puerto.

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

Este diagnóstico también está integrado en la aplicación principal, pero
**solo prueba eventos NFC de diagnóstico**. La salud de Flask/SQLite se verifica
por separado en `/api/v1/health` y con `monopoly-nfc check`. Ninguna de
estas comprobaciones certifica que la edición física del juego sea oficial.
Consulta el [README](../README.md) para instalación y recuperación.
