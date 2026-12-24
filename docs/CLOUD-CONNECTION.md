# Conexão com a nuvem — preview privado do Mission Control 2.0

## O que este preview oferece

O aplicativo continua independente. Um relay opcional recebe **registros operacionais da conversa ativa** quando o agente usa uma ferramenta MCP autorizada. O cliente local consulta o relay e incorpora os registros à base local. Não é necessário copiar e colar JSON a cada atualização quando a ferramenta estiver disponível, habilitada e efetivamente for chamada.

Este preview fornece o protocolo, a lógica local e um modelo de plugin. **Não fornece um serviço hospedado, uma integração pública aprovada, um login central ou acesso ao histórico privado de uma conta ChatGPT/Claude.** Não há promessa de captura de todos os eventos das sessões na nuvem. Uma ferramenta ausente, confirmação de escrita pendente, recurso indisponível no plano ou perda do contexto da sessão podem impedir atualizações. Uma conversa sem eventos confirmados não deve aparecer como ativa ou concluída por inferência.

```
Conversa ativa autorizada
  → MCP sync_office (writer, escopo de escrita)
  → relay privado (registros mínimos isolados por conta)
  → polling HTTPS (reader, escopo de leitura)
  → banco local do Mission Control
```

## Compatibilidade e autorização

| Plataforma | Situação no preview |
| --- | --- |
| ChatGPT Free / Plus | O diretório de plugins existe nos planos, mas a disponibilidade de cada plugin e app depende das permissões. Modelo privado em `plugin/`; o upload, o uso real e a publicação ainda não foram verificados em contas Free/Plus. |
| Claude Free / Pro / superiores | A documentação prevê conectores MCP remotos, com limite de um conector personalizado no Free. Um administrador pode precisar habilitar o recurso em espaços gerenciados. A autenticação e a compatibilidade deste relay ainda precisam ser testadas em uma conta real. |
| Claude Desktop / Cowork | Conectores remotos são intermediados pela infraestrutura da Anthropic, inclusive no aplicativo de computador. MCP local é um mecanismo diferente, limitado à execução local autorizada. |
| Conversas, agentes e tarefas históricos | A conexão MCP não concede acesso retroativo a chats privados, nem lista automaticamente todos os chats. A importação oficial do histórico em lote é uma etapa futura e separada. |

O servidor MCP remoto recebe a autorização no cabeçalho HTTP, nunca por query string. Este protótipo usa credenciais de capacidade de alta entropia (Bearer), com funções separadas de leitura e escrita. A credencial **writer** pertence ao conector; a **reader** pertence ao desktop. Nunca envie nenhuma delas para o modelo em uma mensagem, skill, arquivo do plugin ou histórico. Nunca copie cookies de sessão das plataformas.

## Pré-requisitos para integração real

1. Implantar um relay dedicado em infraestrutura controlada, separado do computador e do banco local. O serviço foi projetado para escutar somente em loopback; o proxy reverso é a única porta de entrada em uma eventual implantação.
2. Configurar domínio próprio, certificado TLS válido, HTTPS na porta 443, firewall/ACL de entrada, restrição de acesso administrativo e de leitura dos arquivos de dados. Não encaminhar o banco local, o servidor MCP local nem a porta de depuração.
3. Antes de expor o serviço em produção, implementar e validar OAuth (ver abaixo), configuração de logs, rate limits, limites de corpo, armazenamento protegido, retenção e procedimentos de revogação. Um TLS válido não substitui autorização.
4. Provisionar as credenciais de teste fora da interface pública, por um operador autorizado. Cada conta deve possuir suas próprias credenciais, sem compartilhamento entre usuários. Não colocar os valores em argumentos, URLs, capturas de tela, logs ou repositórios.
5. Configurar a URL HTTPS base e a credencial reader na seção de sincronização do aplicativo. Conectar o plugin ou conector usando apenas o writer correspondente ao mesmo tenant.

Os testes locais do protocolo podem usar um relay em loopback e clientes de teste; não são evidência de que um conector na nuvem esteja instalado. Um teste privado externo só deve ser feito em um endpoint com TLS, proteção de acesso, autorização do proprietário e dados sintéticos; não exponha o serviço experimental aberto à internet. O domínio `.invalid` do manifesto não é um endpoint.

## Configurar o conector (depois de disponibilizar um endpoint autorizado)

### ChatGPT

O diretório `plugin/` contém o formato portátil `plugin.json`, a configuração `mcp.json` e um skill reutilizável. Faça uma cópia fora do repositório, substitua a URL de exemplo pela URL HTTPS `/mcp` e use o fluxo privado de instalação que a conta oferecer. A declaração de `api_key` Bearer do modelo descreve o transporte da credencial; não atribui privilégios nem contém a chave. Só configure a chave no fluxo de conexão seguro. Se sua conta não oferecer o upload ou a conexão privada, não há integração válida por esse caminho.

