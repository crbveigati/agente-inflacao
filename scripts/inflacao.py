#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Presente INFLACAO: IPCA, CPI dos EUA e dólar com dados oficiais."""
import argparse
import csv
import io
import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAIDAS = RAIZ / "saidas"
D = "Conteúdo educacional. Não é recomendação individual de investimento."
AVISO = "Passado não garante futuro. A projeção é uma simulação, não uma previsão."
BRASILIA = timezone(timedelta(hours=-3))


class Erro(Exception):
    pass


def hoje():
    return datetime.now(BRASILIA).date()


def add(k, n):
    y, m = map(int, k.split("-"))
    t = y * 12 + m - 1 + n
    return "%04d-%02d" % (t // 12, t % 12 + 1)


def mes(k):
    return k[5:7] + "/" + k[:4]


def num(v, casas=2):
    s = ("{:,.%df}" % casas).format(v)
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def reais(v, casas=2):
    return "R$ " + num(v, casas)


def pct(v):
    return ("+" if v >= 0 else "") + num(v * 100) + "%"


def baixar(url, corpo=None, tentativas=2, timeout=30):
    ultimo = None
    for i in range(tentativas):
        try:
            headers = {"User-Agent": "Mozilla/5.0 (compatible; agente-inflacao/1.0)", "Accept": "*/*"}
            data = None
            if corpo is not None:
                data = json.dumps(corpo).encode("utf-8")
                headers["Content-Type"] = "application/json"
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8-sig")
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeError) as e:
            ultimo = e
            if i + 1 < tentativas:
                time.sleep(1)
    raise Erro("Não consegui baixar os dados de %s (%s)." % (urllib.parse.urlparse(url).netloc, ultimo))


def bcb(serie, inicio, fim):
    # O Banco Central limita consultas de séries diárias a 10 anos.
    tudo = {}
    atual = inicio
    while atual <= fim:
        limite = min(fim, atual + timedelta(days=365 * 5))
        q = urllib.parse.urlencode({
            "formato": "json",
            "dataInicial": atual.strftime("%d/%m/%Y"),
            "dataFinal": limite.strftime("%d/%m/%Y"),
        })
        url = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.%d/dados?%s" % (serie, q)
        dados = json.loads(baixar(url))
        if not isinstance(dados, list):
            raise Erro("O Banco Central devolveu uma resposta inesperada.")
        for x in dados:
            d = datetime.strptime(x["data"], "%d/%m/%Y").date()
            v = float(x["valor"])
            if not math.isfinite(v):
                raise Erro("O Banco Central devolveu um valor inválido.")
            tudo[d.isoformat()] = v
        atual = limite + timedelta(days=1)
    return dict(sorted(tudo.items()))


def cpi_fred(base):
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv?" + urllib.parse.urlencode({"id": "CPIAUCNS", "cosd": base + "-01"})
    rows = csv.reader(io.StringIO(baixar(url, tentativas=1, timeout=25)))
    head = next(rows, [])
    if len(head) < 2 or head[1] != "CPIAUCNS":
        raise Erro("O FRED devolveu uma resposta inesperada.")
    out = {}
    for row in rows:
        if len(row) < 2 or row[0][:7] < base:
            continue
        try:
            v = float(row[1])
        except ValueError:
            out[row[0][:7]] = None
            continue
        out[row[0][:7]] = v if math.isfinite(v) and v > 0 else None
    if not out:
        raise Erro("O FRED não devolveu dados.")
    return out


def cpi_bls(base, fim):
    out = {}
    ano = int(base[:4])
    while ano <= fim.year:
        ultimo = min(fim.year, ano + 9)
        r = json.loads(baixar("https://api.bls.gov/publicAPI/v2/timeseries/data/", {
            "seriesid": ["CUUR0000SA0"], "startyear": str(ano), "endyear": str(ultimo)
        }))
        if r.get("status") != "REQUEST_SUCCEEDED":
            raise Erro("O BLS não aceitou a consulta: " + "; ".join(r.get("message", [])))
        for s in r.get("Results", {}).get("series", []):
            for x in s.get("data", []):
                p = x.get("period", "")
                if len(p) == 3 and p[0] == "M" and p[1:].isdigit() and 1 <= int(p[1:]) <= 12:
                    k = x["year"] + "-" + p[1:]
                    if k >= base:
                        try:
                            v = float(x["value"])
                            out[k] = v if math.isfinite(v) and v > 0 else None
                        except ValueError:
                            out[k] = None
        ano = ultimo + 1
    if not out:
        raise Erro("O BLS não devolveu dados.")
    return dict(sorted(out.items()))


