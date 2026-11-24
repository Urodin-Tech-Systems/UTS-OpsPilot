\getenv app_db_password APP_DB_PASSWORD
\getenv postgres_db POSTGRES_DB

CREATE ROLE opspilot_app
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOINHERIT
    NOREPLICATION
    NOBYPASSRLS
    PASSWORD :'app_db_password';

GRANT CONNECT ON DATABASE :"postgres_db" TO opspilot_app;
