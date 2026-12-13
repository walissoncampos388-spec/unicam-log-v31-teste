"""Entrypoint futuro do aplicativo privado, sem fallback para produção."""
import streamlit as st
from lab_config import endpoint

try:
    endpoint(st.secrets["homologacao"])
except Exception:
    st.error("Homologação bloqueada. Confira o projeto autorizado.")
    st.stop()

import runpy
runpy.run_path("app.py", run_name="__main__")
