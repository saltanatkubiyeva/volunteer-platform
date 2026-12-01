-- Interface theme chosen by the user: light, dark or system.

-- up
ALTER TABLE users ADD COLUMN theme TEXT;

-- down
ALTER TABLE users DROP COLUMN theme;
