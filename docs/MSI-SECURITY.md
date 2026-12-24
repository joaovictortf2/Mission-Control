# Migração para MSI — validação e bloqueio de publicação

Estado em 24/12/2026: **em desenvolvimento; o MSI já é gerado e testado no GitHub Actions, mas nenhum instalador foi publicado**.
O incidente do Defender na tentativa de baixar a prévia 2.0.0 continua em investigação. Não se confirmou a origem do arquivo temporário `.crdownload`, nem se trata de um falso positivo confirmado. A distribuição desta prévia segue suspensa. Não desative, exclua ou contorne proteções do Windows.

## Arquitetura planejada

- Instalador Windows Installer nativo, com interface padrão WiX, ícone, atalhos por usuário, entrada em Aplicativos instalados e atualização MSI com rollback. `installers/msi/MissionControl.wxs` é compilado por `installers/msi/build_msi.py`.
- Separar os arquivos gerenciados pelo MSI (`%LOCALAPPDATA%\MissionControl\App`) dos projetos, SQLite, preferências e credenciais (`%LOCALAPPDATA%\MissionControl\Data`). O caminho dos dados, a proteção do atualizador legado e a migração explícita do banco estável com backup já foram implementados no código-fonte do futuro runtime standalone, com testes sintéticos. A homologação ponta a ponta no aplicativo empacotado ainda está pendente.
- Nenhum BAT autoextrator, custom action executável, instalação automática de dependências, alteração de política de scripts, execução como administrador, hooks ou ativação automática da integração no MSI. A integração, quando autorizada, será configurada no próprio aplicativo.
- O modelo de distribuição prevê um executável standalone auditado, com dependências identificadas e licenciadas. O executável é gerado com PyInstaller em pasta aberta, sem autoextração nem compactação, e ainda não tem assinatura nem auditoria.
- A versão estável e seu atualizador não são modificados neste trabalho. A migração futura deve impedir que o atualizador legado sobrescreva a instalação MSI.

## Ciclo completo em Windows real

O fluxo `.github/workflows/msi.yml` gera o executável e o MSI em uma máquina descartável do GitHub e executa `installers/msi/check_msi.py` com dados fictícios. O instalador não é anexado nem publicado. Aprovado em 24/12/2026:

- instalação por usuário, dois atalhos e arquivos idênticos ao inventário;
- pergunta de migração respondida na janela real, com banco antigo intacto, backup criado e projeto antigo no painel;
- servidor MCP empacotado registrando um agente que aparece no painel;
- reparo, atualização com dados preservados, recusa de versão mais antiga e remoção sem apagar dados;
- validação do Windows Installer, com ICE38, ICE64 e ICE91 suprimidas (perfil móvel e instalação para vários usuários);
- verificação do Microsoft Defender sem detecções no executável e no MSI, com a proteção em tempo real desligada na máquina do GitHub.

Não coberto: Defender em tempo real e SmartScreen, conta sem administrador, Windows 10/11 de mesa, assinatura e uso com contas reais de Claude e Codex.

A tela **Conectar Claude e Codex** (`src/integracoes.py`) registra `MissionControlMCP.exe`. O teste usa o Codex CLI real e uma configuração fictícia do Claude Desktop, executa os comandos registrados e desconecta tudo. O MSI não altera essas configurações ao ser removido: é preciso desconectar antes de desinstalar.

## Versão e atualizações

`build_msi.py` grava a versão do pacote em `app-version.txt`; painel, servidor MCP e Windows Installer mostram o mesmo número. O aplicativo consulta `updates/msi.json` na `main` (`{"schema":1,"version":"X.Y.Z"}`) e, havendo versão mais nova, apenas abre a página oficial de lançamentos. Nada é baixado ou executado pelo aplicativo: instalar sozinho exigiria assinatura com chave separada da hospedagem (portão 6). Enquanto `msi.json` não existir, nenhuma versão é anunciada. Publique a página de lançamento antes de criar esse arquivo.

## Evidência anterior, no ambiente de desenvolvimento

O alvo `installers/msi/fixture.py` cria exclusivamente um MSI de laboratório com um arquivo de texto inerte, sem incluir qualquer arquivo do aplicativo, sem usar o ZIP/BAT suspenso e sem ações de execução. Não é instalador de produto e não deve ser distribuído.

| Verificação | Resultado observado |
|---|---|
| Criação do banco MSI pela API nativa `msi.dll` | OK |
| `MsiVerifyPackageW` no MSI de laboratório | retorno 0 |
| Exportação das tabelas e verificação da lista de arquivos | OK, somente `fixture.txt` |
| Ausência de tabelas de ações personalizadas, binários, serviços e registro no fixture | OK |
| Teste estrutural XML do modelo de produto (por usuário, dois atalhos, sem ações personalizadas) | OK |
| Tentativa real de instalação do fixture em diretório descartável de teste | Bloqueada: `msiexec` retornou 1601; log: acesso negado ao conectar ao serviço (`0x80070005`) |
| Desinstalação, reparo, atualização, validação ICE e preservação de dados ponta a ponta | Feitas depois, no GitHub Actions (seção anterior) |
| Compilação do modelo WiX do produto | Feita depois, no GitHub Actions (seção anterior) |
| Antivírus, assinatura Authenticode, revisão oficial Microsoft | Pendentes |

