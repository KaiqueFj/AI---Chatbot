from datetime import datetime

import pytest

from .support import open_channel


@pytest.fixture(params=['sqlite', 'postgres'])
def channel(request, tmp_path, monkeypatch):
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    if request.param == 'sqlite':
        config = {'path': tmp_path / 'inbox.db'}
    else:
        _, schema, dsn = request.getfixturevalue('postgres_runtime')
        config = {'postgres_dsn': dsn, 'postgres_schema': schema}

    def start():
        return open_channel(**config)

    return start
