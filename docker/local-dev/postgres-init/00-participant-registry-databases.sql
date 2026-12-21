-- Databases needed to run the DA Registry locally. Runs once on first
-- Postgres container start (docker-entrypoint-initdb.d).

SELECT 'CREATE DATABASE participant_registry_db OWNER postgres'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'participant_registry_db')\gexec

SELECT 'CREATE DATABASE master_data_db OWNER postgres'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'master_data_db')\gexec

-- IAM Staff Portal API
SELECT 'CREATE DATABASE iam_staff OWNER postgres'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'iam_staff')\gexec

-- Approval Workflow Engine (AWE)
SELECT 'CREATE DATABASE awe OWNER postgres'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'awe')\gexec

-- OpenG2P ID Generator (functional / registry IDs)
SELECT 'CREATE DATABASE idgenerator OWNER postgres'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'idgenerator')\gexec

-- Required for registry search indexes (search_text trigram index)
\c participant_registry_db
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- AWE builds a trigram index on approval_task.search_text at startup.
\c awe
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Partner Management and the Consent Manager, where an approved organisation is
-- set up as a partner (participant-extension partner_setup.py). Also run on an
-- existing volume by the partner-db-init service of docker-compose.yml.
SELECT 'CREATE DATABASE partner_management_db OWNER postgres'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'partner_management_db')\gexec

SELECT 'CREATE DATABASE consent_manager_db OWNER postgres'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'consent_manager_db')\gexec
