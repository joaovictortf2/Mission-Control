"""Assistente interativo do instalador portatil do Mission Control."""
import pathlib, sys
import instalar

def select_config():
    candidates=instalar.desktop_candidates()
    existing=[x for x in candidates if x.is_file()]
    options=existing or candidates
    if len(options)==1:
        return options[0]
    if not options:
        print('Nao encontrei o Claude Desktop. Abra o aplicativo instalado uma vez e feche-o.')
        print('Se necessario, abra Configuracoes > Desenvolvedor > Editar configuracao.')
        return None
    print('Foram encontradas varias configuracoes possiveis:')
    for i,path in enumerate(options,1):
        print(f'  {i}. {path}')
    while True:
        value=input('Escolha o numero da configuracao correta (Enter cancela): ').strip()
        if not value:return None
        if value.isdigit() and 1<=int(value)<=len(options):
            return options[int(value)-1]
        print('Escolha invalida.')

def main():
    print('\nMISSION CONTROL v1.3 | Configuracao do Claude Desktop')
    print('Arquivos do programa: '+str(pathlib.Path(__file__).resolve().parent))
    print('O instalador preserva outros servidores MCP e cria backup da configuracao.')
    print('Nao utiliza internet e nao solicita permissao de administrador.')
    close=input('\nConfirma que fechou completamente o Claude Desktop? [S/N]: ').strip().lower()
    if close!='s':
        print('Configuracao cancelada. Feche o Claude Desktop e execute o BAT novamente.')
        return 1
    config=select_config()
    if config is None:
        print('Nenhuma configuracao foi alterada.')
        return 1
    print('\nConfiguracao selecionada: '+str(config))
    if input('Registrar Mission Control nessa configuracao? [S/N]: ').strip().lower()!='s':
        print('Configuracao cancelada.')
        return 1
    try:
        instalar.desktop(str(config))
    except (OSError, ValueError, TypeError) as exc:
        print('Erro ao registrar o Mission Control:',exc)
        return 1
    print('\nOpcional: monitore um projeto local do Claude Code.')
    print('Informe a pasta completa do projeto ou pressione Enter para pular.')
    directory=input('Pasta do projeto: ').strip().strip('"')
    if directory:
        try:
            instalar.project(directory)
        except (OSError, ValueError, TypeError) as exc:
            print('O Claude Desktop foi configurado, mas os hooks do projeto nao foram instalados:',exc)
            print('Voce pode repetir esta etapa posteriormente.')
    print('\nINSTALACAO DO MCP CONCLUIDA.')
    print('Abra novamente o Claude Desktop e, em um chat, envie:')
    print('Abra o Mission Control utilizando a ferramenta MCP abrir_mission_control.')
    print('A interface embutida depende do suporte a MCP Apps da versao do Claude.')
    print('Para dados reais no Claude Code, reabra as sessoes dos projetos configurados.')
    print('Para escritorios na nuvem (Cowork), peca ao coordenador que use sincronizar_escritorio.')
    print('Informe projeto, sessao exclusiva por conversa, conversation_title, IDs fixos e atividades verificadas.')
    print('Para perguntas do escritorio, use registrar_pergunta e consultar_respostas.')
    return 0

if __name__=='__main__':
    sys.exit(main())
