import io
import json
import sqlite3
import subprocess
import sys
from unittest.mock import Mock

import pandas as pd
import pytest
import requests
import streamlit as st
from reportlab.pdfgen.canvas import Canvas
from streamlit.testing.v1 import AppTest

import database
from drafts import Conflict, Draft, Limit, LocalStore
from test_referencia import calcular


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("UNICAM_DRAFT_DIR", str(tmp_path))
    monkeypatch.setattr(st, "secrets", {})
    monkeypatch.setattr(database, "require_login", lambda: ({"id":"A","nome":"Teste"}, {"cotacao","pedido"}))
    monkeypatch.setattr(database, "client", lambda: pytest.fail("Acesso inesperado ao banco"))
    monkeypatch.setattr(requests, "get", lambda *a, **k: pytest.fail("Consulta CEP"))
    monkeypatch.setattr(requests, "post", lambda *a, **k: pytest.fail("Consulta API"))
    st.cache_data.clear()
    monkeypatch.setattr(pd, "read_excel", lambda *a, **k: pd.DataFrame([
        {"CIDADE":"Vila Teste","UF":"ZZ","TRANSPORTADORA":n,"PRAZO":"2",
         "VALOR MINIMO A PARTIR DE":"35,00"} for n in ("Teste A", "Teste B")]))
    return LocalStore(tmp_path, "A")


def open_app(page="cotacao"):
    app = AppTest.from_file("../app.py", default_timeout=15)
    app.session_state["tela_ativa"] = page
    app.run()
    assert not app.exception
    return app


def resume():
    app = open_app()
    app.button(key="draft_continue").click().run()
    assert not app.exception
    return app


def test_refresh_and_whatsapp_return(lab):
    a = open_app()
    calcular(a, 2)
    a.checkbox[-1].uncheck().run()
    a.text_area[0].set_value("Mensagem manual").run()
    a.run()  # aba volta sem troca de sessão
    assert a.text_area[0].value == "Mensagem manual"
    b = resume()  # nova sessão, mesmo usuário
    assert b.number_input(key="calc_un").value == 2
    assert b.text_area[0].value == "Mensagem manual"
    assert not b.checkbox[-1].value
    assert len(lab.list()) == 1


def test_navigation(lab):
    a = open_app()
    calcular(a, 3)
    a.button(key="nav_pedido").click().run()
    a.button(key="nav_cotacao").click().run()
    assert not a.exception
    assert a.number_input(key="calc_un").value == 3
    assert "VILA TESTE" in a.text_area[0].value


def test_expired_auth(lab, monkeypatch):
    calcular(open_app(), 2)
    with monkeypatch.context() as m:
        m.setattr(database, "require_login", st.stop)
        expired = open_app()
        assert not expired.text_area and not expired.selectbox
    assert resume().number_input(key="calc_un").value == 2


def test_disconnect_restart(lab):
    calcular(open_app(), 4)
    key = lab.list()[0][0]
    subprocess.run([sys.executable, "-B", "-c",
                    "from drafts import LocalStore; import sys; "
                    "assert LocalStore(sys.argv[1], 'A').load(sys.argv[2]).data['fields']['calc_un']==4",
                    str(lab.path.parent), key], check=True)
    assert resume().number_input(key="calc_un").value == 4


def test_owner_limit_and_conflict(lab):
    other = LocalStore(lab.path.parent, "B", limit=1)
    lab.save("test", 0, "{}")
    assert not other.list()
    with pytest.raises(Conflict):
        other.load("test")
    with pytest.raises(Conflict):
        other.delete("test", 1)
    with pytest.raises(Conflict):
        other.save("test", 1, "{}")
    other.save("other", 0, "{}")
    with pytest.raises(Limit):
        other.save("second", 0, "{}")
    lab.save("test", 1, "{}")
    with pytest.raises(Conflict):
        lab.delete("test", 1)


def test_abas(lab):
    a = open_app()
    calcular(a, 2)
    b = resume()
    a.text_area[0].set_value("Versão A").run()
    b.text_area[0].set_value("Versão B").run()
    assert any("Conflito" in w.value for w in b.warning)
    assert resume().text_area[0].value == "Versão A"
    b.run()
    b.button(key="draft_copy").click().run()
    assert len(lab.list()) == 2


def test_write_failure(lab, monkeypatch):
    a = open_app()
    with monkeypatch.context() as m:
        m.setattr(LocalStore, "save", Mock(side_effect=sqlite3.OperationalError()))
        a.number_input(key="calc_un").set_value(5).run()
        assert any("Falha no salvamento" in i.value for i in a.error)
        assert not lab.list()
    a.run()
    assert resume().number_input(key="calc_un").value == 5


