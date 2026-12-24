# Supabase: contrato de banco (preview 2.0)

Esta migração é experimental e ainda não foi aplicada a uma instância hospedeira. Use um projeto Supabase exclusivo para o Mission Control; não use o banco de um sistema existente. PostgreSQL + Supabase Auth + PostgREST são pré-requisitos. Nenhuma credencial real é incluída. Não é necessário `service_role` no desktop, MCP ou gateway.

## Fluxos e segurança

- `mc_private` não deve integrar **Exposed schemas** do Data API. Suas seis tabelas têm RLS ativa. Nenhuma possui grant direto para `anon`/`authenticated`. As políticas permitem ler somente linhas próprias a uma sessão first-party (e os grants permanecem revogados), nunca com JWT OAuth de um agente. Tabelas privadas de chaves e tokens são default-deny.
- RPCs em `public` são `SECURITY DEFINER` com `search_path` vazio, grants explícitos e isolamento obrigatório via predicados de `owner` (derivado de `auth.uid()` ou do token de leitura autenticado, jamais de um argumento de tenant). RLS não é uma alegação de proteção dentro de uma função cujo dono ignora RLS; ali a proteção é a verificação explícita de identidade, autorização e escopo. Não altere grants nem proprietário sem revisão.
- Todos os RPCs de dados exigem `p_gateway`, chave aleatória de 32 bytes em base64url sem padding, entregue **somente** ao gateway; armazene seu SHA-256 em `mc_private.gateway_keys`. O gateway usa a chave além do JWT do chamador, ou credencial anônima do projeto para leitura. **Nunca** exponha o segredo em JavaScript de navegador, MCP manifest, app desktop ou Git. Trate segredos/tokens como dados proibidos em logs, tracing, erros e parâmetros de URL.
- Configure o login com Supabase Auth (gestão/validação de senhas e rate limits nativos; não há tabela de senhas própria). Exija e-mail verificado ou provedor de identidade, desative login anônimo, configure expiração curta dos JWTs e rate limits do Auth. O gateway deve rejeitar solicitações excessivas/sem autorização **antes** do PostgREST; as quotas SQL são segunda barreira para requisições válidas por usuário, não um limitador global de tentativas inválidas.
- OAuth server 2.1: cadastre **somente** clientes ChatGPT/Claude efetivamente verificados, suas URLs de redirecionamento e sua URI de recurso MCP exata. Desabilite registro dinâmico por padrão. Não atribua acesso só por nome de cliente. O JWT do OAuth mantém `aud=authenticated` para PostgREST, mas exige também `client_id` e claim assinada `mc_resource` igual ao `resource_uri` da allowlist. Revogar o cliente (`active=false`) no banco corta novos appends, inclusive com JWT que ainda não expirou.
- Ative o **Custom Access Token Hook** em Authentication → Hooks, função `public.mc_access_token_hook`. Ela só é acessível ao papel `supabase_auth_admin`; mantém as claims padrão, não confia em metadados editáveis pelo usuário, adiciona `mc_resource` somente a um OAuth client ativo e `mc_first_party=true` apenas a sessões de login próprias sem client_id e com método direto de autenticação recente (`password`, `oauth`, `otp`, `totp`, `magiclink`, `sso/saml`). Refresh sem client_id não ganha essa claim: o usuário deverá entrar novamente para emitir/revogar leitor, por segurança. Login OAuth server sem allowlist não recebe essas claims. Confirme em homologação as claims em emissão inicial e refresh, antes de liberar produção. A claim de recurso privada não equivale a uma comprovação de compatibilidade RFC 8707 do parâmetro `resource`; teste as plataformas reais.
- Tokens de leitura são emitidos exclusivamente para sessões first-party com claim `mc_first_party=true`; OAuth writer não pode provisioná-los. Token `mc1.<24 hex>.<43 base64url>`: 256 bits criptograficamente aleatórios + identificador de 96 bits. Somente SHA-256 do token completo é armazenado. Alta entropia torna inadequado tratar esses tokens como senhas humanas; não há senha do ChatGPT/Claude em nosso banco. Token completo retorna uma vez, expira em 90 dias; até 10 leitores ativos/usuário; revogação individual pelo ID. Remover o usuário Auth elimina seus eventos e tokens por cascata.
- Eventos são exclusivamente snapshots mínimos (não mensagens completas, transcrições, segredos nem corpos de arquivos). Validam chaves, IDs, status, hierarquia sem ciclos, referências de tarefas, contagem e tamanho. Sem garantia absoluta de ausência de segredos em texto livre: o cliente/agente deve omiti-los.
- Sequência por tenant contígua e idempotente, com lock de `tenant_state` por transação. Mesmo `event_id` e payload é retry; reutilizar ID com outro payload falha. Limites por evento: 256 KiB e por usuário: 10 mil eventos/100 MiB; sem apagar eventos automaticamente, para não invalidar cursores. Páginas limitadas a 100 eventos/~1 MB. Em caso de quota, serviço deve alertar operador; retenção/compactação com preservação de cursores ainda pendente.

