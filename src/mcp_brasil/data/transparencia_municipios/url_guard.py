"""Validação anti-SSRF para URLs informadas pelo usuário (defesa na borda).

As tools de transparência municipal aceitam uma ``url`` explícita do portal,
que é repassada ao motor Go para coleta HTTP. Sem validação, um chamador
poderia apontar essa URL para a rede interna de quem roda o servidor
(``http://127.0.0.1/...``, ``http://169.254.169.254/...`` — metadados de
nuvem —, hosts ``.local``/``.internal`` etc.), caracterizando SSRF.

``validate_public_https_url`` exige, antes de qualquer chamada ao binário:

- esquema ``https`` (nada de ``http``, ``file``, ``gopher``...);
- host presente, sem credenciais embutidas (``user:pass@host``);
- hostname diferente de ``localhost``/``*.localhost``/``*.local``/``*.internal``;
- resolução DNS (``socket.getaddrinfo``) em que **todos** os IPs retornados
  são públicos (``ipaddress``: ``is_global``, fora de faixas privadas,
  loopback, link-local, reservadas, CGNAT e multicast). Se qualquer IP
  resolvido for não-público, a URL é recusada — isso também cobre formas
  alternativas de IP literal (``2130706433``, ``0x7f000001``) que o
  resolvedor normaliza para ``127.0.0.1``.

Limitação conhecida: validar na borda não elimina TOCTOU/DNS rebinding
(o DNS pode responder diferente na hora da conexão). A defesa completa
exige revalidação no momento do dial, no lado que faz a requisição HTTP
(motor Go); esta camada é a primeira barreira e rejeita o abuso óbvio
antes de o processo externo ser acionado.
"""

from __future__ import annotations

import ipaddress
from socket import IPPROTO_TCP, gaierror, getaddrinfo
from urllib.parse import urlsplit

_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal")


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True apenas para IPs globalmente roteáveis na internet pública."""
    if isinstance(ip, ipaddress.IPv6Address):
        # Desembrulha formas que embutem um IPv4 (::ffff:127.0.0.1, 6to4,
        # Teredo) para julgar o endereço efetivamente alcançado.
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is None and ip.teredo is not None:
            embedded = ip.teredo[1]
        if embedded is not None:
            ip = embedded
    # is_global já exclui privado/loopback/link-local/reservado/CGNAT;
    # multicast é a exceção conhecida (224.0.0.0/4 tem is_global=True).
    return ip.is_global and not ip.is_multicast and not ip.is_unspecified


def _resolve_host_ips(hostname: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Resolve o hostname e retorna todos os IPs (v4 e v6), sem duplicatas."""
    try:
        ascii_host = hostname.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        ascii_host = hostname
    try:
        infos = getaddrinfo(ascii_host, 443, proto=IPPROTO_TCP)
    except (gaierror, UnicodeError) as err:
        raise ValueError(
            f"URL recusada: não foi possível resolver o host '{hostname}' ({err})."
        ) from err

    ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for info in infos:
        sockaddr = info[4]
        raw = str(sockaddr[0]).split("%", 1)[0]  # remove zone id IPv6
        try:
            ip = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if ip not in ips:
            ips.append(ip)
    return ips


def validate_public_https_url(url: str) -> str:
    """Valida uma URL informada pelo usuário e a retorna (sem espaços).

    Levanta ``ValueError`` com mensagem em pt-BR se a URL não for um
    endereço HTTPS público seguro para coleta.
    """
    candidate = url.strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        raise ValueError("URL recusada: endereço vazio ou contendo espaços.")

    parts = urlsplit(candidate)
    if parts.scheme.lower() != "https":
        raise ValueError(
            "URL recusada: apenas URLs https:// de portais públicos são aceitas "
            f"(esquema recebido: '{parts.scheme or 'ausente'}')."
        )
    if parts.username or parts.password:
        raise ValueError("URL recusada: credenciais embutidas na URL não são aceitas.")

    hostname = (parts.hostname or "").rstrip(".").lower()
    if not hostname:
        raise ValueError("URL recusada: host ausente.")
    try:
        _ = parts.port  # valida porta fora do intervalo / não numérica
    except ValueError as err:
        raise ValueError(f"URL recusada: porta inválida ({err}).") from err

    if hostname == "localhost" or hostname.endswith(_BLOCKED_HOST_SUFFIXES):
        raise ValueError(f"URL recusada: host local/interno '{hostname}' não é um portal público.")

    try:
        literal_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(
            hostname
        )
    except ValueError:
        literal_ip = None

    ips = [literal_ip] if literal_ip is not None else _resolve_host_ips(hostname)
    if not ips:
        raise ValueError(f"URL recusada: nenhum IP encontrado para o host '{hostname}'.")

    for ip in ips:
        if not _is_public_ip(ip):
            raise ValueError(
                f"URL recusada: o host '{hostname}' resolve para o IP não público "
                f"{ip} (rede privada/local). Apenas portais públicos são aceitos."
            )
    return candidate