def test_stale(lab):
    calcular(open_app(), 2)
    key, rev, _ = lab.list()[0]
    d = lab.load(key)
    d.data["result"]["time"] = 1
    d.data["fields"].update(cep_input_fiel="00000000", ultimo_cep="00000000")
    lab.save(key, rev, json.dumps(d.data))
    b = resume()
    assert any("revalidar" in i.value for i in b.warning)
    assert not any("Salvar cotação" in i.label for i in b.button)
    assert not any("api.whatsapp.com" in i.value for i in b.markdown)


def test_new_and_discard(lab):
    a = open_app()
    calcular(a, 2)
    a.button(key="draft_new").click().run()
    assert a.number_input(key="calc_un").value == 0
    calcular(a, 5)
    assert len(lab.list()) == 2
    a.run()
    a.button(key="draft_delete").click().run()
    assert len(lab.list()) == 2
    a.button(key="draft_confirm").click().run()
    assert len(lab.list()) == 1


def pdf(n):
    buf = io.BytesIO()
    c = Canvas(buf)
    c.setFont("Courier", 10)
    for i, line in enumerate([f"Código do pedido: {n}", "Identificação do cliente",
        "Nome: Cliente Teste   CPF/CNPJ: 00000000000", "Endereço: Rua X   Bairro: Vila",
        "CIDADE/UF: Vila Teste - ZZ", "CEP: 00000-000", "Relação de Produtos",
        "Loja X    2    Calça azul    R$ 99,00    R$ 198,00", "Total produtos: R$ 198,00"]):
        c.drawString(20, 760-25*i, line)
    c.save()
    buf.name = f"teste{n}.pdf"
    return buf


def test_multi_pdf(lab, monkeypatch):
    with monkeypatch.context() as m:
        files = [pdf(1), pdf(2)]
        m.setattr(st, "file_uploader", lambda *a, **k: files)
        a = open_app("pedido")
        next(i for i in a.number_input if i.label == "Enviar").set_value(1).run()
        next(i for i in a.text_input if i.label == "Nome do cliente").set_value("Cliente corrigido").run()
    d = lab.load(lab.list()[0][0])
    assert d.data["send"] == [1, 2]
    assert len(d.data["pdf"]["destinations"]) == 2
    assert "%PDF" not in d.saved
    b = resume()
    assert next(i for i in b.text_input if i.label == "Nome do cliente").value == "Cliente corrigido"
    assert [i.value for i in b.number_input if i.label == "Enviar"] == [1,2]


def test_medidas_e_recalculo(lab):
    a = open_app()
    calcular(a, 2)
    a.number_input(key="calc_un").set_value(83).run()
    assert a.number_input(key="volumes_reais").value == 2
    a.number_input(key="volumes_reais").set_value(3).run()
    a.checkbox(key="medidas_reais").check().run()
    a.number_input(key="comprimento").set_value(73).run()
    a.number_input(key="peso_real").set_value(18.2).run()
    a.text_input(key="nf_manual_txt").set_value("300,00").run()
    b = resume()
    assert b.number_input(key="volumes_reais").value == 3
    assert b.number_input(key="comprimento").value == 73
    assert b.number_input(key="peso_real").value == 18.2
    assert b.text_input(key="nf_manual_txt").value == "300,00"


def test_no_secret(lab):
    d = Draft()
    d.collect({"password":"private","_session_token":"private","calc_un":1}, "cotacao")
    assert d.data["fields"] == {"calc_un":1}


def test_revalidar(lab):
    a = open_app()
    calcular(a, 2)
    a.text_area[0].set_value("Texto anterior").run()
    a.number_input(key="calc_un").set_value(3).run()
    assert not any("Salvar cotação" in i.label for i in a.button)
    a.button(key="trigger_calculo").click().run()
    assert "3 peças" in a.text_area[0].value
    assert any(t.value == "Texto anterior" for t in a.text)


def test_reabertura_e_troca_de_vendedor(lab, monkeypatch):
    a = open_app()
    calcular(a, 7)
    del a
    with monkeypatch.context() as m:
        m.setattr(database, "require_login", lambda: ({"id": "B"}, {"cotacao"}))
        b = open_app()
        assert not any(button.key == "draft_continue" for button in b.button)
        assert b.number_input(key="calc_un").value == 0
        calcular(b, 3)
    assert resume().number_input(key="calc_un").value == 7


