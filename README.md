# Presente INFLACAO · Inflação: o que come o seu patrimônio · @ocarlosveiga

**Prompt responde. Agente trabalha.**

O comando **/inflacao** baixa dados reais de fontes oficiais e gratuitas, gera um gráfico com três curvas e calcula o poder de compra do seu dinheiro. Não precisa de chave de API.

- **IPCA:** inflação do Brasil, calculada pelo IBGE. Banco Central, SGS 433.
- **CPI:** inflação dos Estados Unidos. FRED, série CPIAUCNS. Se o FRED falhar, o agente tenta o BLS, série CUUR0000SA0.
- **Dólar:** PTAX de venda. Banco Central, SGS 1.

## Windows

1. Instale o Python 3.9 ou mais novo em https://www.python.org/downloads/. Durante a instalação, marque **Add Python to PATH**.
2. Clique com o botão direito no zip e escolha **Extrair tudo**.
3. Abra a pasta extraída **agente-inflacao**. Na barra de endereço do Explorador de Arquivos, digite `powershell` e aperte Enter.
4. Instale a biblioteca do gráfico, só na primeira vez:

    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt

5. Rode:

    .venv\Scripts\python.exe scripts\inflacao.py --abrir

Se `python` não funcionar, tente `py`.

## Mac

1. Instale o Python 3.9 ou mais novo em https://www.python.org/downloads/.
2. Dê dois cliques no zip para extrair.
3. Abra o Terminal, digite `cd` e um espaço, arraste a pasta **agente-inflacao** para a janela e aperte Enter.
4. Instale a biblioteca do gráfico, só na primeira vez:

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt

5. Rode:

    .venv/bin/python scripts/inflacao.py --abrir

## Conversar com o Claude Code

Instale o Claude Code seguindo https://code.claude.com/docs/pt/overview. Na pasta **agente-inflacao**, digite `claude` e depois **/inflacao**.

## Opções

Acrescente as opções ao comando usado acima.

| Opção | O que faz |
|---|---|
| `--ano 2020` | Começa em janeiro de 2020. O padrão é 2015. |
| `--valor 1000` | Calcula com R$ 1.000. O padrão é R$ 100. |
| `--abrir` | Abre o gráfico quando terminar. |
| `--salvo` | Recalcula com o último download, sem internet. |
| `--exemplo` | Usa a cópia de dados reais incluída no presente, sem internet. Salva em saidas/exemplo. |

Exemplo no Windows: `.venv\Scripts\python.exe scripts\inflacao.py --ano 2020 --valor 1000 --abrir`

Exemplo no Mac: `.venv/bin/python scripts/inflacao.py --ano 2020 --valor 1000 --abrir`

## Arquivos

- `saidas/inflacao.png`: gráfico de 1080x1056, bom para a metade de cima de um Reel.
- `saidas/inflacao-vertical.png`: gráfico vertical de 1080x1920.
- `saidas/inflacao.md`: relatório.
- `saidas/inflacao.csv`: dados para abrir em uma planilha.
- `saidas/inflacao.json`: cálculos.
- `saidas/dados-salvos.json`: dados do último download.

Uma nova execução substitui os arquivos anteriores. No celular, o gráfico pode ser aberto pelo próprio visualizador de imagens; o agente roda no computador.

## Como a conta é feita

As três curvas começam em 100 no fim de dezembro do ano anterior ao ano inicial. O IPCA mensal é acumulado mês a mês. O poder de compra é o valor inicial dividido pela inflação acumulada. O gráfico termina no último mês em que as três séries têm dados.

A simulação dos 12 meses seguintes repete, para cada curva, o ritmo dos últimos 12 meses disponíveis. Ela aparece tracejada. Não é previsão.

Se faltar algum mês do CPI na fonte oficial, o gráfico mostra uma interrupção. O agente não preenche esse mês com um valor inventado.

## Se der erro

- Confira a internet e tente novamente.
- Se o ambiente virtual não for criado no Windows, reinstale o Python marcando a opção PATH.
- No Mac, a primeira instalação pode pedir para instalar ferramentas da linha de comando; siga a janela do sistema.
- Se **/inflacao** não aparecer, abra o Claude Code dentro da pasta agente-inflacao, onde estão CLAUDE.md e a pasta oculta .claude.

O agente não escolhe investimentos, não indica corretoras e não faz operações. Não precisa informar dados pessoais.

## Licença

MIT. Veja LICENSE.

Passado não garante futuro. Conteúdo educacional. Não é recomendação individual de investimento.

**Carlos Veiga · @ocarlosveiga · Prompt responde. Agente trabalha.**
