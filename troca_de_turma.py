import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, BrokenBarrierError
from uuid import uuid4

import psycopg2
from dotenv import load_dotenv
from psycopg2.errors import DeadlockDetected

from ambiente_demo import esquema_de_demonstracao, transacao_de_demonstracao
from idempotencia import inscrever_com_idempotencia


def trocar_turma(cursor, oficina_id, aluno_id, origem_id, destino_id):
    """Move a inscrição e atualiza as vagas na transação do cursor."""
    if origem_id == destino_id:
        return False

    cursor.execute(
        """
        SELECT id, vagas_disponiveis
        FROM turmas
        WHERE oficina_id = %s AND id IN (%s, %s)
        ORDER BY id
        FOR UPDATE
        """,
        (oficina_id, origem_id, destino_id),
    )
    vagas = dict(cursor.fetchall())
    if origem_id not in vagas or vagas.get(destino_id, 0) == 0:
        return False

    cursor.execute(
        """
        UPDATE inscricoes
        SET turma_id = %s
        WHERE oficina_id = %s AND aluno_id = %s AND turma_id = %s
        RETURNING id
        """,
        (destino_id, oficina_id, aluno_id, origem_id),
    )
    if cursor.fetchone() is None:
        return False

    cursor.execute(
        """
        UPDATE turmas
        SET vagas_disponiveis = vagas_disponiveis + CASE WHEN id = %s THEN 1 ELSE -1 END
        WHERE oficina_id = %s AND id IN (%s, %s)
        """,
        (origem_id, oficina_id, origem_id, destino_id),
    )
    return True


def executar_troca(esquema, oficina_id, movimento, encontro, reproduzir_erro):
    aluno_id, origem_id, destino_id = movimento
    try:
        with transacao_de_demonstracao(esquema) as cursor:
            if reproduzir_erro:
                bloquear = "SELECT id FROM turmas WHERE oficina_id = %s AND id = %s FOR UPDATE"
                cursor.execute(bloquear, (oficina_id, origem_id))
                encontro.wait()
                cursor.execute(bloquear, (oficina_id, destino_id))
            else:
                encontro.wait()
            trocou = trocar_turma(cursor, oficina_id, aluno_id, origem_id, destino_id)
    except DeadlockDetected as erro:
        return f"deadlock ({erro.pgcode})"
    return "confirmada" if trocou else "recusada"


def conferir_estado(cursor, oficina_id, turmas, turmas_esperadas):
    cursor.execute(
        "SELECT aluno_id, turma_id FROM inscricoes WHERE oficina_id = %s ORDER BY aluno_id",
        (oficina_id,),
    )
    inscricoes = dict(cursor.fetchall())
    if inscricoes != turmas_esperadas:
        raise SystemExit("Há alunos em turmas diferentes das esperadas.")

    cursor.execute(
        "SELECT id, capacidade, vagas_disponiveis FROM turmas WHERE oficina_id = %s ORDER BY id",
        (oficina_id,),
    )
    for turma_id, capacidade, vagas in cursor.fetchall():
        alunos = [str(aluno) for aluno, turma in inscricoes.items() if turma == turma_id]
        if vagas + len(alunos) != capacidade:
            raise SystemExit(f"O estoque de vagas de {turmas[turma_id]} diverge das inscrições.")
        print(f"{turmas[turma_id]} | Alunos inscritos: {', '.join(alunos) or 'nenhum'} | Vagas: {vagas}")


def demonstrar(reproduzir_erro):
    with esquema_de_demonstracao() as (esquema, cursor):
        cursor.execute(
            "SELECT oficina_id, id, nome FROM turmas WHERE nome IN ('Turma A', 'Turma B') ORDER BY nome"
        )
        (oficina_id, turma_a, nome_a), (_, turma_b, nome_b) = cursor.fetchall()
        turmas = {turma_a: nome_a, turma_b: nome_b}
        cursor.execute(
            "UPDATE turmas SET capacidade = 2, vagas_disponiveis = 2 WHERE oficina_id = %s",
            (oficina_id,),
        )
        with transacao_de_demonstracao(esquema) as transacao:
            inscrever_com_idempotencia(transacao, oficina_id, turma_a, 1, str(uuid4()))
            inscrever_com_idempotencia(transacao, oficina_id, turma_b, 2, str(uuid4()))

        encontro = Barrier(2, timeout=10)
        movimentos = [(1, turma_a, turma_b), (2, turma_b, turma_a)]
        with ThreadPoolExecutor(max_workers=2) as executor:
            tentativas = [
                executor.submit(executar_troca, esquema, oficina_id, movimento, encontro, reproduzir_erro)
                for movimento in movimentos
            ]
            resultados = [tentativa.result() for tentativa in tentativas]

        turmas_esperadas = {}
        for (aluno_id, origem_id, destino_id), resultado in zip(movimentos, resultados):
            print(f"Aluno {aluno_id} | {turmas[origem_id]} -> {turmas[destino_id]} | {resultado}")
            turmas_esperadas[aluno_id] = destino_id if resultado == "confirmada" else origem_id

        esperados = ["confirmada", "deadlock (40P01)" if reproduzir_erro else "confirmada"]
        if sorted(resultados) != esperados:
            raise SystemExit("As trocas concorrentes não produziram os resultados esperados.")
        conferir_estado(cursor, oficina_id, turmas, turmas_esperadas)

        if not reproduzir_erro:
            with transacao_de_demonstracao(esquema) as transacao:
                inscricao_id = inscrever_com_idempotencia(transacao, oficina_id, turma_b, 3, str(uuid4()))
                if inscricao_id is None:
                    raise SystemExit("Não foi possível preencher a última vaga da Turma B.")
            with transacao_de_demonstracao(esquema) as transacao:
                trocou = trocar_turma(transacao, oficina_id, 2, turma_a, turma_b)
                if trocou:
                    raise SystemExit("A troca para a turma lotada deveria ser recusada.")
            print("Aluno 2 | Turma A -> Turma B | recusada (turma de destino lotada)")
            turmas_esperadas[3] = turma_b
            conferir_estado(cursor, oficina_id, turmas, turmas_esperadas)


def main():
    parser = argparse.ArgumentParser(description="Demonstra trocas de turma concorrentes.")
    parser.add_argument("modo", choices=("erro", "corrigido"))
    args = parser.parse_args()

    load_dotenv(Path(__file__).with_name(".env"))
    try:
        demonstrar(args.modo == "erro")
    except BrokenBarrierError:
        raise SystemExit("As duas transações não chegaram ao ponto de sincronização.") from None
    except psycopg2.Error as erro:
        raise SystemExit(f"Erro ao demonstrar a troca de turma no PostgreSQL: {erro}") from None


if __name__ == "__main__":
    main()
