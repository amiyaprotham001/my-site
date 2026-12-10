import asyncio
import ipaddress
import logging
import os
import socket

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("egress-proxy")
ALLOWED_HOSTS = frozenset(
    host.strip().lower().rstrip(".")
    for host in os.environ.get("DIRECT_MEDIA_HOSTS", "").split(",")
    if host.strip()
)
CONNECTIONS = asyncio.Semaphore(48)
MAX_HEADER_BYTES = 16_384


async def resolve_public(hostname: str) -> list[str]:
    try:
        records = await asyncio.get_running_loop().getaddrinfo(
            hostname, 443, type=socket.SOCK_STREAM
        )
    except socket.gaierror as exc:
        raise ValueError("destination_unavailable") from exc
    addresses = sorted({record[4][0] for record in records})
    if not addresses:
        raise ValueError("destination_unavailable")
    for address in addresses:
        parsed = ipaddress.ip_address(address)
        if (
            not parsed.is_global
            or parsed.is_private
            or parsed.is_loopback
            or parsed.is_link_local
            or parsed.is_reserved
            or parsed.is_multicast
        ):
            raise ValueError("destination_rejected")
    return addresses


async def relay(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while chunk := await reader.read(64 * 1024):
            writer.write(chunk)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        return


async def handle(client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter) -> None:
    upstream_writer = None
    async with CONNECTIONS:
        try:
            header = await asyncio.wait_for(client_reader.readuntil(b"\r\n\r\n"), timeout=5)
            if len(header) > MAX_HEADER_BYTES:
                raise ValueError("request_too_large")
            request_line = header.split(b"\r\n", 1)[0].decode("ascii")
            method, authority, protocol = request_line.split(" ", 2)
            if method != "CONNECT" or protocol not in {"HTTP/1.0", "HTTP/1.1"}:
                raise ValueError("connect_only")
            host, separator, port_text = authority.rpartition(":")
            host = host.lower().rstrip(".")
            if not separator or port_text != "443" or host not in ALLOWED_HOSTS:
                raise ValueError("destination_rejected")
            if not host or any(char in host for char in "/@[]"):
                raise ValueError("destination_rejected")

            try:
                host = host.encode("idna").decode("ascii")
            except UnicodeError as exc:
                raise ValueError("destination_rejected") from exc
            addresses = await resolve_public(host)
            last_error = None
            for address in addresses:
                try:
                    upstream_reader, upstream_writer = await asyncio.wait_for(
                        asyncio.open_connection(address, 443), timeout=10
                    )
                    break
                except OSError as exc:
                    last_error = exc
            else:
                raise ValueError("destination_unavailable") from last_error

            client_writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await client_writer.drain()
            client_to_upstream = asyncio.create_task(relay(client_reader, upstream_writer))
            upstream_to_client = asyncio.create_task(relay(upstream_reader, client_writer))
            done, pending = await asyncio.wait(
                {client_to_upstream, upstream_to_client},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*done, *pending, return_exceptions=True)
        except (ValueError, UnicodeError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError) as exc:
            logger.info("Rejected outbound tunnel: %s", str(exc) or "invalid_request")
            try:
                client_writer.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                await client_writer.drain()
            except ConnectionError:
                pass
        except (ConnectionError, OSError) as exc:
            logger.info("Outbound tunnel failed: %s", type(exc).__name__)
            try:
                client_writer.write(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                await client_writer.drain()
            except ConnectionError:
                pass
        finally:
            if upstream_writer is not None:
                upstream_writer.close()
                await upstream_writer.wait_closed()
            client_writer.close()
            await client_writer.wait_closed()


async def main() -> None:
    server = await asyncio.start_server(handle, "0.0.0.0", 3128, limit=MAX_HEADER_BYTES)
    logger.info("Allowlist egress gateway ready for %d configured host(s)", len(ALLOWED_HOSTS))
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
