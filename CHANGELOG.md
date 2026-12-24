# Histórico de versões

Os marcos abaixo foram reconstituídos a partir dos artefatos salvos durante o desenvolvimento do Mission Control. As versões foram commitadas em ordem, com tags locais, para preservar o estado do código correspondente a cada instalador.

## 2.0 — preview de desenvolvimento (não publicado como atualização estável)
- **Mensagens para a conversa**: escreva do painel para o Claude, inclusive nas conversas da nuvem. O painel mostra se a mensagem está guardada, foi entregue ou respondida.
- Opção **Abrir junto com o Windows**, desligada por padrão, e texto pronto para o Claude registrar o andamento em todas as conversas.
- O aplicativo abre direto no painel com todas as conversas. Saem da tela **Nova conversa**, **Visão consolidada** e **Importar conversa**; conversas e históricos já registrados são preservados.
- Botão **Entrar**: login no navegador e conexão automática do computador, sem copiar endereço ou credencial. A nuvem continua opcional.
- Contas criadas pela própria pessoa com Google e link de convite; página do responsável para convites e acessos; exclusão da conta e dos dados da nuvem.
- Limpeza automática dos registros antigos da nuvem, menos tráfego e renovação do acesso enquanto o computador é usado.
- Ponte experimental para ingestão de estados de conversas autorizadas na nuvem.
- Assistente de integrações para nuvem própria: infraestrutura, teste HTTPS de leitura sem persistência, conexão explícita, URL MCP copiável, status de sincronização e desconexão sem apagar dados locais.
- Autorização de leitura e escrita separada por credencial, sem senhas de contas.
- Cliente desktop opt-in; o serviço remoto e a autenticação OAuth de produção
  exigem configuração e validação separadas.
- Importação local em lote de catálogos ZIP/JSON do ChatGPT e Claude (formato Claude experimental), sem persistir mensagens; títulos e identificadores derivados não são publicados por MCP.
- Gateway HTTPS com verificação de tokens OAuth, allowlist de clientes, recurso assinado, limites de requisições e credenciais de leitura separadas.
- Migração Supabase PostgreSQL com RLS, cotas, revogação e testes SQL; portal de consentimento e modelo de manifesto OAuth. A implantação, os testes SQL reais e a revisão pública permanecem pendentes.

## v1.10.2
- Corrige leitura UTF-8 da lista MCP do Codex no Windows, evitando falha CP1252 durante registro.
- Mensagem clara em caso de resposta JSON inválida, sem alterar configuração existente.

## v1.10.1
- Identidade visual oficial no painel e nos ícones PNG/ICO do aplicativo e dos atalhos Windows.
- Atualização dos atalhos existentes após a troca de versão, sem modificar a configuração de inicialização. Feche e reabra a janela para aplicar o ícone nativo.

## v1.10.0
- Atualizador integrado ao aplicativo, consulta de versão no GitHub e opção de instalação automática quando não houver agentes trabalhando.
- Pacote HTTPS com SHA-256, tamanho e inventário explícito; substituição dos arquivos do aplicativo na mesma pasta, sem apagar dados ou configurações.
- Backup dos arquivos gerenciados da versão anterior e retorno quando a nova versão não inicia. Instalador ZIP também disponível para a primeira atualização.

## v1.9.0
- Nova tela inicial com compositor, pasta de projeto e navegação lateral pesquisável.
- Visões por conversa e consolidada, com tarefas, decisões e agentes isolados.
- Criação e retomada de conversas próprias pelo app-server oficial do Codex local, sem elevação automática de permissões.
- Instruções enviadas pela central e respostas recebidas ficam no histórico local; não importa transcrições externas.

## v1.8.1
- Reorganiza o repositorio em `src/`, `tests/`, `installers/` e `docs/`.
- Mantem os instaladores anteriores e separa o manual da documentacao de desenvolvimento.
- Nenhuma alteracao de funcionalidade ou banco de dados.

