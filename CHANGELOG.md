# Histórico

## v1.3 · 31/12/2026

- **/inflacao** mostra o futuro: nova imagem com a simulação do próximo ano, mês a mês, parado e em dólar.
- O relatório começa pelo próximo ano, e o gráfico das três curvas traz a mesma projeção escrita.

## v1.2 · 31/12/2026

- Novo comando **/resumo-da-manha** e script `scripts/resumo_da_manha.py`.
- Baixa, sem chave de API: dólar PTAX (Banco Central, SGS 1), meta Selic (SGS 432), IPCA em 12 meses (SGS 13522), juros do título de 10 anos dos EUA (FRED, DGS10) e CPI dos EUA (FRED, CPIAUCNS).
- Gera um resumo em português simples, com fonte, data e a mudança em relação à leitura anterior, e dois gráficos em fundo claro: `saidas/resumo-da-manha.png` (1080x1056) e `saidas/resumo-da-manha-vertical.png` (1080x1920).
- Inclui instruções para rodar todo dia às 8h no Windows e no Mac, e um exemplo de GitHub Actions em `exemplos/`, desligado até a pessoa copiar para o próprio fork.
- O comando **/inflacao** continua igual.

## v1.1 · 30/12/2026

- Gráficos com fundo claro e fonte Inter.

## v1 · 30/12/2026

- Primeira versão: IPCA, CPI dos EUA e dólar com dados oficiais.
