# Instalar o painel Mission Control

Copie o texto abaixo e cole em uma conversa nova do Claude. O painel é criado na sua conta, privado, e só você vê os dados.

```
Instale o painel Mission Control na minha conta do Claude, a partir de https://github.com/joaovictortf2/mission-control, ramificação "painel-claude", pasta "painel".

1. Baixe o repositório, leia o arquivo painel/index.html inteiro e me diga em uma linha se há algo estranho nele. Se houver, pare.
2. Crie um artefato novo e privado com esse arquivo, sem mudar nada nele. Título "Mission Control", ícone "agent".
3. Declare estas capacidades no artefato:
{"db":{"rules":[{"path":"","read":"owner","write":"owner"}]},"sample":{"webSearch":true},"desktop":{},"mcp":{"servers":[{"server":"Claude Code Remote","tools":["fire_trigger"]}]}}
4. Grave no banco do artefato o documento config/painel com {"slug":"o código (slug) do artefato criado","nome":"meu primeiro nome"}. Se não souber o meu nome, grave sem ele.
5. Me dê o link e diga para eu abrir a tela Início e seguir os Primeiros passos.

Se faltar alguma ferramenta, pare e me diga qual. Não compartilhe o painel com ninguém.
```

## O que é preciso
- Uma conta do Claude com artefatos e as ferramentas de artefatos disponíveis na conversa.
- Para as respostas acordarem a conversa: a ferramenta de lembretes (`send_later`). Sem ela, o painel funciona, mas você precisa escrever "veja o painel" na conversa.

## Atualizar
Peça ao Claude: "Atualize o meu painel Mission Control com o painel/index.html da ramificação painel-claude de https://github.com/joaovictortf2/mission-control". Os seus dados continuam no lugar.
