import os
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from openmeet_api.core.db import Postgres


@pytest.fixture
def db():
    dsn = os.getenv("OPENMEET_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set OPENMEET_TEST_DATABASE_URL to a PostgreSQL test database with pgvector")
    schema = f"openmeet_test_{uuid4().hex}"
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            yield Postgres(make_conninfo(dsn, options=f"-csearch_path={schema},public"))
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
