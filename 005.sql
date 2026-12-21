-- A durable, coalesced hint. Dispatch still owns all searching and reservations.
ALTER TABLE jobs ADD COLUMN sleeping boolean NOT NULL DEFAULT false;
CREATE INDEX sleeping_dispatch ON jobs(o) WHERE sleeping;
CREATE TABLE supply_changes(r text PRIMARY KEY REFERENCES actors);

CREATE FUNCTION signal_supply() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS (SELECT FROM jobs WHERE sleeping) THEN
   INSERT INTO supply_changes(r) VALUES(NEW.r) ON CONFLICT DO NOTHING;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER position_supply AFTER INSERT OR UPDATE ON positions
 FOR EACH ROW EXECUTE FUNCTION signal_supply();
CREATE TRIGGER release_supply AFTER UPDATE OF state ON offers
 FOR EACH ROW WHEN (OLD.state IN ('active','pending') AND NEW.state IN ('done','cancelled','expired'))
 EXECUTE FUNCTION signal_supply();
