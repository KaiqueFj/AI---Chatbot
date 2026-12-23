import re
from hashlib import sha256

from psycopg import Connection, Cursor, sql
from psycopg.pq import TransactionStatus
from psycopg.rows import tuple_row

from scripts.database.import_sqlite import TABLES, TEXT_KEYS, TABLE_VERSIONS, source_columns
from app.persistence.postgres_migrations import MIGRATIONS


REHEARSAL_SCHEMA = re.compile(r'barber_transfer_[0-9a-f]{32}')
COPY_OPTIONS = sql.SQL("WITH (FORMAT text, ENCODING 'UTF8')")


class TransferRejected(ValueError):
    pass


def _check_schema(cursor: Cursor, schema: str, *, allow_older: bool = False) -> int:
    versions = cursor.execute(
        sql.SQL('SELECT version FROM {} ORDER BY version').format(sql.Identifier(schema, 'schema_migrations')),
    ).fetchall()
    if versions == [(version,) for version in range(1, len(MIGRATIONS) + 1)]:
        return len(versions)
    version = len(versions)
    if allow_older and 0 < version < len(MIGRATIONS) and versions == [(v,) for v in range(1, version + 1)]:
        for table, introduced in TABLE_VERSIONS.items():
            present, = cursor.execute('SELECT to_regclass(%s)', (f'{schema}.{table}',)).fetchone()
            if (present is not None) != (introduced <= version):
                break
        else:
            return version
    raise TransferRejected('The source rehearsal schema must be supported and the destination must be current.')


def _copy_out(table_name: sql.Identifier, table: str, columns: sql.Composed) -> sql.Composed:
    if table in TEXT_KEYS:
        order = sql.SQL(', ').join(
            sql.SQL("pg_catalog.convert_to({}, 'UTF8')").format(sql.Identifier(key)) for key in TEXT_KEYS[table]
        )
    else:
        order = sql.Identifier('id')
    return sql.SQL('COPY (SELECT {} FROM {} ORDER BY {}) TO STDOUT {}').format(
        columns, table_name, order, COPY_OPTIONS,
    )


def _copy_table(
    source: Cursor, target: Cursor, source_schema: str, target_schema: str, table: str, source_version: int,
) -> int:
    source_name = sql.Identifier(source_schema, table)
    target_name = sql.Identifier(target_schema, table)
    columns = sql.SQL(', ').join(map(sql.Identifier, source_columns(table, source_version)))
    source_count, = source.execute(sql.SQL('SELECT count(*) FROM {}').format(source_name)).fetchone()

    # PostgreSQL's text format is reversible for these column types and avoids converting JSONB through Python.
    expected = sha256()
    with source.copy(_copy_out(source_name, table, columns)) as reader:
        with target.copy(sql.SQL('COPY {} ({}) FROM STDIN {}').format(target_name, columns, COPY_OPTIONS)) as writer:
            for block in reader:
                expected.update(block)
                writer.write(block)

    actual = sha256()
    with target.copy(_copy_out(target_name, table, columns)) as reader:
        for block in reader:
            actual.update(block)
    target_count, = target.execute(sql.SQL('SELECT count(*) FROM {}').format(target_name)).fetchone()
    if target_count != source_count or expected.digest() != actual.digest():
        raise TransferRejected(f'The destination did not match the source for {table}.')

    if TABLES[table][0] == 'id' and table != 'business_profile' and target_count:
        latest, = target.execute(sql.SQL('SELECT max(id) FROM {}').format(target_name)).fetchone()
        target.execute(sql.SQL('ALTER TABLE {} ALTER COLUMN id RESTART WITH {}').format(
            target_name, sql.Literal(max(1, latest + 1)),
        ))
    return source_count


def copy_schema_rows(
    source: Connection, target: Connection, *, source_schema: str, target_schema: str,
) -> dict[str, int]:
    """Copy and verify application tables between disposable rehearsal schemas."""
    if source_schema == target_schema or any(
        not isinstance(schema, str) or REHEARSAL_SCHEMA.fullmatch(schema) is None
        for schema in (source_schema, target_schema)
    ):
        raise TransferRejected('Use two different generated rehearsal schemas.')
    if source is target or any(
        db.info.transaction_status != TransactionStatus.IDLE for db in (source, target)
    ):
        raise TransferRejected('The transfer requires two distinct idle connections.')

    counts: dict[str, int] = {}
    # Exit the source transaction first so a source-side failure can still roll back the target.
    with target.transaction(), source.transaction():
        target.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
        source.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        for db in (source, target):
            db.execute("SET LOCAL DateStyle TO 'ISO, YMD'")
            db.execute("SET LOCAL TimeZone TO 'UTC'")

        with source.cursor(row_factory=tuple_row) as source_cursor, target.cursor(row_factory=tuple_row) as target_cursor:
            source_version = _check_schema(source_cursor, source_schema, allow_older=True)
            _check_schema(target_cursor, target_schema)
            targets = [sql.Identifier(target_schema, table) for table in TABLES]
            target_cursor.execute(sql.SQL('LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE').format(
                sql.SQL(', ').join(targets),
            ))
            for target_name in targets:
                if target_cursor.execute(sql.SQL('SELECT 1 FROM {} LIMIT 1').format(target_name)).fetchone():
                    raise TransferRejected('The destination rehearsal schema must be empty.')

            for table in TABLES:
                if TABLE_VERSIONS.get(table, 1) > source_version:
                    counts[table] = 0
                else:
                    counts[table] = _copy_table(
                        source_cursor, target_cursor, source_schema, target_schema, table, source_version,
                    )
    return counts
