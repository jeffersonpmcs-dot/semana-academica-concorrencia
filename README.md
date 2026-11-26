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

## Próximas tarefas do grupo

| Tarefa | Como verificar |
| --- | --- |
| Implementar a disputa pela última vaga | A versão inicial deve reproduzir o erro com dois clientes. Na versão corrigida, o sistema deve confirmar apenas um deles. |
| Implementar o controle de estoque de vagas | Atualizar as vagas disponíveis e registrar a inscrição na mesma transação. Em 200 solicitações de alunos diferentes para a Turma A, com 20 vagas, o resultado esperado é 20 inscrições e 180 recusas. |
| Tratar reenvios | Reutilizar a mesma chave em cada reenvio. Os 40 reenvios devem preservar o total de inscrições e vagas. |
| Testar troca de turma | Reproduzir o deadlock em duas sessões, bloqueando A e B em ordens opostas. Depois bloquear as duas turmas sempre pela ordem dos IDs. |
| Simular duas instâncias | Rodar dois processos conectados ao mesmo banco e comparar o resultado com a execução em um processo. |
