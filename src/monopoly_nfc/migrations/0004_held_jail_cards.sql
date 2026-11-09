-- Si una partida anterior mantiene cartas retenidas sin identidad de mazo,
-- no inventar cuál de los dos ejemplares posee. Exigir recuperación manual.
CREATE TABLE _legacy_card_inventory_guard(n INTEGER NOT NULL CHECK(n=0));
INSERT INTO _legacy_card_inventory_guard(n)
  SELECT 1 FROM game_players WHERE held_jail_cards>0 LIMIT 1;
DROP TABLE _legacy_card_inventory_guard;

-- Carta física de salir de cárcel: un ejemplar por mazo y partida.
-- No se inventa titularidad a partir de contadores heredados no verificables.
CREATE TABLE game_held_jail_cards (
  game_id TEXT NOT NULL REFERENCES games(id),
  deck TEXT NOT NULL CHECK(deck IN ('CHANCE','CHEST')),
  card_id TEXT NOT NULL,
  player_id TEXT NOT NULL,
  PRIMARY KEY(game_id,deck),
  UNIQUE(game_id,card_id),
  FOREIGN KEY(game_id,player_id) REFERENCES game_players(game_id,id)
);
CREATE INDEX game_held_cards_owner ON game_held_jail_cards(game_id,player_id);
