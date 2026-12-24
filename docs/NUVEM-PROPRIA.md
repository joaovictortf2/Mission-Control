# Mission Control — configure sua própria nuvem

O Mission Control é distribuído como código e aplicativo Windows, não como um serviço de nuvem compartilhado. Para sincronizar conversas de ChatGPT/Claude na nuvem, **cada instalador/operador é responsável por criar e administrar seu próprio banco Supabase e sua própria hospedagem HTTPS**. O aplicativo local continua independente; sem infraestrutura e credenciais válidas, a sincronização remota permanece desativada.

> Estado: preview de desenvolvimento. A versão estável 1.10.2 ainda não contém esse fluxo completo. Não há conector público aprovado, nem garantia de acesso em contas Free ou Plus. O guia prepara a integração; não substitui a homologação de ponta a ponta.

## 1. Pré-requisitos

- Windows, Python 3.10+ e o código da branch `cloud-sync-preview` (baixe o ZIP da branch ou clone o repositório).
- Sua própria conta [Supabase Cloud](https://supabase.com/dashboard), sua própria conta [Cloudflare](https://dash.cloudflare.com/) e [Node.js 22+](https://nodejs.org/).
- Comece pelos planos gratuitos, confira cotas e não ative complementos pagos sem querer. A hospedagem, o banco e o envio de e-mail são responsabilidade do operador. O fluxo não chama APIs pagas de modelos por conta própria.
- O gateway atual foi preparado especificamente para Supabase Cloud (`*.supabase.co`) e Cloudflare Workers. Outros bancos ou serviços exigem adaptação e testes; não basta informar uma conexão PostgreSQL genérica.

## 2. Banco de dados no Supabase

1. Crie um projeto exclusivo, por exemplo `Mission Control`, na sua organização. Não use o banco de outro sistema. Escolha região e senha de administração próprias; guarde a senha no seu gerenciador de senhas.
2. Em **SQL Editor → New query**, cole e execute o conteúdo de `supabase/migrations/20261224000100_mission_control.sql` uma única vez. O projeto deve estar vazio.
3. Em **Settings → Data API**, deixe o schema `mc_private` fora de Exposed schemas. Mantenha as seis tabelas privadas com RLS e sem grants diretos para `anon`/`authenticated`. Não desative as políticas para corrigir erros.
4. Em **Settings → API Keys**, copie a URL do projeto e somente a chave pública `sb_publishable_...`. Nunca forneça `service_role`, `sb_secret_...`, senha do banco ou token administrativo ao aplicativo Windows ou ao navegador.
5. Em **Authentication → Sign In / Providers**, habilite e-mail com confirmação e não habilite autenticação anônima. Configure expiração e limites de login/OTP (verifique os menus Rate Limits e Emails). No template de autenticação por e-mail utilize `{{ .Token }}` (código numérico de 6 a 10 dígitos). Para usuários fora da equipe do projeto, configure SMTP próprio. O portal usa OTP e não solicita senha do ChatGPT/Claude.
6. Em **Authentication → Auth Hooks**, habilite o **Custom Access Token Hook** como função PostgreSQL `public.mc_access_token_hook`. Use chaves de assinatura JWT assimétricas; mantenha o OAuth e o cadastro externo fechados até concluir o portal e a lista de clientes.

Valide a migração com `supabase/tests/mission_control_security.sql` em ambiente descartável. Ela termina em rollback. Se o editor gerenciado negar `SET LOCAL ROLE supabase_auth_admin`, verifique as concessões a esse papel separadamente e teste a lógica em uma transação como proprietário. Isso não substitui validar a emissão real de tokens e o isolamento entre contas.

## 3. Hospedagem da API HTTPS (Cloudflare Workers)

Em um PowerShell aberto na pasta do código, execute:

```powershell
cd cloud\worker
Copy-Item wrangler.example.toml wrangler.toml
npx wrangler@4 login
```

Edite o `wrangler.toml` local. Ele está ignorado pelo Git. Escolha um nome de Worker próprio. No primeiro deploy é esperado que o gateway recuse solicitações (HTTP 503) enquanto as configurações OAuth e a credencial de gateway estiverem ausentes. Não use o deploy automático do repositório original para sua infraestrutura; se quiser CI, faça um fork próprio e configure apenas o seu Worker.

| Campo | Valor a preencher |
|---|---|
| `name` | Nome do **seu** Worker |
| `PUBLIC_ORIGIN` | Origem HTTPS do Worker, sem `/mcp` nem barra final |
| `SUPABASE_URL` | `https://SEU-PROJETO.supabase.co` |
| `SUPABASE_PUBLISHABLE_KEY` | Sua chave pública `sb_publishable_...` |
| `CONSENT_ORIGIN` | Origem HTTPS do seu portal de consentimento |
| `MCP_ORIGINS` | Array JSON de origens HTTPS verificados dos clientes, ou `[]` se não houver Origin nos pedidos servidor-a-servidor |
| `OAUTH_CLIENTS` | Objeto JSON com UUID real de cada cliente OAuth e plataforma (`chatgpt` / `claude`), inicialmente `{}` |

Preserve `IP_LIMIT` e `CREDENTIAL_LIMIT` do modelo. Não habilite logging de cabeçalhos, payloads ou credenciais. Execute `npx wrangler@4 deploy` para criar/atualizar o seu Worker no plano escolhido; confirme a origem HTTPS no painel. Atualize a configuração com essa origem exata. Não avance para uso real até todas as etapas de autenticação passarem.

### Credencial privada do gateway

Gere em seu gerenciador de segredos 32 bytes aleatórios, convertidos para base64url sem padding (43 caracteres). Calcule o SHA-256 do texto ASCII sem quebra de linha em ambiente local seguro. Armazene a chave somente no seu Worker, em **Settings → Variables and secrets → Add → Secret**, com o nome `MC_GATEWAY_KEY`, ou execute `npx wrangler@4 secret put MC_GATEWAY_KEY` e cole o valor no prompt. Não coloque a chave no arquivo TOML, em chat, no GitHub ou no desktop.

No SQL Editor, substitua apenas o placeholder pelo digest hexadecimal de 64 caracteres (não pelo segredo):

```sql
insert into mc_private.gateway_keys(digest)
values (decode('<SHA256_HEX_DO_GATEWAY>', 'hex'));
```

Veja [detalhes e rotação da credencial](../supabase/README.md). O Worker autentica todas as rotas de dados; a descoberta OAuth publica apenas metadados. O segredo e o hash não devem ser compartilhados com outros operadores.

## 4. OAuth e portal de consentimento próprio

O portal e o gateway são dois componentes. Escolha uma hospedagem estática HTTPS separada (por exemplo, Cloudflare Pages, dentro da sua conta). Defina a origem real do portal e seu caminho `/oauth/consent/` antes de cadastrar os clientes. Em **Authentication → URL Configuration**, use a origem real como Site URL; em **OAuth Server**, configure o Authorization Path `/oauth/consent/` e habilite OAuth 2.1 quando a página puder ser instalada. Não habilite registro dinâmico aberto.

Em **OAuth Apps**, registre somente os clientes que a plataforma realmente oferecer, usando o tipo público/PKCE S256 quando compatível e callbacks HTTPS exatos fornecidos pela integração oficial. O build do portal exige ao menos um cliente real. Não invente IDs ou callbacks. O mesmo UUID precisa estar nas três allowlists: banco, gateway e portal. Para cada cliente, execute um INSERT com os valores reais:

```sql
insert into mc_private.oauth_clients(client_id, platform, resource_uri)
values ('<UUID_REAL_DO_CLIENTE>', '<chatgpt_OU_claude>', 'https://<SEU-WORKER>/mcp');
```

Em `cloud/worker/wrangler.toml`, configure `OAUTH_CLIENTS` com os UUIDs autorizados (JSON), `MCP_ORIGINS` com origens exatas se necessário e `CONSENT_ORIGIN` com a origem real do portal; reimplante o Worker sem substituir o secret. Não aceite `*` para CORS.

No PowerShell, volte à raiz do código e prepare o portal:

```powershell
cd cloud\consent
Copy-Item config.example.json config.local.json
npm install --ignore-scripts
npm audit
npm test
```

Edite `config.local.json`: informe `supabaseUrl`, `publishableKey`, `gatewayOrigin` e `clients` (cada objeto tem `id`, `provider` e `redirectUris`, conforme [manual do portal](../cloud/consent/README.md)). Nunca coloque secrets nesse JSON. Revise dependências e o resultado da auditoria; não ignore falha no build ou de segurança. Depois execute `npm run build`. O SDK é hospedado no próprio pacote compilado.

Publique somente o conteúdo de `dist/`, mantendo os arquivos relativos juntos. Para configurar o caminho de consentimento acima, organize uma raiz estática contendo `_headers` no nível raiz e os demais arquivos de `dist/` em `oauth/consent/` (incluindo `vendor/`), e faça upload desse diretório pelo painel **Workers & Pages → Create application → Pages → Direct Upload**. Use o URL HTTPS real que sua hospedagem fornecer e confira os cabeçalhos CSP, `frame-ancestors 'none'`, `Cache-Control: no-store`, `Referrer-Policy` e `X-Content-Type-Options`. Se a origem real mudar, atualize a configuração do Worker, do Supabase e, quando necessário, reconstrua o portal. Não publique o código-fonte do portal sem o build.

### Alternativa mais simples: portal e gateway no mesmo Worker

Com `cloud/consent/config.local.json` preenchido (`gatewayOrigin` igual ao endereço do seu Worker) e as dependências instaladas, execute na raiz do código:

```powershell
node cloud/montar.mjs ..\minha-nuvem nome-do-worker
```

A pasta gerada contém o gateway, o portal em `/oauth/consent/`, os cabeçalhos de segurança e o `wrangler.toml` preenchido somente com valores públicos. Publique-a com `npx wrangler@4 deploy` ou por um repositório **privado** seu ligado ao Cloudflare. O segredo `MC_GATEWAY_KEY` continua sendo cadastrado apenas nos segredos do Worker. Use a mesma origem como Site URL no Supabase.

### Contas por convite e login com Google

Depois da primeira migração, crie o seu usuário e execute `supabase/migrations/20261224000200_accounts_and_pairing.sql` uma única vez. O usuário mais antigo do projeto vira o responsável; confira o resultado antes de continuar. Ative o provedor **Google** no Supabase, com um cliente OAuth do tipo aplicativo web seu, e inclua `"loginProviders": ["google"]` em `config.local.json`. Não solicite escopos além de `openid`, e-mail e perfil.

Execute também `supabase/migrations/20261224000300_messages.sql` uma vez para habilitar as mensagens do painel para as conversas.

Entrar com Google não dá acesso por si só: a pessoa precisa de um convite, criado na página da conta do responsável (até 10 usos, 7 dias). O limite é de 20 contas, 2.000 registros, 30 dias e 20 MB por conta. O registro mais recente é preservado. Quem administra o Supabase consegue ler os dados das pessoas convidadas e deve avisá-las.

O botão **Entrar** do aplicativo usa o endereço em `CLOUD_ORIGIN` (`src/branding.py`). O retorno acontece em `127.0.0.1`, com código de uso único, válido por 2 minutos e ligado ao pedido feito naquele aplicativo. Altere `CLOUD_ORIGIN` ao distribuir a sua própria versão, ou use a aba **Nuvem própria**.

### Login com senha, sem servidor de e-mail

No plano gratuito, o Supabase só permite alterar os modelos de e-mail com SMTP próprio, e o modelo padrão envia um link, não o código que o portal aceita. Para uso individual, crie seu usuário em **Authentication → Users → Add user**, com e-mail confirmado e senha exclusiva, e entre no portal com a senha. O Supabase Auth guarda e valida a senha; o Mission Control não a armazena. Depois disso, desligue **Allow new users to sign up**. O código por e-mail continua disponível para quem configurar SMTP.

## 5. Conectar seu aplicativo Windows e as plataformas

1. No seu portal de consentimento, entre com o seu e-mail, confirme o OTP e gere uma **credencial de leitura**. Ela aparece uma única vez; não é a chave do Supabase nem o segredo da API.
2. No Mission Control (preview), abra **Configurações → Integrações → Conexão**, informe somente a origem HTTPS do seu Worker e a credencial de leitura. Clique em **Testar conexão** (não salva nem importa dados); depois clique em **Conectar**. O app valida novamente a resposta autenticada antes de salvar e usa DPAPI para proteger a credencial no Windows. Na aba **Plataformas**, copie o endpoint MCP e siga as instruções de autorização externa. O estado da sincronização é atualizado e distingue configuração ausente, aguardando, sucesso e falha. Não é possível verificar a propriedade legal da hospedagem pelo aplicativo; use exclusivamente infraestrutura que você administra e autoriza.
3. Para Claude, adicione um conector MCP remoto autorizado com `https://SEU-WORKER/mcp` se a sua conta oferecer esse recurso. Para ChatGPT, configure uma cópia privada do manifesto `plugin/mcp.oauth.example.json` com as URLs de OAuth e o ID do cliente registrado (não coloque secret no manifesto); use somente o mecanismo oficialmente disponível na sua conta. Aprovação de conector público ou acesso no Free não é garantido. Não forneça cookies, credenciais de conta ou API keys de modelos.
4. Em uma conversa de teste, autorize a ferramenta `sync_office` e peça ao agente que reporte apenas estados reais. Confira se os registros aparecem no Mission Control. O fluxo não lê todo o histórico, não abre chats inativos e não executa ordens na nuvem. O histórico anterior pode ser importado localmente por exportação oficial quando disponível.

## 6. Checklist antes de usar dados reais

- [ ] Gateway HTTPS e política TLS válidos; sem configuração o gateway retorna 503; após configurar, rotas protegidas recusam credencial ausente/incorreta (401/403).
- [ ] Rate limiting, limites de tamanho e cotas ativos; teste HTTP 429 sem bombardear o serviço.
- [ ] Login com confirmação, OTP expirado/errado, consentimento/recusa, PKCE e callbacks exatos; teste emissão real, recurso e cliente errados, refresh e revogação.
- [ ] Duas contas de teste com isolamento real entre tenants; nenhuma credencial nos logs, Git, ZIP ou arquivos de atualização.
- [ ] Desktop sincroniza somente o que a sua conta autorizou; teste revogação do token e desconexão sem apagar dados locais.
- [ ] Cotas e política de retenção, backup protegido, exclusão de dados e resposta a incidentes definidas. Não use dados sensíveis até homologar toda a cadeia.

## Referências

- [Deploy e segurança detalhados](CLOUD-DEPLOYMENT.md)
- [Configuração OAuth no Supabase](https://supabase.com/docs/guides/auth/oauth-server/getting-started)
- [Auth Hook](https://supabase.com/docs/guides/auth/auth-hooks/custom-access-token-hook)
- [SMTP](https://supabase.com/docs/guides/auth/auth-smtp)
- [Cloudflare Workers](https://developers.cloudflare.com/workers/get-started/guide/)
- [Cloudflare Pages Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/)
