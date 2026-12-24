# Mission Control Preview 2.0 — instalação isolada

Este pacote é somente para testar o assistente de nuvem própria. **Não é uma atualização da versão estável.** A conexão OAuth real com ChatGPT e Claude ainda requer homologação.

1. Instale Python 3.10 ou superior, se necessário.
2. Extraia o ZIP e execute `Instalar-Mission-Control-Preview-2.0.0.bat`.
3. Confirme a extração. O instalador usa exclusivamente `%LOCALAPPDATA%\MissionControlPreview-2.0.0`. Não sobrescreve pasta existente. Se já instalou, abra pelo atalho ou por `Abrir-Mission-Control-Preview.bat` dentro dessa pasta.
4. Selecione a criação dos atalhos **Mission Control Preview 2.0** e a abertura da janela, se desejar. A prévia usa a janela de aplicativo Edge/Chrome com perfil separado; não instala componentes adicionais.
5. Abra **Configurações → Integrações** e percorra Infraestrutura, Conexão e Plataformas. Para teste real use exclusivamente sua API HTTPS autorizada e a credencial de leitura gerada no seu portal. Clique em Testar conexão antes de Conectar. Sem API configurada é possível consultar a interface, mas não receber estados reais da nuvem.

O banco SQLite, os tokens protegidos por DPAPI, o estado da janela e o perfil de navegador ficam na pasta exclusiva da prévia. Nenhuma conversa existente é copiada. Descoberta automática e execução local de Codex, registro MCP/hook, inicialização automática e atualizações estão desativados. A versão estável continua funcionando em sua própria pasta.

- Para verificar a integridade sem instalar: `Instalar-Mission-Control-Preview-2.0.0.bat /verificar`.
- Para remover a prévia, feche sua janela e aguarde o processo local finalizar; remova somente a pasta e os atalhos **Preview 2.0** após preservar os dados da prévia que desejar. Não remova a pasta `MissionControlClaude`.
- [Guia de configuração de nuvem própria](https://github.com/joaovictortf2/Mission-Control/blob/cloud-sync-preview/docs/NUVEM-PROPRIA.md).

Não carregue dados reais confidenciais até validar autenticação, revogação, isolamento e segurança da sua hospedagem.