Os dois testes de código (`python -m unittest discover -s tests -p test_msi_fixture.py -v`) passaram. Nenhum instalador de aplicativo foi gerado, executado, publicado ou disponibilizado ao usuário. A pasta de teste tinha apenas o arquivo sentinela após a tentativa bloqueada. Não fizemos nenhuma alteração de segurança para permitir a instalação.

## Prévia visual e evolução do runtime

`installers/msi/demo.html` é uma demonstração offline e interativa do fluxo planejado: boas-vindas, locais, revisão, progresso simulado, conclusão e dashboard de exemplo. Não executa comandos, não acessa a rede e não instala o aplicativo. A aparência do instalador WiX real ainda necessita de implementação e validação visual; a demonstração não é uma imagem de um MSI compilado.

Testes adicionais: 4 testes de caminhos e bloqueio do atualizador, 3 de identidade visual, 11 do atualizador legado e 5 do servidor passaram. O fluxo da demonstração e as verificações JS da nuvem/atualizador passaram. Dois dos oito testes de protocolo de nuvem foram interrompidos pelo ambiente com WinError 10053 durante conexões loopback; não foram contabilizados como aprovados. A instalação completa continua sem validação. A amostra foi encaminhada ao usuário para submissão à Microsoft, mas não há parecer oficial registrado neste documento.

## Migração da instalação BAT existente

O módulo `src/legacy_migration.py` identifica somente a base estável `MissionControlClaude/mission-control.sqlite3` no perfil atual. No primeiro lançamento da futura aplicação MSI, antes de abrir o serviço e o banco novo, a interface pedirá uma escolha explícita: migrar, iniciar sem importar ou cancelar. A biblioteca Tkinter e o módulo de migração precisam estar incluídos no futuro aplicativo standalone.

- A origem deve estar fechada. O marcador `window-state.json` pode sobrar após queda de energia, então a migração confere se a porta local do serviço antigo recusa conexão; qualquer resposta, demora ou marcador inválido bloqueia o procedimento. Uma atualização legada iniciada há menos de 10 minutos também bloqueia; um marcador mais antigo é sobra e não impede a migração. Gravação interrompida no banco pede para abrir a central antiga uma vez. O marcador e os arquivos antigos não são alterados. A migração usa backup SQLite em modo somente leitura, incluindo registros WAL já confirmados, verifica integridade/esquema e preserva o original.
- Cria uma cópia independente `legacy-migration-backup.sqlite3` e publica o banco novo sem substituir arquivos existentes, inclusive em caso de concorrência. Se já houver dados no destino, não faz mesclagem automática. O backup contém dados pessoais; permanece no perfil do usuário, nunca é enviado à nuvem.
- O histórico é preservado, mas execuções antigas em andamento são bloqueadas na cópia migrada até nova autorização, e turnos em execução passam a estado desconhecido. O backup retém o estado original. Credenciais, hooks, perfil de navegador, preferências de inicialização, arquivos executáveis e banco da prévia experimental não são copiados. Reconectar as plataformas é obrigatório.
- Os 10 testes de migração em bancos sintéticos passaram no Windows, incluindo autorização, integridade, WAL, recusa de destino existente, concorrência, instalação antiga em uso, recusa de banco inválido, backup independente e prevenção de reenvio. Os 4 testes de caminho e 5 do servidor também passaram após esta alteração. Não houve transferência de dados reais, instalação MSI nem teste da caixa de diálogo em aplicativo empacotado.

## Portões obrigatórios antes de publicar uma versão MSI

1. Encerrar o incidente e registrar o parecer da análise da amostra original (o envio ao portal Microsoft permanece pendente; preservamos o original e seus hashes).
2. Revisar o código e as dependências, produzir inventário/SBOM e corrigir todos os achados bloqueantes. A revisão estática inicial não constitui certificação de ausência de malware.
3. Implementar separação de dados e migração explícita com backup, validar rollback e desativar o mecanismo legado para instalações MSI.
4. Construir com toolchain oficial fixada e dependências revisadas. Verificar o modelo WiX compilado e as regras ICE em runner Windows isolado. O executável e o MSI devem usar assinatura Authenticode válida com carimbo de tempo. Não armazenar certificado ou chave privada no GitHub.
5. Realizar testes em VM Windows limpa com Defender ativo e atualizado: instalar sem admin, ícones/atalhos, execução normal, reparo, atualização, desinstalação, preservação de dados e confirmação das integrações opt-in. Submeter a amostra definitiva ao processo de segurança se houver detecção; não permitir arquivos detectados.
6. Verificar assinatura do pacote e do manifesto de atualização com chave pública de confiança separada da hospedagem, recusar adulterações/downgrade não autorizado e publicar somente após revisão independente.

Referências: [Windows Installer](https://learn.microsoft.com/windows/win32/msi/windows-installer-portal), [WiX UI](https://docs.firegiant.com/wix/tools/wixext/wixui/), [Microsoft SignTool](https://learn.microsoft.com/windows/win32/seccrypto/signtool), [Microsoft Security Intelligence](https://www.microsoft.com/en-us/wdsi/filesubmission).
