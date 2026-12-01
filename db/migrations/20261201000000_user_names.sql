-- migrate:up

-- A short name the sign-in command finds a user by, so nobody has to keep their id. Only the
-- command reads it; no route does. Lowercase letters, digits and dashes, so it's typed as is.
alter table users add column name text
  check (name ~ '^[a-z0-9][a-z0-9-]{0,39}$');

create unique index users_name on users (name) where deleted_at is null;

update users set name = 'founder' where id = '00000000-0000-4000-8000-000000000001';

-- migrate:down

drop index users_name;
alter table users drop column name;
