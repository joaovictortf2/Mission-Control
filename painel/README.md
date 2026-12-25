# Painel Mission Control

Um painel em estilo retrô, dentro do Claude, para acompanhar os agentes de todas as suas conversas de trabalho.

- **Escritórios:** cada projeto ativo, com os agentes, as tarefas e o progresso.
- **Perguntas:** o que os agentes precisam que você decida, com opções A, B e C, separadas por conversa.
- **Respostas na hora:** você responde no painel e a conversa do agente acorda.
- **Balão:** fale com um agente sem sair do painel.

Para instalar, veja [INSTALAR.md](INSTALAR.md).

## Dados e limite de uso
- Cada pessoa tem o próprio painel e os próprios dados, guardados no artefato dela. Não há servidor deste projeto.
- Olhar o painel não gasta o limite do Claude. Gastam: os registros que os agentes fazem, as respostas e mensagens que acordam uma conversa e os pedidos feitos pelo próprio painel.
- Não grave senhas nem dados pessoais.
- Um painel que usa conectores não pode ter link público. Para mostrar a alguém, instale outro.

## Limites conhecidos
- O painel só acorda conversas que já criaram a campainha. As antigas precisam que você cole um texto uma única vez.
- A porcentagem é informada pelo agente. Sem ela, o painel mostra "% não informada".

Projeto independente, sem ligação com a Anthropic. Licença [MIT](../LICENSE).
