"""Usa o pacote português da máquina de testes quando disponível."""
import os
from pathlib import Path


def configure_ocr():
    directory = Path("/workspace/unicam-ocr")
    if (directory / "por.traineddata").is_file():
        os.environ.setdefault("TESSDATA_PREFIX", str(directory))
