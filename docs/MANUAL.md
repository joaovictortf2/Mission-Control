# Mission Control

**Central independente de agentes | v1.10.2**

Aplicativo local para Windows que acompanha projetos, conversas, agentes, tarefas e decisões em uma única janela, sem precisar manter Claude ou ChatGPT aberto.

## Instalação rápida (Windows)

1. Instale [Python 3.10 ou superior](https://www.python.org/downloads/windows/).
2. Baixe [Mission-Control-v1.10.2.zip](https://github.com/joaovictortf2/Mission-Control/raw/refs/heads/main/installers/Mission-Control-v1.10.2.zip) e extraia o BAT.
3. Feche o Mission Control anterior. Se for configurar Claude ou Codex, feche também as sessões dessas plataformas.
4. Execute o BAT e confirme a extração. O banco existente na pasta de instalação não é substituído.
5. Escolha se deseja instalar o componente opcional pywebview (requer internet e WebView2). Sem ele, a central abre em uma janela de aplicativo do Edge/Chrome sem abas.
6. Crie o atalho no desktop; se desejar, habilite a abertura automática com o Windows.
7. Selecione apenas as integrações desejadas: Claude Desktop, Codex CLI local e/ou hooks do Claude Code.
8. Abra pelo atalho **Mission Control** ou por `Abrir-Mission-Control.bat`. Não precisa abrir nenhuma IA.

O instalador aceita finais de linha CRLF e LF. Para verificar o pacote sem instalar: `Instalar-Mission-Control-v1.10.2.bat /verificar`. Não precisa de privilégios administrativos. A instalação padrão não requer internet, exceto quando você escolhe instalar o componente opcional de janela nativa.

## Nuvem própria (preview de desenvolvimento)

A sincronização remota exige uma API HTTPS e um banco Supabase administrados pelo próprio usuário. Nenhuma infraestrutura central é fornecida. Configure seu ambiente com o [guia de nuvem própria](https://github.com/joaovictortf2/Mission-Control/blob/cloud-sync-preview/docs/NUVEM-PROPRIA.md). A versão estável ainda não inclui o fluxo completo. O uso local não exige hospedagem.

No preview, abra **Configurações → Integrações**. Em **Infraestrutura**, acesse o manual; em **Conexão**, informe a origem HTTPS e a credencial de leitura, use **Testar conexão** sem salvar e depois **Conectar**. Em **Plataformas**, copie a URL MCP e autorize o conector no ChatGPT ou Claude. Os status refletem sincronização real, não instalação automática do conector. Desconectar remove a credencial local sem apagar registros anteriores.

## Plataformas

### Espaço de trabalho e conversas

O aplicativo abre no painel com todas as conversas. A barra lateral lista cada uma, com busca, filtros de projeto e plataforma, indicação de atividade e perguntas pendentes. Clique numa conversa para ver somente ela. Para voltar, use **← Ver tudo** ou clique em **Mission Control**, no topo da barra lateral.

As conversas chegam pelas integrações: use **Conectar Claude e Codex** para as deste computador e **Configurações → Entrar** para as da nuvem. Conversas do Codex criadas pela central em versões anteriores continuam disponíveis e aceitam novas instruções no painel **Conversa com Codex**.

### Mensagens para a conversa

Abra uma conversa e escreva em **Mensagens para a conversa**. O texto fica guardado e é entregue quando aquela conversa registrar o andamento ou consultar as mensagens. **Guardada** significa que o Claude ainda não recebeu; **Entregue** significa que a chamada dele recebeu o texto, não que o pedido foi executado. A resposta aparece no mesmo quadro. O Mission Control não consegue acordar uma conversa parada: escreva "continue" nela. Nas conversas da nuvem, a mensagem e a resposta passam pela sua conta e são apagadas após 30 dias, conforme o uso. Não envie senhas.

As sessões criadas pela central solicitam o sandbox `workspace-write` (ou aceitam somente leitura quando o ambiente limita o acesso), sem solicitação de elevação automática (`never`). A central não aprova comandos fora do sandbox nem permissões nativas interativas; use o Codex original quando precisar dessas aprovações. As perguntas de negócio registradas pelo MCP continuam respondíveis no painel. A criação precisa de acesso autenticado do Codex e de versão compatível do app-server.

Apenas as instruções digitadas diretamente na central e as respostas finais que ela recebe nessa execução são mantidas no SQLite local, para reabrir a conversa. Os textos desse histórico não são expostos pela consulta de progresso MCP. A descoberta passiva e os hooks continuam sem ler transcrições. Se a central for encerrada durante a execução, não presume conclusão: registra a situação como não confirmada quando reiniciar.

| Plataforma | Integração |
|---|---|
| Claude Desktop/Cowork | MCP local; o coordenador reporta atividades e consulta a fila |
| Claude Code | Hooks globais ou por projeto (opcionais) e MCP |
| Work / Codex local | Descoberta por metadados e hooks; MCP para relatos e consultas |
| ChatGPT na web | Importação manual de JSON, sem sincronização ou entrega de consultas automática |

O filtro de plataforma atua sobre agentes, conversas, tarefas, perguntas e atividades. Use o mesmo identificador de projeto para reunir conversas de diferentes plataformas e um ID de sessão exclusivo para cada conversa. Registros anteriores são identificados como Claude por compatibilidade.

### Atualizar um registro existente do Claude Desktop

Feche completamente o Claude, o Mission Control e sessões de agentes. Se houver um MCP `mission-control` anterior, o instalador mostra os caminhos e pede autorização antes de atualizar. O JSON recebe backup e os outros MCPs e campos adicionais são preservados. Se o banco anterior tiver dados e o novo estiver vazio, é possível copiar a base com verificação SQLite, sem alterar o original. Se as duas bases contiverem dados, não há mesclagem automática: confirme manter a base nova ou cancele para preservar o registro antigo. Se precisar reparar somente o registro, execute `python instalar.py --desktop` na pasta do programa, com `--config CAMINHO` se houver mais de uma configuração.

### Descoberta automática do Work no Windows

Na instalação, confirme **Identificar sessões Work/Codex locais automaticamente**. É uma opção que usa o CLI Codex no PATH, o servidor local oficial e somente `thread/list` com filtro de fontes interativas gráficas (`appServer`, `vscode`), sem arquivados, sem subagentes como conversas e sem ler transcrições. A consulta ocorre a cada minuto enquanto a central estiver aberta. O nome é o título fornecido pela API; quando não existir, é exibido um ID curto. Sessões descobertas sem eventos ainda não têm agentes nem coordenador conectado.

O instalador também adiciona hooks ao arquivo de usuário `%USERPROFILE%\.codex\hooks.json` (ou `CODEX_HOME`), preservando os hooks anteriores. Reabra o aplicativo e revise/autorize os hooks de Mission Control em suas configurações ou no comando `/hooks`. O instalador não ignora a etapa de confiança. Os hooks registram atividades de sessões de trabalho executadas pelo Codex local, inclusive CLI; conversas normais da nuvem do ChatGPT não são rastreadas. Não são guardados prompts, saídas, transcrições ou argumentos de ferramentas. Sessões de trabalho hospedadas exclusivamente na nuvem não são descobertas pela API local.

Para habilitar/desabilitar a opção depois: `python instalar.py --work-auto` / `python instalar.py --work-off`. Os registros anteriores permanecem disponíveis.

### Claude: detecção local e Cowork

Confirme **Monitorar automaticamente todos os projetos Claude Code locais** para instalar hooks no arquivo de usuário do Claude Code, sem precisar configurar cada projeto. A opção `python instalar.py --claude-auto` habilita; `--claude-off` desabilita os hooks próprios, mantendo outros hooks. Retome as sessões para receber eventos.

O Claude Cowork em nuvem não disponibiliza uma listagem pessoal de sessões por MCP local. A API de conformidade da Anthropic exige acesso organizacional autorizado. Para Cowork, mantenha a integração MCP e as instruções de sincronização do coordenador (uma vez por conversa ou nas instruções do projeto). Não é necessário importar JSON no Cowork conectado. Nenhuma base privada do Claude Desktop é vasculhada. Pedidos de aprovação nativos de uma plataforma devem ser respondidos nela; perguntas registradas pelo MCP continuam respondíveis na central.

### Codex

A opção do instalador usa `codex mcp add` para registrar o servidor local sem alterar outras entradas. Requer o CLI disponível no PATH. Se já houver uma entrada diferente com o mesmo nome no Codex, o instalador não a substitui. Reinicie o Codex após registrar. Para ativar posteriormente, execute `python instalar.py --codex` na pasta do programa. Envie o prompt de coordenador abaixo ao iniciar cada conversa. O relato ocorre quando o agente usa as ferramentas MCP, não captura automática de todas as conversas.

### ChatGPT na web

Abra **Importar atualização de outra conversa**, copie o prompt para a conversa do ChatGPT, cole o JSON devolvido no painel e confirme. A importação registra apenas atualizações declaradas no JSON. A conversa importada não recebe perguntas ou consultas da central. Uma integração automática com o ChatGPT na web exigirá um servidor MCP remoto autorizado (ou túnel MCP seguro), autenticação e permissões do plano; esta versão não expõe o banco na internet.

## Quadro de tarefas: atribuir e executar

Na janela independente, arraste um cartão de **Pendentes** ou **Bloqueadas** para **Em andamento**, ou sobre a estação de um agente. Também pode clicar **Executar** no cartão. Confirme a conversa e o responsável na janela de confirmação. Se a origem for uma conversa importada, escolha uma sessão Claude ou Work/Codex realmente conectada; somente o título e os identificadores da tarefa serão disponibilizados ao destinatário.

A solicitação é guardada na fila persistente. Se o alvo for uma sessão local descoberta pela API do Codex, a central tenta encaminhar o comando usando `codex queue --thread ... --resume`. Isso pode acordar a sessão, mas não garante que o agente começou; exige o CLI e um daemon local compatíveis. O agente usa MCP `detalhar_execucao` para obter a tarefa, e `atualizar_execucao` para confirmar o início, bloqueio ou conclusão.

No Claude, o coordenador consulta `consultar_execucoes` ou o campo `executions` de `consultar_solicitacoes`. Se ele estiver inativo ou desconectado, a tarefa aguarda sua próxima consulta. Ele deve delegar ao agente responsável indicado e reportar o estado real. Não se tenta acordar conversas Claude na nuvem por mecanismos não autorizados.

A tarefa original não muda de coluna até o agente confirmar; pedidos ativos duplicados são rejeitados. A execução não substitui aprovações pendentes e uma tarefa bloqueada com decisão pendente não é retomada automaticamente. Não é possível arrastar tarefas concluídas para fingir nova execução.

## Como abrir a central

- **Janela própria:** atalho Mission Control na área de trabalho, ou `Abrir-Mission-Control.bat` em `%LOCALAPPDATA%\MissionControlClaude`.
- **Dentro do Claude (opcional):** peça para abrir o Mission Control utilizando a ferramenta MCP abrir_mission_control.

O painel consulta o banco de dados local a cada cinco segundos enquanto aberto. No escritório virtual, cada mesa exibe a atividade atual, a indicação **Aguardando resposta** se houver pergunta pendente daquele agente, ou **Ocioso** quando aguarda trabalho. Agentes sem atualização permanecem identificados como tal, sem supor que estão trabalhando. Selecione uma conversa para isolar agentes, tarefas, perguntas e delegações. Selecione **Todos os projetos / Todas as conversas** para obter a visão consolidada.

## Configurar os agentes da nuvem (Cowork)

Envie o seguinte prompt **em cada conversa que deseja monitorar**:

> Utilize o Mission Control como central de gerenciamento deste projeto. Registre o estado real dos agentes e tarefas com sincronizar_escritorio, usando project estável, session único e permanente para esta conversa e conversation_title legível. Preserve os IDs dos agentes e tarefas ao retomar a conversa. Atualize ao iniciar, delegar, concluir, bloquear ou trocar tarefas. Registre perguntas e solicitações de aprovação com registrar_pergunta; consulte minhas decisões com consultar_respostas e confirme_recebimento. Consulte também as solicitações enviadas pelo usuário com consultar_solicitacoes e responda com responder_solicitacao. Consulte também consultar_execucoes e o campo executions de consultar_solicitacoes; ao iniciar, concluir ou bloquear uma execução solicitada, use atualizar_execucao com o ID recebido. Delegue ao responsável indicado. Consulte as filas durante a execução e antes de retomar etapas bloqueadas. Não invente atividades nem leia dados de outras conversas.

**Atalhos de teclado:** Enter envia a mensagem nos campos de resposta e consulta; Shift+Enter cria uma nova linha. Enter envia uma resposta textual por padrão, sem aprovar ou recusar automaticamente. Caso tenha escolhido deliberadamente Aprovar ou Recusar, Enter na etapa de confirmação confirma a escolha.

Para uma decisão, use a seção **Perguntas e decisões** do painel, escolha Aprovar, Recusar ou Responder e confirme. A seção abre na aba **Pendentes**. Após confirmar, a pergunta sai da fila e passa para a aba **Histórico**, onde é possível consultar a pergunta, a decisão, a resposta, a data e a confirmação de recebimento pelo coordenador. Ambas as abas respeitam os filtros de projeto e conversa. A decisão fica registrada localmente; o coordenador deve consultar a resposta antes de executar qualquer ação.

Para uma consulta, selecione a conversa e escreva em **Consultar coordenador**. A resposta será exibida quando o coordenador usar a ferramenta correspondente. Use **Fechar resposta** para dispensar toda a consulta respondida; ela deixa de aparecer na central, inclusive após reiniciar. O registro original é preservado no banco local, sem aba de histórico para essa consulta.

## Claude Code (local)

O instalador pode adicionar hooks ao arquivo `.claude/settings.local.json` de um projeto. Os hooks registram eventos suportados de sessões locais, incluindo início e fim de subagentes, ferramentas, tarefas e bloqueios. Reabra as sessões após instalar e aprove somente hooks cujo caminho você reconhece.

Para registrar um novo projeto a partir do código-fonte:

```powershell
python src/instalar.py --projeto "C:\Caminho\MeuProjeto"
```

## Notificações

Na janela própria, clique em **Ativar notificações** e conceda a permissão do navegador, se disponível. O painel sinaliza perguntas pendentes, novas perguntas e respostas do coordenador. Mantenha a janela aberta ou minimizada; o navegador e o Windows podem limitar avisos em segundo plano.

## Privacidade e escopo

- O SQLite é local e pertence à instalação daquele computador. Não há sincronização entre máquinas.
- A janela independente usa apenas loopback (127.0.0.1), protegida por token de sessão; não expõe o banco na rede.
- Nenhum banco de dados, histórico de projetos, credencial, token ou configuração de usuário faz parte deste repositório.
- Os hooks não armazenam prompts integrais, transcrições, parâmetros gerais de ferramentas ou saídas. O coordenador deve evitar registrar dados privados desnecessários.
- A captura de agentes na nuvem depende de o coordenador usar as ferramentas MCP; não é uma leitura automática de todos os chats nem uma forma de iniciar, interromper ou acordar agentes remotos.
- A renderização dentro do Claude depende de o host oferecer suporte a MCP Apps. A janela local funciona independentemente do painel embutido.

## Desenvolvimento

Consulte o [guia de desenvolvimento](https://github.com/joaovictortf2/Mission-Control/blob/main/docs/DESENVOLVIMENTO.md) para executar o codigo-fonte e os testes.

## Atualização e remoção

### Atualizador pela internet (v1.10.0+)

Instale esta versão pelo BAT uma única vez. Depois, ao abrir a central, ela consulta o manifesto público `updates/latest.json` no repositório oficial do Mission Control, sem enviar conversas, tarefas, arquivos ou tokens. O botão **Atualizações** permite verificar e instalar uma versão nova. A opção de instalar automaticamente é desativada por padrão; quando habilitada, a instalação automática só é iniciada sem agentes em execução conhecidos. A central bloqueia a troca de arquivos enquanto uma instrução própria do Codex estiver ativa. Para uma atualização manual, termine o trabalho externo e reinicie as sessões Claude/Codex após a troca, para carregarem o código MCP atualizado.

O atualizador baixa somente o pacote da versão indicada no repositório oficial por HTTPS, valida tamanho, SHA-256, inventário e nomes de arquivos, e rejeita redirecionamentos e caminhos inesperados. O digest não é uma assinatura digital independente: confie somente no repositório oficial e proteja o acesso administrativo ao GitHub. Se não houver internet, o aplicativo continua funcionando normalmente.

O sistema mantém o mesmo diretório `%LOCALAPPDATA%\MissionControlClaude`; substitui arquivos listados, adiciona novos e remove apenas arquivos do inventário anterior que ficaram obsoletos. O SQLite, configurações, hooks, atalhos e histórico não são substituídos. O antigo servidor local encerra e o novo usa a mesma porta, para recarregar a janela. A última versão dos arquivos de programa é mantida em `update-backup`. Pacotes e arquivos temporários são limpos após confirmação da nova versão. Se a inicialização falhar, o atualizador tenta restaurar os arquivos anteriores e reiniciar o servidor. O backup é de código, não substitui o backup regular do seu banco de dados.

Em caso de interrupção do computador durante a troca, não apague `update-backup` nem a pasta `.mc-update-*` de recuperação. Aguarde o atualizador; se a janela não voltar, preserve esses diretórios e procure suporte ou reinstale a versão correta do BAT. Nunca reinstale enquanto a atualização estiver em andamento.

Para desativar a abertura automática, execute o instalador e responda N à opção correspondente. O monitor fica na pasta Inicializar do Windows, não depende do Claude e não inicia o próprio Claude. A janela embutida no chat, por ser parte do Claude, não pode continuar aberta quando ele fecha.

Para atualizar uma instalação feita pelo BAT, feche o Claude Desktop e a central, execute a versão mais recente, confirme a instalação e reabra o Claude. O banco SQLite não é sobrescrito. Para desinstalar, feche o Claude, remova apenas a entrada MCP mission-control e os hooks associados em cada projeto; preserve o banco se desejar manter os registros.

Veja [CHANGELOG.md](https://github.com/joaovictortf2/Mission-Control/blob/main/CHANGELOG.md) para o histórico das versões. Os commits do início do projeto foram reconstruídos a partir dos instaladores e pacotes salvos, em ordem de versão, não correspondendo a hashes de commits históricos preexistentes.

### Ícone oficial no Windows

A partir da versão 1.10.1 o ícone oficial acompanha o pacote. Após atualizar, feche e reabra a janela pelo atalho Mission Control. Os atalhos existentes da instalação são atualizados sem alterar a preferência de abertura automática. Se o Windows mostrar o ícone antigo em um item fixado, desafixe e fixe novamente a janela. No modo alternativo Edge/Chrome, o navegador controla a identidade da barra de tarefas; para o ícone próprio use a janela nativa opcional.
