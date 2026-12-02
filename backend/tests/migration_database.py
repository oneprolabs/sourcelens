"""Provide an empty database for forward-only migration regression tests."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.db import DEFAULT_DB_ALIAS, connections


@contextmanager
def migration_database():
    """Keep historical migrations and their default ORM queries off the test database."""

    original = connections[DEFAULT_DB_ALIAS]
    isolated = original.copy()
    with TemporaryDirectory() as directory:
        if original.vendor == "sqlite":
            isolated.settings_dict["NAME"] = str(Path(directory) / "migration.sqlite3")
            database = None
        elif original.vendor == "postgresql":
            name = f"test_migration_{uuid4().hex}"
            database = original.ops.quote_name(name)
            with original.cursor() as cursor:
                cursor.execute(f"CREATE DATABASE {database}")
            isolated.settings_dict["NAME"] = name
        else:
            raise NotImplementedError(f"Migration test database is unsupported on {original.vendor}")

        connections[DEFAULT_DB_ALIAS] = isolated
        try:
            yield isolated
        finally:
            connections[DEFAULT_DB_ALIAS] = original
            isolated.close()
            if database is not None:
                with original.cursor() as cursor:
                    cursor.execute(f"DROP DATABASE {database}")
