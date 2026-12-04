def registrar_inscricao(cursor, oficina_id, turma_id, aluno_id, chave_idempotencia):
    cursor.execute(
        """
        INSERT INTO inscricoes (oficina_id, turma_id, aluno_id, chave_idempotencia)
        VALUES (%s, %s, %s, %s)
        RETURNING id
        """,
        (oficina_id, turma_id, aluno_id, chave_idempotencia),
    )
    (inscricao_id,) = cursor.fetchone()
    return inscricao_id


def inscrever_aluno(cursor, oficina_id, turma_id, aluno_id, chave_idempotencia):
    """Reserva e registra na transação aberta, ou retorna None se a reserva falhar."""
    cursor.execute(
        """
        UPDATE turmas
        SET vagas_disponiveis = vagas_disponiveis - 1
        WHERE oficina_id = %s AND id = %s AND vagas_disponiveis > 0
        RETURNING id
        """,
        (oficina_id, turma_id),
    )
    if cursor.fetchone() is None:
        return None

    return registrar_inscricao(cursor, oficina_id, turma_id, aluno_id, chave_idempotencia)
