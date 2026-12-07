"""Planificateur minimal : tâches périodiques dans une seule boucle."""

from __future__ import annotations

import logging
import signal
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class Task:
    name: str
    interval: float
    func: Callable[[], None]
    next_run: float = field(default=0.0, init=False)


class Scheduler:
    def __init__(self) -> None:
        self._tasks: list[Task] = []
        self._stop = threading.Event()

    def register(self, name: str, interval: float, func: Callable[[], None]) -> None:
        if interval <= 0:
            raise ValueError("l'intervalle doit être strictement positif")
        self._tasks.append(Task(name, interval, func))

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def stop(self) -> None:
        self._stop.set()

    def _run_task(self, task: Task) -> None:
        try:
            task.func()
        except Exception:
            log.exception("tâche %s en échec", task.name)

    def _run_due(self, now: float) -> None:
        for task in self._tasks:
            if self._stop.is_set():
                return
            if task.next_run <= now:
                self._run_task(task)
                task.next_run = time.monotonic() + task.interval

    def run(self) -> None:
        """Boucle jusqu'à `stop()`. Les tâches sont toutes dues au premier tour."""
        while not self._stop.is_set():
            self._run_due(time.monotonic())
            if not self._tasks:
                self._stop.wait(1.0)
                continue
            delay = min(t.next_run for t in self._tasks) - time.monotonic()
            self._stop.wait(max(delay, 0.0))
        log.info("planificateur arrêté")


def install_signal_handlers(scheduler: Scheduler) -> None:
    """Arrêt propre sur SIGTERM et SIGINT."""

    def handler(signum: int, _frame: object) -> None:
        log.info("signal %s reçu, arrêt", signal.Signals(signum).name)
        scheduler.stop()

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)
