-- Primera migración: solo control de versiones de esquema.
-- Las tablas del juego se agregarán cuando sus invariantes estén implementadas.
CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY CHECK (version > 0),
    checksum TEXT NOT NULL CHECK (length(checksum) = 64),
    applied_at TEXT NOT NULL
);
