-- NFC es material permanente; cada tarjeta de jugador se asigna SOLO durante
-- una partida. El modo NFC exige que todos los participantes elijan tarjeta
-- y ficha distintas. El valor por defecto preserva las partidas DEMO previas.
ALTER TABLE games ADD COLUMN require_player_cards INTEGER NOT NULL DEFAULT 0
  CHECK(require_player_cards IN (0,1));
CREATE INDEX game_players_card_lookup ON game_players(game_id,nfc_tag_id)
  WHERE nfc_tag_id IS NOT NULL;

-- Rechazar también escrituras directas incorrectas a SQLite, no solamente
-- solicitudes API. La misma tarjeta puede reutilizarse en otra partida.
CREATE TRIGGER validate_player_card_insert BEFORE INSERT ON game_players
WHEN NEW.nfc_tag_id IS NOT NULL
BEGIN
  SELECT RAISE(ABORT,'invalid player card')
  WHERE NOT EXISTS (
    SELECT 1 FROM nfc_tags WHERE id=NEW.nfc_tag_id
    AND kind='PLAYER' AND status='ACTIVE'
  );
END;
CREATE TRIGGER validate_player_card_update BEFORE UPDATE OF nfc_tag_id ON game_players
WHEN NEW.nfc_tag_id IS NOT NULL
BEGIN
  SELECT RAISE(ABORT,'invalid player card')
  WHERE NOT EXISTS (
    SELECT 1 FROM nfc_tags WHERE id=NEW.nfc_tag_id
    AND kind='PLAYER' AND status='ACTIVE'
  );
END;
