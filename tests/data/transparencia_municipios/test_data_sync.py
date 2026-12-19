"""Sincronia dos CSVs duplicados entre o fallback Python e o motor Go.

municipios.csv, estados.csv e megasoft_municipios.csv existem em duas
cópias: src/mcp_brasil/data/transparencia_municipios/data/ (fallback
Python, distribuída no pacote PyPI) e pkg/transparencia/data/ (embed do
motor Go). Cada lado precisa da sua cópia, mas elas devem ser idênticas —
este teste falha se divergirem. Num layout de pacote instalado (sem o
repositório Go ao lado), o teste é pulado.
"""

from pathlib import Path

import pytest

from mcp_brasil.data.transparencia_municipios import constants

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GO_DATA_DIR = _REPO_ROOT / "pkg" / "transparencia" / "data"

_SYNCED_CSVS = ["municipios.csv", "estados.csv", "megasoft_municipios.csv"]


@pytest.mark.parametrize("filename", _SYNCED_CSVS)
def test_csv_python_e_go_sincronizados(filename: str) -> None:
    go_copy = _GO_DATA_DIR / filename
    if not go_copy.is_file():
        pytest.skip(f"cópia Go ausente ({go_copy}); layout de pacote instalado")

    python_copy = constants.DATA_DIR / filename
    assert python_copy.is_file(), f"cópia Python ausente: {python_copy}"
    assert python_copy.read_bytes() == go_copy.read_bytes(), (
        f"{filename} divergiu entre {python_copy} e {go_copy}; "
        "atualize as duas cópias (fallback Python e embed Go) juntas."
    )
