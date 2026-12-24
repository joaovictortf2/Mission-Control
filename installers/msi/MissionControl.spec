# PyInstaller: dois programas na mesma pasta, sem autoextracao e sem compactador UPX.
#   MissionControl.exe     janela e servico local
#   MissionControlMCP.exe  servidor MCP e hooks (entrada e saida padrao)
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]
SRC = ROOT / 'src'
ICON = str(SRC / 'mission-control.ico')
DATAS = [(str(SRC / name), '.') for name in ('dashboard.html', 'mission-control-icon.png', 'mission-control.ico')]
DATAS.append((str(ROOT / 'LICENSE'), '.'))


def program(script, name, console):
    analysis = Analysis([str(SRC / script)], pathex=[str(SRC)], datas=DATAS,
                        # Instaladores antigos e componentes de teste ficam de fora.
                        excludes=['setup_interativo', 'setup_preview', 'unittest', 'pydoc', 'pip', 'setuptools', 'webview'])
    exe = EXE(PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True, name=name,
              console=console, icon=ICON, upx=False)
    return exe, analysis


app, app_analysis = program('abrir_janela.py', 'MissionControl', False)
mcp, mcp_analysis = program('server.py', 'MissionControlMCP', True)
COLLECT(app, app_analysis.binaries, app_analysis.datas,
        mcp, mcp_analysis.binaries, mcp_analysis.datas, upx=False, name='MissionControl')
