"""Entrada exclusiva de homologação. A lista vazia impede conexões por padrão."""
import os
import re

APPROVED_REFS = frozenset()


def lab():
    return os.getenv("UNICAM_ENV") == "homologacao"


def endpoint(config):
    ref = config["project_ref"]
    key = config["publishable_key"]
    if (not lab() or os.getenv("UNICAM_DRAFT_DIR") or ref not in APPROVED_REFS
            or not re.fullmatch("[a-z0-9]{20}", ref) or not key.startswith("sb_publishable_")):
        raise ValueError("Configuração de homologação recusada")
    return f"https://{ref}.supabase.co", key
