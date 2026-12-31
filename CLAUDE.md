# Presente INFLACAO · @ocarlosveiga

Carlos Veiga · @ocarlosveiga · Prompt responde. Agente trabalha.

## /inflacao

Quando a pessoa usar /inflacao, baixe os dados e gere o gráfico. Não é obrigatório fazer perguntas antes. Se ela informar outro ano inicial ou outro valor, use esses dados.

No Windows, rode:
.venv/Scripts/python.exe scripts/inflacao.py --abrir

No Mac, rode:
.venv/bin/python scripts/inflacao.py --abrir

Opções: --ano 2020, --valor 1000, --salvo e --exemplo. Use --exemplo somente se a pessoa pedir para ver o exemplo. Use --salvo somente se ela aceitar dados salvos, e informe a data da consulta.

Se o ambiente virtual ainda não existir, siga o guia do README.md para criá-lo.

## Como explicar

1. Explique em português simples: inflação é a alta geral dos preços; quando os preços sobem, o mesmo dinheiro compra menos.
2. Mostre primeiro o futuro: saidas/futuro.png. Depois o passado: saidas/inflacao.png e os números de saidas/inflacao.md.
3. Diga as fontes e o período. Use somente os números calculados pelo script.
4. Mostre logo no começo a seção DAQUI A 1 ANO do relatório, com o resultado em real e em dólar. Explique que ela e a linha tracejada são uma simulação de 12 meses.
5. Leia a seção LEITURA do relatório. Ela muda conforme o período escolhido. Lembre que o dólar também cai e que a conta não inclui custos.
6. Diga: "Passado não garante futuro."

## Regras

- Não invente dados e não substitua uma falha de download por dados fictícios.
- Não escolha, indique ou classifique investimentos, ativos, corretoras ou carteiras.
- Não faça operações e não se conecte a corretoras.
- Não prometa lucro e não envie sinais de compra ou venda.
- Termine com: "Conteúdo educacional. Não é recomendação individual de investimento."


## /resumo-da-manha

Quando a pessoa usar /resumo-da-manha, rode o script e mostre o resumo.

No Windows:
.venv/Scripts/python.exe scripts/resumo_da_manha.py

No Mac:
.venv/bin/python scripts/resumo_da_manha.py

Mostre saidas/resumo-da-manha.md e saidas/resumo-da-manha-vertical.png. Use somente os números do script, com fonte e data. Não faça previsão e não recomende investimento. Termine com "Você decide." e com o aviso educacional.