## v1.8.0
- Kanban com arrastar e soltar para solicitar execução ou delegar a um agente.
- Fila persistente, seleção de conversa conectada e tentativa de acordar Codex local por comando oficial.
- Estados reais confirmados por MCP, proteção contra solicitações duplicadas e aprovações pendentes.
- Conversas importadas podem encaminhar tarefas a destinos autorizados, sem fingir conexão.

## v1.7.0
- Descoberta opt-in de sessões Work/Codex locais pela API oficial de metadados, sem importar mensagens.
- Hooks globais opcionais do Codex e Claude Code para registrar novas sessões, retomadas, agentes e atividades reais.
- Sessões descobertas sem atividade aparecem sem agentes fabricados.
- Mantém integração MCP do Cowork; nuvem sem listagem automática.

## v1.6.1
- Permite atualizar registro MCP existente do Claude, com consentimento e backup.
- Copia a base anterior para uma instalação vazia, se autorizado, sem apagar a original.
- Não sobrescreve bases que já possuem dados nem substitui outros MCPs.

## v1.6.0
- Central independente com atalho próprio e abertura opcional ao iniciar o Windows.
- Janela nativa opcional via pywebview, com alternativa em modo aplicativo do navegador.
- Integração opcional com Codex local, identificação e filtro de plataformas.
- Importação manual para ChatGPT web; sem acesso remoto automático.
- Mantém os dados e integrações anteriores.

## v1.5.6
- Corrige leitura do pacote integrado em arquivos BAT baixados com finais de linha LF ou CRLF.
- Exibe mensagem clara quando o pacote está ausente e mantém a verificação SHA-256 antes da extração.

## v1.5.5
- Enter envia respostas textuais e consultas ao coordenador; Shift+Enter insere uma nova linha.
- Aprovações e recusas mantêm a etapa explícita de confirmação.
- Evita disparos repetidos e envio durante a composição de caracteres pelo teclado.

## v1.5.4
- Mesas do escritório virtual exibem a atividade real em vez do status genérico de execução.
- Perguntas pendentes por agente, projeto e conversa ganham prioridade visual; agentes livres aparecem como ociosos.
- Textos longos quebram linhas e atividades desatualizadas não são apresentadas como atuais.

## v1.5.3
- Fechar resposta dispensa toda a consulta respondida da central de forma persistente, sem apagar o registro original.
- Abertura automática opcional com Claude Desktop via monitor independente no Windows.
- Janela em perfil dedicado do navegador; evita depender da janela do Claude.

## v1.5.2
- Botão para fechar e reabrir a resposta do coordenador sem apagar o histórico, mantendo o estado durante as atualizações automáticas do painel.

## v1.5.1
- Correção dos cartões da equipe: atividade e nomes de projetos/conversas quebram linhas em telas estreitas, sem barra de rolagem horizontal.

## v1.5.0
- Perguntas pendentes separadas do histórico de decisões.
- Histórico com resposta, data de decisão e confirmação de recebimento, filtrado por projeto/conversa.
- Nenhum registro anterior é apagado; o banco e a integração MCP permanecem compatíveis.

## v1.4.0
- Central em janela dedicada do navegador, serviço local com autenticação por token.
- Consultas do usuário ao coordenador, respostas e notificações.
- Atalho opcional na área de trabalho e BAT atualizado.
- Banco compartilhado com a integração MCP local.

## v1.3.0
- Perguntas e solicitações de decisão por conversa.
- Confirmação explícita de aprovar, recusar ou responder.
- Consulta e confirmação de leitura pelo coordenador.

## v1.2.0
- Vários projetos e conversas, filtros e identificadores estáveis.
- Consolidação de agentes, tarefas e eventos.

## v1.1.0
- Sincronização em lote do escritório na nuvem.
- Tarefas sem responsável e histórico sem duplicação de eventos idênticos.
- Origem dos dados distinguida no painel.

## v1.0.1
- Descoberta das diferentes pastas de configuração do Claude Desktop no Windows.
- Instalador BAT independente, com verificação de integridade e backup.

## v1.0.0
- Primeiro painel MCP, escritório virtual, mapa e Kanban.
- Captura de eventos locais do Claude Code e registro de agentes via MCP.
