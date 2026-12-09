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

## Tarefa 2 — Controle de vagas

A simulação começa com 20 vagas na Turma A. Cada aluno tem seu próprio pedido, processado em uma transação separada. O programa roda até oito pedidos em paralelo, depois confere as inscrições e as vagas no PostgreSQL.

```powershell
& .\.venv\Scripts\python.exe .\estoque_vagas.py
```

O padrão é de 200 pedidos. O resultado esperado é **20 confirmadas, 180 recusadas e 0 vagas restantes**. Para testar primeiro a transição de vaga disponível para turma lotada, use `--pedidos 21`. Cada execução começa com um novo esquema de demonstração.

## Tarefa 3 — Idempotência dos reenvios

Cada solicitação recebe uma chave UUID antes do primeiro envio. A tabela `solicitacoes_inscricao` guarda os dados do pedido e seu resultado. Um reenvio com a mesma chave e os mesmos dados devolve o resultado original, seja uma confirmação com o mesmo ID de inscrição ou uma recusa. Reutilizar a chave com dados diferentes gera um erro.

```powershell
& .\.venv\Scripts\python.exe .\estoque_vagas.py --pedidos 200 --reenvios 40
```

Depois dos 200 pedidos originais, o programa reenvia 20 confirmações e 20 recusas. O teste compara cada resposta com a original e confere que os totais permanecem em **20 inscrições e 0 vagas restantes**. Para um teste menor, use `--pedidos 21 --reenvios 2`.

Em um banco existente, execute `init.sql` para criar a tabela nova e registrar as chaves das inscrições já confirmadas.

## Tarefa 4 — Troca de turma

A demonstração usa um esquema de teste com duas turmas de duas vagas, cada uma com um aluno inscrito. Duas conexões tentam trocar esses alunos de turma ao mesmo tempo.

```powershell
& .\.venv\Scripts\python.exe .\troca_de_turma.py erro
& .\.venv\Scripts\python.exe .\troca_de_turma.py corrigido
```

- **`erro`**. Cada conexão bloqueia a turma de origem e depois tenta bloquear a de destino. O PostgreSQL detecta o deadlock (`40P01`), desfaz uma transação e permite que a outra confirme.
- **`corrigido`**. As conexões bloqueiam as duas turmas com `ORDER BY id FOR UPDATE`. As duas trocas são confirmadas, com um aluno e uma vaga em cada turma. Em seguida, a Turma B é preenchida e uma nova tentativa é recusada. O aluno continua na Turma A e o estoque confere com as inscrições.

## Divisão do trabalho

✅ O teste da última vaga está concluído e serve de abertura para a demonstração do grupo.

| Responsável | Entrega | Como verificar |
| --- | --- | --- |
| Jefferson | ✅ **Concluída.** Controle de vagas com atualização do estoque e registro da inscrição na mesma transação. | Teste no PostgreSQL com 200 solicitações à Turma A: **20 inscrições confirmadas, 180 recusadas e 0 vagas restantes**. O teste de rollback confirmou que uma falha ao registrar a inscrição devolve a vaga. |
| Kaio | ✅ **Concluída.** Idempotência dos reenvios pela chave da solicitação. | Os 40 reenvios devolveram as respostas originais, com 20 confirmações e 20 recusas repetidas. Os totais permaneceram em **20 inscrições e 0 vagas restantes**. |
| Participante 3 | Troca de turma. Demonstrar o deadlock ao bloquear A e B em ordens opostas. Corrigir o bloqueio para seguir sempre a ordem dos IDs. | Executar trocas em duas sessões antes e depois da correção. Conferir as vagas e a turma de cada aluno após as trocas e após uma recusa por falta de vagas. |
| Participante 4 | Duas instâncias e SSI. Dividir a carga entre dois processos no mesmo banco e testar `SERIALIZABLE` com repetição da transação inteira em caso de `40001`, usando a mesma chave. | Comparar um e dois processos com 200 solicitações originais e 40 reenvios no total por execução. Conferir os totais e registrar separadamente as tentativas extras por falha de serialização. |

O controle de vagas fornece a operação que o tratamento de reenvios reutiliza. A troca de turma pode ser desenvolvida em paralelo. O teste com duas instâncias integra o controle de vagas e a idempotência.

Para fechar o trabalho, cada participante registra o comando, o resultado esperado e o resultado obtido na sua etapa. O grupo roda a demonstração completa a partir da `main` em um banco de teste e combina a ordem de apresentação seguindo a tabela.
