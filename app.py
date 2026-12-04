import os
from contextlib import closing
from pathlib import Path

import psycopg2
from dotenv import load_dotenv


def conectar():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "semana_academica"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASS", ""),
        connect_timeout=5,
    )


def main():
    load_dotenv(Path(__file__).with_name(".env"))

    try:
        with closing(conectar()) as connection:
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT oficinas.nome, turmas.nome, turmas.vagas_disponiveis
                    FROM turmas
                    JOIN oficinas ON oficinas.id = turmas.oficina_id
                    ORDER BY oficinas.nome, turmas.nome
                """)
                turmas = cursor.fetchall()
    except psycopg2.Error as error:
        raise SystemExit(f"Erro ao consultar o PostgreSQL: {error}") from None

    for oficina, turma, vagas in turmas:
        print(f"{oficina} | {turma} | {vagas} vaga(s) disponível(is)")


if __name__ == "__main__":
    main()
