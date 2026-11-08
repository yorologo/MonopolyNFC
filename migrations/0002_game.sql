-- Estado de las partidas DEMO. Las ediciones físicas permanecen no verificadas
-- hasta revisión del tablero, manual y 32 cartas.
CREATE TABLE games (
  id TEXT PRIMARY KEY,
  status TEXT NOT NULL CHECK(status IN ('REGISTERING','READY','ACTIVE','PAUSED','FINISHED','ABANDONED')),
  mode TEXT NOT NULL CHECK(mode IN ('DEMO','OFFICIAL_STRICT')),
  edition_id TEXT NOT NULL,
  profile_json TEXT NOT NULL CHECK(json_valid(profile_json)),
  profile_sha256 TEXT NOT NULL CHECK(length(profile_sha256)=64),
  state_version INTEGER NOT NULL DEFAULT 0 CHECK(state_version>=0),
  turn_order INTEGER NOT NULL DEFAULT 0 CHECK(turn_order BETWEEN 0 AND 5),
  turn_number INTEGER NOT NULL DEFAULT 0 CHECK(turn_number>=0),
  turn_state TEXT NOT NULL DEFAULT 'AWAITING_ROLL',
  consecutive_doubles INTEGER NOT NULL DEFAULT 0 CHECK(consecutive_doubles BETWEEN 0 AND 2),
  extra_roll INTEGER NOT NULL DEFAULT 0 CHECK(extra_roll IN (0,1)),
  pending_json TEXT CHECK(pending_json IS NULL OR json_valid(pending_json)),
  houses_bank INTEGER NOT NULL DEFAULT 32 CHECK(houses_bank BETWEEN 0 AND 32),
  hotels_bank INTEGER NOT NULL DEFAULT 12 CHECK(hotels_bank BETWEEN 0 AND 12),
  created_at TEXT NOT NULL,
  closed_at TEXT
);
CREATE UNIQUE INDEX one_unfinished_game ON games ((1))
 WHERE status IN ('REGISTERING','READY','ACTIVE','PAUSED');