## Configuração (última etapa, após autorização do operador)

1. Aplique `migrations/20261224000100_mission_control.sql` **somente** no projeto de homologação vazio. Use as migrations do CLI ou SQL Editor; não reexecute manualmente uma migration já aplicada.
2. Gere o segredo do gateway em gerenciador de segredos local e obtenha o SHA-256 (do texto base64url de 43 caracteres, sem newline). Configure o segredo no gateway por mecanismo seguro; no SQL Editor, armazene somente o digest de 64 dígitos hexadecimais. Modelo (placeholders não representam credenciais):

   ```sql
   insert into mc_private.gateway_keys(digest) values (decode('<SHA256_HEX_DO_GATEWAY>', 'hex'));
   insert into mc_private.oauth_clients(client_id, platform, resource_uri)
   values ('<CLIENT_ID_CHATGPT>', 'chatgpt', 'https://<ENDPOINT>/mcp'),
          ('<CLIENT_ID_CLAUDE>', 'claude', 'https://<ENDPOINT>/mcp');
   ```

   A URI deve corresponder ao endereço MCP real (incluindo o caminho exato, quando o gateway tiver prefixo). Nenhum exemplo carrega configuração funcional até que o operador os substitua. Rotação do gateway: adicione o digest de uma nova chave, altere o secret no gateway e desative a antiga (`active=false`).
3. Ative OAuth 2.1, cadastre clientes estritamente permitidos e configure consentimento/auth hook. Siga a documentação oficial: [OAuth para MCP](https://supabase.com/docs/guides/auth/oauth-server/mcp-authentication), [RLS e OAuth](https://supabase.com/docs/guides/auth/oauth-server/token-security), [Custom Access Token Hook](https://supabase.com/docs/guides/auth/auth-hooks/custom-access-token-hook). Configuração depende do painel/conta e ainda não foi realizada.
4. Execute `tests/mission_control_security.sql` somente no banco descartável de teste e confirme que termina com rollback, sem erro. O teste usa duas identidades sintéticas e simula as claims do PostgREST. Ainda exige teste com JWT real assinado, revogação, CORS/HTTPS, endpoints MCP e clientes Free/Plus; não serve como auditoria externa.

## Contas, convites e conexão do computador

A segunda migração acrescenta `members`, `invites` e `pair_codes`, também com RLS e sem grants diretos. Escrita, leitura e emissão de credenciais passam a exigir uma conta ativa. `mc_join`, `mc_pair`, `mc_profile`, `mc_leave` e `mc_admin` exigem sessão first-party; `mc_pair_exchange` e `mc_reader_logout` usam `anon`, a chave do gateway e a posse do código ou da credencial. `mc_read` inclui `starts_after` somente quando registros antigos foram apagados. Teste com `supabase/tests/accounts_and_pairing.sql` em banco descartável. Esta seção substitui os limites antigos de 10 mil eventos e 100 MiB.

## Contrato JSON-RPC do PostgREST

Chamadas `POST /rest/v1/rpc/<função>` com `Content-Type: application/json`, `apikey` publicável e `Authorization: Bearer <JWT de usuário>` para as três RPCs autenticadas. `mc_read` usa papel `anon`: nenhuma credencial Auth de usuário/serviço é necessária. Todas exigem gateway secret, que somente o gateway conhece.

| Função | Argumentos | Resultado |
| --- | --- | --- |
| `mc_append` | `p_gateway`, `p_event` (objeto `event_id/platform/office`) | `{ok:true,event_id,seq,duplicate}` |
| `mc_issue_reader` | `p_gateway` | `{reader_token,tenant_id,token_id}` (mostrar credencial somente uma vez) |
| `mc_revoke_reader` | `p_gateway`, `p_token_id` | `true` se revogou token próprio; senão `false` |
| `mc_read` | `p_gateway`, `p_token`, `p_after` (>=0), `p_limit` (1–100) | `{tenant_id,events:[{seq,event_id,platform,office}],next_after}` |

Tenant ID = UUID de `auth.uid()` sem hífens; `next_after` = último `seq` entregue ou cursor recebido caso sem eventos. Encaminhar apenas erros públicos; não encaminhar detalhes, nomes de estruturas ou payloads privados de PostgREST.

| SQLSTATE | HTTP público sugerido |
| --- | --- |
| `42501` | 401 Unauthorized |
| `22023` | 400 Bad Request |
| `23505` | 409 Conflict |
| `54000` | 507 Insufficient Storage |
| `57014` | 429 Too Many Requests |

Limites fixos por usuário por minuto: 120 appends, 120 páginas de leitura, 5 provisões, 20 revogações. Tentativas fracassadas revertem a transação; contador SQL não contabiliza inválidas. Limitação de tentativas de login e chamadas maliciosas depende de Auth + gateway.

**Limitação explícita:** SQL não foi executado nesta máquina (PostgreSQL/Supabase CLI/Docker indisponíveis). Até a homologação real, a configuração não deve ser disponibilizada como produção ou enviada aos usuários pela atualização automática.