Submissões públicas de MCP remoto da OpenAI não aceitam chaves de API ou tokens fixos. Para disponibilizar um plugin público autenticado para Free/Plus, substitua o modelo por OAuth, submeta à revisão aplicável e teste o acesso nos dois planos. Não há garantia de aprovação, disponibilidade ou ausência de custos operacionais de hospedagem. Não se deve publicar este modelo API-key como se fosse o plugin final.

### Claude

Quando sua conta e o endpoint estiverem aptos, abra **Conectores**, adicione um conector web personalizado, informe a URL HTTPS `/mcp` e conclua a autorização. Se o fluxo oferecer a opção “API key” para um teste privado autorizado, o envio esperado é `Authorization: Bearer`, com o **writer**. Caso contrário, aguarde a integração OAuth. Não use “Sem login”. O acesso de nuvem ocorre a partir dos servidores da Anthropic e requer endpoint acessível, inclusive em Cowork/Desktop; `localhost` não funciona como destino remoto para esses clientes. Consultar a documentação de rede atual e regras do plano antes da implantação.

Em ambos os casos, habilite o conector na conversa desejada e autorize explicitamente o acompanhamento. Nas mudanças verificadas do trabalho, o agente deve chamar `sync_office`. Não se promete execução em todo evento, acesso a outras conversas ou uma instalação global sem consentimento.

## Contrato de dados

`POST /mcp`: ferramenta `sync_office`, autenticada com writer. O corpo abaixo exemplifica os **argumentos da ferramenta**, não o envelope JSON-RPC inteiro. Exemplo fictício: IDs não contêm e-mails, nomes privados, tokens ou caminhos do computador.

```json
{
  "event_id": "ev-demo-001",
  "platform": "chatgpt",
  "office": {
    "project": "demo",
    "session": "chatgpt-demo-session-001",
    "conversation_title": "Projeto de exemplo",
    "agents": [
      {"id": "coordenador", "name": "Coordenador", "status": "working", "activity": "Revisando tarefas"},
      {"id": "executor-a", "name": "Executor A", "status": "idle", "activity": "Disponível", "parent": "coordenador"}
    ],
    "tasks": [
      {"id": "t01", "title": "Revisar requisitos", "status": "working", "agent": "coordenador"}
    ]
  }
}
```

O mesmo evento pode ser reapresentado com **mesmo ID e mesmo conteúdo** em caso de uma falha temporária. O agente não deve trocar o conteúdo mantendo o ID; eventos novos exigem IDs novos. A sessão precisa de um identificador estável e exclusivo, com prefixo da plataforma; se o host não fornecer um identificador, um alias opaco consentido e preservado no contexto é uma alternativa sujeita à perda de contexto. Um novo ID não prova que se trata de uma nova conversa. O cliente usa um cursor paginado e recibos de ingestão; não deve interpretar uma falha de rede como exclusão ou conclusão de agentes.

`POST /v1/events`: mesmo conteúdo, writer, para integração técnica autorizada.

`GET /v1/events?after=0&limit=100`: reader. Resposta esperada: objeto `events` com registros contendo `seq`, `event_id`, `platform`, `office` e campos `next_after` para continuar e `tenant_id` opaco, atribuido pelo relay a partir da credencial. Isso preserva o cursor quando uma chave e rotacionada. Somente os registros pertencentes à capacidade autenticada podem ser lidos. IDs de conta não são confiados ao cliente.

Os dados são uma projeção de estado operacional, não uma retransmissão de transcrições. A ferramenta não concede acesso ao histórico geral, a prompts, a arquivos ou a comandos de aprovação. Estados enviados pelo agente são reportes declarados, não evidência independente de execução na plataforma.

## Segurança e limites de produção

