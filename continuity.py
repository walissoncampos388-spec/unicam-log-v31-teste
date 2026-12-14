"""Fila volátil de homologação. Somente snapshots JSON já filtrados pelo Draft."""
from threading import RLock, Timer
from time import monotonic
from uuid import uuid4

TTL = 15 * 60
MAX_BYTES = 1_000_000
_lock = RLock()
_entries = {}


def _purge():
    with _lock:
        now = monotonic()
        for key, (deadline, _) in list(_entries.items()):
            if deadline <= now:
                del _entries[key]
        if _entries:
            _schedule()


def _schedule():
    timer = Timer(60, _purge)
    timer.daemon = True
    timer.start()


def keep(scope, previous, snapshot):
    """Troca atômica. Um retorno atrasado nunca apaga uma edição mais nova."""
    if not scope or len(snapshot.encode()) > MAX_BYTES:
        return None
    with _lock:
        existing = _entries.get((scope, previous))
        if existing and existing[0] > monotonic() and existing[1] == snapshot:
            return previous  # Reconexões automáticas não renovam a validade.
        if not existing and (len(_entries) >= 128 or sum(s == scope for s, _ in _entries) >= 10):
            return None
        if not _entries:
            _schedule()
        _entries.pop((scope, previous), None)
        token = uuid4().hex
        _entries[scope, token] = monotonic() + TTL, snapshot
        return token


def available(scope):
    with _lock:
        now = monotonic()
        return [key for (owner, key), (deadline, _) in _entries.items()
                if owner == scope and deadline > now]


def read(scope, key):
    with _lock:
        deadline, snapshot = _entries.get((scope, key), (0, None))
        return snapshot if deadline > monotonic() else None


def forget(scope, key):
    with _lock:
        _entries.pop((scope, key), None)
