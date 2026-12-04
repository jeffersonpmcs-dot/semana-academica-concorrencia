import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier, BrokenBarrierError
from uuid import uuid4

import psycopg2
from dotenv import load_dotenv
from psycopg2 import sql
from psycopg2.extensions import TRANSACTION_STATUS_IDLE

from app import conectar


def reservar_com_erro(cursor, turma_id, encontro):
    cursor.execute("SELECT vagas_disponiveis FROM turmas WHERE id = %s", (turma_id,))
    (vagas_lidas,) = cursor.fetchone()
    # Os dois clientes leem a mesma vaga antes que qualquer um grave.
    encontro.wait()
    if vagas_lidas <= 0:
        return False

    cursor.execute(
        "UPDATE turmas SET vagas_disponiveis = %s WHERE id = %s",
        (vagas_lidas - 1, turma_id),
    )
    return True


def reservar_vaga(cursor, turma_id, encontro):
    encontro.wait()
    cursor.execute(
        """
        UPDATE turmas
        SET vagas_disponiveis = vagas_disponiveis - 1
        WHERE id = %s AND vagas_disponiveis > 0
        RETURNING id
        """,
        (turma_id,),
    )
    return cursor.fetchone() is not None


def tentar_inscricao(aluno_id, oficina_id, turma_id, esquema, encontro, reservar):
    with closing(conectar()) as connection:
        connection.set_session(isolation_level="READ COMMITTED")
        with connection, connection.cursor() as cursor:
            cursor.execute(sql.SQL("SET LOCAL search_path TO {}").format(esquema))
            if not reservar(cursor, turma_id, encontro):
                return False

            cursor.execute(
                """
                INSERT INTO inscricoes (oficina_id, turma_id, aluno_id, chave_idempotencia)
                VALUES (%s, %s, %s, %s)
                """,
                (oficina_id, turma_id, aluno_id, str(uuid4())),
            )
    return True


def demonstrar(reservar):
    esquema = sql.Identifier(f"demo_vaga_{uuid4().hex}")
    estrutura = Path(__file__).with_name("init.sql").read_text(encoding="utf-8")

    with closing(conectar()) as connection, connection.cursor() as cursor:
        connection.autocommit = True
        cursor.execute(sql.SQL("CREATE SCHEMA {}").format(esquema))
        try:
            cursor.execute(sql.SQL("SET search_path TO {}").format(esquema))
            cursor.execute(estrutura)
            cursor.execute(
                """
                UPDATE turmas SET vagas_disponiveis = 1
                WHERE nome = 'Turma A'
                RETURNING oficina_id, id
                """
            )
            oficina_id, turma_id = cursor.fetchone()
            encontro = Barrier(2, timeout=10)
            alunos = (1, 2)

            with ThreadPoolExecutor(max_workers=2) as executor:
                tentativas = [
                    executor.submit(
                        tentar_inscricao, aluno, oficina_id, turma_id, esquema, encontro, reservar
                    )
                    for aluno in alunos
                ]
                for aluno, tentativa in zip(alunos, tentativas):
                    resultado = "confirmada" if tentativa.result() else "recusada (turma lotada)"
                    print(f"Aluno {aluno}: inscrição {resultado}")

            cursor.execute("SELECT COUNT(*) FROM inscricoes WHERE turma_id = %s", (turma_id,))
            (inscricoes,) = cursor.fetchone()
            cursor.execute("SELECT vagas_disponiveis FROM turmas WHERE id = %s", (turma_id,))
            (vagas_restantes,) = cursor.fetchone()
            print(f"Inscrições registradas: {inscricoes} | Vagas restantes: {vagas_restantes}")
        finally:
            if connection.get_transaction_status() != TRANSACTION_STATUS_IDLE:
                cursor.execute("ROLLBACK")
            cursor.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(esquema))


def main():
    parser = argparse.ArgumentParser(description="Simula dois alunos disputando a última vaga.")
    parser.add_argument("modo", choices=("erro", "corrigido"))
    args = parser.parse_args()
    load_dotenv(Path(__file__).with_name(".env"))

    reservar = reservar_com_erro if args.modo == "erro" else reservar_vaga
    try:
        demonstrar(reservar)
    except psycopg2.Error as error:
        raise SystemExit(f"Erro ao executar a demonstração no PostgreSQL: {error}") from None
    except BrokenBarrierError:
        raise SystemExit("Os dois clientes não chegaram a tempo ao ponto de sincronização.") from None


if __name__ == "__main__":
    main()
