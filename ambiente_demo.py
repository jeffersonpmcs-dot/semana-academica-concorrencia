from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from psycopg2 import sql
from psycopg2.extensions import TRANSACTION_STATUS_IDLE

from app import conectar


@contextmanager
def esquema_de_demonstracao():
    esquema = sql.Identifier(f"demo_vaga_{uuid4().hex}")
    estrutura = Path(__file__).with_name("init.sql").read_text(encoding="utf-8")

    with closing(conectar()) as connection, connection.cursor() as cursor:
        connection.autocommit = True
        cursor.execute(sql.SQL("CREATE SCHEMA {}").format(esquema))
        try:
            cursor.execute(sql.SQL("SET search_path TO {}").format(esquema))
            cursor.execute(estrutura)
            yield esquema, cursor
        finally:
            if connection.get_transaction_status() != TRANSACTION_STATUS_IDLE:
                cursor.execute("ROLLBACK")
            cursor.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(esquema))


@contextmanager
def transacao_de_demonstracao(esquema, isolamento="READ COMMITTED"):
    with closing(conectar()) as connection:
        connection.set_session(isolation_level=isolamento)
        with connection, connection.cursor() as cursor:
            cursor.execute(sql.SQL("SET LOCAL search_path TO {}").format(esquema))
            yield cursor
