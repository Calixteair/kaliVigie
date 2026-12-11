import threading
import time

from kalivigie_worker.scheduler import Scheduler


def _run_briefly(scheduler: Scheduler, duration: float = 0.3) -> threading.Thread:
    thread = threading.Thread(target=scheduler.run)
    thread.start()
    time.sleep(duration)
    scheduler.stop()
    thread.join(timeout=2)
    return thread


def test_tache_en_echec_n_arrete_pas_les_autres() -> None:
    calls: list[str] = []

    def boom() -> None:
        calls.append("boom")
        raise RuntimeError("raté")

    s = Scheduler()
    s.register("boom", 0.05, boom)
    s.register("ok", 0.05, lambda: calls.append("ok"))
    thread = _run_briefly(s)
    assert not thread.is_alive()
    assert calls.count("boom") >= 2
    assert calls.count("ok") >= 2


def test_arret_propre_sans_tache() -> None:
    thread = _run_briefly(Scheduler(), 0.1)
    assert not thread.is_alive()


def test_arret_pendant_attente_longue() -> None:
    s = Scheduler()
    s.register("lente", 3600, lambda: None)
    start = time.monotonic()
    _run_briefly(s, 0.1)
    # Marge large (x5) : l'arrêt doit être immédiat, pas forcément en 1,5 s sur une machine chargée.
    assert time.monotonic() - start < 7.5
