import argparse
import multiprocessing
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from uuid import uuid4

import psycopg2
from dotenv import load_dotenv
from psycopg2 import errors, sql

from ambiente_demo import esquema_de_demonstracao, transacao_de_demonstracao
from estoque_vagas import consultar_totais, selecionar_reenvios
from idempotencia import inscrever_com_idempotencia

ISOLAMENTOS = {"serializable": "SERIALIZABLE", "read-committed": "READ COMMITTED"}
LIMITE_DE_TENTATIVAS = 100


def solicitar_com_repeticao(esquema, isolamento, oficina_id, turma_id, pedido):
    """Repete a transação inteira, com a mesma chave, enquanto houver falha de serialização."""
    indice, aluno_id, chave = pedido
    tentativas_extras = 0
    while True:
        try:
            with transacao_de_demonstracao(esquema, isolamento) as cursor:
                inscricao_id = inscrever_com_idempotencia(cursor, oficina_id, turma_id, aluno_id, chave)
            return indice, inscricao_id, tentativas_extras
        except errors.SerializationFailure:
            # 40001: o PostgreSQL desfez a transação. Nada dela foi gravado, então
            # a solicitação inteira pode ser refeita com a mesma chave de idempotência.
            tentativas_extras += 1
            if tentativas_extras >= LIMITE_DE_TENTATIVAS:
                raise
            time.sleep(random.uniform(0, 0.002 * min(tentativas_extras, 10)))


def instancia(numero, nome_esquema, isolamento, oficina_id, turma_id, conexoes, entrada, saida):
    """Processo da aplicação: recebe lotes de pedidos até receber None."""
    load_dotenv(Path(__file__).with_name(".env"))
    solicitar = partial(
        solicitar_com_repeticao, sql.Identifier(nome_esquema), isolamento, oficina_id, turma_id
    )
    with ThreadPoolExecutor(max_workers=conexoes) as executor:
        while (lote := entrada.get()) is not None:
            try:
                saida.put((numero, os.getpid(), list(executor.map(solicitar, lote)), None))
            except Exception as error:  # repassa o erro para o processo principal não ficar esperando
                saida.put((numero, os.getpid(), [], f"{type(error).__name__}: {error}"))


def distribuir(instancias, saida, lotes):
    """Envia um lote a cada instância e devolve as respostas e os PIDs que as processaram."""
    for (_, entrada), lote in zip(instancias, lotes):
        entrada.put(lote)
    respostas, pids = [], set()
    for _ in instancias:
        numero, pid, resultado, erro = saida.get()
        if erro:
            raise SystemExit(f"A instância {numero + 1} falhou: {erro}")
        respostas.extend(resultado)
        pids.add(pid)
    return sorted(respostas), pids