- **Autenticação e privilégios:** nenhuma rota de dados deve estar acessível sem uma credencial válida. Reader e writer não são intercambiáveis. Uma credencial vazada deve ser revogada e substituída. Sem autorização verdadeira, não fingir que a sincronização aconteceu.
- **Senhas:** não existe login por senha próprio neste preview; as capacidades aleatórias não são armazenadas em texto puro no catálogo do relay. Para um login humano futuro, preferir um provedor de identidade auditado; caso o projeto realmente armazene senhas, utilizar hash de senha resistente à força bruta (por exemplo Argon2id com salt aleatório), nunca senha reversivelmente criptografada.
- **Limites:** restringir corpo, frequência das requisições e tentativas inválidas; incluir rate limits no proxy para resistir à sobrecarga. Não confiar em cabeçalhos de IP encaminhados por clientes não confiáveis. Em produção, registrar somente metadados mínimos de falhas, sem tokens ou corpos.
- **Isolamento:** o SQLite não oferece RLS nativa. O relay separa bancos por tenant e deriva o tenant da credencial verificada, não de um parâmetro do cliente. A separação lógica e física dos arquivos não impede um administrador do host de acessá-los; política de acesso do sistema operacional e criptografia em repouso da infraestrutura continuam necessárias. Não alegar RLS implementada. Caso o armazenamento migre para PostgreSQL, usar `ENABLE` e `FORCE ROW LEVEL SECURITY`, políticas de leitura/escrita sobre `tenant_id` atribuído no servidor e uma role da aplicação sem BYPASSRLS/ownership; testar acesso cruzado e transações do pool antes de implantar.
- **Desktop:** a proteção de credencial persistida tem de ser vinculada ao usuário do Windows (DPAPI), sem token na interface de estado, no histórico, em arquivos de configuração em texto puro ou em logs. Em ambientes sem um cofre apropriado, usar credencial apenas em memória ou configuração dedicada, nunca salvar silenciosamente em texto puro.
- **Conexão externa:** validar certificado TLS; restringir a origem HTTPS explicitamente selecionada; não seguir redirecionamentos que possam encaminhar o bearer para outro destino. Não expor o banco de Misson Control local pela internet.
- **Dados no disco:** resumo de atividade ainda pode conter informações privadas, mesmo com campos permitidos. Limite o conteúdo, defina política de retenção/backup, criptografe os volumes do relay e restrinja o acesso do operador. Esta etapa não implementa criptografia campo a campo nem ingestão de transcrições antigas.
- **Idempotência:** validar chaves/eventos e cursores; não deixar replay duplicar histórico, nem aceitar troca de conteúdo do mesmo evento. A semântica de hierarquia deve preservar vínculos verdadeiros, evitar autorreferências e rejeitar inconsistências, em vez de inventar coordenadores.

### Próxima etapa de autenticação: OAuth 2.1

Para a distribuição pública, usar um provedor de identidade/autorização confiável compatível com OAuth 2.1 para o relay, sem implementar um servidor de senhas improvisado. Planejar Authorization Code com PKCE, `state`, descoberta de recursos protegidos (RFC 9728) e metadados do servidor de autorização, registro de clientes compatível (CIMD/DCR conforme provedor e plataforma), redirect URIs exatos e escopo específico de escrita. O relay passa a atuar como resource server: deve validar assinatura ou introspecção, emissor, destinatário, expiração, escopo e associação autenticada de conta, além de bloquear token de outra API. Nunca repassar tokens da plataforma para serviços não autorizados. O client secret, se exigido, é configurado no fluxo seguro da plataforma, não no ZIP do plugin.

Exigir teste de ponta a ponta com revogação/expiração, tentativas inválidas e separação entre contas, bem como teste de instalação real nas plataformas e validação de elegibilidade dos planos, antes de publicar o recurso como disponível. O preview não contém esse fluxo OAuth.

## Histórico anterior — etapa planejada, não implementada

Solicite o arquivo de exportação da conta pessoal pelo recurso oficial do ChatGPT (e o equivalente oficial do Claude, quando disponível para a conta). Um pedido de exportação pode exigir verificação do titular. O importador futuro deve aceitar apenas um arquivo escolhido de forma explícita, validar o formato/tamanho com limites para ZIPs, impedir travessia de diretórios, extrair somente metadados/itens selecionados, deduplicar por IDs oficiais e apresentar uma prévia da importação. Por padrão, guardar os dados apenas localmente. Distinguir conversas de trabalho somente onde os metadados ou a seleção do usuário permitirem; não classificar automaticamente conversas privadas sem consentimento. Não reconstruir atividade antiga dos agentes a partir de conjecturas. A sincronização subsequente recebe apenas eventos novos que efetivamente forem reportados pelo conector.

## Referências oficiais consultadas em 23/12/2026

- [OpenAI — Plugins in ChatGPT](https://help.openai.com/en/articles/20001256-plugins-in-chatgpt)
- [OpenAI Developers — Package your plugin](https://developers.openai.com/plugins/build/plugins)
- [OpenAI — Exportando seu histórico e dados](https://help.openai.com/pt-br/articles/7260999-exporting-your-chatgpt-history-and-data)
- [Claude — Get started with custom connectors using remote MCP](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)
- [MCP — especificação de autorização HTTP/OAuth](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)

## Executar com dados sinteticos no ambiente de teste

Na raiz do repositorio, use uma pasta privada fora do Git. Por exemplo:

    python cloud/relay.py --data-dir cloud-data provision
    python cloud/relay.py --data-dir cloud-data serve

O primeiro comando mostra as duas credenciais de teste uma unica vez. Nao
capture ou envie essa saida. O segundo abre HTTP apenas em 127.0.0.1:8766,
para testes locais; o desktop exige HTTPS valido e nao aceita esse HTTP.
Para uma conexao real e privada, configure primeiro o proxy TLS e o host
permitido conforme os requisitos acima.

    $env:PYTHONPATH = "src"
    python -m unittest discover -s tests -p "test_cloud*.py"

O teste de protocolo usa dados sinteticos, exercita MCP/HTTP em loopback e
insere o estado no banco local isolado. Ele nao testa um plugin real nem
um certificado TLS externo. Nenhuma atualizacao de producao e publicada
pelo preview.
