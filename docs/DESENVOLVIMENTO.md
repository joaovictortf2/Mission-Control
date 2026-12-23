# Desenvolvimento

Requisitos: Python 3.10+ e Node.js para os testes JavaScript. Execute os comandos abaixo na raiz do repositório, no PowerShell.

## Executar o código-fonte

```powershell
python src/abrir_janela.py
```

Os módulos Python ficam juntos em `src/`, assim como o HTML e o inicializador BAT. As integrações devem ser configuradas conforme o [manual](MANUAL.md).

## Executar testes

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
Get-ChildItem tests/test_*.js | ForEach-Object { node $_.FullName; if ($LASTEXITCODE -ne 0) { throw "Falha em $($_.Name)" } }
```

Os testes Python verificam armazenamento, integração, descoberta, execução de tarefas e instalador. Os testes JavaScript verificam a interface. Eles não são distribuídos dentro do instalador.

## Gerar instalador

```powershell
python installers/build_installer.py 1.10.0
cmd /d /c installers\Instalar-Mission-Control-v1.10.0.bat /verificar
```

O gerador utiliza o cabeçalho do instalador 1.8.0 como base e gera um ZIP embutido com uma lista explícita de componentes, checksum SHA-256 e finais de linha CRLF. O manual é empacotado como `README.md` para consulta após a instalação. Não são incluídos bancos locais, testes, credenciais ou configurações pessoais.

Para publicar uma versão, atualize os identificadores de versão no código e documentação, gere o BAT, execute todos os testes, registre a alteração no `CHANGELOG.md` e faça o commit. Os instaladores antigos devem permanecer inalterados. No GitHub, uma Release pode disponibilizar o BAT como arquivo de download.

O gerador também cria `installers/Mission-Control-vX.Y.Z.zip` para download manual, o pacote de arquivos gerenciados `updates/Mission-Control-vX.Y.Z.zip` e o manifesto `updates/latest.json`. Publique pacote e manifesto juntos no mesmo commit. Os arquivos de instalação devem manter a compatibilidade com o banco da versão anterior para permitir recuperação; não coloque dados locais, chaves ou segredos nos pacotes. O manifesto deve apontar à versão mais recente e os pacotes anteriores devem permanecer imutáveis.
