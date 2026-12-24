# Portal de autenticação e consentimento (preview)

Portal estático separado do aplicativo Windows. O usuário entra com a senha da própria
conta no Supabase Auth deste projeto ou, com SMTP configurado, com um código por e-mail; o Mission Control não pede senhas de ChatGPT,
Claude ou Codex nem implementa um banco de senhas. O formulário usa sessão Supabase em
memória, sem persistência em localStorage, sem detecção automática de sessão na URL e
sem redirecionamento automático do SDK ao aprovar/recusar.

## Preparação (não é uma implantação)

1. Em um projeto Supabase exclusivo habilite Email/OTP com confirmação, Auth OAuth
   2.1 Server e o hook de claims da migração Mission Control. Use templates de e-mail
   com `{{ .Token }}`; configure código numérico entre 6 e 10 dígitos. Configure
   limites de tentativas/expiração e SMTP próprio (o SMTP padrão tem restrições para
   usuários externos). O portal adiciona espera de 60 s e 5 tentativas locais por
   código **apenas como proteção complementar**, não como controle de servidor.
   Valide os controles Auth antes de qualquer lançamento público.
2. Registre explicitamente os clientes OAuth autorizados (ChatGPT/Claude, conforme
   exigência de cada plataforma) com callbacks HTTPS exatos e sem query string.
   Não habilite registro dinâmico indiscriminado. Use o mesmo ID e plataforma na
   allowlist do banco, gateway e portal. O portal rejeita escopos desconhecidos
   (os rótulos de escopo OIDC não substituem as permissões de escrita do MCP).
3. Em `cloud/consent`, copie `config.example.json` para `config.local.json` e edite:
   - `supabaseUrl`: origem HTTPS do projeto (ex. https://[referência].supabase.co).
   - `publishableKey`: chave **pública** `sb_publishable_...`. Não use JWT legado,
     service-role, secret key, client secret nem token de sessão.
   - `gatewayOrigin`: origem HTTPS do gateway sem caminho.
   - `clients`: lista de objetos `{"id":"UUID real", "provider":"chatgpt" ou
     "claude", "redirectUris":["https://callback-oficial/..."]}`. O ID é o UUID do
     cliente OAuth registrado no Supabase, não um ID inventado.
   O arquivo local é ignorado pelo Git. A configuração pública compilada contém
   apenas dados públicos; não coloque segredos nela.
4. Instale SDK fixado no `package.json`, gere e revise o lockfile e as dependências
   (`npm install --ignore-scripts`, `npm audit`, `npm test`, `npm run build` com Node
   22+). O build copia a distribuição UMD do SDK para o próprio site, sem CDN ou
   JavaScript de terceiros em runtime, e exige a licença no pacote. Se a estrutura
   do pacote mudou, revise o build, não desabilite a verificação de versão.
5. Hospede apenas `dist/` em HTTPS, de preferência com origem própria e com o
   `index.html` acessível em `/oauth/consent/` ou na raiz. Caso use caminho no
   mesmo domínio do gateway, garanta que todos os assets relativos estejam
   disponíveis no mesmo diretório e a barra final faça parte da URL.
   Configure o **Site URL** e **Authorization Path** de Supabase para a URL real
   da página, com a barra final se necessária. Configure CORS do gateway para
   aceitar somente a origem real do portal. O arquivo `_headers` é destinado a
   hosts estáticos que o suportam; se hospedado de outra forma, replique os
   cabeçalhos HTTP (CSP com `frame-ancestors 'none'`, X-Frame-Options,
   Referrer-Policy, Cache-Control e X-Content-Type-Options). Não publique
   `index.html` de origem sem executar build.
6. Teste autenticação, confirmação de e-mail, expiração de código, limites de
   tentativas, autorizar/recusar a partir dos clientes reais, revogação,
   redirecionamento e isolamento de duas contas. O fluxo atual **não foi
   executado contra um projeto Supabase real**.

## Interface e privacidade

- A página de autorização mostra o cliente conhecido, a conta e os escopos reais
  devolvidos pelo Auth e exige clique explícito. Um consentimento anterior pode
  produzir uma URL de retorno; ainda exigimos confirmação para retornar. O JS
  usa `skipBrowserRedirect: true` e valida URI exata permitida, resultado OAuth
  único e ausência de fragmento/credenciais antes de navegar ao cliente.
- O ID de autorização é mantido apenas em memória; recarregar a página no meio
  do fluxo exige reiniciar a solicitação na plataforma. Não há acesso ao
  histórico da conta nem leitura de conversas pelo portal.
- Para gerar credencial de desktop, abra a página sem `authorization_id` e entre
  com o e-mail da mesma conta que aprovou o cliente. Enviamos somente o JWT da
  sessão em Authorization Bearer ao gateway, nunca e-mail, OTP ou senha.
  `POST /v1/reader` devolve `{reader_token,token_id,tenant_id}`.
  `DELETE /v1/reader` recebe `{"token_id":"24 hex"}` e devolve
  `{"revoked":true|false}`. O gateway exige uma sessão first-party válida.
- O token de leitura é apresentado uma única vez; não é armazenado no navegador.
  Copiar é ação explícita do usuário. O token deve ser salvo apenas no aplicativo
  Windows (DPAPI) ou no gerenciador seguro. O identificador público permite
  revogação posterior. A revogação não elimina dados locais.
- O painel apresenta as autorizações OAuth conhecidas e permite revogá-las
  separadamente. Um JWT já emitido pode continuar válido até expirar; validar
  a latência de revogação é obrigatório antes da produção.
- Encerrar a sessão de login não revoga automaticamente credenciais de leitura
  existentes nem consentimentos OAuth.

## Validação offline

`npm test` usa apenas Node (nenhuma dependência externa necessária) e testa
configuração pública, identificação do usuário/cliente/desvio de callback,
escopos, parâmetros indevidos de redirecionamento, formato da credencial,
origem HTTPS e as chamadas de geração/revogação simuladas. O SDK não foi
instalado neste ambiente por falta de acesso à registry npm; assim o build
com pacote real, a tela no browser e a integração Auth exigem validação online.

Referências oficiais:
- https://supabase.com/docs/guides/auth/oauth-server/getting-started
- https://supabase.com/docs/reference/javascript/oauth-server-getauthorizationdetails
- https://supabase.com/docs/reference/javascript/oauth-server-approveauthorization
- https://supabase.com/docs/reference/javascript/auth-signinwithotp
- https://supabase.com/docs/reference/javascript/auth-verifyotp
- https://supabase.com/docs/guides/auth/auth-email-templates
