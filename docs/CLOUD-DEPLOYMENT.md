# Mission Control 2.0 — preparação da implantação pública

**Preview de desenvolvimento. Nenhuma infraestrutura foi criada, nenhuma conta vinculada, nenhum dado real enviado.** O atualizador público permanece em 1.10.2. O relay Python privado anterior continua disponível para desenvolvimento e não deve ser exposto diretamente à internet.

## Componentes

* `cloud/worker`: gateway HTTPS para Cloudflare Workers; sem dependências na execução. A autenticação JWT é verificada pelo Supabase Auth. O gateway exige emissor, usuário autenticado, cliente previamente cadastrado e claim assinada `mc_resource` para o MCP. O cliente desktop mantém seu token de leitura separado e protegido por DPAPI no Windows.
* `supabase`: migração PostgreSQL, políticas de RLS, procedimentos RPC, hash das credenciais e testes de isolamento. As RPCs não aceitam um ID de usuário escolhido por quem chama. O acesso via RPC privilegiada é verificado explicitamente, e as tabelas privadas não têm concessões diretas aos usuários.
* `cloud/consent`: portal para autenticação própria do Mission Control, consentimento explícito e gerenciamento da credencial de leitura. Não solicita a senha do ChatGPT nem do Claude.
* `plugin/mcp.oauth.example.json`: modelo de manifesto OAuth **não utilizável sem configurações reais**. O manifesto `plugin/mcp.json` de API key foi preservado para o piloto privado anterior e não é elegível para publicação pública.

O Worker é a alternativa preparada para o gateway, pois permite expor `/mcp` e `/v1/events` na mesma origem HTTPS e limitar tentativas antes de chamar o banco. Supabase é o provedor de identidade e banco. Uma variante integralmente no Supabase pode substituir o Worker após validar limitação de abuso e adaptar o caminho das rotas do desktop. Não pressupomos plano pago.

## Implantação — executar somente após autorização e acesso

1. Criar um **projeto Supabase novo e dedicado**, sem utilizar bancos existentes. Conferir limites/custos do plano no painel. Habilitar verificação de email, limitar OTP/login e configurar SMTP de acordo com os requisitos de produção. Não habilitar cadastro anônimo. Usar chave de assinatura assimétrica. Configurar prazo curto para tokens OAuth.
2. Aplicar a migração de `supabase/migrations`, rodar os testes SQL de `supabase/tests` em projeto descartável, e confirmar as permissões e RLS. Não executar a migração em um banco de produção de terceiros. O teste de integração com Auth e PostgREST precisa de instância real.
3. Habilitar servidor OAuth 2.1 do Supabase; configurar o custom access token hook e os clientes previamente registrados, com redirects exatos obtidos nos painéis das plataformas. Desabilitar registro dinâmico aberto neste piloto. Confirmar autorização-code/PKCE S256, renovação de token, revogação, `client_id` e `mc_resource` assinados, negação de um recurso distinto e parâmetros `resource` nos dois endpoints. A autorização pública ainda não é comprovada: se o provedor não suporta adequadamente RFC 8707, não publicar antes de resolver o vínculo do recurso.
4. Configurar o portal de consentimento com a URL do projeto e chave **publishable** (pública), origens e clientes exatos. Publicá-lo em HTTPS; definir a URL do site e caminho de consentimento no Auth. Não incluir secrets no bundle. Verificar fluxo de autorizar, negar, sessão expirada e código de leitura criado/revogado.
5. Gerar um segredo aleatório de 256 bits para o gateway. Guardar exclusivamente como secret do Worker e hash na tabela privada do banco, usando o procedimento do `supabase/README.md`. Não enviar o segredo por chat, não armazená-lo em Git ou em arquivos de exemplo.
6. Copiar `cloud/worker/wrangler.example.toml` para `wrangler.toml` (ignorado pelo Git); preencher origens, ID dos clientes OAuth, URL e chave publishable do novo projeto. Usar Wrangler 4.36 ou superior, configurar `MC_GATEWAY_KEY` pelo gerenciador de secrets e implantar a partir de `cloud/worker`. Não usar chave `service_role`. Exigir rate limiting ativo; as contagens do Worker são aproximadas por localização e complementadas pelas cotas transacionais do banco.
7. Testar `/mcp` com cliente legítimo, autenticação negada, recurso e cliente incorretos; testar `/v1/events` usando token de outro usuário, token expirado/revogado, cursor inválido, limite de tamanho e idempotência. Validar separação entre contas reais de teste, sem dados clínicos, financeiros ou confidenciais. Conferir que nenhum token ou payload é registrado em logs de gateway, banco ou portal.
8. Preparar a cópia do manifesto OAuth substituindo placeholders por endpoints e cliente reais; não enviar segredo no ZIP. Validar a execução usando MCP Inspector, ChatGPT Free/Plus e Claude Free/pago, quando elegíveis. Solicitar revisão da integração pública nas plataformas. Não prometer acesso integral ao histórico ou atualização de chats inativos.
9. Testar o aplicativo Windows com a conexão real e o histórico local. Só então gerar o instalador e o pacote de atualização 2.0, preservar o banco local, testar atualização e reversão; alterar `updates/latest.json` apenas na release aprovada.

