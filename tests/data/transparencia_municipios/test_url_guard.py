"""Tests for url_guard.py (defesa anti-SSRF na borda Python).

O DNS é sempre mockado: nenhum teste depende de rede nem de resolução real.
"""

from __future__ import annotations

import socket
from collections.abc import Callable
from typing import Any

import pytest

from mcp_brasil.data.transparencia_municipios import client, url_guard
from mcp_brasil.data.transparencia_municipios.url_guard import validate_public_https_url

AddrInfo = tuple[Any, ...]


def _fake_getaddrinfo(mapping: dict[str, list[str]]) -> Callable[..., list[AddrInfo]]:
    """getaddrinfo falso: host -> lista de IPs (v4/v6) do mapping."""

    def fake(host: str, port: int, proto: int = 0) -> list[AddrInfo]:
        if host not in mapping:
            raise socket.gaierror(f"host desconhecido no mock: {host}")
        infos: list[AddrInfo] = []
        for ip in mapping[host]:
            if ":" in ip:
                infos.append((socket.AF_INET6, socket.SOCK_STREAM, proto, "", (ip, port, 0, 0)))
            else:
                infos.append((socket.AF_INET, socket.SOCK_STREAM, proto, "", (ip, port)))
        return infos

    return fake


@pytest.fixture
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """DNS mockado em que o portal de exemplo resolve para IPs públicos."""
    monkeypatch.setattr(
        url_guard,
        "getaddrinfo",
        _fake_getaddrinfo({"transparencia.exemplo.gov.br": ["8.8.8.8", "2606:4700:4700::1111"]}),
    )


def test_https_publico_ok(public_dns: None) -> None:
    url = "https://transparencia.exemplo.gov.br/portal?ano=2026"
    assert validate_public_https_url(f"  {url}  ") == url


def test_ip_publico_literal_ok() -> None:
    assert validate_public_https_url("https://8.8.8.8/portal") == "https://8.8.8.8/portal"


@pytest.mark.parametrize(
    "url",
    [
        "http://transparencia.exemplo.gov.br/",
        "file:///etc/passwd",
        "ftp://transparencia.exemplo.gov.br/",
        "gopher://transparencia.exemplo.gov.br/",
        "transparencia.exemplo.gov.br/sem-esquema",
        "",
        "   ",
    ],
)
def test_esquema_nao_https_recusado(url: str, public_dns: None) -> None:
    with pytest.raises(ValueError, match="URL recusada"):
        validate_public_https_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/admin",
        "https://127.0.0.1:2379/version",
        "https://[::1]/admin",
        "https://169.254.169.254/latest/meta-data/",
        "https://192.168.1.10/",
        "https://10.0.0.5/",
        "https://172.16.0.1/",
        "https://100.64.1.1/",  # CGNAT
        "https://0.0.0.0/",
        "https://[fe80::1]/",
        "https://[fd00::1]/",
        "https://[::ffff:127.0.0.1]/",
        "https://224.0.0.1/",  # multicast
    ],
)
def test_ip_nao_publico_literal_recusado(url: str) -> None:
    with pytest.raises(ValueError, match="não público"):
        validate_public_https_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://localhost/admin",
        "https://localhost:8080/admin",
        "https://portal.localhost/",
        "https://servidor.local/",
        "https://metadata.google.internal/",
    ],
)
def test_host_local_ou_interno_recusado(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(host: str, port: int, proto: int = 0) -> list[AddrInfo]:
        raise AssertionError("DNS não deveria ser consultado para host local/interno")

    monkeypatch.setattr(url_guard, "getaddrinfo", explode)
    with pytest.raises(ValueError, match="local/interno"):
        validate_public_https_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://usuario:senha@transparencia.exemplo.gov.br/",
        "https://usuario@transparencia.exemplo.gov.br/",
    ],
)
def test_credencial_embutida_recusada(url: str, public_dns: None) -> None:
    with pytest.raises(ValueError, match="credenciais"):
        validate_public_https_url(url)


def test_host_resolvendo_para_ip_privado_recusado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        url_guard,
        "getaddrinfo",
        _fake_getaddrinfo({"portal.exemplo.gov.br": ["192.168.0.20"]}),
    )
    with pytest.raises(ValueError, match="não público"):
        validate_public_https_url("https://portal.exemplo.gov.br/")


def test_host_resolvendo_misto_publico_e_privado_recusado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Um único IP não-público entre os resolvidos já recusa a URL.
    monkeypatch.setattr(
        url_guard,
        "getaddrinfo",
        _fake_getaddrinfo({"portal.exemplo.gov.br": ["8.8.8.8", "10.1.2.3"]}),
    )
    with pytest.raises(ValueError, match="não público"):
        validate_public_https_url("https://portal.exemplo.gov.br/")


def test_host_que_nao_resolve_recusado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(url_guard, "getaddrinfo", _fake_getaddrinfo({}))
    with pytest.raises(ValueError, match="resolver"):
        validate_public_https_url("https://inexistente.exemplo.gov.br/")


def test_build_hub_args_valida_url() -> None:
    with pytest.raises(ValueError, match="URL recusada"):
        client._build_hub_args("servidores", "Tacuru", uf="MS", url="http://127.0.0.1/")


def test_build_hub_args_aceita_url_publica(public_dns: None) -> None:
    args = client._build_hub_args(
        "servidores",
        "Tacuru",
        uf="MS",
        url="https://transparencia.exemplo.gov.br/",
    )
    assert args[-2:] == ["--url", "https://transparencia.exemplo.gov.br/"]


@pytest.mark.asyncio
async def test_detalhe_servidor_valida_url_antes_do_binario(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def explode(cmd: list[str]) -> dict[str, Any]:
        raise AssertionError("binário Go não deveria ser chamado com URL inválida")

    monkeypatch.setattr(client, "_run_go_binary", explode)
    with pytest.raises(ValueError, match="URL recusada"):
        await client.consultar_detalhe_servidor_municipio(
            "Tacuru", "M100", "MS", url="https://169.254.169.254/latest/meta-data/"
        )
