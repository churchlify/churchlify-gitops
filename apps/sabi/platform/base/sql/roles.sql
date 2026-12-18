\getenv app ALPHA_APP_PASSWORD
\getenv migrator ALPHA_MIGRATOR_PASSWORD
\getenv invitation ALPHA_INVITATION_PASSWORD
\getenv classroom ALPHA_CLASSROOM_PASSWORD
\getenv push ALPHA_PUSH_PASSWORD
BEGIN;
CREATE ROLE sabi_app LOGIN NOINHERIT PASSWORD :'app';
CREATE ROLE sabi_migrator LOGIN PASSWORD :'migrator';
CREATE ROLE sabi_company_bootstrap NOLOGIN NOINHERIT;
CREATE ROLE sabi_invitation_worker LOGIN NOINHERIT PASSWORD :'invitation';
CREATE ROLE sabi_classroom_worker LOGIN NOINHERIT PASSWORD :'classroom';
CREATE ROLE sabi_push_worker LOGIN NOINHERIT PASSWORD :'push';
GRANT sabi_company_bootstrap TO sabi_migrator;
REVOKE ALL ON DATABASE sabi_alpha FROM PUBLIC;
GRANT CONNECT ON DATABASE sabi_alpha TO sabi_app, sabi_migrator, sabi_invitation_worker, sabi_classroom_worker, sabi_push_worker;
ALTER SCHEMA public OWNER TO sabi_migrator;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO sabi_app, sabi_company_bootstrap, sabi_invitation_worker, sabi_classroom_worker, sabi_push_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE sabi_migrator IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sabi_app;
ALTER DEFAULT PRIVILEGES FOR ROLE sabi_migrator IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO sabi_app;
COMMIT;