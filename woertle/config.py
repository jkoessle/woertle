import os
import re
from datetime import UTC, datetime
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

from woertle.game import DATA


def address(value):
    """A single canonical address, never a forwarding chain or scoped IPv6 ID."""
    if not isinstance(value, str) or "%" in value:
        return None
    try:
        ip = ip_address(value)
    except ValueError:
        return None
    return str(ip.ipv4_mapped or ip) if ip.version == 6 else str(ip)


def _valid_origin(value):
    if not isinstance(value, str):
        return False
    try:
        url = urlsplit(value)
        host, port = url.hostname, url.port
    except ValueError:
        return False
    if not host or port == 0:
        return False
    if ":" in host:
        if not address(host):
            return False
        host = f"[{host}]"
    elif len(host) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in host.split(".")
    ):
        return False
    suffix = f":{port}" if port else ""
    return value.lower() == f"https://{host}{suffix}"


def configure(config, overrides):
    load_dotenv()
    config.from_mapping(
        DATABASE=os.getenv("DATABASE", "data/words.db"),
        WORD_LIST_PATH=os.getenv("WORD_LIST_PATH"),
        ANSWERS_PATH=DATA / "answers.json",
        SECURE_COOKIE=os.getenv("SECURE_COOKIE", "false"),
        TRUSTED_PROXY=os.getenv("TRUSTED_PROXY"),
        PUBLIC_ORIGIN=os.getenv("PUBLIC_ORIGIN"),
        BOARD_LIMIT=os.getenv("BOARD_LIMIT", "30"),
        GUESS_LIMIT=os.getenv("GUESS_LIMIT", "120"),
        CLOCK=lambda: datetime.now(UTC),
        MAX_CONTENT_LENGTH=2048,
    )
    if overrides:
        config.update(overrides)

    for name in ("BOARD_LIMIT", "GUESS_LIMIT"):
        value = config[name]
        if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
            value = int(value)
        if type(value) is not int or not 0 < value < 2**63:
            raise ValueError(f"{name} must be a positive integer")
        config[name] = value

    secure = config["SECURE_COOKIE"]
    if isinstance(secure, str):
        secure = {"true": True, "false": False}.get(secure.lower())
    if secure is not True and secure is not False:
        raise ValueError("SECURE_COOKIE must be true or false")
    config["SECURE_COOKIE"] = secure

    proxy = config["TRUSTED_PROXY"]
    config["TRUSTED_PROXY"] = address(proxy)
    if proxy not in (None, "") and not config["TRUSTED_PROXY"]:
        raise ValueError("TRUSTED_PROXY must be a single IP address")
    origin = config["PUBLIC_ORIGIN"]
    if origin not in (None, "") and not _valid_origin(origin):
        raise ValueError(
            "PUBLIC_ORIGIN must be an HTTPS origin without a trailing slash"
        )

    if str(config["DATABASE"]) == ":memory:":
        raise ValueError("DATABASE must be a persistent file")
    for name in ("DATABASE", "ANSWERS_PATH", "WORD_LIST_PATH"):
        path = config[name]
        if name == "WORD_LIST_PATH" and path in (None, ""):
            continue
        if not isinstance(path, (str, Path)) or not str(path).strip():
            raise ValueError(f"{name} must be a file path")
        config[name] = Path(path)
