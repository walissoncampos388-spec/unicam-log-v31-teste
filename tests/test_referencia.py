import io
import socket
from unittest.mock import Mock

import pandas as pd
import pytest
import requests
import streamlit as st
from pypdf import PdfReader
from reportlab.lib.units import cm
from reportlab.pdfgen.canvas import Canvas
from streamlit.testing.v1 import AppTest

import correios_api
import correios_rastreio
import database
from label_design import label_pdf
from logistics import parse_pdf, split_rows


def test_rede_bloqueada():
    with socket.socket() as s, pytest.raises(PermissionError):
        s.connect(("127.0.0.1", 9))


def test_pedido():
    pdf = io.BytesIO()
    c = Canvas(pdf)
    c.setFont("Courier", 10)
    c.drawString(20, 650, "Loja X    2    Calça azul    R$ 99,00    R$ 198,00")
    c.drawString(20, 620, "Total produtos: R$ 198,00")
    c.drawString(20, 600, "CEP: 00000-000")
    c.save()
    rows, total, cep = parse_pdf(pdf.getvalue())
    assert (total, cep) == (198, "00000-000")
    assert [(r["Categoria"], r["Quantidade"], r["Unitário"]) for r in rows] == [("Calças", 2, 99)]


def test_divisao():
    assert split_rows({"Calças": 5, "Polos": 3}, 2) == [
        {"Calças": 3, "Polos": 1}, {"Calças": 2, "Polos": 2}]


def test_etiquetas():
    pdf = label_pdf("Cliente Exemplo", "Rua Teste", "", "", "Teste", "000", 2)
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert len(pages) == 2
    for p in pages:
        assert "CLIENTE EXEMPLO" in p.extract_text().upper()
        assert (float(p.mediabox.width), float(p.mediabox.height)) == pytest.approx((10*cm, 15*cm))


@pytest.mark.parametrize("descricao,status", [
    ("Objeto entregue", "Entregue"), ("Saiu para entrega", "Em trânsito"),
    ("Entrega não efetuada", "Com ocorrência"), ("Objeto não entregue", None)])
def test_rastreio(descricao, status):
    assert correios_rastreio.interpretar({"eventos": [{"descricao": descricao}]})["status"] == status


def test_lotes(monkeypatch):
    tamanhos = []

    def consulta(path, params):
        tamanhos.append(len(params["codigosObjetos"]))
        return {"objetos": []}

    monkeypatch.setattr(correios_rastreio, "_get", consulta)
    correios_rastreio.consultar_lote([f"XX{i:09d}BR" for i in range(51)] + ["inválido", "XX000000000BR"])
    assert tamanhos == [50, 1]


@pytest.mark.parametrize("peso,dim", [(30.001, (40,30,20)), (1, (101,30,20)), (2, (80,80,41))])
def test_limites(peso, dim):
    rows, erro = correios_api.cotar_correios("00000000", peso, *dim, 100)
    assert not rows and "divisão" in erro


def test_rateio(monkeypatch):
    valores = []

    def consulta(path, params):
        code = path.split("/")[-1]
        if "/prazo/" in path:
            return dict(coProduto=code, prazoEntrega=3, dataMaxima="2030-01-01")
        valores.append(params["vlDeclarado"])
        return dict(coProduto=code, pcFinal="15,00",
                    servicoAdicional=[dict(coServAdicional=params["servicosAdicionais"])])

    monkeypatch.setattr(correios_api, "_get", consulta)
    rows, status = correios_api.cotar_correios("00000000", 60, 40, 30, 20, 100.01, 2)
    assert status == "OK"
    assert sorted(valores) == ["50.00", "50.00", "50.01", "50.01"]
    assert [r["VALOR_MINIMO"] for r in rows] == ["30,00", "30,00"]


@pytest.fixture
def tela(monkeypatch):
    st.cache_data.clear()
    monkeypatch.setattr(database, "require_login", lambda: ({"id": "teste"}, {"cotacao"}))
    monkeypatch.setattr(st, "secrets", {})
    tabela = pd.DataFrame([{"CIDADE": "Vila Teste", "UF": "ZZ", "TRANSPORTADORA": nome,
                            "PRAZO": "3", "VALOR MINIMO A PARTIR DE": "42,50"}
                           for nome in ("Expresso Teste", "CARVALIMA")])
    monkeypatch.setattr(pd, "read_excel", lambda *a, **kw: tabela.copy())
    app = AppTest.from_file("../app.py", default_timeout=15)
    app.session_state["tela_ativa"] = "cotacao"
    app.run()
    assert not app.exception
    return app


