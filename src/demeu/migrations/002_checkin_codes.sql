-- QR check-in: a ticket code for every approved registration and who checked the volunteer in.

-- up
ALTER TABLE registrations ADD COLUMN checkin_code TEXT;
ALTER TABLE registrations ADD COLUMN checked_in_at TEXT;
ALTER TABLE registrations ADD COLUMN checked_in_by INTEGER REFERENCES coordinators(coordinator_id) ON DELETE SET NULL;
CREATE UNIQUE INDEX ux_registrations_checkin ON registrations(checkin_code);

-- down
DROP INDEX ux_registrations_checkin;
ALTER TABLE registrations DROP COLUMN checked_in_by;
ALTER TABLE registrations DROP COLUMN checked_in_at;
ALTER TABLE registrations DROP COLUMN checkin_code;
