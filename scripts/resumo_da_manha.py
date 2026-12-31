#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Resumo da manhã: dólar, Selic, IPCA, juros dos EUA e inflação dos EUA."""
import argparse
import csv
import io
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAIDAS = RAIZ / "saidas"
FONTES = RAIZ / "fontes"
D = "Conteúdo educacional. Não é recomendação individual de investimento."
BRASILIA = timezone(timedelta(hours=-3))
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho",
         "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


class Erro(Exception):
    pass


def agora():
    return datetime.now(BRASILIA)


def num(v, casas=2):
    s = ("{:,.%df}" % casas).format(v)
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def reais(v):
    return "R$ " + num(v, 4)


def pct(v, casas=2):
    return num(v, casas) + "%"


def data_br(iso):
    y, m, d = iso.split("-")
    return "%s/%s/%s" % (d, m, y)


def mes_ano(iso):
    y, m, _ = iso.split("-")
    return "%s de %s" % (MESES[int(m) - 1], y)


def baixar(url, tentativas=3, timeout=40):
    ultimo = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (compatible; agente-inflacao/1.2)",
                "Accept": "*/*",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8-sig")
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeError) as e:
            ultimo = e
            if i + 1 < tentativas:
                time.sleep(1.5)
    raise Erro("Não consegui baixar %s (%s)." % (urllib.parse.urlparse(url).netloc, ultimo))


def bcb(serie, dias=400):
    fim = agora().date()
    inicio = fim - timedelta(days=dias)
    q = urllib.parse.urlencode({
        "formato": "json",
        "dataInicial": inicio.strftime("%d/%m/%Y"),
        "dataFinal": fim.strftime("%d/%m/%Y"),
    })
    url = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.%d/dados?%s" % (serie, q)
    bruto = baixar(url)
    dados = json.loads(bruto)
    if not isinstance(dados, list) or not dados:
        raise Erro("O Banco Central não devolveu dados da série %d." % serie)
    pontos = []
    for x in dados:
        d = datetime.strptime(x["data"], "%d/%m/%Y").date().isoformat()
        v = float(str(x["valor"]).replace(",", "."))
        if not math.isfinite(v):
            raise Erro("Valor inválido na série %d." % serie)
        pontos.append({"data": d, "valor": v})
    pontos.sort(key=lambda p: p["data"])
    return pontos, url, bruto


def fred(serie):
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv?" + urllib.parse.urlencode({"id": serie})
    bruto = baixar(url)
    rows = list(csv.reader(io.StringIO(bruto)))
    if not rows or len(rows[0]) < 2 or rows[0][1] != serie:
        raise Erro("O FRED devolveu uma resposta inesperada para %s." % serie)
    pontos = []
    for row in rows[1:]:
        if len(row) < 2 or not row[1].strip() or row[1].strip() == ".":
            continue
        try:
            v = float(row[1])
        except ValueError:
            continue
        if math.isfinite(v):
            pontos.append({"data": row[0], "valor": v})
    if not pontos:
        raise Erro("O FRED não devolveu dados de %s." % serie)
    return pontos, url, bruto


def ultimo_e_anterior(pontos):
    if len(pontos) < 2:
        raise Erro("A série não tem leitura anterior para comparar.")
    return pontos[-1], pontos[-2]


def direcao(atual, anterior, casas):
    a = round(atual, casas)
    b = round(anterior, casas)
    if a > b:
        return "subiu"
    if a < b:
        return "caiu"
    return "ficou igual"


def mudanca(verbo, anterior_txt, data_ant, periodo):
    if verbo == "ficou igual":
        return "Ficou igual à %s, de %s (%s)." % (periodo, data_ant, anterior_txt)
    return "%s em relação à %s, de %s, quando estava em %s." % (
        verbo[0].upper() + verbo[1:], periodo, data_ant, anterior_txt)


