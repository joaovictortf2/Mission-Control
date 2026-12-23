# Mission Control — Claude Desktop

Painel local de acompanhamento de agentes com três visões integradas: escritório virtual, mapa de delegações e gerenciamento de tarefas.

## Prévia imediata
Abra dashboard.html no navegador. O modo demonstração é fictício e devidamente identificado; não monitora o computador.

## Instalação no Windows
1. Extraia a pasta ZIP para um local permanente (exemplo: Documentos\mission-control).
2. Verifique se Python 3.10 ou superior está instalado: abra PowerShell e execute python --version.
3. No PowerShell, navegue até a pasta extraída (a que contém server.py e instalar.py).
4. Feche o Claude Desktop completamente, inclusive na bandeja, e execute:

    python instalar.py --desktop

5. Reabra o Claude Desktop e verifique nas configurações de desenvolvedor/conectores se o servidor mission-control está disponível. Em um chat habilitado para ferramentas MCP, diga:

    Abra o Mission Control com a ferramenta abrir_mission_control.

Se a versão/conta do Claude Desktop não disponibilizar MCP Apps locais, a ferramenta ainda fornece os dados em JSON; a interface inline não é garantida nesses ambientes. Não é uma modificação da interface nativa do aplicativo.

## Capturar atividade real do Claude Code

Para registrar eventos de sessões locais do Claude Code, inclusive as da área Code do Claude Desktop que executam hooks do projeto, execute (com seu caminho real):

    python instalar.py --projeto "C:\Caminho\MeuProjeto"

Reabra a sessão do projeto após instalar. Repita essa etapa para cada projeto monitorado. Se o Claude solicitar autorização para executar os hooks, verifique o caminho e aprove apenas se confiar no código. A instalação preserva outros hooks e servidores e gera backup das configurações alteradas.

Os eventos de início/fim da sessão, início/fim de subagente, ferramentas usadas, falhas, permissões, ociosidade e tarefas são armazenados em um banco SQLite local, criado automaticamente ao lado do servidor. O dashboard consulta o servidor a cada cinco segundos quando aberto e conectado. Os eventos que não carregam a identificação do subagente são atribuídos apenas à sessão que os emitiu. O progresso é calculado com tarefas observadas, não por estimativa de conclusão do código. Um agente sem evento recente passa a mostrar "Sem atualização" após 15 minutos; isso não prova que parou.

## Claude Desktop sem Code / outras ferramentas de agentes

As conversas normais não expõem automaticamente todos os eventos do Claude Code. Nesse caso, pode pedir ao Claude para usar registrar_agente para registrar atualizações verificáveis, passando: project, session, agent, name, status, activity. Campos opcionais: task, title, task_status, parent (id do agente que delegou). Use ids estáveis durante a execução e não invente atividades. A interface mostra apenas o que foi reportado.

## Privacidade e escopo

- Não envia dados a servidores externos; interface sem dependências remotas.
- Os hooks não guardam prompts integrais, parâmetros gerais de ferramentas, saídas ou transcrições; nomes de projeto, agentes, tarefas, ferramentas e estados são registrados.
- O mapa representa delegações observadas ou registradas, não acesso a pensamentos internos nem mensagens privadas.
- Não mede tokens, não controla agentes e não interrompe sua execução.
- Os dados permanecem no arquivo mission-control.sqlite3 até que você o exclua (com o Claude fechado). Os registros são locais e não têm expiração automática.
- Para desinstalar: feche Claude; restaure os backups das configurações se não houve outras alterações, ou remova somente a entrada mission-control do mcpServers e os comandos com server.py --hook de .claude/settings.local.json. Não apague outras configurações.

## Requisitos

Python 3.10+, Claude Desktop atualizado, suporte a servidor MCP local e, para o painel dentro do chat, suporte a MCP Apps. Nenhum pacote Python ou npm adicional é necessário. A interface é responsiva.


## Escritórios de agentes na nuvem (Cowork)

Versão 1.1: solicite ao coordenador que utilize a ferramenta MCP sincronizar_escritorio para registrar o escritório inteiro e as tarefas em lote. Use nomes de projeto, sessões e IDs estáveis. Solicite uma sincronização inicial, ao retomar a conversa e sempre que houver nova delegação, conclusão, bloqueio ou alteração comprovada de tarefa. Consulte o painel com abrir_mission_control. Atualizações em lote não criam eventos duplicados de agentes e tarefas quando o conteúdo não muda.

A consulta do painel ocorre a cada cinco segundos quando aberto e conectado, mas a atualização dos escritórios da nuvem depende do coordenador chamar a ferramenta. Não existe conexão direta com o ambiente remoto ou captura de mensagens internas nesta versão. O coordenador deve omitir dados privados e usar estado desconhecido quando não tiver confirmação. Não é preciso que o usuário lance agente por agente.


## Versão 1.2 - várias conversas

O painel consolida os projetos e os escritórios registrados nesta instalação. Cada conversa deve usar um session único e estável, além do campo conversation_title com um nome legível. Ao retomar uma conversa, preserve project, session e IDs dos agentes e tarefas. Se ela já foi registrada, reaproveite seus identificadores anteriores para evitar duplicidade. Escolha Todos os projetos / Todas as conversas para ver o conjunto, ou selecione uma conversa para ver seus agentes, tarefas, atividades e mapa de delegações. Repita a instrução de sincronização em cada conversa que queira acompanhar: a ferramenta não lista ou lê automaticamente todos os chats da conta Claude.


## Versão 1.3 - perguntas e decisões

O coordenador usa registrar_pergunta para publicar dúvidas e solicitações de aprovação de um agente já registrado. Use project, session, agent, question_id e question; o ID deve permanecer fixo e apontar para uma única pergunta. O usuário escolhe Aprovar, Recusar ou Responder na caixa Perguntas e decisões e confirma a ação. A resposta fica gravada na instalação local, sem executar a tarefa solicitada. O coordenador deve chamar consultar_respostas para a sua sessão antes de retomar etapas bloqueadas; após ler a decisão, use confirmar_recebimento. O painel não envia mensagens diretamente a outros chats nem acorda agentes da nuvem que estejam parados. Uma decisão já registrada não pode ser alterada pelo painel: solicite uma nova pergunta se for necessário reconsiderar.


## Versão 1.4 - central em janela própria

Execute Abrir-Mission-Control.bat na pasta do programa (ou o atalho Mission Control criado pelo instalador). A central abre uma janela independente do Edge ou Chrome e usa a mesma base SQLite do MCP. Se o navegador não suportar modo aplicativo, abre uma aba normal. O servidor roda apenas em 127.0.0.1, com token de sessão. Ao fechar a janela, o serviço encerra após 15 minutos sem consultas. Ative notificações pelo botão do painel e permita-as no navegador. O painel precisa estar aberto ou minimizado para avisar; notificações nativas dependem do navegador e das permissões.

Selecione a conversa, escreva em Consultar coordenador ou clique em Solicitar atualização. A ferramenta consultar_solicitacoes permite ao coordenador consultar a fila da própria conversa, e responder_solicitacao registra sua resposta. O painel não inicia, encerra ou acorda agentes da nuvem diretamente, nem sincroniza dispositivos distintos.
