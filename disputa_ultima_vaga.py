import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, BrokenBarrierError
from uuid import uuid4

import psycopg2
from dotenv import load_dotenv

from ambiente_demo import esquema_de_demonstracao, transacao_de_demonstracao
from inscricoes import inscrever_aluno, registrar_inscricao


def inscrever_com_erro(cursor, oficina_id, turma_id, aluno_id, chave, encontro):
    cursor.execute("SELECT vagas_disponiveis FROM turmas WHERE id = %s", (turma_id,))
    (vagas_lidas,) = cursor.fetchone()
    # Os dois clientes leem a mesma vaga antes que qualquer um grave.
    encontro.wait()
    if vagas_lidas <= 0:
        return None

    cursor.execute(
        "UPDATE turmas SET vagas_disponiveis = %s WHERE id = %s",
        (vagas_lidas - 1, turma_id),
    )
    return registrar_inscricao(cursor, oficina_id, turma_id, aluno_id, chave)


def inscrever_com_controle(cursor, oficina_id, turma_id, aluno_id, chave, encontro):
    encontro.wait()
    return inscrever_aluno(cursor, oficina_id, turma_id, aluno_id, chave)


def tentar_inscricao(aluno_id, oficina_id, turma_id, esquema, encontro, inscrever):
    chave = str(uuid4())
    with transacao_de_demonstracao(esquema) as cursor:
        inscricao_id = inscrever(cursor, oficina_id, turma_id, aluno_id, chave, encontro)
    return inscricao_id is not None


def demonstrar(inscrever):
    with esquema_de_demonstracao() as (esquema, cursor):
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
                    tentar_inscricao, aluno, oficina_id, turma_id, esquema, encontro, inscrever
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


def main():
    parser = argparse.ArgumentParser(description="Simula dois alunos disputando a última vaga.")
    parser.add_argument("modo", choices=("erro", "corrigido"))
    args = parser.parse_args()
    load_dotenv(Path(__file__).with_name(".env"))

    inscrever = inscrever_com_erro if args.modo == "erro" else inscrever_com_controle
    try:
        demonstrar(inscrever)
    except psycopg2.Error as error:
        raise SystemExit(f"Erro ao executar a demonstração no PostgreSQL: {error}") from None
    except BrokenBarrierError:
        raise SystemExit("Os dois clientes não chegaram a tempo ao ponto de sincronização.") from None


if __name__ == "__main__":
    main()