def cpi_12m(pontos):
    por_mes = {p["data"][:7]: p for p in pontos}
    atual = pontos[-1]
    chave = atual["data"][:7]
    y, m = map(int, chave.split("-"))
    ant = "%04d-%02d" % (y - 1, m)
    base = por_mes.get(ant)
    if not base or base["valor"] == 0:
        return None
    return (atual["valor"] / base["valor"] - 1) * 100, ant


def coletar():
    fontes = {}
    brutos = {}

    ptax, url, bruto = bcb(1, 40)
    fontes["dolar"] = url
    brutos["dolar"] = bruto
    selic, url, bruto = bcb(432, 40)
    fontes["selic"] = url
    brutos["selic"] = bruto
    ipca, url, bruto = bcb(13522, 800)
    fontes["ipca"] = url
    brutos["ipca"] = bruto
    dgs, url, bruto = fred("DGS10")
    fontes["juros_eua"] = url
    brutos["juros_eua"] = bruto
    cpi, url, bruto = fred("CPIAUCNS")
    fontes["cpi"] = url
    brutos["cpi"] = bruto

    dolar_a, dolar_b = ultimo_e_anterior(ptax)
    selic_a, selic_b = ultimo_e_anterior(selic)
    ipca_a, ipca_b = ultimo_e_anterior(ipca)
    juros_a, juros_b = ultimo_e_anterior(dgs)
    cpi_a, cpi_b = ultimo_e_anterior(cpi)
    cpi12 = cpi_12m(cpi)
    cpi12_ant = None
    if cpi12 and len(cpi) >= 3:
        # leitura anterior do acumulado em 12 meses, se o mês-base existir
        anterior = cpi[-2]
        chave = anterior["data"][:7]
        y, m = map(int, chave.split("-"))
        base_chave = "%04d-%02d" % (y - 1, m)
        base = next((p for p in cpi if p["data"][:7] == base_chave), None)
        if base and base["valor"]:
            cpi12_ant = (anterior["valor"] / base["valor"] - 1) * 100

    itens = [
        {
            "id": "dolar",
            "nome": "Dólar",
            "traducao": "câmbio, que é o preço do dólar em reais",
            "valor": dolar_a["valor"],
            "valor_txt": reais(dolar_a["valor"]),
            "data": dolar_a["data"],
            "data_txt": data_br(dolar_a["data"]),
            "anterior": dolar_b["valor"],
            "anterior_txt": reais(dolar_b["valor"]),
            "data_anterior": dolar_b["data"],
            "data_anterior_txt": data_br(dolar_b["data"]),
            "verbo": direcao(dolar_a["valor"], dolar_b["valor"], 4),
            "periodo": "leitura anterior, do dia útil anterior quando houve pregão",
            "fonte": "Banco Central, SGS 1, dólar PTAX de venda",
            "unidade": "reais",
        },
        {
            "id": "selic",
            "nome": "Selic",
            "traducao": "Selic, que é o juro básico do Brasil",
            "valor": selic_a["valor"],
            "valor_txt": pct(selic_a["valor"]) + " ao ano",
            "data": selic_a["data"],
            "data_txt": data_br(selic_a["data"]),
            "anterior": selic_b["valor"],
            "anterior_txt": pct(selic_b["valor"]) + " ao ano",
            "data_anterior": selic_b["data"],
            "data_anterior_txt": data_br(selic_b["data"]),
            "verbo": direcao(selic_a["valor"], selic_b["valor"], 2),
            "periodo": "leitura anterior",
            "fonte": "Banco Central, SGS 432, meta Selic",
            "unidade": "% ao ano",
        },
        {
            "id": "ipca",
            "nome": "Preços daqui",
            "traducao": "IPCA em 12 meses, que é quanto os preços no Brasil subiram em um ano",
            "valor": ipca_a["valor"],
            "valor_txt": pct(ipca_a["valor"]),
            "data": ipca_a["data"],
            "data_txt": mes_ano(ipca_a["data"]),
            "anterior": ipca_b["valor"],
            "anterior_txt": pct(ipca_b["valor"]),
            "data_anterior": ipca_b["data"],
            "data_anterior_txt": mes_ano(ipca_b["data"]),
            "verbo": direcao(ipca_a["valor"], ipca_b["valor"], 2),
            "periodo": "leitura anterior",
            "fonte": "Banco Central, SGS 13522, IPCA acumulado em 12 meses (IBGE)",
            "unidade": "%",
        },
        {
            "id": "juros_eua",
            "nome": "Juros lá fora",
            "traducao": "juros lá fora, que é quanto o governo americano paga pra quem empresta dinheiro pra ele por 10 anos",
            "valor": juros_a["valor"],
            "valor_txt": pct(juros_a["valor"]) + " ao ano",
            "data": juros_a["data"],
            "data_txt": data_br(juros_a["data"]),
            "anterior": juros_b["valor"],
            "anterior_txt": pct(juros_b["valor"]) + " ao ano",
            "data_anterior": juros_b["data"],
            "data_anterior_txt": data_br(juros_b["data"]),
            "verbo": direcao(juros_a["valor"], juros_b["valor"], 2),
            "periodo": "leitura anterior, do dia útil anterior quando houve pregão",
            "fonte": "FRED, DGS10, título do Tesouro dos EUA de 10 anos",
            "unidade": "% ao ano",
        },
    ]

    cpi_item = {
        "id": "cpi",
        "nome": "Inflação dos EUA",
        "traducao": "CPI, que é o índice de preços ao consumidor dos Estados Unidos",
        "valor": cpi_a["valor"],
        "data": cpi_a["data"],
        "data_txt": mes_ano(cpi_a["data"]),
        "anterior": cpi_b["valor"],
        "data_anterior": cpi_b["data"],
        "data_anterior_txt": mes_ano(cpi_b["data"]),
        "fonte": "FRED, CPIAUCNS, índice de preços ao consumidor dos EUA",
        "indice_txt": num(cpi_a["valor"], 3),
        "indice_anterior_txt": num(cpi_b["valor"], 3),
    }
    if cpi12:
        cpi_item["valor_12m"] = cpi12[0]
        cpi_item["valor_txt"] = pct(cpi12[0])
        cpi_item["base_12m"] = cpi12[1]
        if cpi12_ant is not None:
            cpi_item["anterior_12m"] = cpi12_ant
            cpi_item["anterior_txt"] = pct(cpi12_ant)
            cpi_item["verbo"] = direcao(cpi12[0], cpi12_ant, 2)
        else:
            cpi_item["verbo"] = "sem comparação"
            cpi_item["anterior_txt"] = "sem base de 12 meses"
    else:
        cpi_item["valor_txt"] = "índice " + num(cpi_a["valor"], 3)
        cpi_item["anterior_txt"] = "índice " + num(cpi_b["valor"], 3)
        cpi_item["verbo"] = direcao(cpi_a["valor"], cpi_b["valor"], 3)
    itens.append(cpi_item)

    gerado = agora()
    return {
        "gerado_em": gerado.strftime("%d/%m/%Y %H:%M"),
        "gerado_iso": gerado.isoformat(timespec="seconds"),
        "itens": itens,
        "fontes_url": fontes,
        "brutos": brutos,
    }


