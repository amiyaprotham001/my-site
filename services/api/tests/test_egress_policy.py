import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

proxy_path = Path(__file__).parents[3] / "infrastructure" / "egress-proxy" / "proxy.py"
spec = importlib.util.spec_from_file_location("omh_egress_proxy", proxy_path)
assert spec and spec.loader
proxy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proxy)


@pytest.mark.asyncio
async def test_egress_gateway_rejects_loopback_and_private_dns_results():
    with pytest.raises(ValueError, match="destination_rejected"):
        await proxy.resolve_public("localhost")


@pytest.mark.asyncio
@pytest.mark.parametrize("address", ["10.0.0.1", "169.254.169.254", "127.0.0.1", "::1", "fc00::1"])
async def test_egress_gateway_rejects_nonpublic_dns_answers(monkeypatch, address):
    async def resolve(*_args, **_kwargs):
        return [(None, None, None, None, (address, 443))]

    monkeypatch.setattr(
        proxy,
        "asyncio",
        SimpleNamespace(get_running_loop=lambda: SimpleNamespace(getaddrinfo=resolve)),
    )
    with pytest.raises(ValueError, match="destination_rejected"):
        await proxy.resolve_public("media.example.test")
