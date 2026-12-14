import json
import time
from unittest.mock import Mock
from uuid import uuid4

import pytest

import drafts
import lab_config
from supabase_drafts import SupabaseStore
from test_drafts import lab, open_app
from test_referencia import calcular


def test_lab_allowlist(monkeypatch):
    ref = "x"*20
    config = {"project_ref":ref, "publishable_key":"sb_publishable_simulacao"}
    with pytest.raises(ValueError):
        lab_config.endpoint(config)
    monkeypatch.setenv("UNICAM_ENV", "homologacao")
    with pytest.raises(ValueError):
        lab_config.endpoint(config)
    monkeypatch.setattr(lab_config, "APPROVED_REFS", {ref})
    assert lab_config.endpoint(config)[0] == f"https://{ref}.supabase.co"
    with pytest.raises(ValueError):
        lab_config.endpoint(dict(config, publishable_key="tipo_invalido"))
    monkeypatch.setenv("UNICAM_DRAFT_DIR", "/tmp")
    with pytest.raises(ValueError):
        lab_config.endpoint(config)


def test_no_owner_argument():
    db = Mock()
    store = SupabaseStore(db, 10)
    key = uuid4()
    body = {"step":"cotacao", "fields":{}}
    db.rpc.return_value.execute.return_value.data = {
        "id":str(key), "revision":2, "updated_at":"2026-01-10T00:00:00Z"}
    rev, ts = store.save(key.hex, 1, json.dumps(body))
    assert rev == 2 and drafts.stamp(ts) == "09/01/2026 21:00:00 SP"
    db.rpc.assert_called_once_with("write_quote_draft", dict(
        action_name="save", draft_id=str(key), expected_revision=1, body=body))


@pytest.mark.parametrize("response", [None, {}, {"revision":8}, {"id":str(uuid4()), "revision":2}])
def test_incomplete_ack(response):
    db = Mock()
    db.rpc.return_value.execute.return_value.data = response
    with pytest.raises((drafts.Conflict, drafts.StoreError)):
        SupabaseStore(db, 10).save(uuid4().hex, 1, "{}")


def test_timeout():
    db = Mock()
    db.rpc.return_value.execute.side_effect = TimeoutError
    with pytest.raises(drafts.StoreError):
        SupabaseStore(db, 10).delete(uuid4().hex, 1)


def test_summary_and_retention():
    data = {"fields":{"calc_un":3, "cidade_input_fiel":"Vila Teste", "uf_input_fiel":"ZZ"},
            "summary":[0,0,0,0,0,2.2], "pdf":{"destinations":[{"name":"Ana Exemplo"}]}}
    label = drafts.describe(data)
    assert "A. E." in label and "Ana" not in label and "Vila Teste/ZZ" in label
    assert "3 peças" in label and "2.20 kg" in label and "Cotação" in label
    assert drafts.review_due(time.time()-7*86400)
    assert not drafts.review_due(time.time()-6*86400)


def test_carrier_deadline(monkeypatch):
    assert drafts.ttl_seconds(["Teste"]) == 1800
    monkeypatch.setenv("UNICAM_CARRIER_MINUTES", '{"Jadlog":10,"Teste":45}')
    assert drafts.ttl_seconds(["🚛 JADLOG (simulação)", "Teste"]) == 600
    assert drafts.ttl_seconds(["Teste"]) == 1800


@pytest.mark.parametrize("action", ["finish_", "share_"])
def test_click_expired(lab, action, monkeypatch):
    a = open_app()
    calcular(a, 2)
    key = lab.list()[0][0]
    monkeypatch.setenv("UNICAM_QUOTE_MINUTES", "0")
    a.button(key=action+key).click().run()
    assert not a.exception and any("revalidar" in w.value for w in a.warning)
    assert lab.list() and not a.success


def test_confirmed_archive(lab):
    a = open_app()
    calcular(a, 2)
    key = lab.list()[0][0]
    a.button(key="share_"+key).click().run()
    assert any("simulado" in i.value for i in a.success)
    a.button(key="finish_"+key).click().run()
    assert not a.exception and not lab.list()
    with lab.connect() as db:
        assert db.execute("select count(*) from test_history").fetchone()[0] == 1
    assert any("arquivado" in i.value for i in a.success)


def test_failure_not_success(lab, monkeypatch):
    a = open_app()
    calcular(a, 2)
    monkeypatch.setattr(drafts.LocalStore, "save", Mock(side_effect=drafts.StoreError))
    a.text_area[0].set_value("Mudança sem confirmação").run()
    assert any("Falha" in i.value for i in a.error)
    assert not any("salvo automaticamente" in i.value for i in a.caption)
    assert not any(i.key and i.key.startswith("finish_") for i in a.button)


def test_supabase_interface_simulada(lab, monkeypatch):
    import database
    monkeypatch.delenv("UNICAM_DRAFT_DIR")
    monkeypatch.setenv("UNICAM_ENV", "homologacao")
    db = Mock()
    rows = []
    query = db.table.return_value.select.return_value.is_.return_value
    query.order.return_value.execute.side_effect = lambda: Mock(data=rows)
    query.eq.return_value.execute.side_effect = lambda: Mock(data=rows)

    def rpc(name, args):
        assert name == "write_quote_draft"
        assert args["action_name"] == "save"
        row = dict(id=args["draft_id"], revision=args["expected_revision"]+1,
                   updated_at="2026-12-13T14:00:00Z", payload=args["body"])
        rows[:] = [row]
        return Mock(execute=lambda: Mock(data=row))

    db.rpc.side_effect = rpc
    monkeypatch.setattr(database, "client", lambda: db)
    a = open_app()
    calcular(a, 2)
    assert len(rows) == 1 and not a.exception
    b = open_app()
    b.button(key="draft_continue").click().run()
    assert b.number_input(key="calc_un").value == 2 and not b.exception
    assert not lab.list()


def test_rpc_confirmada_sem_resposta(lab, monkeypatch):
    import database
    monkeypatch.delenv("UNICAM_DRAFT_DIR")
    monkeypatch.setenv("UNICAM_ENV", "homologacao")
    db = Mock()
    monkeypatch.setattr(database, "client", lambda: db)
    rows = []
    query = db.table.return_value.select.return_value.is_.return_value
    query.order.return_value.execute.side_effect = lambda: Mock(data=rows)
    query.eq.return_value.execute.side_effect = lambda: Mock(data=rows)

    def lost_ack(name, args):
        assert name == "write_quote_draft" and args["expected_revision"] == 0
        rows.append(dict(id=args["draft_id"], revision=1, payload=args["body"],
                         updated_at="2026-12-14T14:00:00Z"))
        raise TimeoutError

    db.rpc.side_effect = lost_ack
    app = open_app()
    app.number_input(key="calc_un").set_value(8).run()
    assert app.error and not app.exception
    app.run()
    assert not app.exception and not app.error
    assert any("Sincronizado" in c.value for c in app.caption)
    db.rpc.assert_called_once()
    assert not lab.list()
