# Mission Control Cloud — modelo de plugin privado

Este é um **modelo experimental**, não um plugin publicado ou aprovado pela OpenAI. O `mcp.json` aponta intencionalmente para `relay.example.invalid`, um domínio que não funciona. Não instale o modelo sem configurar um relay privado próprio, com HTTPS válido e acesso controlado conforme `../docs/CLOUD-CONNECTION.md`.

O manifesto usa o formato portátil documentado de Agent Plugins e declara autenticação `api_key` transmitida como Bearer. Não contém credenciais. Essa opção não é aceita para novas submissões públicas com MCP remoto. O distribuidor precisa adicionar OAuth adequado ao relay, passar pela revisão da plataforma e confirmar disponibilidade para cada plano antes de publicar.

## Preparar um teste privado autorizado (quando o relay estiver implantado)

1. Copie a pasta `plugin` para um diretório de teste fora do repositório.
2. Substitua apenas a URL de exemplo do `mcp.json` pela URL HTTPS `/mcp` do relay de testes autorizado. Jamais escreva token, senha, segredo OAuth ou cookie no manifesto ou nas instruções.
3. Carregue o pacote privado pelo mecanismo disponível na sua plataforma, quando a conta tiver permissão; use a credencial **writer** somente no diálogo de conexão seguro da plataforma. Caso não haja esse diálogo/compatibilidade, não instale e não tente enviar esse token numa conversa.
4. Na conversa que deseja sincronizar, habilite o plugin e autorize o acompanhamento. O skill orienta chamadas de marcos ao MCP. Não há sincronização global de chats nem garantia de uma chamada em cada evento, pois isso depende do host.
5. No aplicativo Windows, conecte o mesmo relay usando a credencial **reader** distinta. Essa credencial não pode chamar `sync_office` nem deve ser inserida em uma conversa.

O diretório `skills` contém a instrução reutilizável; não contém scripts que leiam o histórico do ChatGPT/Claude. O transporte e suas permissões precisam ser validados por plataforma e plano em um teste real antes de distribuir.

## Preparação OAuth para a futura versão pública

O arquivo `mcp.oauth.example.json` é um modelo **separado** com cliente previamente cadastrado e placeholders. A implantação, o hook de tokens, a validação do parâmetro `resource` e a aprovação pelas plataformas são etapas obrigatórias antes de substituir `mcp.json`. Consulte [CLOUD-DEPLOYMENT.md](../docs/CLOUD-DEPLOYMENT.md).
