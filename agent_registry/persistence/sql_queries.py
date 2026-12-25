# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0
#
#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

from enum import Enum


class PostgreSQLQueries(str, Enum):
    CREATE_TABLE = """
        CREATE TABLE IF NOT EXISTS agent_card (
            id              SERIAL PRIMARY KEY,
            name            VARCHAR(100) NOT NULL,
            organization    VARCHAR(100) NOT NULL,
            owner           VARCHAR(100) NULL,
            description     VARCHAR(1000),
            url             VARCHAR(1024),
            version         VARCHAR(50),
            status          VARCHAR(20) DEFAULT 'published',
            layer           VARCHAR(64) NOT NULL DEFAULT 'unknown',
            provider_json   JSONB        NOT NULL,
            capabilities_json JSONB,
            skills_json     JSONB,
            default_input_modes  JSONB,
            default_output_modes JSONB,
            agent_card_json JSONB        NOT NULL,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(name, organization, owner)
        )
    """

    CREATE_INDEX_ORG = "CREATE INDEX IF NOT EXISTS idx_agent_org ON agent_card(organization)"
    CREATE_INDEX_NAME = "CREATE INDEX IF NOT EXISTS idx_agent_name ON agent_card(name)"
    CREATE_INDEX_STATUS = "CREATE INDEX IF NOT EXISTS idx_agent_status ON agent_card(status)"
    CREATE_INDEX_LAYER = "CREATE INDEX IF NOT EXISTS idx_agent_layer ON agent_card(layer)"
    CREATE_INDEX_GIN = "CREATE INDEX IF NOT EXISTS idx_agent_card_json ON agent_card USING GIN(agent_card_json)"

    ADD_COLUMN_STATUS = """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                           WHERE table_name='agent_card' AND column_name='status') THEN
                ALTER TABLE agent_card ADD COLUMN status VARCHAR(20) DEFAULT 'published';
            END IF;
        END $$;
    """

    FIND_BY_KEY = """
        SELECT agent_card_json FROM agent_card
        WHERE name = %s AND organization = %s
    """

    FIND_BY_NAME = """
        SELECT agent_card_json FROM agent_card WHERE name ILIKE %s ESCAPE '!'
    """

    FIND_BY_ORG = """
        SELECT agent_card_json FROM agent_card WHERE organization = %s
    """

    FIND_BY_STATUS = """
        SELECT agent_card_json FROM agent_card WHERE COALESCE(status, 'published') = %s
    """

    FIND_ALL = "SELECT agent_card_json FROM agent_card"

    FIND_BY_TAG = """
        SELECT agent_card_json FROM agent_card
        WHERE tags @> %s::jsonb
    """

    UPDATE_AGENT = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    UPDATE_STATUS = """
        UPDATE agent_card SET status = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    DELETE_AGENT = """
        DELETE FROM agent_card WHERE name = %s AND organization = %s
    """

    COUNT = "SELECT COUNT(*) FROM agent_card"

    COUNT_BY_STATUS = "SELECT COUNT(*) FROM agent_card WHERE COALESCE(status, 'published') = %s"

    GET_CREATED_AT = """
        SELECT created_at FROM agent_card
        WHERE name = %s AND organization = %s
    """

    GET_UPDATED_AT = """
        SELECT updated_at FROM agent_card
        WHERE name = %s AND organization = %s
    """

    ADD_COLUMN_OWNER = """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                           WHERE table_name='agent_card' AND column_name='owner') THEN
                ALTER TABLE agent_card ADD COLUMN owner VARCHAR(100) NULL;
            END IF;
        END $$;
    """

    ADD_COLUMN_LAYER = """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                           WHERE table_name='agent_card' AND column_name='layer') THEN
                ALTER TABLE agent_card ADD COLUMN layer VARCHAR(64) NOT NULL DEFAULT 'unknown';
            END IF;
        END $$;
    """

    NORMALIZE_LAYER = """
        UPDATE agent_card SET layer = 'unknown'
        WHERE layer IS NULL OR TRIM(layer) = ''
    """

    CREATE_INDEX_OWNER = "CREATE INDEX IF NOT EXISTS idx_agent_owner ON agent_card(owner)"

    DROP_OLD_UNIQUE_INDEX = """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'agent_card_name_organization_key') THEN
                ALTER TABLE agent_card DROP CONSTRAINT agent_card_name_organization_key;
            END IF;
        END $$;
    """

    CREATE_OWNER_UNIQUE_INDEX = """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_owner_unique ON agent_card(name, organization, owner)
    """

    CREATE_AGENT_WITH_OWNER = """
        INSERT INTO agent_card (name, organization, owner, description, url, version, status, layer, provider_json,
                                capabilities_json, skills_json, default_input_modes, default_output_modes,
                                agent_card_json, created_at, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (name, organization, owner) DO NOTHING
    """

    FIND_BY_KEY_WITH_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card
        WHERE name = %s AND organization = %s AND owner = %s
    """

    FIND_BY_KEY_ANY_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card
        WHERE name = %s AND organization = %s
        ORDER BY owner NULLS LAST
        LIMIT 1
    """

    FIND_BY_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card WHERE owner = %s
    """

    UPDATE_AGENT_WITH_OWNER = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, updated_at = %s
        WHERE name = %s AND organization = %s AND (owner = %s OR owner IS NULL)
    """

    UPDATE_AGENT_LAYER = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, layer = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    UPDATE_AGENT_WITH_OWNER_LAYER = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, layer = %s, updated_at = %s
        WHERE name = %s AND organization = %s AND (owner = %s OR owner IS NULL)
    """

    DELETE_AGENT_WITH_OWNER = """
        DELETE FROM agent_card 
        WHERE name = %s AND organization = %s AND (owner = %s OR owner IS NULL)
    """

    # Agent card tags column
    ADD_COLUMN_TAGS = """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                           WHERE table_name='agent_card' AND column_name='tags') THEN
                ALTER TABLE agent_card ADD COLUMN tags JSONB DEFAULT '[]'::jsonb;
            END IF;
        END $$;
    """

    GET_AGENT_TAGS = """
        SELECT tags FROM agent_card WHERE name = %s AND organization = %s
    """

    UPDATE_AGENT_TAGS = """
        UPDATE agent_card SET tags = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    # Independent tag table (for tag entity management)
    CREATE_TAG_TABLE = """
        CREATE TABLE IF NOT EXISTS tag (
            tag_id VARCHAR(50) PRIMARY KEY,
            name VARCHAR(50) NOT NULL UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """

    CREATE_TAG_INDEX_NAME = "CREATE INDEX IF NOT EXISTS idx_tag_name ON tag(name)"

    CREATE_TAG = """
        INSERT INTO tag (tag_id, name, created_at, updated_at)
        VALUES (%s, %s, %s, %s)
    """

    GET_TAG_BY_ID = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        WHERE tag_id = %s
    """

    GET_TAG_BY_NAME = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        WHERE name = %s
    """

    UPDATE_TAG = """
        UPDATE tag SET name = %s, updated_at = %s
        WHERE tag_id = %s
    """

    DELETE_TAG = """
        DELETE FROM tag WHERE tag_id = %s
    """

    LIST_TAGS = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        ORDER BY created_at DESC
    """

    # Review state machine history (Requirement 30): one row per status
    # transition, kept for the publisher-facing "where is my registration"
    # query and for audit. Additive table — never ALTERs agent_card.
    CREATE_STATUS_HISTORY_TABLE = """
        CREATE TABLE IF NOT EXISTS agent_status_history (
            id            SERIAL PRIMARY KEY,
            name          VARCHAR(100) NOT NULL,
            organization  VARCHAR(100) NOT NULL,
            from_status   VARCHAR(20),
            to_status     VARCHAR(20) NOT NULL,
            reason        VARCHAR(1000) NOT NULL DEFAULT '',
            operator      VARCHAR(100) NOT NULL DEFAULT '',
            created_at    VARCHAR(64) NOT NULL DEFAULT ''
        )
    """

    CREATE_STATUS_HISTORY_INDEX = """
        CREATE INDEX IF NOT EXISTS idx_status_history_key
        ON agent_status_history(name, organization)
    """

    INSERT_STATUS_HISTORY = """
        INSERT INTO agent_status_history
            (name, organization, from_status, to_status, reason, operator, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """

    SELECT_STATUS_HISTORY = """
        SELECT from_status, to_status, reason, operator, created_at
        FROM agent_status_history
        WHERE name = %s AND organization = %s
        ORDER BY id DESC
        LIMIT %s
    """

    DELETE_STATUS_HISTORY_BY_AGENT = """
        DELETE FROM agent_status_history WHERE name = %s AND organization = %s
    """


class SQLiteQueries(str, Enum):
    """SQL queries for SQLite backend (placeholder: ?, JSON stored as TEXT)."""

    CREATE_TABLE = """
        CREATE TABLE IF NOT EXISTS agent_card (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            name                 TEXT NOT NULL,
            organization         TEXT NOT NULL,
            owner                TEXT,
            description          TEXT,
            url                  TEXT,
            version              TEXT,
            status               TEXT DEFAULT 'published',
            layer                TEXT NOT NULL DEFAULT 'unknown',
            provider_json        TEXT NOT NULL,
            capabilities_json    TEXT,
            skills_json          TEXT,
            default_input_modes  TEXT,
            default_output_modes TEXT,
            agent_card_json      TEXT NOT NULL,
            tags                 TEXT DEFAULT '[]',
            created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """

    CREATE_INDEX_ORG = "CREATE INDEX IF NOT EXISTS idx_agent_org ON agent_card(organization)"
    CREATE_INDEX_NAME = "CREATE INDEX IF NOT EXISTS idx_agent_name ON agent_card(name)"
    CREATE_INDEX_STATUS = "CREATE INDEX IF NOT EXISTS idx_agent_status ON agent_card(status)"
    CREATE_INDEX_LAYER = "CREATE INDEX IF NOT EXISTS idx_agent_layer ON agent_card(layer)"

    NORMALIZE_LAYER = """
        UPDATE agent_card SET layer = 'unknown'
        WHERE layer IS NULL OR TRIM(layer) = ''
    """
    CREATE_INDEX_OWNER = "CREATE INDEX IF NOT EXISTS idx_agent_owner ON agent_card(owner)"

    CREATE_AGENT_WITH_OWNER = """
        INSERT INTO agent_card (name, organization, owner, description, url, version, status, layer, provider_json,
                                capabilities_json, skills_json, default_input_modes, default_output_modes,
                                agent_card_json, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    FIND_BY_KEY_WITH_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card
        WHERE name = ? AND organization = ? AND owner = ?
    """

    FIND_BY_KEY_ANY_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card
        WHERE name = ? AND organization = ?
        ORDER BY owner IS NULL, owner
        LIMIT 1
    """

    FIND_BY_NAME = """
        SELECT agent_card_json FROM agent_card WHERE name LIKE ? ESCAPE '!'
    """

    FIND_BY_ORG = """
        SELECT agent_card_json FROM agent_card WHERE organization = ?
    """

    FIND_BY_STATUS = """
        SELECT agent_card_json FROM agent_card WHERE COALESCE(status, 'published') = ?
    """

    FIND_BY_TAG = """
        SELECT agent_card_json FROM agent_card
        WHERE EXISTS (SELECT 1 FROM json_each(tags) WHERE value = ?)
    """

    FIND_ALL = "SELECT agent_card_json FROM agent_card"

    FIND_BY_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card WHERE owner = ?
    """

    UPDATE_AGENT = """
        UPDATE agent_card SET description = ?, url = ?, version = ?, provider_json = ?, capabilities_json = ?,
            skills_json = ?, default_input_modes = ?, default_output_modes = ?, agent_card_json = ?, updated_at = ?
        WHERE name = ? AND organization = ?
    """

    UPDATE_AGENT_WITH_OWNER = """
        UPDATE agent_card SET description = ?, url = ?, version = ?, provider_json = ?, capabilities_json = ?,
            skills_json = ?, default_input_modes = ?, default_output_modes = ?, agent_card_json = ?, updated_at = ?
        WHERE name = ? AND organization = ? AND (owner = ? OR owner IS NULL)
    """

    UPDATE_AGENT_LAYER = """
        UPDATE agent_card SET description = ?, url = ?, version = ?, provider_json = ?, capabilities_json = ?,
            skills_json = ?, default_input_modes = ?, default_output_modes = ?, agent_card_json = ?, layer = ?, updated_at = ?
        WHERE name = ? AND organization = ?
    """

    UPDATE_AGENT_WITH_OWNER_LAYER = """
        UPDATE agent_card SET description = ?, url = ?, version = ?, provider_json = ?, capabilities_json = ?,
            skills_json = ?, default_input_modes = ?, default_output_modes = ?, agent_card_json = ?, layer = ?, updated_at = ?
        WHERE name = ? AND organization = ? AND (owner = ? OR owner IS NULL)
    """

    UPDATE_STATUS = """
        UPDATE agent_card SET status = ?, updated_at = ?
        WHERE name = ? AND organization = ?
    """

    DELETE_AGENT = """
        DELETE FROM agent_card WHERE name = ? AND organization = ?
    """

    DELETE_AGENT_WITH_OWNER = """
        DELETE FROM agent_card
        WHERE name = ? AND organization = ? AND (owner = ? OR owner IS NULL)
    """

    COUNT = "SELECT COUNT(*) FROM agent_card"

    COUNT_BY_STATUS = "SELECT COUNT(*) FROM agent_card WHERE COALESCE(status, 'published') = ?"

    GET_CREATED_AT = """
        SELECT created_at FROM agent_card
        WHERE name = ? AND organization = ?
    """

    GET_UPDATED_AT = """
        SELECT updated_at FROM agent_card
        WHERE name = ? AND organization = ?
    """

    GET_AGENT_TAGS = """
        SELECT tags FROM agent_card WHERE name = ? AND organization = ?
    """

    UPDATE_AGENT_TAGS = """
        UPDATE agent_card SET tags = ?, updated_at = ?
        WHERE name = ? AND organization = ?
    """

    CREATE_TAG_TABLE = """
        CREATE TABLE IF NOT EXISTS tag (
            tag_id      TEXT PRIMARY KEY,
            name        TEXT NOT NULL UNIQUE,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """

    CREATE_TAG_INDEX_NAME = "CREATE INDEX IF NOT EXISTS idx_tag_name ON tag(name)"

    CREATE_TAG = """
        INSERT INTO tag (tag_id, name, created_at, updated_at)
        VALUES (?, ?, ?, ?)
    """

    GET_TAG_BY_ID = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        WHERE tag_id = ?
    """

    GET_TAG_BY_NAME = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        WHERE name = ?
    """

    UPDATE_TAG = """
        UPDATE tag SET name = ?, updated_at = ?
        WHERE tag_id = ?
    """

    DELETE_TAG = """
        DELETE FROM tag WHERE tag_id = ?
    """

    LIST_TAGS = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        ORDER BY created_at DESC
    """

    # Review state machine history (Requirement 30) — see PostgreSQLQueries.
    CREATE_STATUS_HISTORY_TABLE = """
        CREATE TABLE IF NOT EXISTS agent_status_history (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            name          TEXT NOT NULL,
            organization  TEXT NOT NULL,
            from_status   TEXT,
            to_status     TEXT NOT NULL,
            reason        TEXT NOT NULL DEFAULT '',
            operator      TEXT NOT NULL DEFAULT '',
            created_at    TEXT NOT NULL DEFAULT ''
        )
    """

    CREATE_STATUS_HISTORY_INDEX = """
        CREATE INDEX IF NOT EXISTS idx_status_history_key
        ON agent_status_history(name, organization)
    """

    INSERT_STATUS_HISTORY = """
        INSERT INTO agent_status_history
            (name, organization, from_status, to_status, reason, operator, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """

    SELECT_STATUS_HISTORY = """
        SELECT from_status, to_status, reason, operator, created_at
        FROM agent_status_history
        WHERE name = ? AND organization = ?
        ORDER BY id DESC
        LIMIT ?
    """

    DELETE_STATUS_HISTORY_BY_AGENT = """
        DELETE FROM agent_status_history WHERE name = ? AND organization = ?
    """


GAUSS_CARD_INSERT = """
        INSERT INTO agent_card (name, organization, owner, description, url, version, status, layer, provider_json,
                                capabilities_json, skills_json, default_input_modes, default_output_modes,
                                agent_card_json, created_at, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"""


class GaussDBQueries(str, Enum):
    """SQL queries for GaussDB backend (placeholder: %s, JSON stored as TEXT).

    GaussDB is PG-protocol compatible. JSON columns use TEXT for maximum
    portability. Cast to jsonb at query time for JSON operators.
    """

    CREATE_TABLE = """
        CREATE TABLE IF NOT EXISTS agent_card (
            id                   SERIAL PRIMARY KEY,
            name                 VARCHAR(100) NOT NULL,
            organization         VARCHAR(100) NOT NULL,
            owner                VARCHAR(100) NULL,
            description          VARCHAR(1000),
            url                  VARCHAR(1024),
            version              VARCHAR(50),
            status               VARCHAR(20) DEFAULT 'published',
            layer                VARCHAR(64) NOT NULL DEFAULT 'unknown',
            provider_json        TEXT        NOT NULL,
            capabilities_json    TEXT,
            skills_json          TEXT,
            default_input_modes  TEXT,
            default_output_modes TEXT,
            agent_card_json      TEXT        NOT NULL,
            tags                 TEXT        DEFAULT '[]',
            created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """

    CREATE_INDEX_ORG = "CREATE INDEX IF NOT EXISTS idx_agent_org ON agent_card(organization)"
    CREATE_INDEX_NAME = "CREATE INDEX IF NOT EXISTS idx_agent_name ON agent_card(name)"
    CREATE_INDEX_STATUS = "CREATE INDEX IF NOT EXISTS idx_agent_status ON agent_card(status)"
    CREATE_INDEX_LAYER = "CREATE INDEX IF NOT EXISTS idx_agent_layer ON agent_card(layer)"
    CREATE_INDEX_OWNER = "CREATE INDEX IF NOT EXISTS idx_agent_owner ON agent_card(owner)"

    ADD_COLUMN_STATUS = """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                           WHERE table_name='agent_card' AND column_name='status') THEN
                ALTER TABLE agent_card ADD COLUMN status VARCHAR(20) DEFAULT 'published';
            END IF;
        END $$;
    """

    ADD_COLUMN_TAGS = """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                           WHERE table_name='agent_card' AND column_name='tags') THEN
                ALTER TABLE agent_card ADD COLUMN tags TEXT DEFAULT '[]';
            END IF;
        END $$;
    """

    ADD_COLUMN_OWNER = """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                           WHERE table_name='agent_card' AND column_name='owner') THEN
                ALTER TABLE agent_card ADD COLUMN owner VARCHAR(100) NULL;
            END IF;
        END $$;
    """

    ADD_COLUMN_LAYER = """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                           WHERE table_name='agent_card' AND column_name='layer') THEN
                ALTER TABLE agent_card ADD COLUMN layer VARCHAR(64) NOT NULL DEFAULT 'unknown';
            END IF;
        END $$;
    """

    NORMALIZE_LAYER = """
        UPDATE agent_card SET layer = 'unknown'
        WHERE layer IS NULL OR TRIM(layer) = ''
    """

    DROP_OLD_UNIQUE_INDEX = """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'agent_card_name_organization_key') THEN
                ALTER TABLE agent_card DROP CONSTRAINT agent_card_name_organization_key;
            END IF;
        END $$;
    """

    CREATE_OWNER_UNIQUE_INDEX = """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_owner_unique ON agent_card(name, organization, owner)
    """

    CREATE_AGENT_WITH_OWNER = GAUSS_CARD_INSERT + " ON CONFLICT (name, organization, owner) DO NOTHING"

    FIND_BY_KEY_WITH_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card
        WHERE name = %s AND organization = %s AND owner = %s
    """

    FIND_BY_KEY_ANY_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card
        WHERE name = %s AND organization = %s
        ORDER BY owner NULLS LAST
        LIMIT 1
    """

    FIND_BY_NAME = """
        SELECT agent_card_json FROM agent_card WHERE name ILIKE %s ESCAPE '!'
    """

    FIND_BY_ORG = """
        SELECT agent_card_json FROM agent_card WHERE organization = %s
    """

    FIND_BY_STATUS = """
        SELECT agent_card_json FROM agent_card WHERE COALESCE(status, 'published') = %s
    """

    FIND_BY_TAG = """
        SELECT agent_card_json FROM agent_card
        WHERE tags::jsonb @> %s::jsonb
    """

    FIND_ALL = "SELECT agent_card_json FROM agent_card"

    FIND_BY_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card WHERE owner = %s
    """

    UPDATE_AGENT = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    UPDATE_AGENT_WITH_OWNER = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, updated_at = %s
        WHERE name = %s AND organization = %s AND (owner = %s OR owner IS NULL)
    """

    UPDATE_AGENT_LAYER = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, layer = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    UPDATE_AGENT_WITH_OWNER_LAYER = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, layer = %s, updated_at = %s
        WHERE name = %s AND organization = %s AND (owner = %s OR owner IS NULL)
    """

    UPDATE_STATUS = """
        UPDATE agent_card SET status = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    DELETE_AGENT = """
        DELETE FROM agent_card WHERE name = %s AND organization = %s
    """

    DELETE_AGENT_WITH_OWNER = """
        DELETE FROM agent_card
        WHERE name = %s AND organization = %s AND (owner = %s OR owner IS NULL)
    """

    COUNT = "SELECT COUNT(*) FROM agent_card"

    COUNT_BY_STATUS = "SELECT COUNT(*) FROM agent_card WHERE COALESCE(status, 'published') = %s"

    GET_CREATED_AT = """
        SELECT created_at FROM agent_card
        WHERE name = %s AND organization = %s
    """

    GET_UPDATED_AT = """
        SELECT updated_at FROM agent_card
        WHERE name = %s AND organization = %s
    """

    GET_AGENT_TAGS = """
        SELECT tags FROM agent_card WHERE name = %s AND organization = %s
    """

    UPDATE_AGENT_TAGS = """
        UPDATE agent_card SET tags = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    CREATE_TAG_TABLE = """
        CREATE TABLE IF NOT EXISTS tag (
            tag_id      VARCHAR(50) PRIMARY KEY,
            name        VARCHAR(50) NOT NULL UNIQUE,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """

    CREATE_TAG_INDEX_NAME = "CREATE INDEX IF NOT EXISTS idx_tag_name ON tag(name)"

    CREATE_TAG = """
        INSERT INTO tag (tag_id, name, created_at, updated_at)
        VALUES (%s, %s, %s, %s)
    """

    GET_TAG_BY_ID = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        WHERE tag_id = %s
    """

    GET_TAG_BY_NAME = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        WHERE name = %s
    """

    UPDATE_TAG = """
        UPDATE tag SET name = %s, updated_at = %s
        WHERE tag_id = %s
    """

    DELETE_TAG = """
        DELETE FROM tag WHERE tag_id = %s
    """

    LIST_TAGS = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        ORDER BY created_at DESC
    """

    # Review state machine history (Requirement 30) — see PostgreSQLQueries.
    CREATE_STATUS_HISTORY_TABLE = """
        CREATE TABLE IF NOT EXISTS agent_status_history (
            id            SERIAL PRIMARY KEY,
            name          VARCHAR(100) NOT NULL,
            organization  VARCHAR(100) NOT NULL,
            from_status   VARCHAR(20),
            to_status     VARCHAR(20) NOT NULL,
            reason        VARCHAR(1000) NOT NULL DEFAULT '',
            operator      VARCHAR(100) NOT NULL DEFAULT '',
            created_at    VARCHAR(64) NOT NULL DEFAULT ''
        )
    """

    CREATE_STATUS_HISTORY_INDEX = """
        CREATE INDEX IF NOT EXISTS idx_status_history_key
        ON agent_status_history(name, organization)
    """

    INSERT_STATUS_HISTORY = """
        INSERT INTO agent_status_history
            (name, organization, from_status, to_status, reason, operator, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """

    SELECT_STATUS_HISTORY = """
        SELECT from_status, to_status, reason, operator, created_at
        FROM agent_status_history
        WHERE name = %s AND organization = %s
        ORDER BY id DESC
        LIMIT %s
    """

    DELETE_STATUS_HISTORY_BY_AGENT = """
        DELETE FROM agent_status_history WHERE name = %s AND organization = %s
    """


class MySQLQueries(str, Enum):
    """SQL queries for MySQL backend (placeholder: %s, native JSON columns).

    Dialect notes vs the PG enums:
    - UPSERT uses ON DUPLICATE KEY UPDATE (no ON CONFLICT). The no-op
      `id = id` update keeps affected-rows at 0 on duplicates so create()
      returns False, mirroring ON CONFLICT DO NOTHING.
    - Tag containment uses JSON_CONTAINS(tags, '["<tag>"]') on the native
      JSON column (PG uses @>).
    - MySQL has no ADD COLUMN IF NOT EXISTS / CREATE INDEX IF NOT EXISTS. The
      storage initializer checks and adds the layer column/index explicitly;
      indexes are also inlined in CREATE TABLE.
    - Key columns (name/organization/owner/tag.name) use COLLATE utf8mb4_bin
      so exact matches and UNIQUE constraints stay case-sensitive like PG;
      FIND_BY_NAME compensates with LOWER() on both sides.
    - MySQL has no NULLS LAST; FIND_BY_KEY_ANY_OWNER uses the same
      `ORDER BY owner IS NULL, owner` trick as SQLite.
    - The tag table stores created_at/updated_at as VARCHAR(64) because
      create_tag/update_tag pass ISO-8601 strings whose timezone suffix is
      rejected by MySQL DATETIME columns before 8.0.19.
    - tags JSON has no DEFAULT (MySQL < 8.0.13 forbids JSON/TEXT defaults);
      NULL is treated as [] by the shared parsing code.
    """

    CREATE_TABLE = """
        CREATE TABLE IF NOT EXISTS agent_card (
            id                   BIGINT       NOT NULL AUTO_INCREMENT,
            name                 VARCHAR(100) COLLATE utf8mb4_bin NOT NULL,
            organization         VARCHAR(100) COLLATE utf8mb4_bin NOT NULL,
            owner                VARCHAR(100) COLLATE utf8mb4_bin NULL,
            description          VARCHAR(1000),
            url                  VARCHAR(1024),
            version              VARCHAR(50),
            status               VARCHAR(20)  DEFAULT 'published',
            layer                VARCHAR(64)  NOT NULL DEFAULT 'unknown',
            provider_json        JSON         NOT NULL,
            capabilities_json    JSON         NULL,
            skills_json          JSON         NULL,
            default_input_modes  JSON         NULL,
            default_output_modes JSON         NULL,
            agent_card_json      JSON         NOT NULL,
            tags                 JSON         NULL,
            created_at           DATETIME     DEFAULT CURRENT_TIMESTAMP,
            updated_at           DATETIME     DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (id),
            UNIQUE KEY idx_agent_owner_unique (name, organization, owner),
            KEY idx_agent_org (organization),
            KEY idx_agent_name (name),
            KEY idx_agent_status (status),
            KEY idx_agent_layer (layer),
            KEY idx_agent_owner (owner)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
    """

    CREATE_AGENT_WITH_OWNER = """
        INSERT INTO agent_card (name, organization, owner, description, url, version, status, layer, provider_json,
                                capabilities_json, skills_json, default_input_modes, default_output_modes,
                                agent_card_json, created_at, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE id = id
    """

    FIND_BY_KEY_WITH_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card
        WHERE name = %s AND organization = %s AND owner = %s
    """

    FIND_BY_KEY_ANY_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card
        WHERE name = %s AND organization = %s
        ORDER BY owner IS NULL, owner
        LIMIT 1
    """

    FIND_BY_NAME = """
        SELECT agent_card_json FROM agent_card WHERE LOWER(name) LIKE LOWER(%s) ESCAPE '!'
    """

    FIND_BY_ORG = """
        SELECT agent_card_json FROM agent_card WHERE organization = %s
    """

    FIND_BY_STATUS = """
        SELECT agent_card_json FROM agent_card WHERE COALESCE(status, 'published') = %s
    """

    FIND_BY_TAG = """
        SELECT agent_card_json FROM agent_card
        WHERE JSON_CONTAINS(tags, %s)
    """

    FIND_ALL = "SELECT agent_card_json FROM agent_card"

    FIND_BY_OWNER = """
        SELECT agent_card_json, owner, status, tags, created_at, updated_at, layer FROM agent_card WHERE owner = %s
    """

    UPDATE_AGENT = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    UPDATE_AGENT_WITH_OWNER = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, updated_at = %s
        WHERE name = %s AND organization = %s AND (owner = %s OR owner IS NULL)
    """

    NORMALIZE_LAYER = """
        UPDATE agent_card SET layer = 'unknown'
        WHERE layer IS NULL OR TRIM(layer) = ''
    """

    UPDATE_AGENT_LAYER = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, layer = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    UPDATE_AGENT_WITH_OWNER_LAYER = """
        UPDATE agent_card SET description = %s, url = %s, version = %s, provider_json = %s, capabilities_json = %s,
            skills_json = %s, default_input_modes = %s, default_output_modes = %s, agent_card_json = %s, layer = %s, updated_at = %s
        WHERE name = %s AND organization = %s AND (owner = %s OR owner IS NULL)
    """

    UPDATE_STATUS = """
        UPDATE agent_card SET status = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    DELETE_AGENT = """
        DELETE FROM agent_card WHERE name = %s AND organization = %s
    """

    DELETE_AGENT_WITH_OWNER = """
        DELETE FROM agent_card
        WHERE name = %s AND organization = %s AND (owner = %s OR owner IS NULL)
    """

    COUNT = "SELECT COUNT(*) FROM agent_card"

    COUNT_BY_STATUS = "SELECT COUNT(*) FROM agent_card WHERE COALESCE(status, 'published') = %s"

    GET_CREATED_AT = """
        SELECT created_at FROM agent_card
        WHERE name = %s AND organization = %s
    """

    GET_UPDATED_AT = """
        SELECT updated_at FROM agent_card
        WHERE name = %s AND organization = %s
    """

    GET_AGENT_TAGS = """
        SELECT tags FROM agent_card WHERE name = %s AND organization = %s
    """

    UPDATE_AGENT_TAGS = """
        UPDATE agent_card SET tags = %s, updated_at = %s
        WHERE name = %s AND organization = %s
    """

    CREATE_TAG_TABLE = """
        CREATE TABLE IF NOT EXISTS tag (
            tag_id      VARCHAR(50) COLLATE utf8mb4_bin NOT NULL,
            name        VARCHAR(50) COLLATE utf8mb4_bin NOT NULL,
            created_at  VARCHAR(64) NOT NULL DEFAULT '',
            updated_at  VARCHAR(64) NOT NULL DEFAULT '',
            PRIMARY KEY (tag_id),
            UNIQUE KEY uq_tag_name (name)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
    """

    CREATE_TAG = """
        INSERT INTO tag (tag_id, name, created_at, updated_at)
        VALUES (%s, %s, %s, %s)
    """

    GET_TAG_BY_ID = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        WHERE tag_id = %s
    """

    GET_TAG_BY_NAME = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        WHERE name = %s
    """

    UPDATE_TAG = """
        UPDATE tag SET name = %s, updated_at = %s
        WHERE tag_id = %s
    """

    DELETE_TAG = """
        DELETE FROM tag WHERE tag_id = %s
    """

    LIST_TAGS = """
        SELECT tag_id, name, created_at, updated_at FROM tag
        ORDER BY created_at DESC
    """

    # Review state machine history (Requirement 30) — see PostgreSQLQueries.
    # Timestamps stay VARCHAR like the tag table; ISO strings are passed in.
    CREATE_STATUS_HISTORY_TABLE = """
        CREATE TABLE IF NOT EXISTS agent_status_history (
            id            BIGINT NOT NULL AUTO_INCREMENT,
            name          VARCHAR(100) COLLATE utf8mb4_bin NOT NULL,
            organization  VARCHAR(100) COLLATE utf8mb4_bin NOT NULL,
            from_status   VARCHAR(20) COLLATE utf8mb4_bin,
            to_status     VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
            reason        VARCHAR(1000) COLLATE utf8mb4_bin NOT NULL DEFAULT '',
            operator      VARCHAR(100) COLLATE utf8mb4_bin NOT NULL DEFAULT '',
            created_at    VARCHAR(64) COLLATE utf8mb4_bin NOT NULL DEFAULT '',
            PRIMARY KEY (id),
            KEY idx_status_history_key (name, organization)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
    """

    INSERT_STATUS_HISTORY = """
        INSERT INTO agent_status_history
            (name, organization, from_status, to_status, reason, operator, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """

    SELECT_STATUS_HISTORY = """
        SELECT from_status, to_status, reason, operator, created_at
        FROM agent_status_history
        WHERE name = %s AND organization = %s
        ORDER BY id DESC
        LIMIT %s
    """

    DELETE_STATUS_HISTORY_BY_AGENT = """
        DELETE FROM agent_status_history WHERE name = %s AND organization = %s
    """
