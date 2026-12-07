import os
import signal
from collections.abc import Iterator
from pathlib import Path

import pytest

from kalivigie_worker import __main__ as cli
from kalivigie_worker.config import Config


@pytest.fixture
def restore_signals() -> Iterator[None]:
    old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    yield
    for sig, handler in old.items():
        signal.signal(sig, handler)


@pytest.mark.usefixtures("restore_signals")
def test_arret_pendant_migration(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un SIGTERM reçu pendant la migration la laisse finir, puis run sort sans boucler."""
    finished: list[bool] = []

    def fake_migrate(_config: Config) -> int:
        os.kill(os.getpid(), signal.SIGTERM)
        finished.append(True)
        return 0

    monkeypatch.setattr(cli, "cmd_migrate", fake_migrate)
    assert cli.cmd_run(Config(database_url="x", migrations_dir=Path("."))) == 0
    assert finished == [True]
