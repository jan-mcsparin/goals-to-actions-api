-- migrate:up

-- How a session was started, which sets how long it lasts and which cookie holds it: a
-- passkey (90 days), or a code alone on a local network (14 days, ADR-014).
alter table sessions
    add column signed_in_with text not null default 'passkey'
        check (signed_in_with in ('passkey', 'code'));

-- migrate:down

alter table sessions drop column signed_in_with;
