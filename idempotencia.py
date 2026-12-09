from inscricoes import inscrever_aluno


def inscrever_com_idempotencia(cursor, oficina_id, turma_id, aluno_id, chave):
    """Processa uma chave uma vez na transação do cursor e preserva a resposta."""
    pedido = (oficina_id, turma_id, aluno_id)
    cursor.execute(
        """
        INSERT INTO solicitacoes_inscricao (chave_idempotencia, oficina_id, turma_id, aluno_id)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (chave_idempotencia) DO NOTHING
        RETURNING chave_idempotencia
        """,
        (chave, *pedido),
    )
    if cursor.fetchone() is None:
        # Um novo SELECT vê o resultado confirmado pela outra transação em READ COMMITTED.
        cursor.execute(
            """
            SELECT oficina_id, turma_id, aluno_id, inscricao_id
            FROM solicitacoes_inscricao
            WHERE chave_idempotencia = %s
            """,
            (chave,),
        )
        oficina_original, turma_original, aluno_original, inscricao_id = cursor.fetchone()
        if (oficina_original, turma_original, aluno_original) != pedido:
            raise ValueError("A chave de idempotência já pertence a outra solicitação.")
        return inscricao_id

    # A chave, a inscrição e o desconto da vaga são confirmados na mesma transação.
    inscricao_id = inscrever_aluno(cursor, *pedido, chave)
    cursor.execute(
        "UPDATE solicitacoes_inscricao SET inscricao_id = %s WHERE chave_idempotencia = %s",
        (inscricao_id, chave),
    )
    return inscricao_id
