from pathlib import Path
from tempfile import TemporaryDirectory

import pytest


def pytest_addoption(parser):
    parser.addoption('--live-ollama', action='store_true', help='Run the local Ollama conversation test')
    parser.addoption('--postgres', action='store_true', help='Run tests against local PostgreSQL')


def pytest_configure(config):
    # app.main constructs its default SQLite store at import time.
    database = TemporaryDirectory(prefix='barber-tests-')
    config.add_cleanup(database.cleanup)
    env = pytest.MonkeyPatch()
    env.setenv('DB_PATH', str(Path(database.name) / 'bootstrap.db'))
    env.setenv('BUSINESS_SCHEDULE_PATH', '')
    env.setenv('BUSINESS_CATALOG_PATH', '')
    env.setenv('CONVERSATION_HISTORY_ENABLED', '0')
    config.add_cleanup(env.undo)
