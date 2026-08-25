from urllib.parse import urlparse


def normalize_base_url(url: str) -> str:
    candidate = (url or "").strip().rstrip("/")
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(
            "HFC_BASE_URL must be an absolute http(s) URL, for example "
            "http://127.0.0.1:8876 or https://api-host.tailnet.ts.net"
        )
    return candidate


def api_url(base_url: str, *parts: str) -> str:
    path = "/".join(part.strip("/") for part in parts if part is not None)
    return f"{normalize_base_url(base_url)}/{path}"


def public_serve_url(dns_name: str, https_port: int) -> str:
    host = (dns_name or "").rstrip(".")
    if not host:
        return ""
    if https_port == 443:
        return f"https://{host}"
    return f"https://{host}:{https_port}"