@pytest.mark.parametrize("qtd,cubagem,peso,valor", [
    (2, "0.024", "1.60", "198.00"), (16, "0.060", "10.00", "1584.00"),
    (31, "0.095", "19.00", "3069.00"), (61, "0.160", "37.00", "6039.00")])
def test_resumo(tela, qtd, cubagem, peso, valor):
    tela.number_input(key="calc_un").set_value(qtd).run()
    assert not tela.exception
    assert any(cubagem in c.value for c in tela.caption)
    assert any(f"{peso} kg" in i.value and f"R$ {valor}" in i.value for i in tela.info)


def calcular(tela, qtd):
    tela.text_input(key="cidade_input_fiel").set_value("Vila Teste")
    tela.text_input(key="uf_input_fiel").set_value("ZZ")
    tela.number_input(key="calc_un").set_value(qtd)
    tela.button(key="trigger_calculo").click().run()
    assert not tela.exception and not tela.error
    return tela.text_area[0].value


def test_tarifa_mensagem(tela):
    tela.text_input(key="nf_manual_txt").set_value("1.234,56")
    msg = calcular(tela, 2)
    assert any("1234.56" in i.value for i in tela.info)
    for trecho in ("VILA TESTE - ZZ", "2 peças (1.60 kg)", "40 × 30 × 20 cm",
                   "Expresso Teste", "R$ 42,50", "3 Dias", "R$ 114,33", "Qual destas opções"):
        assert trecho in msg
    tela.text_area[0].set_value(msg + " Teste").run()
    assert tela.text_area[0].value == msg + " Teste"


def test_frenet(tela, monkeypatch):
    monkeypatch.setenv("FRENET_TOKEN", "simulacao")
    monkeypatch.setattr(requests, "get", lambda *a, **kw: Mock(json=lambda: dict(localidade="Vila Teste", uf="ZZ")))
    opcoes = [dict(Carrier=c, ShippingPrice="40,00", DeliveryTime=3) for c in ("Jadlog", "Correios", "Expresso Teste")]
    post = Mock(return_value=Mock(status_code=200, json=lambda: {"ShippingSevicesArray": opcoes}))
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(correios_api, "cotar_correios", lambda *a: ([], "OK"))
    tela.text_input(key="cep_input_fiel").set_value("00000000")
    regra = tela.selectbox(key="box_regra_divisao_fardo")
    regra.select(regra.options[1])
    msg = calcular(tela, 50)
    assert [c.kwargs["json"]["SellerCEP"] for c in post.call_args_list] == ["76320464", "74000000"]
    assert "30.80 kg" in msg and "2 volume(s)" in msg
    assert "JADLOG" in msg and "100,00" in msg and "CORREIOS" not in msg
    assert "42,50" not in msg


@pytest.mark.parametrize("qtd,peso,volumes,tarifa", [
    (17, "10.60", 1, "168,39"), (82, "49.60", 1, "240,83"),
    (83, "50.60", 2, "270,83"), (117, "71.00", 2, "273,73")])
def test_carvalima_e_limite_padrao(tela, qtd, peso, volumes, tarifa):
    msg = calcular(tela, qtd)
    assert f"({peso} kg) | {volumes} volume(s)" in msg
    assert f"Estimativa pela tabela: R$ {tarifa}" in msg


def test_pesos_atuais_por_fluxo(tela):
    from logistics import WEIGHTS

    assert (WEIGHTS["Camisetas"], WEIGHTS["T-shirts"]) == (.28, .20)
    for campo in ("gola_un", "tsh_un"):
        tela.number_input(key=campo).set_value(1).run()
        assert any("0.65 kg" in i.value for i in tela.info)
        tela.number_input(key=campo).set_value(0).run()


def test_ocr_portugues():
    import pytesseract
    import pypdfium2
    import zxingcpp
    from PIL import Image, ImageDraw, ImageFont

    imagem = Image.new("L", (500, 100), 255)
    ImageDraw.Draw(imagem).text((15, 10), "TESTE", font=ImageFont.load_default(size=55), fill=0)
    assert "TESTE" in pytesseract.image_to_string(imagem, lang="por", config="--psm 7", timeout=10)