def coletar(ano):
    base = "%04d-12" % (ano - 1)
    inicio = date(ano - 1, 12, 1)
    fim = hoje()
    print("[1/4] Baixando IPCA do Brasil · Banco Central (SGS 433)...")
    ipca = {k[:7]: v for k, v in bcb(433, date(ano, 1, 1), fim).items()}
    print("[2/4] Baixando dólar PTAX · Banco Central (SGS 1)...")
    ptax = bcb(1, inicio, fim)
    print("[3/4] Baixando inflação dos EUA · FRED (CPIAUCNS)...")
    try:
        cpi = cpi_fred(base)
        fonte = "FRED, série CPIAUCNS (dados do Bureau of Labor Statistics)"
    except (Erro, ValueError) as e:
        print("      FRED indisponível. Tentando o BLS, também sem chave...")
        try:
            cpi = cpi_bls(base, fim)
            fonte = "Bureau of Labor Statistics (BLS), série CUUR0000SA0"
        except (Erro, ValueError) as e2:
            raise Erro("Não consegui baixar o CPI dos EUA. FRED: %s BLS: %s" % (e, e2))
    return {
        "ano": ano,
        "consultado_em": datetime.now(BRASILIA).strftime("%d/%m/%Y %H:%M"),
        "ipca": ipca,
        "ptax": ptax,
        "cpi": cpi,
        "fontes": {
            "ipca": "Banco Central, SGS 433 (IPCA, calculado pelo IBGE)",
            "cpi": fonte,
            "dolar": "Banco Central, SGS 1 (dólar PTAX de venda)",
        },
    }


def calcular(dados, valor):
    ano = dados["ano"]
    base = "%04d-12" % (ano - 1)
    ipca, cpi, ptax = dados["ipca"], dados["cpi"], dados["ptax"]
    mensal = {}
    for d in sorted(ptax):
        mensal[d[:7]] = (d, ptax[d])
    comuns = [k for k in sorted(ipca) if k >= "%04d-01" % ano and cpi.get(k) is not None and k in mensal]
    if not comuns or not cpi.get(base) or base not in mensal:
        raise Erro("Faltam dados para montar o início ou o fim da comparação.")
    fim = comuns[-1]

    linhas = [{
        "mes": base, "ipca": 100.0, "cpi": 100.0, "dolar": 100.0,
        "ptax": mensal[base][1], "data_ptax": mensal[base][0]
    }]
    acumulado = 1.0
    faltantes = []
    k = add(base, 1)
    while k <= fim:
        if k not in ipca or k not in mensal:
            raise Erro("Faltam dados do Banco Central para " + mes(k) + ".")
        acumulado *= 1 + ipca[k] / 100
        c = cpi.get(k)
        if c is None:
            faltantes.append(k)
        linhas.append({
            "mes": k,
            "ipca": 100 * acumulado,
            "cpi": None if c is None else 100 * c / cpi[base],
            "dolar": 100 * mensal[k][1] / mensal[base][1],
            "ptax": mensal[k][1],
            "data_ptax": mensal[k][0],
        })
        k = add(k, 1)

    inicio, final = linhas[0], linhas[-1]
    # Prefere os últimos 12 meses; em séries mais curtas, anualiza todo o período.
    por_mes = {x["mes"]: x for x in linhas}
    janela = 12
    anterior = por_mes.get(add(fim, -12))
    if anterior is None or anterior.get("cpi") is None:
        anterior = inicio
        janela = len(linhas) - 1
    anual = {}
    for serie in ("ipca", "cpi", "dolar"):
        anual[serie] = (final[serie] / anterior[serie]) ** (12 / janela) - 1

    projecao = []
    for n in range(1, 13):
        item = {"mes": add(fim, n)}
        for serie in ("ipca", "cpi", "dolar"):
            item[serie] = final[serie] * (1 + anual[serie]) ** (n / 12)
        projecao.append(item)

    historico = linhas[1:]
    acima = sum(1 for x in historico if x["dolar"] >= x["ipca"])
    dolar = final["dolar"] / 100
    preco = final["ipca"] / 100
    if dolar >= preco:
        leitura = ("Entre o início e o fim deste período, a alta acumulada do dólar em reais foi maior ou igual à alta dos preços no Brasil: "
                   "funcionou como escudo do poder de compra em reais.")
    elif dolar >= 1:
        leitura = ("Entre o início e o fim deste período, o dólar em reais subiu, mas menos do que os preços no Brasil: "
                   "compensou apenas parte da inflação.")
    else:
        leitura = ("Entre o início e o fim deste período, o dólar em reais caiu: "
                   "não protegeu o poder de compra em reais.")

    pico = linhas[0]
    queda = 0.0
    queda_periodo = None
    for x in linhas:
        if x["dolar"] > pico["dolar"]:
            pico = x
        q = x["dolar"] / pico["dolar"] - 1
        if q < queda:
            queda = q
            queda_periodo = [pico["mes"], x["mes"]]

    ultimo_dia = max(ptax)
    return {
        "ano": ano,
        "base": base,
        "fim": fim,
        "valor": valor,
        "consultado_em": dados["consultado_em"],
        "fontes": dados["fontes"],
        "linhas": linhas,
        "projecao": projecao,
        "ritmo_anual": anual,
        "ritmo_inicio": anterior["mes"],
        "ritmo_meses": janela,
        "poder_compra": valor / preco,
        "custo_hoje": valor * preco,
        "em_dolar": valor * dolar,
        "dolar_descontada_inflacao": valor * dolar / preco,
        "poder_compra_eua": 100 / (final["cpi"] / 100),
        "poder_compra_futuro": valor / (1 + anual["ipca"]),
        "em_dolar_futuro": valor * (1 + anual["dolar"]),
        "poder_compra_dolar_futuro": valor * (1 + anual["dolar"]) / (1 + anual["ipca"]),
        "meses": len(historico),
        "meses_dolar_acima": acima,
        "maior_queda_dolar": queda,
        "periodo_queda": queda_periodo,
        "cpi_faltantes": faltantes,
        "leitura": leitura,
        "ptax_recente": {"data": ultimo_dia, "valor": ptax[ultimo_dia]},
    }


