# Mission Control

<img src="src/mission-control-icon.png" alt="Mission Control" width="96">

**Central independente de agentes para Windows | v1.10.2**

Acompanhe projetos, conversas, agentes, tarefas e decisões de Claude e Codex em uma janela própria. Conversas do ChatGPT na web podem ser importadas manualmente.

Na tela inicial, crie uma conversa do Codex local ou abra um escritório existente pela barra lateral. O painel recebe eventos reais durante a execução e mantém as perguntas, tarefas e histórico separados por conversa.

## Preview de sincronização em nuvem (código-fonte)

Este ramo experimental prepara a ponte HTTPS entre conversas autorizadas
e o desktop. O serviço remoto e o plugin precisam de configuração separada.
A versão estável 1.10.2 e o manifesto de atualização continuam inalterados.
**Nuvem própria:** cada operador deve criar seu banco Supabase e sua hospedagem HTTPS; nenhuma infraestrutura central é fornecida. O desktop local continua funcionando sem nuvem.
Siga o [passo a passo de configuração](docs/NUVEM-PROPRIA.md).

> **Aviso de segurança (24/12/2026):** a distribuição da prévia 2.0.0 foi suspensa após relato de uma detecção grave pelo Microsoft Defender durante a tentativa de instalação. O arquivo afetado e a classificação ainda precisam de confirmação. Não baixe nem execute a prévia, não permita a ameaça e não desative o antivírus. Os instaladores foram retirados da árvore atual enquanto investigamos. O código-fonte permanece disponível para auditoria.

[Estado da prévia](docs/PREVIEW.md). [Migração para MSI e critérios de segurança](docs/MSI-SECURITY.md). [Código da demonstração visual offline](installers/msi/demo.html).

O preview não recebe dados de todas as conversas da conta, não acessa
históricos privados e não está disponível como plugin público aprovado.
O catálogo de histórico pode ser importado em lote a partir de uma exportação oficial
escolhida pelo usuário (ZIP/JSON de até 64 MiB); os títulos ficam no computador e
não são enviados por MCP. O formato Claude ainda exige validação com um arquivo real.

- [Guia da integração em nuvem](docs/CLOUD-CONNECTION.md)
- [Requisitos e limites de segurança](SECURITY.md)
- [Preparação OAuth, PostgreSQL/RLS e implantação HTTPS](docs/CLOUD-DEPLOYMENT.md)

## Instalação rápida

1. Instale [Python 3.10 ou superior](https://www.python.org/downloads/windows/).
2. **[Baixar o instalador v1.10.2 (ZIP)](https://github.com/joaovictortf2/Mission-Control/raw/refs/heads/main/installers/Mission-Control-v1.10.2.zip)** e extraia o BAT. Se preferir o arquivo sem ZIP, abra o [BAT no GitHub](installers/Instalar-Mission-Control-v1.10.2.bat) e clique no botão *Download raw file*.
3. Feche a central anterior e, se for configurar integrações, Claude/Codex. Execute o BAT extraído e siga as instruções.
4. Abra o atalho **Mission Control** na área de trabalho.

O instalador é autossuficiente: não inclui testes nem substitui a base de dados existente. A integração com cada plataforma é opcional.

**Atualizações:** a partir da v1.10.0, a janela verifica novas versões no GitHub. Use **Atualizações** para instalar na mesma pasta, com backup e preservação dos dados. A instalação automática é opcional e fica desativada por padrão.

## Documentação

- [Manual completo de instalação e uso](docs/MANUAL.md)
- [Guia de desenvolvimento e testes](docs/DESENVOLVIMENTO.md)
- [Histórico de versões](CHANGELOG.md)
- [Instaladores anteriores](installers/)

## Estrutura do repositório

| Pasta | Conteúdo |
|---|---|
| `src/` | Código do aplicativo, interface e integração MCP |
| `tests/` | Testes automatizados de Python e JavaScript |
| `installers/` | Instaladores BAT e gerador de pacotes |
| `updates/` | Manifesto da versão mais recente e pacotes do atualizador |
| `docs/` | Manual e guia de desenvolvimento |

O código é disponibilizado sob a [licença MIT](LICENSE).
