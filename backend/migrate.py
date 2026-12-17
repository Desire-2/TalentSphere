"""Idempotent schema migrations for the opportunity platform.

The project historically used ``db.create_all()`` instead of Alembic. This runner
adds a real, versioned migration path without rewriting the stack:

* new tables are created through SQLAlchemy metadata (never dropped);
* new columns on existing tables are added only when missing;
* every applied version is recorded in ``schema_migrations`` so re-running is safe.

Usage:
    cd backend
    python migrate.py            # apply pending migrations
    python migrate.py --status   # show applied versions
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import inspect, text

from src.main import app
from src.models.user import db

VERSION = '2026_12_15_cv_imports_v2'

COLUMN_MIGRATIONS = {
    'jobs': [
        ('opportunity_type', "VARCHAR(50) DEFAULT 'full_time_job'"),
        ('details_json', 'TEXT'),
        ('verified_source', 'BOOLEAN DEFAULT FALSE'),
        ('last_verified_at', 'TIMESTAMP'),
    ],
    'scholarships': [
        ('details_json', 'TEXT'),
    ],
}

INDEX_MIGRATIONS = [
    ('ix_jobs_opportunity_type', 'jobs', 'opportunity_type'),
]


def _ensure_version_table(connection):
    connection.execute(text(
        'CREATE TABLE IF NOT EXISTS schema_migrations ('
        'version VARCHAR(120) PRIMARY KEY, applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)'
    ))


def _applied_versions(connection):
    _ensure_version_table(connection)
    rows = connection.execute(text('SELECT version FROM schema_migrations')).fetchall()
    return {row[0] for row in rows}


def _add_missing_columns(connection, inspector):
    dialect = connection.dialect.name
    for table, columns in COLUMN_MIGRATIONS.items():
        existing = {column['name'] for column in inspector.get_columns(table)}
        for name, ddl in columns:
            if name in existing:
                continue
            if dialect == 'sqlite' and 'TIMESTAMP' in ddl:
                ddl = 'DATETIME'
            connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {ddl}'))
            print(f'  + {table}.{name}')


def _add_missing_indexes(connection, inspector):
    for name, table, column in INDEX_MIGRATIONS:
        existing = {index['name'] for index in inspector.get_indexes(table)}
        if name in existing:
            continue
        connection.execute(text(f'CREATE INDEX {name} ON {table} ({column})'))
        print(f'  + index {name}')


def run_migrations():
    with app.app_context():
        engine = db.engine
        with engine.begin() as connection:
            applied = _applied_versions(connection)
            if VERSION in applied:
                print(f'{VERSION} already applied.')
                return
            print(f'Applying {VERSION}...')
            # create_all is additive: existing tables and data are preserved.
            db.metadata.create_all(connection)
            inspector = inspect(connection)
            _add_missing_columns(connection, inspector)
            inspector = inspect(connection)
            _add_missing_indexes(connection, inspector)
            connection.execute(
                text('INSERT INTO schema_migrations (version) VALUES (:version)'),
                {'version': VERSION},
            )
            print('Migration complete.')


def show_status():
    with app.app_context():
        with db.engine.connect() as connection:
            applied = sorted(_applied_versions(connection))
            print('Applied migrations:')
            for version in applied:
                print(f'  {version}')
            if VERSION not in applied:
                print(f'Pending: {VERSION}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--status', action='store_true')
    args = parser.parse_args()
    if args.status:
        show_status()
    else:
        run_migrations()
