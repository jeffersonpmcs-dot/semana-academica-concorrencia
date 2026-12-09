import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from uuid import uuid4

import psycopg2
from dotenv import load_dotenv

from ambiente_demo import esquema_de_demonstracao, transacao_de_demonstracao
from idempotencia import inscrever_com_idempotencia


def solicitar_vaga(esquema, oficina_id, turma_id, pedido):
    aluno_id, chave = pedido
    with transacao_de_demonstracao(esquema) as cursor:
        return inscrever_com_idempotencia(cursor, oficina_id, turma_id, aluno_id, chave)


def consultar_totais(cursor, turma_id):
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
    return cursor.fetchone()


def selecionar_reenvios(resultados, quantidade):
    confirmados = [indice for indice, resultado in enumerate(resultados) if resultado is not None]
    recusados = [indice for indice, resultado in enumerate(resultados) if resultado is None]
    metade_confirmada = min(len(confirmados), (quantidade + 1) // 2)
    quantidade_recusada = min(len(recusados), quantidade - metade_confirmada)
    return confirmados[: quantidade - quantidade_recusada] + recusados[:quantidade_recusada]


def simular_pedidos(pedidos, reenvios=0):
    with esquema_de_demonstracao() as (esquema, cursor):
        cursor.execute("SELECT oficina_id, id, vagas_disponiveis FROM turmas WHERE nome = 'Turma A'")
        oficina_id, turma_id, vagas_iniciais = cursor.fetchone()

        originais = [(aluno, str(uuid4())) for aluno in range(1, pedidos + 1)]
        solicitar = partial(solicitar_vaga, esquema, oficina_id, turma_id)
        with ThreadPoolExecutor(max_workers=8) as executor:
            resultados = list(executor.map(solicitar, originais))
            vagas_restantes, registradas = consultar_totais(cursor, turma_id)
            selecionados = selecionar_reenvios(resultados, reenvios)
            repetidos = list(executor.map(solicitar, (originais[indice] for indice in selecionados)))
        vagas_apos_reenvios, inscricoes_apos_reenvios = consultar_totais(cursor, turma_id)

    confirmadas = sum(resultado is not None for resultado in resultados)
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

    if reenvios:
        respostas_esperadas = [resultados[indice] for indice in selecionados]
        if repetidos != respostas_esperadas:
            raise SystemExit("Um reenvio devolveu uma resposta diferente da tentativa original.")
        if (vagas_apos_reenvios, inscricoes_apos_reenvios) != (vagas_restantes, registradas):
            raise SystemExit("Os reenvios alteraram o total de inscrições ou de vagas.")
        confirmadas_repetidas = sum(resultado is not None for resultado in repetidos)
        print(
            f"Reenvios: {reenvios} | Confirmações repetidas: {confirmadas_repetidas} | "
            f"Recusas repetidas: {reenvios - confirmadas_repetidas}"
        )
        print(
            f"Após os reenvios: {inscricoes_apos_reenvios} inscrições | "
            f"{vagas_apos_reenvios} vagas restantes"
        )


def main():
    parser = argparse.ArgumentParser(description="Simula pedidos concorrentes pelas vagas da Turma A.")
    parser.add_argument("--pedidos", type=int, default=200, help="quantidade de alunos (padrão: 200)")
    parser.add_argument("--reenvios", type=int, default=0, help="quantidade de pedidos para reenviar")
    args = parser.parse_args()
    if args.pedidos < 1:
        parser.error("--pedidos deve ser maior que zero")
    if not 0 <= args.reenvios <= args.pedidos:
        parser.error("--reenvios deve estar entre zero e a quantidade de pedidos")

    load_dotenv(Path(__file__).with_name(".env"))
    try:
        simular_pedidos(args.pedidos, args.reenvios)
    except psycopg2.Error as error:
        raise SystemExit(f"Erro ao simular os pedidos no PostgreSQL: {error}") from None


if __name__ == "__main__":
    main()
