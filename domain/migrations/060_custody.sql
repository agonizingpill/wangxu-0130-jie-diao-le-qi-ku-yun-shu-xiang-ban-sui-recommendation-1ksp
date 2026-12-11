CREATE TABLE custody_handoffs (
    receipt TEXT PRIMARY KEY CHECK(length(receipt) BETWEEN 1 AND 80),
    tour_key TEXT NOT NULL CHECK(length(tour_key) BETWEEN 1 AND 80),
    tour_revision INTEGER NOT NULL,
    custodian TEXT NOT NULL CHECK(length(custodian) BETWEEN 1 AND 80),
    custodian_label TEXT NOT NULL CHECK(length(custodian_label) BETWEEN 1 AND 80),
    rain INTEGER NOT NULL DEFAULT 0 CHECK(rain IN (0,1)),
    opened_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX custody_handoff_by_tour ON custody_handoffs(tour_key);

CREATE TABLE custody_items (
    receipt TEXT NOT NULL REFERENCES custody_handoffs(receipt),
    instrument_ref TEXT NOT NULL CHECK(length(instrument_ref) BETWEEN 1 AND 80),
    position INTEGER NOT NULL CHECK(position >= 0),
    needs_stable_humidity INTEGER NOT NULL CHECK(needs_stable_humidity IN (0,1)),
    needs_night_attendant INTEGER NOT NULL CHECK(needs_night_attendant IN (0,1)),
    released INTEGER NOT NULL DEFAULT 0 CHECK(released IN (0,1)),
    PRIMARY KEY (receipt, instrument_ref)
);
CREATE INDEX custody_item_point ON custody_items(receipt, instrument_ref);
CREATE INDEX custody_pending_point ON custody_items(receipt) WHERE released=0;

CREATE TABLE custody_pickups (
    receipt TEXT NOT NULL,
    instrument_ref TEXT NOT NULL,
    transport TEXT NOT NULL CHECK(length(transport) BETWEEN 1 AND 80),
    picked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (receipt, instrument_ref),
    FOREIGN KEY (receipt, instrument_ref) REFERENCES custody_items(receipt, instrument_ref)
);
