import ast
import io
from pathlib import Path
import socket
import pytest
from pypdf import PdfReader
from streamlit.testing.v1 import AppTest
from pedidos import import_samples, labels, split_rows


def new():
    a = AppTest.from_file("../app.py", default_timeout=10).run()
    assert not a.exception
    return a


def start():
    a = new()
    a.button(key="start").click().run()
    assert not a.exception
    return a


def test_isolation():
    a = start()
    assert len(a.session_state["saved"]) == 1
    assert not new().session_state["saved"]
    assert not a.get("file_uploader") and not a.text_input


def test_import():
    a = new()
    a.multiselect[0].set_value(["D01","D02","D03"]).run()
    a.button(key="start").click().run()
    assert not a.exception
    assert a.session_state["active"]["qty"] == [8, 12, 30]
    assert len(import_samples(["D01", "D01"])) == 1


def test_label():
    parts = split_rows({"Calças": 35}, 2)
    pages = PdfReader(io.BytesIO(labels(3, "Modelo", parts))).pages
    assert len(pages) == 2 and all("SEM VALOR POSTAL" in p.extract_text() for p in pages)


def test_change():
    a = start()
    a.button(key="calculate").click().run()
    assert a.code
    a.number_input[0].set_value(3).run()
    assert a.warning and not a.code


def test_expired():
    a = start()
    a.button(key="calculate").click().run()
    d = a.session_state["active"]
    d["offer"] = (d["offer"][0], 0, 10)
    a.run()
    assert a.warning and not a.code


def test_offline():
    a = start()
    a.toggle[0].set_value(True).run()
    a.number_input[0].set_value(5).run()
    assert a.button(key="start").disabled and a.button(key="resume1").disabled
    assert a.session_state["saved"][1]["qty"] == [8]
    a.toggle[0].set_value(False).run()
    assert a.session_state["saved"][1]["qty"] == [5]


def test_recovery():
    a = start()
    a.button(key="advance").click().run()
    a.button(key="calculate").click().run()
    a.button(key="start").click().run()
    assert len(a.session_state["saved"]) == 2 and not a.code
    a.button(key="resume1").click().run()
    assert a.code and a.session_state["active"]["step"] == 1
    a.checkbox(key="check1").check().run()
    a.button(key="delete1").click().run()
    assert list(a.session_state["saved"]) == [2] and not a.exception


def test_no_connectors():
    for file in Path(".").glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    name = node.module if isinstance(node, ast.ImportFrom) else alias.name
                    assert name.split(".")[0] in {
                        "streamlit","copy","datetime","zoneinfo","time","pathlib","base64",
                        "pedidos","re","io","unicodedata","decimal","reportlab","pypdf"}
    with socket.socket() as sock, pytest.raises(PermissionError):
        sock.connect(("127.0.0.1", 1))


def test_limit():
    a = start()
    for _ in range(9):
        a.button(key="start").click().run()
    assert a.button(key="start").disabled
    assert len(a.session_state["saved"]) == 10
    assert not a.exception


def test_config():
    import tomllib
    config = tomllib.loads(Path(".streamlit/config.toml").read_text())
    assert config["server"] == dict(enableCORS=True, enableXsrfProtection=True,
                                    enableStaticServing=False)
    assert not config["browser"]["gatherUsageStats"]
    assert config["client"]["showErrorDetails"] == "none"
    assert not Path(".streamlit/secrets.toml").exists()
