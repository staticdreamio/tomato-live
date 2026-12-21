CREATE INDEX active_route ON orders(rider,s,status) WHERE status IN ('READY','PICKED_UP');
CREATE INDEX open_orders ON orders(changed) WHERE status NOT IN ('CANCELLED','DELIVERED');
CREATE INDEX pending_rider ON offers(r,created) WHERE state='pending';
CREATE FUNCTION validate_slot() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT FROM actors WHERE id=NEW.r AND role='rider' AND NEW.n BETWEEN 1 AND capacity)
 THEN RAISE EXCEPTION 'slot outside rider capacity'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER bounded_slots BEFORE INSERT OR UPDATE ON slots FOR EACH ROW EXECUTE FUNCTION validate_slot();
