# MonopolyNFC

Asistente local para administrar la banca de un Monopoly **físico** mediante
tarjetas de jugador y etiquetas de propiedades NFC. Los datos monetarios
representarán únicamente unidades ficticias del juego.

## Estado: fases 0 y 1 — NFC y base Flask/SQLite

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

## Base de la aplicación (Fase 1)

La aplicación está separada del diagnóstico NFC. Usa **Flask 3.1.3** y SQLite
de Python, sin servicios externos, cuentas online ni root. Su API es por ahora
**solo lectura**: aún no crea partidas, altera propiedades ni mueve dinero.

Para instalar en un nuevo entorno, usa un entorno virtual e instala el paquete
del `pyproject.toml` (no hace falta reinstalar Flask cuando ya está disponible
en el Termux autorizado). No ejecutes instalaciones globales automáticamente.


~~~bash
# Inicialización controlada: solo crea instance/monopoly.sqlite3 si no existe.
python scripts/manage.py init-db
# Comprueba integridad, migraciones y checksums; no repara datos automáticamente.
python scripts/manage.py check
# Servidor de desarrollo únicamente para diagnosticar la base, sin operaciones de banca.
bash scripts/start_app.sh
~~~

Abrir en el **mismo dispositivo** <http://localhost:8081/api/v1/health>.
Se usa el puerto 8081 para no interrumpir la prueba NFC existente en 8080.
El servidor se vincula solo a `127.0.0.1` y nunca activa depuración.
No es todavía un despliegue de producción: antes de permitir operaciones
económicas se utilizará un servidor WSGI apropiado y se integrará el control
transaccional completo.

La base de datos vive en `instance/monopoly.sqlite3`, privada (modo
0600) y excluida de Git, con un directorio 0700. El esquema inicial conserva
solamente el historial de migraciones y su SHA-256; las tablas financieras
**todavía no existen**. Una base incompatible no se sobrescribe.

### Pruebas de ambas fases


~~~bash
python -m unittest discover -s tests -p "test_*.py" -v
node --test tests/*.test.mjs
python -m compileall -q src scripts tests
~~~

Las pruebas automatizadas validan reglas de arranque y contratos HTTP/NFC
simulados, no certifican el lector físico ni la funcionalidad del juego.

## Desarrollo y Git

- `main`: base estable; no trabajar directamente.
- `develop`: integración de ingeniería.
- Repositorio **solo local**: no existe `origin` por diseño.
- Los datos privados, futuros respaldos y SQLite deben permanecer fuera de Git.

Siguiente paso: validar el diagnóstico NFC físico exportado y desarrollar
perfiles de edición verificables. Después se integrarán operaciones idempotentes,
libro mayor y reglas reglamentarias, siempre con pruebas.