def simular(processos, pedidos, reenvios, conexoes, isolamento):
    contexto = multiprocessing.get_context("spawn")
    with esquema_de_demonstracao() as (esquema, cursor):
        cursor.execute("SELECT oficina_id, id, vagas_disponiveis FROM turmas WHERE nome = 'Turma A'")
        oficina_id, turma_id, vagas_iniciais = cursor.fetchone()

        saida = contexto.Queue()
        instancias = []
        for numero in range(processos):
            entrada = contexto.Queue()
            processo = contexto.Process(
                target=instancia,
                args=(
                    numero,
                    esquema.strings[0],
                    isolamento,
                    oficina_id,
                    turma_id,
                    conexoes // processos,
                    entrada,
                    saida,
                ),
            )
            processo.start()
            instancias.append((processo, entrada))

        try:
            originais = [(indice, indice + 1, str(uuid4())) for indice in range(pedidos)]
            inicio = time.perf_counter()
            # Os pedidos se alternam entre as instâncias, como em um balanceador round-robin.
            respostas, pids = distribuir(
                instancias, saida, [originais[n::processos] for n in range(processos)]
            )
            tempo_originais = time.perf_counter() - inicio
            resultados = [inscricao_id for _, inscricao_id, _ in respostas]
            extras_originais = sum(extras for _, _, extras in respostas)
            vagas_restantes, registradas = consultar_totais(cursor, turma_id)

            # Cada reenvio vai para a instância seguinte à que recebeu o pedido original.
            selecionados = selecionar_reenvios(resultados, reenvios)
            lotes = [[] for _ in range(processos)]
            for indice in selecionados:
                lotes[(indice + 1) % processos].append(originais[indice])
            inicio = time.perf_counter()
            repetidas, pids_reenvio = distribuir(instancias, saida, lotes)
            tempo_reenvios = time.perf_counter() - inicio
            extras_reenvios = sum(extras for _, _, extras in repetidas)
            vagas_apos_reenvios, inscricoes_apos_reenvios = consultar_totais(cursor, turma_id)
        finally:
            for processo, entrada in instancias:
                entrada.put(None)
            for processo, _ in instancias:
                processo.join()

    confirmadas = sum(resultado is not None for resultado in resultados)
    esperadas = min(pedidos, vagas_iniciais)
    if (confirmadas, registradas, vagas_restantes) != (esperadas, esperadas, vagas_iniciais - esperadas):
        raise SystemExit("Os totais da simulação não correspondem às vagas e inscrições no banco.")
    if any(inscricao_id != resultados[indice] for indice, inscricao_id, _ in repetidas):
        raise SystemExit("Um reenvio devolveu uma resposta diferente da tentativa original.")
    if (vagas_apos_reenvios, inscricoes_apos_reenvios) != (vagas_restantes, registradas):
        raise SystemExit("Os reenvios alteraram o total de inscrições ou de vagas.")
    if len(pids | pids_reenvio) != processos:
        raise SystemExit("Os pedidos não foram divididos entre os processos esperados.")

    return {
        "processos": processos,
        "pids": sorted(pids | pids_reenvio),
        "confirmadas": confirmadas,
        "recusadas": pedidos - confirmadas,
        "inscricoes": inscricoes_apos_reenvios,
        "vagas": vagas_apos_reenvios,
        "reenvios": len(selecionados),
        "confirmacoes_repetidas": sum(r is not None for _, r, _ in repetidas),
        "extras_originais": extras_originais,
        "extras_reenvios": extras_reenvios,
        "tempo": tempo_originais + tempo_reenvios,
    }


def imprimir(resultado, pedidos):
    print(f"\n{resultado['processos']} processo(s) | PIDs: {', '.join(map(str, resultado['pids']))}")
    print(f"Pedidos: {pedidos} | Confirmadas: {resultado['confirmadas']} | Recusadas: {resultado['recusadas']}")
    print(
        f"Reenvios: {resultado['reenvios']} | Confirmações repetidas: {resultado['confirmacoes_repetidas']} | "
        f"Recusas repetidas: {resultado['reenvios'] - resultado['confirmacoes_repetidas']}"
    )
    print(f"No banco: {resultado['inscricoes']} inscrições | {resultado['vagas']} vagas restantes")
    print(
        f"Tentativas extras por 40001: {resultado['extras_originais']} nos pedidos originais | "
        f"{resultado['extras_reenvios']} nos reenvios"
    )
    print(f"Tempo: {resultado['tempo']:.2f} s")


def main():
    parser = argparse.ArgumentParser(
        description="Divide as inscrições entre processos da aplicação no mesmo PostgreSQL."
    )
    parser.add_argument("--processos", type=int, choices=(1, 2), help="roda só com 1 ou 2 processos")
    parser.add_argument("--pedidos", type=int, default=200, help="pedidos originais (padrão: 200)")
    parser.add_argument("--reenvios", type=int, default=40, help="reenvios no total (padrão: 40)")
    parser.add_argument("--conexoes", type=int, default=8, help="conexões simultâneas no total (padrão: 8)")
    parser.add_argument("--isolamento", choices=ISOLAMENTOS, default="serializable")
    args = parser.parse_args()
    if args.pedidos < 1:
        parser.error("--pedidos deve ser maior que zero")
    if not 0 <= args.reenvios <= args.pedidos:
        parser.error("--reenvios deve estar entre zero e a quantidade de pedidos")
    if args.conexoes < 2 or args.conexoes % 2:
        parser.error("--conexoes deve ser um número par, para dividir igualmente entre dois processos")

    load_dotenv(Path(__file__).with_name(".env"))
    isolamento = ISOLAMENTOS[args.isolamento]
    print(f"Isolamento: {isolamento} | Conexões simultâneas no total: {args.conexoes}")
    try:
        for processos in [args.processos] if args.processos else [1, 2]:
            imprimir(simular(processos, args.pedidos, args.reenvios, args.conexoes, isolamento), args.pedidos)
    except psycopg2.Error as error:
        raise SystemExit(f"Erro ao simular os pedidos no PostgreSQL: {error}") from None


if __name__ == "__main__":
    main()