def frase_item(item):
    if item["id"] == "dolar":
        inicio = "O câmbio, que é o preço do dólar em reais, está em %s." % item["valor_txt"]
    elif item["id"] == "selic":
        inicio = "A Selic, que é o juro básico do Brasil, está em %s." % item["valor_txt"]
    elif item["id"] == "ipca":
        inicio = "Os preços daqui, medidos pelo IPCA em 12 meses, que é quanto os preços no Brasil subiram em um ano, estão em %s." % item["valor_txt"]
    elif item["id"] == "juros_eua":
        inicio = "Os juros lá fora, que é quanto o governo americano paga pra quem empresta dinheiro pra ele por 10 anos, estão em %s." % item["valor_txt"]
    else:
        if "valor_12m" in item:
            inicio = "A inflação dos EUA, medida pelo CPI, que é o índice de preços ao consumidor dos Estados Unidos, está em %s em 12 meses." % item["valor_txt"]
        else:
            inicio = "A inflação dos EUA, medida pelo CPI, que é o índice de preços ao consumidor dos Estados Unidos, está no índice %s." % item["indice_txt"]
    fonte = "Fonte: %s. Data de referência: %s." % (item["fonte"], item["data_txt"])
    if item["id"] == "cpi" and "anterior_12m" not in item and "valor_12m" in item:
        mud = "A leitura anterior do acumulado em 12 meses não pôde ser calculada, porque falta um mês na série oficial."
    else:
        periodo = "leitura anterior"
        mud = mudanca(item["verbo"], item["anterior_txt"], item["data_anterior_txt"], periodo)
    return " ".join([inicio, fonte, mud])


