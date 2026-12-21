-- Events are durable. Notifications only shorten the time to a fresh snapshot.
CREATE FUNCTION wake_tracking() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 PERFORM pg_notify('tomato_tracking', NEW.o);
 RETURN NEW;
END $$;
CREATE TRIGGER tracking_event AFTER INSERT ON events
 FOR EACH ROW EXECUTE FUNCTION wake_tracking();

-- Capacity is fixed when the evaluation actor is provisioned.
CREATE FUNCTION fixed_capacity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.capacity <> OLD.capacity OR NEW.role <> OLD.role THEN
   RAISE EXCEPTION 'immutable capacity and role';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER actor_capacity BEFORE UPDATE OF capacity,role ON actors
 FOR EACH ROW EXECUTE FUNCTION fixed_capacity();
ALTER TABLE actors ADD CONSTRAINT capacity_range CHECK(capacity BETWEEN 1 AND 20);
ALTER TABLE offers ALTER COLUMN o SET NOT NULL, ALTER COLUMN r SET NOT NULL,
 ALTER COLUMN n SET NOT NULL, ALTER COLUMN deadline SET NOT NULL;