def test_retomar_sem_consultas(lab, monkeypatch):
    import correios_api

    a = open_app()
    with monkeypatch.context() as m:
        m.setattr(requests, "get", lambda *a, **k: Mock(json=lambda: dict(localidade="Vila Teste", uf="ZZ")))
        m.setattr(correios_api, "cotar_correios", lambda *a: ([], "OK"))
        a.text_input(key="cep_input_fiel").set_value("00000000")
        calcular(a, 2)
    monkeypatch.setattr(correios_api, "cotar_correios", lambda *a: pytest.fail("Nova consulta"))
    b = resume()
    assert "VILA TESTE" in b.text_area[0].value
    assert b.text_input(key="cep_input_fiel").value == "00000000"
    assert b.button(key="draft_new")
    assert len(lab.list()) == 1


@pytest.mark.parametrize("existing", [False, True])
def test_resposta_perdida_sem_duplicar(lab, monkeypatch, existing):
    app = open_app()
    if existing:
        app.number_input(key="calc_un").set_value(1).run()
    save = LocalStore.save

    def timeout_after_commit(*args):
        save(*args)
        raise TimeoutError

    with monkeypatch.context() as m:
        m.setattr(LocalStore, "save", timeout_after_commit)
        app.number_input(key="calc_un").set_value(7).run()
        assert any("Falha no salvamento" in item.value for item in app.error)
        assert not any("Sincronizado" in item.value for item in app.caption)
    before = lab.list()
    app.run()
    assert not app.exception and len(before) == 1 and lab.list() == before
    assert any("Sincronizado" in item.value for item in app.caption)
    assert resume().number_input(key="calc_un").value == 7


def test_troca_de_rede_movel_simulada(lab, monkeypatch):
    celular = open_app()
    calcular(celular, 2)
    with monkeypatch.context() as m:
        m.setattr(LocalStore, "list", Mock(side_effect=ConnectionError))
        celular.text_area[0].set_value("Edição durante a troca de rede").run()
        assert celular.error and not celular.exception
        assert not celular.text_area
    celular.button[0].click().run()
    assert not celular.exception
    computador = resume()
    assert computador.text_area[0].value == "Edição durante a troca de rede"


def test_conflito_apos_timeout_com_edicao_remota(lab, monkeypatch):
    celular = open_app()
    calcular(celular, 2)
    computador = resume()
    with monkeypatch.context() as m:
        m.setattr(LocalStore, "save", Mock(side_effect=TimeoutError))
        celular.text_area[0].set_value("Local").run()
    computador.text_area[0].set_value("Remoto").run()
    celular.run()
    assert celular.button(key="draft_continue").disabled
    assert celular.button(key="draft_delete").disabled
    assert celular.text_area[0].value == "Local"
    assert resume().text_area[0].value == "Remoto"
    celular.button(key="draft_copy").click().run()
    assert {lab.load(k).data["result"]["message"] for k, _, _ in lab.list()} == {"Local", "Remoto"}


def test_reenvio_pdfs_ordem_invertida(lab, monkeypatch):
    files = [pdf(101), pdf(102)]
    monkeypatch.setattr(st, "file_uploader", lambda *a, **k: files)
    app = open_app("pedido")
    next(i for i in app.number_input if i.label == "Enviar").set_value(1).run()
    files.reverse()
    app.run()
    assert not app.exception and len(lab.list()) == 1
    data = lab.load(lab.list()[0][0]).data
    assert [r["Pedido"] for r in data["pdf"]["rows"]] == ["101", "102"]
    assert data["send"] == [1, 2]


def test_nova_edicao_antes_da_confirmacao(lab, monkeypatch):
    app = open_app()
    calcular(app, 3)
    save = LocalStore.save

    def lost_ack(*args):
        save(*args)
        raise TimeoutError

    with monkeypatch.context() as m:
        m.setattr(LocalStore, "save", lost_ack)
        app.text_area[0].set_value("Primeira edição").run()
    key, revision, _ = lab.list()[0]
    app.text_area[0].set_value("Segunda edição").run()
    assert not app.exception and len(lab.list()) == 1
    assert lab.load(key).revision == revision + 1
    assert resume().text_area[0].value == "Segunda edição"


def test_novo_pedido_invalida_tarifas(lab, monkeypatch):
    app = open_app()
    calcular(app, 2)
    files = [pdf(201), pdf(202)]
    monkeypatch.setattr(st, "file_uploader", lambda *a, **k: files)
    app.button(key="nav_pedido").click().run()
    assert not app.exception
    app.button(key="nav_cotacao").click().run()
    assert not app.exception
    assert any("revalidar" in w.value for w in app.warning)
    assert not any((b.key or "").startswith(("finish_", "share_")) for b in app.button)