def resumo(dados):
    linhas = [
        "Resumo da manhã · %s (horário de Brasília)" % dados["gerado_em"],
        "",
        "Este é o resumo que o agente deixa pronto. Ele acompanha os números, mostra o que mudou e não diz o que fazer.",
        "",
    ]
    for item in dados["itens"]:
        linhas.append(frase_item(item))
        linhas.append("")
    dolar = next(i for i in dados["itens"] if i["id"] == "dolar")
    if dolar["verbo"] == "subiu":
        linhas.append("Quando o dólar sobe, alguns preços daqui costumam subir depois. Isso descreve o que costuma acontecer, não é previsão.")
    elif dolar["verbo"] == "caiu":
        linhas.append("O dólar caiu desde a leitura anterior. Quando o dólar sobe, alguns preços daqui costumam subir depois. Isso não é previsão.")
    else:
        linhas.append("O dólar ficou igual à leitura anterior. Quando o dólar sobe, alguns preços daqui costumam subir depois. Isso não é previsão.")
    linhas.append("")
    linhas.append("Você decide.")
    linhas.append("")
    linhas.append(D)
    linhas.append("")
    return "\n".join(linhas)


def fonte_inter(peso, tamanho):
    from matplotlib import font_manager
    arquivo = FONTES / ("Inter-Bold.ttf" if peso == "bold" else "Inter-Regular.ttf")
    if arquivo.exists():
        return font_manager.FontProperties(fname=str(arquivo), size=tamanho)
    return font_manager.FontProperties(family="DejaVu Sans", size=tamanho, weight=peso)


def cor_verbo(verbo):
    if verbo == "subiu":
        return "#07845E"
    if verbo == "caiu":
        return "#C45C5C"
    return "#514D45"


