"""Isolamento antes da coleta dos testes. Requer Linux e libseccomp."""
import ctypes as c
import errno
import os
from pathlib import Path
import tempfile

import pytest


def bloquear_rede():
    lib = c.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = c.c_void_p
    ctx = c.c_void_p(lib.seccomp_init(0x7fff0000))  # SCMP_ACT_ALLOW
    if not ctx:
        raise RuntimeError("Sem contexto seccomp")
    try:
        for nome in (b"connect", b"sendto", b"sendmsg", b"sendmmsg", b"io_uring_setup"):
            numero = lib.seccomp_syscall_resolve_name(nome)
            if numero < 0 or lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, numero, 0):
                raise RuntimeError("Não foi possível bloquear a rede")
        if lib.seccomp_attr_set(ctx, 4, 1):  # SCMP_FLTATR_CTL_TSYNC
            raise RuntimeError("Sem sincronização de threads")
        if lib.seccomp_load(ctx):
            raise RuntimeError("Filtro de rede indisponível")
    finally:
        lib.seccomp_release(ctx)


bloquear_rede()
if Path(".streamlit/secrets.toml").exists():
    pytest.exit("Use um checkout sem segredos locais", returncode=2)
_home = tempfile.TemporaryDirectory()
for chave in list(os.environ):
    if chave not in {"PATH", "LANG", "TESSDATA_PREFIX", "PYTEST_DISABLE_PLUGIN_AUTOLOAD"}:
        del os.environ[chave]
os.environ.update(HOME=_home.name, STREAMLIT_BROWSER_GATHER_USAGE_STATS="false")

from ocr_config import configure_ocr

configure_ocr()