def data_br(d):
    return d[8:10] + "/" + d[5:7] + "/" + d[:4]


def relatorio(r, origem):
    a, z, f = r["linhas"][0], r["linhas"][-1], r["projecao"][-1]
    v = r["valor"]
    out = [
        "INFLAÇÃO: O QUE COME O SEU PATRIMÔNIO · /inflacao",
        "",
        "Inflação é a alta geral dos preços. Quando os preços sobem, o mesmo dinheiro compra menos.",
        "Período: fim de %s até fim de %s." % (mes(r["base"]), mes(r["fim"])),
        "Dados consultados em %s (horário de Brasília). %s" % (r["consultado_em"], origem),
        "",
        "DAQUI A 1 ANO, SE O RITMO SE REPETIR · simulação até %s" % mes(f["mes"]),
        "• %s parados em real: continuam %s, mas compram o que %s compravam no fim de %s." % (
            reais(v), reais(v), reais(r["poder_compra_futuro"]), mes(r["fim"])),
        "• %s em dólar: valeriam %s e comprariam o que %s compravam no fim de %s, sem custos e impostos." % (
            reais(v), reais(r["em_dolar_futuro"]), reais(r["poder_compra_dolar_futuro"]), mes(r["fim"])),
    ] + [
        "• Em %d anos: parados compram o que %s compram agora; em dólar, o que %s compram agora." % (
            n, reais(v / (1 + r["ritmo_anual"]["ipca"]) ** n),
            reais(v * ((1 + r["ritmo_anual"]["dolar"]) / (1 + r["ritmo_anual"]["ipca"])) ** n)) for n in (5, 10)
    ] + [
        "O dólar também cai: esta conta só repete o ritmo recente. Quanto mais longe, mais incerta. Não é previsão.",
        "",
        "AS TRÊS CURVAS",
        "• IPCA (Brasil): " + pct(z["ipca"] / 100 - 1),
        "• CPI (Estados Unidos): " + pct(z["cpi"] / 100 - 1),
        "• Dólar em reais: %s, de %s em %s para %s em %s." % (
            pct(z["dolar"] / 100 - 1), reais(a["ptax"], 4), data_br(a["data_ptax"]),
            reais(z["ptax"], 4), data_br(z["data_ptax"])),
        "",
        "PODER DE COMPRA",
        "• %s deixados parados no início compravam, no fim de %s, o equivalente a %s do início." % (
            reais(v), mes(r["fim"]), reais(r["poder_compra"])),
        "• O que custava %s no início custava %s no fim de %s." % (reais(v), reais(r["custo_hoje"]), mes(r["fim"])),
        "• %s convertidos em dólar no início valeriam %s em reais no fim de %s, sem custos e impostos." % (
            reais(v), reais(r["em_dolar"]), mes(r["fim"])),
        "• Descontando o IPCA, esses dólares teriam o poder de compra de %s do início." % reais(r["dolar_descontada_inflacao"]),
        "• Nos EUA, US$ 100 passaram a comprar o equivalente a US$ %s do início." % num(r["poder_compra_eua"]),
        "",
        "SE O RITMO CONTINUAR · simulação até %s" % mes(f["mes"]),
        "Repete o ritmo anual observado de %s a %s (%d meses)." % (
            mes(r["ritmo_inicio"]), mes(r["fim"]), r["ritmo_meses"]),
    ]
    nomes = {"ipca": "IPCA", "cpi": "CPI", "dolar": "Dólar"}
    for s in ("ipca", "cpi", "dolar"):
        out.append("• %s: %s ao ano; índice passaria de %s para %s (início = 100)." % (
            nomes[s], pct(r["ritmo_anual"][s]), num(z[s]), num(f[s])))
    out += [
        "• Se esse ritmo do IPCA continuar, %s parados pelos 12 meses seguintes comprariam o equivalente a %s do fim de %s." % (
            reais(v), reais(r["poder_compra_futuro"]), mes(r["fim"])),
        "• O dólar não segue uma tendência constante; a linha dele é só uma conta para comparar cenários.",
        "",
        "LEITURA",
        r["leitura"],
        "• No fechamento de %d de %d meses, o dólar acumulado estava igual ou acima do IPCA acumulado." % (
            r["meses_dolar_acima"], r["meses"]),
    ]
    if r["periodo_queda"]:
        out.append("• Maior queda do dólar entre fechamentos mensais: %s, de %s a %s." % (
            pct(r["maior_queda_dolar"]), mes(r["periodo_queda"][0]), mes(r["periodo_queda"][1])))
    out += [
        "A conta não inclui spread, IOF, impostos, tarifas ou rendimento. O dólar também perde poder de compra com a inflação dos EUA.",
        AVISO,
        "",
        "PTAX mais recente disponível na consulta: %s em %s. O gráfico termina no último mês comum às três séries." % (
            reais(r["ptax_recente"]["valor"], 4), data_br(r["ptax_recente"]["data"])),
    ]
    if r["cpi_faltantes"]:
        out.append("CPI não publicado para: %s. O gráfico deixa uma interrupção nesse trecho; não inventamos valores." % (
            ", ".join(mes(k) for k in r["cpi_faltantes"])))
    out += [
        "",
        "FONTES",
        "• " + r["fontes"]["ipca"],
        "• " + r["fontes"]["cpi"],
        "• " + r["fontes"]["dolar"],
        "",
        "Este agente não escolhe investimentos e não faz operações.",
        D,
    ]
    return "\n".join(out) + "\n"


