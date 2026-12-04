# Semana Acadêmica — Controle de Concorrência

Projeto inicial do Grupo 6 de Banco de Dados II. A proposta é simular a abertura de inscrições para a Turma A de uma oficina com 20 vagas, com 200 solicitações de alunos e 40 reenvios. A etapa distribuída usará dois processos da aplicação conectados ao mesmo PostgreSQL.

## Rodar a base no Windows

Pré-requisitos: Python 3.10 ou superior e PostgreSQL em execução.

1. Crie um banco dedicado chamado `semana_academica`. No pgAdmin, abra o Query Tool desse banco e execute `init.sql` para criar as tabelas e cadastrar duas turmas de demonstração.
2. Abra o PowerShell na pasta do projeto e execute:

```powershell
Copy-Item .env.example .env
notepad .env
```

3. Em `.env`, informe o usuário e a senha do seu PostgreSQL. Depois execute:

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe .\app.py
```

O programa lista as duas turmas e suas vagas. Se você usou o ambiente virtual do exemplo anterior em `$env:USERPROFILE\.venv`, já tem as duas dependências. Nesse caso, execute `& "$env:USERPROFILE\.venv\Scripts\python.exe" .\app.py` da pasta do projeto.

## Tarefa 1 — Disputa pela última vaga

Cada execução cria um esquema de teste no banco configurado no `.env`, reutiliza o `init.sql` e deixa a Turma A com uma vaga. Dois alunos tentam se inscrever por conexões separadas. O esquema é removido ao terminar. O usuário do PostgreSQL precisa ter permissão para criar esquemas nesse banco.

1. Reproduza o erro:

   ```powershell
   & .\.venv\Scripts\python.exe .\disputa_ultima_vaga.py erro
   ```

   Os dois alunos leem `1` vaga antes de qualquer atualização. Cada um grava `0` com base na leitura anterior e registra uma inscrição. Resultado esperado: **2 inscrições e 0 vagas restantes**.

2. Rode a versão corrigida:

   ```powershell
   & .\.venv\Scripts\python.exe .\disputa_ultima_vaga.py corrigido
   ```

   O `UPDATE` só desconta a vaga se `vagas_disponiveis > 0`. Depois que a primeira transação confirma, o PostgreSQL reavalia a condição para a segunda e ela encontra a turma lotada. O `RETURNING` indica se uma linha foi atualizada. A reserva e a inscrição são confirmadas na mesma transação. Resultado esperado: **1 inscrição e 0 vagas restantes**. Qual aluno consegue a vaga pode variar.

## Próximas tarefas do grupo

| Tarefa | Como verificar |
| --- | --- |
| Implementar o controle de estoque de vagas | Atualizar as vagas disponíveis e registrar a inscrição na mesma transação. Em 200 solicitações de alunos diferentes para a Turma A, com 20 vagas, o resultado esperado é 20 inscrições e 180 recusas. |
| Tratar reenvios | Reutilizar a mesma chave em cada reenvio. Os 40 reenvios devem preservar o total de inscrições e vagas. |
| Testar troca de turma | Reproduzir o deadlock em duas sessões, bloqueando A e B em ordens opostas. Depois bloquear as duas turmas sempre pela ordem dos IDs. |
| Simular duas instâncias | Rodar dois processos conectados ao mesmo banco e comparar o resultado com a execução em um processo. |