def grafico(dados, destino, vertical=False):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch

    fundo = "#F4EFE6"
    tinta = "#22211E"
    suave = "#514D45"
    ouro = "#C4A36A"
    cartao = "#FFFFFF"
    W, H = (10.8, 19.2) if vertical else (10.8, 10.56)
    fig = plt.figure(figsize=(W, H), dpi=100, facecolor=fundo)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.set_facecolor(fundo)

    def texto(x, y, conteudo, tamanho, cor=tinta, peso="normal", **kw):
        ax.text(x, y, conteudo, color=cor, fontproperties=fonte_inter(peso, tamanho),
                va=kw.pop("va", "top"), ha=kw.pop("ha", "left"), **kw)

    texto(0.06, 0.965 if vertical else 0.955, "RESUMO DA MANHÃ", 28 if vertical else 26, ouro, "bold")
    texto(0.06, 0.925 if vertical else 0.895, "Gerado em %s · horário de Brasília" % dados["gerado_em"],
          16 if vertical else 15, suave)

    itens = dados["itens"]
    if vertical:
        topo = 0.89
        altura = 0.145
        gap = 0.012
        for i, item in enumerate(itens):
            y = topo - i * (altura + gap) - altura
            ax.add_patch(FancyBboxPatch((0.055, y), 0.89, altura,
                                        boxstyle="round,pad=0.008,rounding_size=0.012",
                                        facecolor=cartao, edgecolor="#E6DFD2", linewidth=1.2,
                                        transform=ax.transAxes, mutation_aspect=0.6))
            texto(0.085, y + altura - 0.018, item["nome"].upper(), 15, ouro, "bold")
            texto(0.085, y + altura - 0.048, item["valor_txt"], 28, tinta, "bold")
            verbo = item.get("verbo", "")
            texto(0.62, y + altura - 0.055, verbo.upper(), 18, cor_verbo(verbo), "bold")
            texto(0.085, y + 0.038, "%s · %s" % (item["fonte"], item["data_txt"]), 12.5, suave)
            if item.get("verbo") == "sem comparação":
                texto(0.085, y + 0.016, "Sem comparação de 12 meses: falta outubro de 2025 na série oficial.", 12.5, suave)
            else:
                texto(0.085, y + 0.016, "Antes: %s em %s" % (item["anterior_txt"], item["data_anterior_txt"]), 12.5, suave)
        texto(0.06, 0.075, "O agente acompanha e avisa. Você decide.", 16, tinta, "bold")
        texto(0.06, 0.048, D, 13, suave)
    else:
        pos = [
            (0.05, 0.62), (0.52, 0.62),
            (0.05, 0.38), (0.52, 0.38),
            (0.05, 0.12),
        ]
        larg, alt = 0.43, 0.21
        for i, item in enumerate(itens):
            x, y = pos[i]
            w = 0.90 if i == 4 else larg
            ax.add_patch(FancyBboxPatch((x, y), w, alt,
                                        boxstyle="round,pad=0.006,rounding_size=0.012",
                                        facecolor=cartao, edgecolor="#E6DFD2", linewidth=1.2))
            texto(x + 0.02, y + alt - 0.025, item["nome"].upper(), 13, ouro, "bold")
            texto(x + 0.02, y + alt - 0.062, item["valor_txt"], 24, tinta, "bold")
            verbo = item.get("verbo", "")
            texto(x + w - 0.02, y + alt - 0.070, verbo.upper(), 14, cor_verbo(verbo), "bold", ha="right")
            texto(x + 0.02, y + 0.048, item["fonte"], 10.5, suave)
            if item.get("verbo") == "sem comparação":
                texto(x + 0.02, y + 0.022, "Ref.: %s · sem comparação de 12 meses" % item["data_txt"], 10.5, suave)
            else:
                texto(x + 0.02, y + 0.022, "Ref.: %s · antes %s (%s)" % (
                    item["data_txt"], item["anterior_txt"], item["data_anterior_txt"]), 10.5, suave)
        texto(0.05, 0.045, "O agente acompanha e avisa. Você decide.  " + D, 11, suave)

    fig.savefig(str(destino), dpi=100, facecolor=fundo)
    plt.close(fig)


def salvar(dados, destino):
    destino.mkdir(parents=True, exist_ok=True)
    texto = resumo(dados)
    (destino / "resumo-da-manha.md").write_text(texto, encoding="utf-8")
    publico = {k: v for k, v in dados.items() if k != "brutos"}
    (destino / "resumo-da-manha.json").write_text(
        json.dumps(publico, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    brutos = destino / "fontes-brutas"
    brutos.mkdir(exist_ok=True)
    for nome, conteudo in dados["brutos"].items():
        ext = "csv" if nome in ("juros_eua", "cpi") else "json"
        (brutos / ("%s.%s" % (nome, ext))).write_text(conteudo, encoding="utf-8")
    grafico(dados, destino / "resumo-da-manha.png", vertical=False)
    grafico(dados, destino / "resumo-da-manha-vertical.png", vertical=True)
    return texto


def principal():
    p = argparse.ArgumentParser(description="Gera o resumo da manhã com fontes públicas.")
    p.add_argument("--saida", default=str(SAIDAS), help="Pasta onde salvar o resumo e os gráficos.")
    args = p.parse_args()
    try:
        dados = coletar()
        texto = salvar(dados, Path(args.saida))
    except Erro as e:
        print(str(e), file=sys.stderr)
        return 1
    print(texto)
    print("Arquivos salvos em: " + str(Path(args.saida)))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
