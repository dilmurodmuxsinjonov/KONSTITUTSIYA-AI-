"""SQLite + FTS5 DDL schema for konstitutsiya_2026.db."""

from __future__ import annotations

import sqlite3

DDL_STATEMENTS = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS kb_manifest (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sections (
    section_number INTEGER PRIMARY KEY,
    roman_title TEXT NOT NULL,
    title TEXT NOT NULL,
    full_header TEXT NOT NULL,
    chapter_count INTEGER NOT NULL,
    start_article INTEGER NOT NULL,
    end_article INTEGER NOT NULL,
    article_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS chapters (
    chapter_number INTEGER PRIMARY KEY,
    section_number INTEGER NOT NULL REFERENCES sections(section_number),
    roman_title TEXT NOT NULL,
    title TEXT NOT NULL,
    full_header TEXT NOT NULL,
    start_article INTEGER NOT NULL,
    end_article INTEGER NOT NULL,
    article_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS articles (
    article_number INTEGER PRIMARY KEY,
    section_number INTEGER NOT NULL,
    chapter_number INTEGER,
    section_title TEXT NOT NULL,
    chapter_title TEXT NOT NULL,
    full_text TEXT NOT NULL,
    amendments_json TEXT NOT NULL DEFAULT '[]',
    commentaries_json TEXT NOT NULL DEFAULT '[]',
    cross_refs_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS search_units (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    unit_type TEXT NOT NULL,         -- 'part' | 'band' | 'commentary' | 'concept' | 'fact' | 'law_clause'
    article_number INTEGER NOT NULL, -- 1..155 for Constitution, 0 for Preamble/External laws
    source_title TEXT NOT NULL,
    display_header TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    contextual_text TEXT NOT NULL,
    normalized_text TEXT NOT NULL,
    stemmed_text TEXT NOT NULL,
    embedding BLOB NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS search_units_fts USING fts5(
    unit_id UNINDEXED,
    article_number UNINDEXED,
    normalized_text,
    stemmed_text,
    tokenize = 'unicode61'
);
"""


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(DDL_STATEMENTS)
    conn.commit()
