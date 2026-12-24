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
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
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


async def _load_owner_service(netuid: int, network: str) -> Any:
    """The subnet owner's published service, read from the chain by the SDK."""
    import bittensor as bt

    async with bt.Client(network) as client:
        return await bt.services.load(client, netuid)


async def chain_receiver(
    netuid: int,
    method: str,
    url: str,
    network: str = "finney",
    *,
    load: Callable[[int, str], Awaitable[Any]] | None = None,
) -> str:
    """The hotkey to sign ``method url`` for: the subnet owner's, as the chain
    publishes it, and only if that endpoint is one of the owner's published
    operations.

    A services document fetched by URL can name any hotkey, and a signature
    made out to the wrong receiver could be replayed to that hotkey's real
    service. The chain ties a published service's hotkey to its document, so
    the receiver is taken from there. Raises ``ValueError`` when the endpoint
    is not published by the owner; SDK errors propagate.
    """
    from ..registry import find_operation, operations_of

    service = await (load or _load_owner_service)(netuid, network)
    published = SimpleNamespace(hotkey=service.hotkey, url=service.url, service=service, owner=True)
    ops, _ = operations_of([published], netuid)
    op = find_operation(method, url, ops)
    if op is None:
        raise ValueError(f"{method} {url} is not an operation of SN{netuid}'s published service")
    if op.auth not in ("hotkey", "optional"):
        raise ValueError(f"SN{netuid} publishes {method} {url} as {op.auth}, not signed")
    hotkey = service.hotkey
    if not isinstance(hotkey, str) or not hotkey:
        raise ValueError(f"SN{netuid}'s published service has no hotkey")
    return hotkey
