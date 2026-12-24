---
name: sincronizar-mission-control
description: Sincroniza o estado real de agentes e tarefas da conversa ativa com um relay privado Mission Control autorizado, sem coletar histórico de outras conversas.
---

# Sincronização da conversa ativa

Use exclusivamente quando o usuário habilitar explicitamente o Mission Control para esta conversa e a ferramenta MCP `sync_office` estiver disponível. Não solicite senha, cookie, token, credencial, ou transcrição ao usuário. A autorização é tratada pela instalação do conector, fora da conversa.

## O que enviar

- `event_id`: um identificador único do evento, estável em tentativas de reenvio do mesmo conteúdo. Use um novo ID ao enviar um estado novo. Nunca reutilize um ID para conteúdo diferente.
- `platform`: `chatgpt` ou `claude`, de acordo com a plataforma real.
- `office`: objeto contendo `project` (identificador estável do projeto), `session` (identificador estável e exclusivo, prefixado `chatgpt-`, `claude-` ou `cloud-`), `conversation_title`, `agents` e `tasks`.
- Em `agents`, use IDs estáveis, nomes, estado (`working`, `idle`, `done`, `blocked`, `stopped`, `unknown`), atividade curta e `parent` apenas se o superior for conhecido.
- Em `tasks`, use `id`, `title`, `status` (`todo`, `working`, `done`, `blocked`) e `agent` (ID real ou vazio quando não atribuído).

Obtenha a identidade da sessão por metadados oficiais disponibilizados ao agente, ou um identificador estável já associado a esta conversa. Se estiver indisponível, crie um identificador opaco para a conversa com autorização e reutilize-o sempre que ele estiver preservado no contexto; nunca o derive de texto privado, de títulos compartilhados entre conversas ou de dados de outra sessão. Não alegue deduplicação entre sessões se essa identidade se perder. Não fabrique vínculos, nomes, estados, conclusões ou tarefas ausentes. Use `unknown` apenas para agentes conhecidos cujo estado não foi confirmado.

Envie apenas um resumo operacional mínimo. Não inclua prompts, respostas completas, transcrições, URLs privadas, segredos, caminhos de arquivos locais, mensagens de aprovação ou conteúdo pessoal. Remova dados sensíveis inclusive dos campos de texto permitidos. IDs devem ser opacos, não e-mails, nomes pessoais ou credenciais.

## Quando chamar a ferramenta

Após consentimento, use `sync_office` no começo do trabalho, depois de delegações reais ou mudanças confirmadas de status, e na conclusão da tarefa quando a ferramenta estiver disponível e a política da plataforma permitir. Um pedido pendente pode ser resumido como atividade bloqueada; não tente aprovar, encaminhar, executar ou alterar a decisão do usuário. Não declare transmissão automática para eventos que a plataforma não entregou. Este plugin não instala hooks de monitoramento global.

Se a chamada falhar ou for recusada, não contorne o controle nem reenvie cegamente. Preserve o último estado confirmado, informe que a atualização não foi entregue e repita apenas com o mesmo `event_id` e conteúdo quando apropriado. Se a plataforma pedir confirmação de escrita, aguarde resposta. Não repita o pedido de confirmação para forçá-la.

Se o usuário desativar ou desconectar a sincronização, pare as chamadas. Não tente conectar outros chats, reabrir conversas arquivadas, carregar todo o histórico nem obter dados por APIs privadas.