CREATE TABLE game_players (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 40),
  icon TEXT NOT NULL CHECK(length(icon) BETWEEN 1 AND 40),
  turn_order INTEGER NOT NULL CHECK(turn_order BETWEEN 0 AND 5),
  nfc_tag_id TEXT,
  position INTEGER NOT NULL DEFAULT 0 CHECK(position BETWEEN 0 AND 39),
  in_jail INTEGER NOT NULL DEFAULT 0 CHECK(in_jail IN (0,1)),
  jail_attempts INTEGER NOT NULL DEFAULT 0 CHECK(jail_attempts BETWEEN 0 AND 3),
  held_jail_cards INTEGER NOT NULL DEFAULT 0 CHECK(held_jail_cards>=0),
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','BANKRUPT')),
  UNIQUE(game_id,id),
  UNIQUE(game_id,turn_order),
  UNIQUE(game_id,icon),
  UNIQUE(game_id,nfc_tag_id)
);
CREATE TABLE game_properties (
  game_id TEXT NOT NULL REFERENCES games(id),
  position INTEGER NOT NULL CHECK(position BETWEEN 0 AND 39),
  owner_id TEXT,
  level INTEGER NOT NULL DEFAULT 0 CHECK(level BETWEEN 0 AND 5),
  mortgaged INTEGER NOT NULL DEFAULT 0 CHECK(mortgaged IN (0,1)),
  PRIMARY KEY(game_id,position),
  FOREIGN KEY(game_id,owner_id) REFERENCES game_players(game_id,id)
);
CREATE TABLE accounts (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  player_id TEXT,
  kind TEXT NOT NULL CHECK(kind IN ('BANK','PLAYER')),
  balance INTEGER NOT NULL DEFAULT 0,
  UNIQUE(game_id,id),
  FOREIGN KEY(game_id,player_id) REFERENCES game_players(game_id,id),
  CHECK((kind='BANK' AND player_id IS NULL) OR
        (kind='PLAYER' AND player_id IS NOT NULL AND balance>=0))
);
CREATE UNIQUE INDEX one_game_bank ON accounts(game_id) WHERE kind='BANK';
CREATE UNIQUE INDEX one_player_account ON accounts(game_id,player_id) WHERE kind='PLAYER';
CREATE TABLE game_events (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  ordinal INTEGER NOT NULL,
  kind TEXT NOT NULL,
  actor_id TEXT,
  payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
  created_at TEXT NOT NULL,
  UNIQUE(game_id,ordinal),
  UNIQUE(game_id,id),
  FOREIGN KEY(game_id,actor_id) REFERENCES game_players(game_id,id)
);
CREATE TABLE transactions (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  event_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  cause TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(game_id,id),
  UNIQUE(game_id,cause),
  UNIQUE(game_id,idempotency_key),
  FOREIGN KEY(game_id,event_id) REFERENCES game_events(game_id,id)
);
CREATE TABLE ledger_entries (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL,
  transaction_id TEXT NOT NULL,
  account_id TEXT NOT NULL,
  delta INTEGER NOT NULL CHECK(delta<>0),
  FOREIGN KEY(game_id,transaction_id) REFERENCES transactions(game_id,id),
  FOREIGN KEY(game_id,account_id) REFERENCES accounts(game_id,id)
);
CREATE TABLE request_receipts (
  game_id TEXT NOT NULL REFERENCES games(id),
  idempotency_key TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  response_json TEXT NOT NULL CHECK(json_valid(response_json)),
  created_at TEXT NOT NULL,
  PRIMARY KEY(game_id,idempotency_key)
);
CREATE TABLE rent_claims (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  event_id TEXT NOT NULL,
  property_position INTEGER NOT NULL,
  debtor_id TEXT NOT NULL,
  creditor_id TEXT NOT NULL,
  amount INTEGER NOT NULL CHECK(amount>=0),
  roll_number INTEGER NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('CLAIMABLE','CLAIMED','EXPIRED','PAID')),
  UNIQUE(game_id,event_id),
  FOREIGN KEY(game_id,event_id) REFERENCES game_events(game_id,id),
  FOREIGN KEY(game_id,debtor_id) REFERENCES game_players(game_id,id),
  FOREIGN KEY(game_id,creditor_id) REFERENCES game_players(game_id,id)
);
CREATE TABLE debts (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  debtor_id TEXT NOT NULL,
  creditor_id TEXT,
  amount INTEGER NOT NULL CHECK(amount>0),
  cause TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('OPEN','PAID','BANKRUPTCY_RESOLVED')),
  created_at TEXT NOT NULL,
  UNIQUE(game_id,cause),
  FOREIGN KEY(game_id,debtor_id) REFERENCES game_players(game_id,id),
  FOREIGN KEY(game_id,creditor_id) REFERENCES game_players(game_id,id)
);
CREATE TABLE auctions (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  property_position INTEGER NOT NULL CHECK(property_position BETWEEN 0 AND 39),
  status TEXT NOT NULL CHECK(status IN ('OPEN','SETTLED','NO_BIDS')),
  winning_player_id TEXT,
  winning_amount INTEGER NOT NULL DEFAULT 0 CHECK(winning_amount>=0),
  FOREIGN KEY(game_id,winning_player_id) REFERENCES game_players(game_id,id)
);
CREATE TABLE auction_bids (
  id TEXT PRIMARY KEY,
  auction_id TEXT NOT NULL REFERENCES auctions(id),
  player_id TEXT NOT NULL REFERENCES game_players(id),
  amount INTEGER NOT NULL CHECK(amount>0),
  created_at TEXT NOT NULL,
  UNIQUE(auction_id,id)
);
CREATE TABLE physical_actions (
  id TEXT PRIMARY KEY,
  game_id TEXT NOT NULL REFERENCES games(id),
  event_id TEXT NOT NULL,
  instruction TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','CONFIRMED','DISPUTED')),
  created_at TEXT NOT NULL,
  confirmed_at TEXT,
  FOREIGN KEY(game_id,event_id) REFERENCES game_events(game_id,id)
);
CREATE TABLE nfc_tags (
  id TEXT PRIMARY KEY,
  token TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL CHECK(kind IN ('PLAYER','PROPERTY')),
  status TEXT NOT NULL CHECK(status IN ('RESERVED','ACTIVE','REVOKED')),
  created_at TEXT NOT NULL,
  verified_at TEXT
);
CREATE TABLE property_tag_links (
  id TEXT PRIMARY KEY,
  edition_id TEXT NOT NULL,
  position INTEGER NOT NULL CHECK(position BETWEEN 0 AND 39),
  nfc_tag_id TEXT NOT NULL REFERENCES nfc_tags(id),
  active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
);
CREATE UNIQUE INDEX unique_active_title_tag ON property_tag_links(edition_id,position) WHERE active=1;
CREATE UNIQUE INDEX unique_active_tag_title ON property_tag_links(nfc_tag_id) WHERE active=1;
CREATE TABLE audit_log (
  id TEXT PRIMARY KEY,
  game_id TEXT,
  kind TEXT NOT NULL,
  detail_json TEXT NOT NULL CHECK(json_valid(detail_json)),
  created_at TEXT NOT NULL,
  FOREIGN KEY(game_id) REFERENCES games(id)
);
