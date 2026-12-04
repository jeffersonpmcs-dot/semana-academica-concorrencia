import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from uuid import uuid4

import psycopg2
from dotenv import load_dotenv

from ambiente_demo import esquema_de_demonstracao, transacao_de_demonstracao
from inscricoes import inscrever_aluno


def solicitar_vaga(esquema, oficina_id, turma_id, aluno_id):
    chave = str(uuid4())
    with transacao_de_demonstracao(esquema) as cursor:
        inscricao_id = inscrever_aluno(cursor, oficina_id, turma_id, aluno_id, chave)
    return inscricao_id is not None


def simular_pedidos(pedidos):
    with esquema_de_demonstracao() as (esquema, cursor):
        cursor.execute("SELECT oficina_id, id, vagas_disponiveis FROM turmas WHERE nome = 'Turma A'")
        oficina_id, turma_id, vagas_iniciais = cursor.fetchone()

        solicitar = partial(solicitar_vaga, esquema, oficina_id, turma_id)
        with ThreadPoolExecutor(max_workers=8) as executor:
            confirmadas = sum(executor.map(solicitar, range(1, pedidos + 1)))

        cursor.execute(
            """
            SELECT turmas.vagas_disponiveis, COUNT(inscricoes.id)
            FROM turmas
            LEFT JOIN inscricoes ON inscricoes.turma_id = turmas.id
            WHERE turmas.id = %s
            GROUP BY turmas.id, turmas.vagas_disponiveis
            """,
            (turma_id,),
        )
        vagas_restantes, registradas = cursor.fetchone()

    print(f"Pedidos: {pedidos} | Vagas iniciais: {vagas_iniciais}")
    print(f"Confirmadas: {confirmadas} | Recusadas: {pedidos - confirmadas}")
    print(f"Inscrições registradas: {registradas} | Vagas restantes: {vagas_restantes}")

    esperadas = min(pedidos, vagas_iniciais)
    if (confirmadas, registradas, vagas_restantes) != (
        esperadas,
        esperadas,
        vagas_iniciais - esperadas,
    ):
        raise SystemExit("Os totais da simulação não correspondem às vagas e inscrições no banco.")


def main():
    parser = argparse.ArgumentParser(description="Simula pedidos concorrentes pelas vagas da Turma A.")
    parser.add_argument("--pedidos", type=int, default=200, help="quantidade de alunos (padrão: 200)")
    args = parser.parse_args()
    if args.pedidos < 1:
        parser.error("--pedidos deve ser maior que zero")

    load_dotenv(Path(__file__).with_name(".env"))
    try:
        simular_pedidos(args.pedidos)
    except psycopg2.Error as error:
        raise SystemExit(f"Erro ao simular os pedidos no PostgreSQL: {error}") from None


if __name__ == "__main__":
    main()
