from unittest.mock import Mock

import pytest
import streamlit as st

import continuity
import database
import drafts
from test_drafts import lab, open_app, resume, calcular, pdf


def recover(app):
    next(b for b in app.button if (b.key or "").startswith("recover_")).click().run()
    assert not app.exception
    return app


def fail_write(app, monkeypatch, qty=6):
    with monkeypatch.context() as m:
        m.setattr(drafts.LocalStore, "save", Mock(side_effect=TimeoutError))
        app.number_input(key="calc_un").set_value(qty).run()
        assert app.error and not app.exception


def test_encerramento_inesperado(lab, monkeypatch):
    fail_write(open_app(), monkeypatch)
    assert not lab.list()
    a = recover(open_app())
    assert a.number_input(key="calc_un").value == 6
    assert len(lab.list()) == 1
    assert not any((b.key or "").startswith("recover_") for b in open_app().button)


def test_outro_vendedor_sem_acesso(lab, monkeypatch):
    fail_write(open_app(), monkeypatch)
    monkeypatch.setattr(database, "require_login", lambda: ({"id":"B","nome":"Teste"}, {"cotacao"}))
    assert not any((b.key or "").startswith("recover_") for b in open_app().button)


def test_validade_e_escopo(monkeypatch):
    clock = Mock(return_value=10)
    monkeypatch.setattr(continuity, "monotonic", clock)
    scope = ("ambiente", "teste")
    key = continuity.keep(scope, None, "exemplo")
    assert not continuity.read(("outro", "teste"), key)
    assert not continuity.read(("ambiente", "B"), key)
    clock.return_value += 899
    assert continuity.keep(scope, key, "exemplo") == key
    clock.return_value += 1
    assert not continuity.available(scope) and not continuity.read(scope, key)
    continuity.forget(scope, key)


def test_confirmacao_atrasada():
    scope = ("laboratorio", "teste")
    first = continuity.keep(scope, None, "anterior")
    second = continuity.keep(scope, first, "atual")
    continuity.forget(scope, first)
    assert continuity.read(scope, second) == "atual"
    assert not continuity.keep(scope, second, "a" * (continuity.MAX_BYTES+1))
    assert continuity.read(scope, second) == "atual"
    continuity.forget(scope, second)


def test_reconexao_concorrente(lab, monkeypatch):
    a = open_app()
    calcular(a, 2)
    b = resume()
    fail_write(a, monkeypatch)
    b.number_input(key="calc_un").set_value(9).run()
    restored = recover(open_app())
    assert any("Conflito" in w.value for w in restored.warning)
    assert restored.number_input(key="calc_un").value == 6
    assert lab.load(lab.list()[0][0]).data["fields"]["calc_un"] == 9
    assert len(lab.list()) == 1


def test_whatsapp_nova_sessao_e_retorno_rapido(lab):
    app = open_app()
    calcular(app, 3)
    app.text_area[0].set_value("Mensagem fictícia").run()
    app = open_app()
    app.button(key="resume_recent").click().run()
    assert not app.exception and app.text_area[0].value == "Mensagem fictícia"


def test_retomar_pedido_apos_falha(lab, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(st, "file_uploader", lambda *a, **k: [pdf(31), pdf(32)])
        m.setattr(drafts.LocalStore, "save", Mock(side_effect=TimeoutError))
        open_app("pedido")
    app = recover(open_app())
    assert app.session_state.tela_ativa == "pedido"
    assert [n.value for n in app.number_input if n.label == "Enviar"] == [2, 2]


def test_disparo_revalida_app(monkeypatch):
    callbacks = []
    def fragment(run_every):
        assert run_every == 10
        def register(fn):
            callbacks.append(fn)
            return fn
        return register
    monkeypatch.setattr(st, "fragment", fragment)
    monkeypatch.setattr(st, "rerun", Mock())
    monkeypatch.setattr(st, "caption", Mock())
    monkeypatch.setattr(drafts, "time", Mock(monotonic=Mock(side_effect=[1, 1, 11])))
    drafts.schedule_retry()
    st.rerun.assert_not_called()
    callbacks[0]()
    st.rerun.assert_called_once_with(scope="app")


def test_renovacao_local_explicita(lab):
    calcular(open_app(), 2)
    key, rev, _ = lab.list()[0]
    with lab.connect() as db:
        db.execute("UPDATE drafts SET updated=1 WHERE id=?", (key,))
    lab.list()
    assert lab.labels[key] == "Rascunho vencido"
    with pytest.raises(drafts.Conflict):
        lab.load(key)
    with pytest.raises(drafts.Conflict):
        lab.save(key, rev, "{}")
    with pytest.raises(drafts.Conflict):
        drafts.LocalStore(lab.path.parent, "B").renew(key, rev)
    app = open_app()
    assert app.button(key="draft_continue").disabled
    app.button(key="renew_local").click().run()
    assert not app.exception and lab.load(key).revision == rev+1
    with pytest.raises(drafts.Conflict):
        lab.renew(key, rev)
    assert resume().number_input(key="calc_un").value == 2
