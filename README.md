# Mission Control

**Central de acompanhamento de agentes para Claude Desktop | v1.5.6**

Um painel local para acompanhar escritórios de agentes, projetos e conversas, registrar decisões de aprovação, consultar coordenadores e receber avisos de atividade. Inclui dashboard, escritório virtual, mapa de delegações, Kanban e uma janela independente do navegador.

## Instalação rápida (Windows)

1. Instale o [Claude Desktop](https://claude.com/download) e abra-o ao menos uma vez.
2. Instale [Python 3.10 ou superior](https://www.python.org/downloads/windows/) e confirme que `python` ou `py` funciona no terminal.
3. Baixe o arquivo [Instalar-Mission-Control-v1.5.6.bat](installers/Instalar-Mission-Control-v1.5.6.bat) (no GitHub, use a opção de baixar o arquivo).
4. Feche completamente o Claude Desktop, inclusive na bandeja do Windows.
5. Execute o BAT e confirme a extração dos arquivos e o registro do servidor MCP.
6. Caso use Claude Code local, informe a pasta do projeto quando solicitado. Para agentes na nuvem, pressione Enter para pular essa etapa.
7. Se desejar, confirme a criação do atalho **Mission Control** na área de trabalho.
8. Confirme **Abrir Mission Control automaticamente ao iniciar Claude Desktop?** (S recomendado).
9. Reabra o Claude Desktop. A janela própria será aberta por um monitor independente do Claude. Se já estiver ativa, não abre uma segunda.

O instalador v1.5.6 aceita arquivos com finais de linha Windows (CRLF) ou Unix (LF), incluindo downloads diretos do GitHub. Se a instalação anterior falhou com IndexError, baixe novamente a versão atual. Para verificar o pacote sem instalar, execute o BAT com /verificar.

O BAT contém os arquivos necessários. Não requer instalação de dependências Python, privilégios administrativos ou desativação de proteções do Windows. Configurações existentes são preservadas e recebem backup.

> Se já houver uma instalação anterior registrada com caminho diferente, o instalador não a substitui silenciosamente. Use a instalação original ou revise a entrada MCP antes de migrar.

## Como abrir a central

- **Janela própria (independente):** abra o atalho Mission Control ou execute `Abrir-Mission-Control.bat` na pasta `%LOCALAPPDATA%\MissionControlClaude`.
- **Dentro do Claude:** envie no chat a mensagem:

  > Abra o Mission Control utilizando a ferramenta MCP abrir_mission_control.

O painel consulta o banco de dados local a cada cinco segundos enquanto aberto. No escritório virtual, cada mesa exibe a atividade atual, a indicação **Aguardando resposta** se houver pergunta pendente daquele agente, ou **Ocioso** quando aguarda trabalho. Agentes sem atualização permanecem identificados como tal, sem supor que estão trabalhando. Selecione uma conversa para isolar agentes, tarefas, perguntas e delegações. Selecione **Todos os projetos / Todas as conversas** para obter a visão consolidada.

## Configurar os agentes da nuvem (Cowork)

Envie o seguinte prompt **em cada conversa que deseja monitorar**:

> Utilize o Mission Control como central de gerenciamento deste projeto. Registre o estado real dos agentes e tarefas com sincronizar_escritorio, usando project estável, session único e permanente para esta conversa e conversation_title legível. Preserve os IDs dos agentes e tarefas ao retomar a conversa. Atualize ao iniciar, delegar, concluir, bloquear ou trocar tarefas. Registre perguntas e solicitações de aprovação com registrar_pergunta; consulte minhas decisões com consultar_respostas e confirme_recebimento. Consulte também as solicitações enviadas pelo usuário com consultar_solicitacoes e responda com responder_solicitacao. Consulte as filas durante a execução e antes de retomar etapas bloqueadas. Não invente atividades nem leia dados de outras conversas.

**Atalhos de teclado:** Enter envia a mensagem nos campos de resposta e consulta; Shift+Enter cria uma nova linha. Enter envia uma resposta textual por padrão, sem aprovar ou recusar automaticamente. Caso tenha escolhido deliberadamente Aprovar ou Recusar, Enter na etapa de confirmação confirma a escolha.

Para uma decisão, use a seção **Perguntas e decisões** do painel, escolha Aprovar, Recusar ou Responder e confirme. A seção abre na aba **Pendentes**. Após confirmar, a pergunta sai da fila e passa para a aba **Histórico**, onde é possível consultar a pergunta, a decisão, a resposta, a data e a confirmação de recebimento pelo coordenador. Ambas as abas respeitam os filtros de projeto e conversa. A decisão fica registrada localmente; o coordenador deve consultar a resposta antes de executar qualquer ação.

Para uma consulta, selecione a conversa e escreva em **Consultar coordenador**. A resposta será exibida quando o coordenador usar a ferramenta correspondente. Use **Fechar resposta** para dispensar toda a consulta respondida; ela deixa de aparecer na central, inclusive após reiniciar. O registro original é preservado no banco local, sem aba de histórico para essa consulta.

## Claude Code (local)

O instalador pode adicionar hooks ao arquivo `.claude/settings.local.json` de um projeto. Os hooks registram eventos suportados de sessões locais, incluindo início e fim de subagentes, ferramentas, tarefas e bloqueios. Reabra as sessões após instalar e aprove somente hooks cujo caminho você reconhece.

Para registrar um novo projeto a partir do código-fonte:

```powershell
python instalar.py --projeto "C:\Caminho\MeuProjeto"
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

Todo o código Python usa a biblioteca padrão.

| Arquivo | Função |
|---|---|
| `server.py` | Servidor MCP, hooks, armazenamento, perguntas e consultas |
| `dashboard.html` | Interface interativa |
| `abrir_janela.py` | Servidor local e navegador em modo aplicativo |
| `instalar.py` | Descoberta de configurações e instalação de MCP/hooks |
| `setup_interativo.py` | Assistente de instalação |
| `Abrir-Mission-Control.bat` | Inicializador da janela própria |
| `installers/` | Instaladores autossuficientes das versões |

Para iniciar diretamente do código-fonte (depois de registrar o MCP):

```powershell
python abrir_janela.py
```

Para testar:

```powershell
python -m unittest -v
# Regressao da interface (Node.js):
node test_inbox.js
```

## Atualização e remoção

Para desativar a abertura automática, execute o instalador e responda N à opção correspondente. O monitor fica na pasta Inicializar do Windows, não depende do Claude e não inicia o próprio Claude. A janela embutida no chat, por ser parte do Claude, não pode continuar aberta quando ele fecha.

Para atualizar uma instalação feita pelo BAT, feche o Claude Desktop e a central, execute a versão mais recente, confirme a instalação e reabra o Claude. O banco SQLite não é sobrescrito. Para desinstalar, feche o Claude, remova apenas a entrada MCP mission-control e os hooks associados em cada projeto; preserve o banco se desejar manter os registros.

Veja [CHANGELOG.md](CHANGELOG.md) para o histórico das versões. Os commits do início do projeto foram reconstruídos a partir dos instaladores e pacotes salvos, em ordem de versão, não correspondendo a hashes de commits históricos preexistentes.
