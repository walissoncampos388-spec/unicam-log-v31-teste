"""Pré-voo offline. Não autentica, não vincula e não executa migrações."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tomllib

from lab_config import APPROVED_REFS

ROOT = Path(__file__).resolve().parent
BASE = "e71c8ef961a0b9ebeffbf845f80fbba73ff7e857"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def validate_target(ref, linked, approved):
    require(re.fullmatch("[a-z0-9]{20}", ref) and approved == {ref},
            "Referência única de homologação ainda não autorizada.")
    require(linked == ref, "Vínculo ausente ou divergente.")


def migrations(folder):
    config = tomllib.loads((folder / "config.toml").read_text())
    require(config["project_id"] == "unicam-log-homologacao" and
            config["db"]["migrations"]["enabled"] and not config["db"]["seed"]["enabled"]
            and not config.get("remotes"), "Configuração divergente.")
    files = sorted((folder / "migrations").glob("*.sql"))
    require(files and all(re.fullmatch(r"[0-9]{14}_[a-z0-9_]+\.sql", f.name) for f in files)
            and len({f.name[:14] for f in files}) == len(files), "Migrações inválidas.")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--linked-ref")
    opts = parser.parse_args()
    require(git("branch", "--show-current") == "v4.0-dev", "Branch incorreta.")
    git("merge-base", "--is-ancestor", BASE, "HEAD")
    folder = ROOT / "supabase"
    for f in migrations(folder):
        print(hashlib.sha256(f.read_bytes()).hexdigest(), f.name)
    print("Commit local", git("rev-parse", "HEAD"))
    if opts.linked_ref is not None:
        require(not git("status", "--porcelain"), "Diretório de trabalho com alterações.")
        link = folder / ".temp/project-ref"
        validate_target(opts.linked_ref, link.read_text().strip() if link.exists() else "", APPROVED_REFS)
        print("Vínculo local confere. Validar o destino no painel antes de qualquer operação.")
    else:
        print("Estrutura verificada offline. Destino remoto não validado.")


if __name__ == "__main__":
    main()
