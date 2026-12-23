from fastapi.testclient import TestClient
from starlette.types import ASGIApp


def local_client(app: ASGIApp, *, raise_server_exceptions: bool = True) -> TestClient:
    return TestClient(
        app,
        base_url='http://127.0.0.1',
        client=('127.0.0.1', 50000),
        raise_server_exceptions=raise_server_exceptions,
    )