def em_markdown(texto):
    # O mesmo relatório, com títulos e listas de verdade, para abrir formatado no VS Code, no GitHub e no chat.
    out = []
    for i, linha in enumerate(texto.splitlines()):
        if not linha:
            continue
        if linha.startswith("• "):
            item = "- " + linha[2:]
            if out and out[-1].startswith("- "):
                out[-1] += "\n" + item
            else:
                out.append(item)
        elif i == 0:
            out.append("# " + linha)
        elif linha.split(" · ")[0].isupper():
            out.append("## " + linha)
        else:
            out.append(linha)
    return "\n\n".join(out) + "\n"


def texto_fig(fig, x, y, texto, **kw):
    # Evita que dois cifrões sejam interpretados como fórmula matemática.
    from matplotlib import rcParams
    anterior = rcParams.get("text.parse_math", None)
    if anterior is not None:
        import matplotlib.pyplot as plt
        with plt.rc_context({"text.parse_math": False}):
            t = fig.text(x, y, texto, **kw)
            t.set_parse_math(False)
        return t
    return fig.text(x, y, texto.replace("$", chr(92) + "$"), **kw)


def grafico(r, destino, vertical=False):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import FancyBboxPatch

    pasta_fontes = RAIZ / "fontes"
    if pasta_fontes.is_dir():
        for arquivo in sorted(pasta_fontes.glob("Inter-*.ttf")):
            font_manager.fontManager.addfont(str(arquivo))
    familias = {}
    for f in font_manager.fontManager.ttflist:
        if f.name == "Inter" and f.style == "normal":
            familias[str(f.weight)] = f
    instaladas = {f.name for f in font_manager.fontManager.ttflist}
    fonte = "Inter" if "Inter" in instaladas else "DejaVu Sans"

    def iprop(peso="normal", tamanho=16):
        candidatos = [f for f in font_manager.fontManager.ttflist
                      if f.name == "Inter" and f.style == "normal"
                      and Path(f.fname).parent == pasta_fontes]
        if candidatos:
            alvo = "Inter-Bold.ttf" if peso == "bold" else "Inter-Regular.ttf"
            for f in candidatos:
                if Path(f.fname).name == alvo:
                    return font_manager.FontProperties(fname=f.fname, size=tamanho)
        if fonte == "Inter":
            pesados = [f for f in font_manager.fontManager.ttflist
                       if f.name == "Inter" and f.style == "normal"
                       and str(f.weight) in ("700", "800", "bold")]
            if peso == "bold" and not pesados:
                peso = "normal"
        return font_manager.FontProperties(family=fonte, weight=peso, size=tamanho)

    fundo, tinta, suave = "#F4EFE6", "#22211E", "#514D45"
    cores = {"ipca": "#C98200", "cpi": "#2563EB", "dolar": "#08A877"}
    textos_cores = {"ipca": "#A86600", "cpi": "#2563EB", "dolar": "#07845E"}
    H = 19.2 if vertical else 10.56
    fig = plt.figure(figsize=(10.8, H), dpi=100, facecolor=fundo)

    L = r["linhas"]
    P = r["projecao"]
    n = len(L) - 1

    def texto(x, y, conteudo, tamanho, cor=tinta, peso="normal", **kw):
        return texto_fig(fig, x, 1 - y / H, conteudo, color=cor,
                         fontproperties=iprop(peso, tamanho), va="top", **kw)

    if vertical:
        inicio = 1.55
        card_top, card_bottom = 4.95, 15.30
        titulo = 43
    else:
        inicio = 0.38
        card_top, card_bottom = 2.52, 8.96
        titulo = 36

    texto(0.065, inicio, "PASSO 0 · INFLAÇÃO E DÓLAR", 14 if not vertical else 17,
          cor="#716B60", peso="bold")
    from_title_y = inicio + (0.78 if vertical else 0.34)
    if vertical:
        texto(0.065, inicio + 0.43, "O preço de deixar", titulo, peso="bold")
        texto(0.065, inicio + 1.13, "o dinheiro parado", titulo, peso="bold")
        sub_y = inicio + 2.00
    else:
        texto(0.065, from_title_y, "O preço de deixar o dinheiro parado", titulo, peso="bold")
        sub_y = inicio + 1.03
    valor = num(r["valor"], 0 if float(r["valor"]).is_integer() else 2)
    # Valor muito grande diminui a letra, para as frases caberem na largura.
    def cabe(frase):
        return min(25, 25 * 56 / len(frase)) if vertical else min(21, 21 * 64 / len(frase))
    passado = "Poder de compra: %s reais de %s = %s reais" % (valor, r["ano"], num(r["poder_compra"]))
    futuro = "Em 1 ano, se o ritmo se repetir: %s reais = %s" % (valor, num(r["poder_compra_futuro"]))
    texto(0.065, sub_y, passado, cabe(passado), cor=suave)
    texto(0.065, sub_y + (0.56 if vertical else 0.45), futuro, cabe(futuro), peso="bold")

    card = FancyBboxPatch((0.045, 1 - card_bottom / H), 0.91,
                          (card_bottom - card_top) / H,
                          boxstyle="round,pad=0,rounding_size=0.018",
                          transform=fig.transFigure, facecolor="#FFFFFF",
                          edgecolor="#E4DDD0", linewidth=1.2, zorder=-2)
    fig.add_artist(card)

    if vertical:
        nomes = {"ipca": "IPCA · Brasil", "cpi": "CPI · Estados Unidos", "dolar": "Dólar em reais"}
        for i, serie in enumerate(("dolar", "ipca", "cpi")):
            y = card_top + 0.40 + i * 0.62
            from matplotlib.lines import Line2D
            yy = 1 - (y + 0.18) / H
            fig.add_artist(Line2D([0.09, 0.145], [yy, yy], transform=fig.transFigure,
                                  color=cores[serie], linewidth=6, solid_capstyle="round"))
            texto(0.17, y, nomes[serie], 23, peso="bold")
            texto(0.91, y, pct(L[-1][serie] / 100 - 1), 23,
                  cor=textos_cores[serie], peso="bold", ha="right")
        ax_top = card_top + 2.65
        ax_bottom = card_bottom - 0.85
    else:
        from matplotlib.lines import Line2D
        posicoes = [0.085, 0.365, 0.665]
        curtos = {"ipca": "IPCA", "cpi": "CPI EUA", "dolar": "Dólar"}
        for x, serie in zip(posicoes, ("ipca", "cpi", "dolar")):
            y = card_top + 0.32
            yy = 1 - (y + 0.13) / H
            fig.add_artist(Line2D([x, x + 0.032], [yy, yy], transform=fig.transFigure,
                                  color=cores[serie], linewidth=5, solid_capstyle="round"))
            texto(x + 0.043, y, "%s %s" % (curtos[serie], pct(L[-1][serie] / 100 - 1)),
                  15.5, peso="bold")
        ax_top = card_top + 1.15
        ax_bottom = card_bottom - 0.65

    ax = fig.add_axes([0.145, 1 - ax_bottom / H, 0.755, (ax_bottom - ax_top) / H],
                      facecolor="#FFFFFF")
    ax.axvspan(n, n + len(P), color="#F4EFE6", alpha=0.9, linewidth=0, zorder=0)
    for serie in ("cpi", "ipca", "dolar"):
        ys = [float("nan") if x[serie] is None else x[serie] for x in L]
        ax.plot(range(len(L)), ys, color=cores[serie],
                linewidth=4.8 if vertical else 4.0,
                solid_capstyle="round", solid_joinstyle="round", zorder=3)
        ax.plot([n] + [n + j + 1 for j in range(len(P))],
                [L[-1][serie]] + [x[serie] for x in P],
                color=cores[serie], linewidth=4.2 if vertical else 3.5,
                linestyle=(0, (3, 2.2)), zorder=3)
        ax.scatter([n], [L[-1][serie]], color=cores[serie], s=48,
                   edgecolors="#FFFFFF", linewidths=1.2, zorder=4)

    ax.axhline(100, color="#CFC7B9", linewidth=1.2, zorder=1)
    ax.axvline(n, color="#BDB4A5", linewidth=1.2, linestyle=":", zorder=1)
    ax.annotate("Área sombreada: simulação do próximo ano", xy=(1, 1), xycoords="axes fraction",
                xytext=(0, 12), textcoords="offset points",
                ha="right", va="bottom", color=suave,
                fontproperties=iprop("normal", 14 if vertical else 12))

    ticks, labels = [0], [str(r["ano"])]
    anos = list(range(r["ano"] + 1, int(r["fim"][:4]) + 1))
    passo = max(1, math.ceil((len(anos) + 1) / 7))
    for y in anos:
        if (y - r["ano"]) % passo == 0:
            idx = (y - r["ano"]) * 12
            if idx < n - 4:
                ticks.append(idx)
                labels.append(str(y))
    ax.set_xticks(ticks)
    ax.set_xticklabels(labels)
    eixo = 16 if vertical else 14
    for t in ax.get_xticklabels() + ax.get_yticklabels():
        t.set_fontproperties(iprop("normal", eixo))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
        lambda v, _: "%d" % v))
    ax.tick_params(axis="both", colors=suave, length=0, pad=8)
    ax.set_xlim(-1, n + len(P))
    ax.set_ylabel("Índice (início = 100)", color=suave, fontproperties=iprop("normal", 15 if vertical else 13.5))
    ax.yaxis.labelpad = 10
    ax.grid(axis="y", color="#EEEAE2", linewidth=1)
    ax.set_axisbelow(True)
    for side in ax.spines.values():
        side.set_visible(False)

    fonte_cpi = "FRED / BLS" if r["fontes"]["cpi"].startswith("FRED") else "BLS"
    rodape = [
        ("Tracejado: simulação de 12 meses, repetindo o ritmo recente. Não é previsão.", tinta),
        ("Histórico: %s a %s. Passado não garante futuro." % (mes(add(r["base"], 1)), mes(r["fim"])), tinta),
        ("Fontes: Banco Central (SGS 433 e 1) e %s. Consulta: %s." % (fonte_cpi, r["consultado_em"][:10]), suave),
        (D, suave),
    ]
    for i, (conteudo, cor) in enumerate(rodape):
        texto(0.065, card_bottom + (0.40 if vertical else 0.25) + i * (0.43 if vertical else 0.30),
              conteudo, 14.5 if vertical else 13.5, cor=cor)

    fig.savefig(str(destino), dpi=100, facecolor=fundo)
    plt.close(fig)


