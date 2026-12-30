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

    fonte = "DejaVu Sans"
    plt.rcParams["font.family"] = fonte
    fundo, tinta, suave = "#0B1F33", "#F4EFE6", "#C5CFD8"
    cores = {"ipca": "#FEC23D", "cpi": "#7DC8FF", "dolar": "#2EE59D"}
    nomes = {"ipca": "IPCA · Brasil", "cpi": "CPI · EUA", "dolar": "Dólar em reais"}
    if vertical:
        fig = plt.figure(figsize=(10.8, 19.2), dpi=100, facecolor=fundo)
    else:
        fig = plt.figure(figsize=(10.8, 10.56), dpi=100, facecolor=fundo)

    L = r["linhas"]
    P = r["projecao"]
    n = len(L) - 1
    if vertical:
        topo = 0.88
        ax = fig.add_axes([0.12, 0.30, 0.78, 0.43], facecolor=fundo)
    else:
        topo = 0.955
        ax = fig.add_axes([0.12, 0.255, 0.82, 0.485], facecolor=fundo)

    texto_fig(fig, 0.07, topo, "O preço de deixar o dinheiro parado", color=tinta,
             fontsize=29 if not vertical else 31, fontweight="bold", va="top")
    texto_fig(fig, 0.07, topo - (0.052 if not vertical else 0.035),
             "Poder de compra: %s reais de %s = %s reais" % (
                 num(r["valor"], 0 if float(r["valor"]).is_integer() else 2),
                 r["ano"], num(r["poder_compra"])),
             color=cores["ipca"], fontsize=23, fontweight="bold", va="top")

    for i, s in enumerate(("ipca", "cpi", "dolar")):
        ys = [float("nan") if x[s] is None else x[s] for x in L]
        label = "%s  %s" % (nomes[s], pct(L[-1][s] / 100 - 1))
        ax.plot(range(len(L)), ys, color=cores[s], linewidth=3.4, label=label)
        ax.plot([n] + [n + j + 1 for j in range(len(P))],
                [L[-1][s]] + [x[s] for x in P],
                color=cores[s], linewidth=3.0, linestyle=(0, (4, 3)))
        ax.scatter([n], [L[-1][s]], color=cores[s], s=38, zorder=4)

    ax.axhline(100, color=suave, linewidth=1, alpha=0.45)
    ax.axvspan(n, n + len(P), color="#FFFFFF", alpha=0.07, linewidth=0)
    ax.axvline(n, color=suave, linewidth=1.2, linestyle=":")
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
    ax.set_xticklabels(labels, color=tinta, fontsize=14)
    ax.tick_params(axis="y", colors=tinta, labelsize=14)
    ax.tick_params(axis="x", length=0)
    ax.set_xlim(-1, n + len(P))
    ax.set_ylabel("Índice (início = 100)", color=suave, fontsize=15)
    ax.grid(axis="y", color="#FFFFFF", alpha=0.12)
    for side in ax.spines.values():
        side.set_visible(False)
    handles, _ = ax.get_legend_handles_labels()
    curtos = ["%s: %s" % (
        {"ipca": "IPCA", "cpi": "CPI EUA", "dolar": "Dólar"}[s],
        pct(L[-1][s] / 100 - 1)) for s in ("ipca", "cpi", "dolar")]
    leg = ax.legend(handles, curtos, loc="lower left", bbox_to_anchor=(-0.02, 1.01),
                    ncol=3, frameon=False, fontsize=16, handlelength=1.3,
                    columnspacing=1.0, handletextpad=0.5, borderaxespad=0)
    for t in leg.get_texts():
        t.set_color(tinta)

    y0 = 0.165 if not vertical else 0.235
    dy = 0.031 if not vertical else 0.024
    fonte_cpi = "FRED / BLS" if r["fontes"]["cpi"].startswith("FRED") else "BLS"
    rodape = [
        ("Tracejado: simulação de 12 meses, repetindo o ritmo recente. Não é previsão.", tinta),
        ("Histórico: %s a %s. Passado não garante futuro." % (mes(add(r["base"], 1)), mes(r["fim"])), tinta),
        ("Fontes: Banco Central (SGS 433 e 1) e %s. Consulta: %s." % (fonte_cpi, r["consultado_em"][:10]), suave),
        (D, suave),
    ]
    for i, (texto, cor) in enumerate(rodape):
        texto_fig(fig, 0.07, y0 - i * dy, texto, color=cor, fontsize=13.5)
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
        (destino / "inflacao.tmp.md").write_text(texto, encoding="utf-8")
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
        if not (a.exemplo or a.salvo):
            tmp = destino / "dados-salvos.tmp.json"
            tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(str(tmp), str(destino / "dados-salvos.json"))
        print()
        print(texto, end="")
        print("Arquivos salvos em: " + str(destino))
        if a.abrir:
            abrir(destino / "inflacao.png")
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
