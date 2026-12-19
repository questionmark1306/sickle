CREATE TABLE auth_owner (
    id smallint PRIMARY KEY CHECK (id = 1),
    username text NOT NULL CHECK (username ~ '^[A-Za-z0-9_.-]{1,64}$'),
    salt bytea NOT NULL CHECK (octet_length(salt) = 16),
    password_hash bytea NOT NULL CHECK (octet_length(password_hash) = 32)
);