def futuro(r, destino, vertical=False):
    """O futuro: quanto o dinheiro de hoje compra em 1, 5 e 10 anos, se o ritmo recente se repetir."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties
    from matplotlib.patches import FancyBboxPatch

    def letra(peso, tamanho):
        arquivo = RAIZ / "fontes" / ("Inter-Bold.ttf" if peso == "bold" else "Inter-Regular.ttf")
        return FontProperties(fname=str(arquivo), size=tamanho) if arquivo.is_file() else FontProperties(family="DejaVu Sans", weight=peso, size=tamanho)

    fundo, tinta, suave = "#F4EFE6", "#22211E", "#514D45"
    H = 19.2 if vertical else 10.56
    fig = plt.figure(figsize=(10.8, H), dpi=100, facecolor=fundo)

    def texto(y, conteudo, tamanho, cor=tinta, peso="normal"):
        t = texto_fig(fig, 0.065, 1 - y / H, conteudo, color=cor, fontproperties=letra(peso, tamanho), va="top")
        # Valor muito grande diminui a letra, para caber na largura.
        largura = t.get_window_extent(fig.canvas.get_renderer()).width
        if largura > 945:
            t.set_fontproperties(letra(peso, tamanho * 945 / largura))

    v = r["valor"]
    valor = num(v, 0 if float(v).is_integer() else 2)
    i, d = 1 + r["ritmo_anual"]["ipca"], 1 + r["ritmo_anual"]["dolar"]
    parado = [v / i ** n for n in range(11)]
    dolar = [v * (d / i) ** n for n in range(11)]

    if vertical:
        ys, card_top, card_bottom = (1.55, 1.98, 2.68, 3.62, 4.12), 6.05, 15.30
    else:
        ys, card_top, card_bottom = (0.38, 0.70, None, 1.42, 1.80), 3.50, 8.96
    texto(ys[0], "O FUTURO · SIMULAÇÃO", 17 if vertical else 14, "#716B60", "bold")
    if vertical:
        texto(ys[1], "Daqui a 1 ano,", 43, peso="bold")
        texto(ys[2], "seus %s reais parados" % valor, 43, peso="bold")
    else:
        texto(ys[1], "Daqui a 1 ano, seus %s reais parados" % valor, 36, peso="bold")
    texto(ys[3], "se a inflação repetir o ritmo, compram o que hoje custa", 25 if vertical else 21, suave)
    texto(ys[4], reais(parado[1]), 96 if vertical else 80, "#A86600", "bold")

    fig.add_artist(FancyBboxPatch((0.045, 1 - card_bottom / H), 0.91, (card_bottom - card_top) / H,
                                  boxstyle="round,pad=0,rounding_size=0.018", transform=fig.transFigure,
                                  facecolor="#FFFFFF", edgecolor="#E4DDD0", linewidth=1.2, zorder=-2))
    alto, baixo = card_top + (1.25 if vertical else 0.90), card_bottom - (0.95 if vertical else 0.72)
    ax = fig.add_axes([0.085, 1 - baixo / H, 0.60, (baixo - alto) / H], facecolor="#FFFFFF")
    texto_fig(fig, 0.085, 1 - (card_top + (0.45 if vertical else 0.30)) / H, "E em 5 e 10 anos? O que %s reais compram" % valor,
              color=tinta, fontproperties=letra("bold", 20 if vertical else 16), va="top")
    pontos = parado + dolar
    folga = (max(pontos) - min(pontos)) or v * 0.01
    baixo_y, alto_y = min(pontos) - folga * 0.18, max(pontos) + folga * 0.18
    series = [("Parados", parado, "#C98200"), ("Em dólar", dolar, "#08A877")]
    # Os nomes ficam no fim de cada linha. Se as linhas terminarem juntas, eles se afastam.
    lugar = {nome: s[-1] for nome, s, _ in series}
    minimo = (alto_y - baixo_y) * (0.13 if vertical else 0.21)
    acima, abaixo = sorted(lugar, key=lugar.get, reverse=True)
    if lugar[acima] - lugar[abaixo] < minimo:
        meio = (lugar[acima] + lugar[abaixo]) / 2
        lugar[acima], lugar[abaixo] = meio + minimo / 2, meio - minimo / 2
    for nome, s, cor in series:
        ax.plot(range(11), s, color=cor, linewidth=4.8 if vertical else 4, linestyle=(0, (3, 2.2)), zorder=3, clip_on=False)
        ax.scatter([1, 5, 10], [s[1], s[5], s[10]], color=cor, s=95, edgecolors="#FFFFFF", linewidths=1.5, zorder=4, clip_on=False)
        for conteudo, peso, tam, desvio in ((nome, "normal", 17 if vertical else 14.5, 3), (reais(s[-1]), "bold", 23 if vertical else 19, -3)):
            t = ax.annotate(conteudo, xy=(10, lugar[nome]), xytext=(18, desvio), textcoords="offset points", ha="left",
                            va="bottom" if desvio > 0 else "top", color=tinta, fontproperties=letra(peso, tam), annotation_clip=False)
            t.set_parse_math(False)
            sobra = 1010 - t.get_window_extent(fig.canvas.get_renderer()).x1
            if sobra < 0:
                t.set_fontproperties(letra(peso, max(8, tam * (1 + sobra / t.get_window_extent(fig.canvas.get_renderer()).width))))
    ax.set_xlim(0, 10)
    ax.set_ylim(baixo_y, alto_y)
    ax.set_xticks([1, 5, 10])
    ax.set_xticklabels(["1 ano", "5 anos", "10 anos"])
    ax.yaxis.set_visible(False)
    for t in ax.get_xticklabels():
        t.set_fontproperties(letra("normal", 17 if vertical else 14))
    ax.tick_params(axis="x", colors=suave, length=0, pad=10)
    # Valores de 1 e 5 anos: a linha de cima leva o número em cima; a de baixo, embaixo.
    for nome, s, _ in series:
        for ano in (1, 5):
            em_cima = nome == acima
            numero = reais(s[ano])
            t = ax.annotate(numero, xy=(ano, s[ano]), xytext=(0, 13 if em_cima else (-50 if vertical else -26)), textcoords="offset points",
                            ha="center" if len(numero) < 12 else "left", va="bottom" if em_cima else "top", color=tinta,
                            fontproperties=letra("bold", min(1, 13 / len(numero)) * (17 if vertical else 14.5)))
            t.set_parse_math(False)
    for lado in ax.spines.values():
        lado.set_visible(False)

    rodape = [
        ("Simulação: repete todo ano a inflação (%s) e o dólar (%s) dos últimos 12 meses." % (pct(i - 1), pct(d - 1)), tinta),
        ("Não é previsão: quanto mais longe, mais incerto. O dólar pode cair. Sem taxas ou rendimento. Escala ampliada.", tinta),
        ("Hoje = preços do fim de %s. Fontes: Banco Central. Consulta: %s." % (mes(r["fim"]), r["consultado_em"][:10]), suave),
        (D, suave),
    ]
    for n, (conteudo, cor) in enumerate(rodape):
        texto(card_bottom + (0.40 if vertical else 0.25) + n * (0.43 if vertical else 0.30), conteudo, 14.5 if vertical else 13.5, cor)
    fig.savefig(str(destino), dpi=100, facecolor=fundo)
    plt.close(fig)


def abrir(caminho):
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(caminho))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(caminho)])
        else:
            subprocess.Popen(["xdg-open", str(caminho)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        print("Abra manualmente o arquivo: " + str(caminho))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Erro("Comando inválido: " + message)


def principal():
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8", line_buffering=True)
    try:
        p = Parser(description="Compara IPCA, inflação dos EUA e dólar com dados oficiais.")
        p.add_argument("--ano", type=int, default=2015, help="Ano inicial (padrão: 2015).")
        p.add_argument("--valor", default="100", help="Valor em reais (padrão: 100). Use vírgula para centavos.")
        modo = p.add_mutually_exclusive_group()
        modo.add_argument("--exemplo", action="store_true", help="Usa a cópia de dados reais incluída no presente, sem internet.")
        modo.add_argument("--salvo", action="store_true", help="Recalcula com os dados do último download bem-sucedido.")
        p.add_argument("--fonte-cpi", choices=["fred", "bls"], default="fred", help=argparse.SUPPRESS)
        p.add_argument("--abrir", action="store_true", help="Abre o gráfico ao terminar.")
        a = p.parse_args()

        if a.ano < 2000 or a.ano >= hoje().year:
            raise Erro("Escolha um ano inicial entre 2000 e %d." % (hoje().year - 1))
        texto = a.valor.strip()
        try:
            valor = float(texto.replace(".", "").replace(",", ".") if "," in texto else texto)
        except ValueError:
            raise Erro("Informe um valor em reais, por exemplo 100 ou 150,50.")
        if not math.isfinite(valor) or valor <= 0 or valor > 1000000000:
            raise Erro("Informe um valor maior que zero e de até R$ 1.000.000.000.")
        try:
            import matplotlib  # noqa: F401
        except ImportError:
            raise Erro("Falta a biblioteca do gráfico. Rode: python -m pip install -r requirements.txt (no Mac, use python3).")

        destino = SAIDAS
        if a.exemplo or a.salvo:
            arquivo = RAIZ / "dados" / "dados-exemplo.json" if a.exemplo else SAIDAS / "dados-salvos.json"
            if not arquivo.exists():
                raise Erro("Não encontrei dados salvos. Rode o agente com internet primeiro.")
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            if a.ano != dados["ano"]:
                raise Erro("Os dados salvos começam em %d. Para começar em %d, baixe os dados sem --exemplo ou --salvo." % (dados["ano"], a.ano))
            origem = "CÓPIA SALVA DE DADOS REAIS, sem novo download."
            if a.exemplo:
                destino = SAIDAS / "exemplo"
            print("Usando dados reais salvos em " + dados["consultado_em"] + ".")
        else:
            if a.fonte_cpi == "bls":
                dados = coletar_bls(a.ano)
            else:
                dados = coletar(a.ano)
            origem = "Dados baixados agora das fontes oficiais."

        r = calcular(dados, valor)
        print("[4/4] Calculando e gerando o gráfico...")
        texto = relatorio(r, origem)
        destino.mkdir(parents=True, exist_ok=True)

        # Gera primeiro os arquivos temporários para preservar a saída anterior se algo falhar.
        grafico(r, destino / "inflacao.tmp.png", vertical=False)
        grafico(r, destino / "inflacao-vertical.tmp.png", vertical=True)
        futuro(r, destino / "futuro.tmp.png", vertical=False)
        futuro(r, destino / "futuro-vertical.tmp.png", vertical=True)
        (destino / "inflacao.tmp.md").write_text(em_markdown(texto), encoding="utf-8")
        r["origem"] = origem
        (destino / "inflacao.tmp.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        with (destino / "inflacao.tmp.csv").open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["mes", "tipo", "ipca_indice", "cpi_indice", "dolar_indice", "ptax", "data_ptax"])
            for tipo, linhas in (("historico", r["linhas"]), ("simulacao", r["projecao"])):
                for x in linhas:
                    vals = [x["mes"], tipo]
                    for s in ("ipca", "cpi", "dolar", "ptax"):
                        vals.append("" if x.get(s) is None else ("%.6f" % x[s]).replace(".", ","))
                    vals.append(x.get("data_ptax", ""))
                    w.writerow(vals)
        for ext in ("png", "md", "json", "csv"):
            os.replace(str(destino / ("inflacao.tmp." + ext)), str(destino / ("inflacao." + ext)))
        os.replace(str(destino / "inflacao-vertical.tmp.png"), str(destino / "inflacao-vertical.png"))
        for nome in ("futuro", "futuro-vertical"):
            os.replace(str(destino / (nome + ".tmp.png")), str(destino / (nome + ".png")))
        if not (a.exemplo or a.salvo):
            tmp = destino / "dados-salvos.tmp.json"
            tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(str(tmp), str(destino / "dados-salvos.json"))
        print()
        print(texto, end="")
        print("Arquivos salvos em: " + str(destino))
        if a.abrir:
            abrir(destino / "inflacao.png")
            abrir(destino / "futuro.png")
        return 0
    except (Erro, OSError, ValueError, KeyError) as e:
        print("Erro: " + str(e))
        if not (isinstance(e, Erro) and "Falta a biblioteca" in str(e)):
            print("Confira a conexão e os parâmetros. Se já houver um download salvo, use --salvo para recalcular com ele.")
        print(D)
        return 1


def coletar_bls(ano):
    # Opção interna usada para conferir a fonte alternativa.
    global cpi_fred
    def indisponivel(_base):
        raise Erro("FRED ignorado nesta execução.")
    original = cpi_fred
    cpi_fred = indisponivel
    try:
        return coletar(ano)
    finally:
        cpi_fred = original


if __name__ == "__main__":
    sys.exit(principal())
