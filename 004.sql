-- The empty group is the shared evaluator city. Each browser demo gets a private group.
ALTER TABLE actors ADD COLUMN dispatch_group text NOT NULL DEFAULT '';
CREATE INDEX actor_group ON actors(dispatch_group, id);
CREATE INDEX live_dispatch_orders ON orders(id) WHERE status='READY' AND rider IS NULL;
CREATE INDEX failed_dispatch_jobs ON jobs(o) WHERE failures>=5;
