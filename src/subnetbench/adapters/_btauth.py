"""btauth/1 request signing with a local bittensor hotkey.

Gamma-paid subnet services authenticate each request with a signature from
the hotkey that spent gamma at the service (see
https://bittensor.com/docs/guides/signed-requests). The hotkey file is read
locally by the bittensor SDK; only the signature headers are sent.

This path is implemented against the SDK's documented ``http_auth.sign`` API
but was not exercised against a live paid service while building this repo
(that requires gamma, which costs TAO).
"""

from __future__ import annotations

import os
from typing import Any

WALLET_NAME_ENV = "SUBNETBENCH_WALLET_NAME"
WALLET_HOTKEY_ENV = "SUBNETBENCH_WALLET_HOTKEY"
WALLET_PATH_ENV = "SUBNETBENCH_WALLET_PATH"


def wallet_configured() -> bool:
    return bool(os.environ.get(WALLET_NAME_ENV))


def load_wallet() -> Any:
    """The configured ``bittensor.Wallet`` (keys are loaded lazily by the SDK)."""
    import bittensor as bt

    kwargs: dict[str, str] = {"name": os.environ[WALLET_NAME_ENV]}
    if os.environ.get(WALLET_HOTKEY_ENV):
        kwargs["hotkey"] = os.environ[WALLET_HOTKEY_ENV]
    if os.environ.get(WALLET_PATH_ENV):
        kwargs["path"] = os.environ[WALLET_PATH_ENV]
    return bt.Wallet(**kwargs)


def sign_headers(
    wallet: Any, *, method: str, path: str, body: bytes, receiver: str
) -> dict[str, str]:
    """btauth/1 headers for one request. ``path`` includes any query string."""
    import bittensor as bt

    headers = bt.http_auth.sign(wallet, method=method, path=path, body=body, receiver_ss58=receiver)
    return {str(k): str(v) for k, v in headers.items()}


def check_wallet(wallet: Any, receiver: str) -> None:
    """Fail early (in prepare) if the hotkey cannot be loaded or cannot sign."""
    sign_headers(wallet, method="POST", path="/", body=b"", receiver=receiver)


def publisher_hotkey(services_document: Any) -> str:
    """First publisher hotkey of a services document (the btauth receiver)."""
    publishers = (
        services_document.get("publishers") if isinstance(services_document, dict) else None
    )
    if not isinstance(publishers, list) or not publishers:
        raise ValueError("services document lists no publishers")
    hotkey = publishers[0].get("hotkey") if isinstance(publishers[0], dict) else None
    if not isinstance(hotkey, str) or not hotkey:
        raise ValueError("services document publisher has no hotkey")
    return hotkey
