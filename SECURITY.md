# Mission Control -- seguranca da ponte de nuvem (preview)

A ponte experimental recebe somente estados explicitamente enviados por uma
conversa autorizada: identificador, titulo, agentes, tarefas e atividades
resumidas. Nao busca a conta do ChatGPT/Claude nem le conversas de outras
pessoas. Nao exponha o banco de dados do aplicativo Windows.

## Fronteiras de confianca

- O desktop inicia a conexao para um endereco HTTPS escolhido pelo usuario.
- O relay separa credenciais de leitura e escrita; a credencial da conversa
  nao deve permitir ler estados de outros agentes nem receber dados locais.
- A identidade do locatario vem da credencial validada, nunca de um campo
  enviado pelo agente. Nao use IDs de projeto como autorizacao.
- SQLite nao tem RLS nativa. O preview usa bancos fisicamente separados
  por locatario no relay. Se migrarmos para PostgreSQL, habilitar e forcar
  RLS, usar papel de aplicacao sem BYPASSRLS e testar SELECT/INSERT/UPDATE/DELETE
  entre locatarios antes de publicar.
- Nao ha cadastro publico por senha neste preview. Chaves aleatorias de alta
  entropia devem ser revogaveis e armazenadas apenas como verificadores no
  relay. Se senhas forem adicionadas posteriormente, usar um provedor de
  identidade ou Argon2id com salt unico, nunca criptografia reversivel ou
  texto puro.

## Condicoes para liberar em producao

1. Provedor de identidade OAuth 2.1/OIDC, validacao de emissor, audiencia,
   recurso, expiracao e escopos, vinculacao de conta/locatario pelo servidor.
   Nao usar tokens de sessao do ChatGPT, cookies ou credenciais da conta.
2. HTTPS real, proxy com limites de corpo/conexoes/tempo e rate limiting;
   segredo e armazenamento privado sob conta de servico sem privilegios.
   Nao expor o servidor HTTP de desenvolvimento diretamente.
3. Limites de retencao e cotas por locatario, revogacao, rotacao e backup
   criptografado. Os estados resumidos podem conter informacoes pessoais:
   nao registrar payloads, cabecalhos Authorization nem chaves em logs.
4. Auditoria independente, testes contra acesso entre locatarios, replay
   e exaustao de recursos, testes de falhas e de restauracao.
5. Validacao ponta a ponta com ChatGPT Free e Plus e Claude em contas
   autorizadas. Plugins publicos remotos protegidos exigem OAuth e revisao
   da plataforma; tokens Bearer fixos sao apenas para piloto privado.

## Reporte de vulnerabilidades

Nao publique segredos em issues, commits, screenshots ou logs. Use uma
comunicacao privada com o mantenedor para relatar uma vulnerabilidade,
com passos de reproducao sem dados reais.

Referencias: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html
e https://developers.openai.com/plugins/deploy/submission .