## Limites e tarefas restantes

O MCP `sync_office` apenas publica metadados de uma conversa que autorizou a ferramenta, quando o agente está ativo e o host a invoca. O portal não consegue listar o histórico privado inteiro das plataformas. A importação de exportação oficial anterior é uma operação local autorizada, não um espelhamento contínuo. Envio de comandos/aprovações para conversas em nuvem requer fila autenticada, confirmação real de recebimento e suporte da plataforma; não existe execução automática de chats encerrados. Antes de publicar é necessário definir retenção/limpeza de metadados, exclusão de conta, política de privacidade, limites de armazenamento, procedimentos de incidentes e executar auditoria com infraestrutura de teste.

## Referências oficiais

* [Supabase OAuth 2.1 para MCP](https://supabase.com/docs/guides/auth/oauth-server/mcp-authentication)
* [Supabase segurança de token e RLS](https://supabase.com/docs/guides/auth/oauth-server/token-security)
* [OpenAI autenticação de plugins](https://developers.openai.com/plugins/build/auth)
* [Cloudflare rate limiting](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/)

## Worker por integração Git (ambiente de prévia)

O arquivo raiz `wrangler.toml` permite implantação automática do gateway sem
nenhuma credencial versionada. Para o Worker dedicado `mission-control`, em
Workers & Pages → Settings → Builds, configure a branch de produção
`cloud-sync-preview`, diretório raiz `/`, comando de build vazio e comando
de deploy `npx wrangler deploy`. Desative builds de preview de outras branches.
A branch estável `main` e o atualizador Windows não devem ser alterados nesta fase.
Use o token de deploy gerenciado pelo Cloudflare e não copie seu valor para Git.

A configuração raiz mantém as variáveis do painel (`keep_vars = true`), desativa
observabilidade e URLs de preview, e define os dois bindings de rate limiting.
Os valores de runtime devem ser definidos em Settings → Variables and Secrets,
com `MC_GATEWAY_KEY` no tipo Secret. Não são variáveis de build. O gateway
retorna 503 até que as configurações obrigatórias sejam válidas; esse retorno
é esperado na primeira implantação. Não significa que OAuth esteja ativo.

O teste SQL em Supabase gerenciado pode encontrar restrição a
`SET LOCAL ROLE supabase_auth_admin` no SQL Editor. Nesse caso execute o teste
de lógica do hook como proprietário em uma transação com rollback e confira
independentemente as concessões ao papel. Ainda teste a emissão real de tokens
e o isolamento pelo Auth/PostgREST antes da publicação pública.
