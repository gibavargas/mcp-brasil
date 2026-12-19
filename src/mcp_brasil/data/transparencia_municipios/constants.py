"""Constantes e URLs da feature Transparência Municípios e Estados."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

# Raiz do repositório em layout de desenvolvimento (src/mcp_brasil/...).
# Numa instalação via PyPI este caminho aponta para dentro do site-packages
# e não contém bin/ — ver resolve_go_binary().
PROJECT_ROOT = Path(__file__).resolve().parents[4]

# Variável de ambiente para apontar explicitamente o motor Go.
GO_BINARY_ENV_VAR = "MCP_BRASIL_GO_BINARY"
GO_BINARY_NAME = "transparencia-go"


def resolve_go_binary() -> Path | None:
    """Localiza o binário nativo ``transparencia-go``, se houver.

    Ordem de resolução:

    1. ``$MCP_BRASIL_GO_BINARY`` (caminho explícito; respeitado mesmo se o
       arquivo não existir, para o erro apontar o caminho configurado);
    2. ``bin/transparencia-go`` na raiz do projeto (layout de
       desenvolvimento, gerado por ``make build-go``);
    3. ``transparencia-go`` no ``PATH`` (``shutil.which``).

    O binário Go **não** é distribuído no pacote PyPI: quem instala via
    ``pip install mcp-brasil`` roda no fallback Python (catálogo local,
    sem descoberta dinâmica nem conectores completos), a menos que compile
    o motor (``make build-go`` num clone) e o exponha via PATH ou pela
    variável de ambiente acima.
    """
    env_value = os.environ.get(GO_BINARY_ENV_VAR, "").strip()
    if env_value:
        return Path(env_value).expanduser()

    dev_binary = PROJECT_ROOT / "bin" / GO_BINARY_NAME
    if dev_binary.is_file() and os.access(dev_binary, os.X_OK):
        return dev_binary

    on_path = shutil.which(GO_BINARY_NAME)
    if on_path:
        return Path(on_path)

    return None


# Caminho do motor Go resolvido na importação (a env var deve estar definida
# antes de o servidor subir). Sem binário, mantém o caminho de
# desenvolvimento como referência para mensagens de erro; client.py trata a
# ausência caindo para o fallback Python. Testes fazem monkeypatch de
# client.GO_BINARY_PATH.
GO_BINARY_PATH = resolve_go_binary() or (PROJECT_ROOT / "bin" / GO_BINARY_NAME)

# Caminho para dados embutidos.
# NOTA: municipios.csv/estados.csv/megasoft_municipios.csv existem em duas
# cópias sincronizadas — aqui (fallback Python) e em pkg/transparencia/data/
# (embed do motor Go). Cada lado precisa da sua; um teste de sincronia
# (tests/data/transparencia_municipios/test_data_sync.py) falha se divergirem.
DATA_DIR = Path(__file__).resolve().parent / "data"
ESTADOS_CSV_PATH = DATA_DIR / "estados.csv"
MUNICIPIOS_CSV_PATH = DATA_DIR / "municipios.csv"
MEGASOFT_CSV_PATH = DATA_DIR / "megasoft_municipios.csv"

# Portais e bases públicas nacionais de transparência
RADAR_ATRICON_BASE = "https://radardatransparencia.atricon.org.br"
SICONFI_BASE = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt"
PNCP_BASE = "https://pncp.gov.br"
TRANSFEREGOV_BASE = "https://transferegov.sistema.gov.br"
TRANSPARENCIA_FEDERAL_BASE = "https://portaldatransparencia.gov.br"

TOTAL_MUNICIPIOS_OFICIAL = 5571
TOTAL_UFS_OFICIAL = 27
