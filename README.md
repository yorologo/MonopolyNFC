# MonopolyNFC

Asistente local para administrar la banca de un Monopoly **físico** mediante
tarjetas de jugador y etiquetas de propiedades NFC. Los datos monetarios
representarán únicamente unidades ficticias del juego.

## Estado: Fase 0 — viabilidad Web NFC

Se implementó una **prueba de diagnóstico**, no la banca, el motor de reglas
ni una aplicación lista para jugar. No se afirma que la lectura/escritura física
esté validada hasta ejecutar las pruebas con una etiqueta NDEF real.

La fuente de requisitos es [especificacion_v2.md](docs/especificacion_v2.md).

### Iniciar la prueba en el teléfono Termux

Requisitos: Python 3, Chrome Android, hardware NFC habilitado y una etiqueta
NDEF **vacía, regrabable y dedicada a pruebas**. No se requiere root, red
externa, pip, npm ni una cuenta de usuario.

Desde la raíz del repositorio:


~~~bash
bash scripts/start_nfc_smoke.sh
~~~

Abrir **en el mismo teléfono** con Chrome: <http://localhost:8080>.

La herramienta sirve únicamente recursos locales y vincula su puerto a
`127.0.0.1`. No contiene endpoints de banca ni pagos.

### Validaciones automáticas


~~~bash
python -m unittest discover -s tests -p "test_*.py" -v
node --test tests/*.test.mjs
python -m compileall -q scripts
node --check scripts/nfc-smoke/app.mjs
~~~

Las pruebas automatizadas comprueban contratos de software y HTTP,
no sustituyen el escaneo físico.

Consultar [guía de prueba y recuperación](docs/nfc-smoke-test.md).

## Desarrollo y Git

- `main`: base estable; no trabajar directamente.
- `develop`: integración de ingeniería.
- Repositorio **solo local**: no existe `origin` por diseño.
- Los datos privados, futuros respaldos y SQLite deben permanecer fuera de Git.

Siguiente paso después de la prueba NFC real: implementar la base Flask/SQLite,
validación de perfiles de edición y motor de operaciones idempotentes de forma
incremental, manteniendo pruebas que justifiquen cada avance.
