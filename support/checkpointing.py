import atexit
import threading

from django.conf import settings
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_lock = threading.Lock()
_pool = None
_saver = None


def _conninfo():
    db = settings.DATABASES["default"]
    return make_conninfo(
        host=db["HOST"], port=db["PORT"], dbname=db["NAME"],
        user=db["USER"], password=db["PASSWORD"],
    )


def _close_pool():
    """প্রক্রিয়া বন্ধের আগে pool-এর থ্রেড গুটিয়ে নেওয়া (Python 3.14-এর shutdown-সমস্যা এড়াতে)।"""
    global _pool, _saver
    if _pool is not None:
        try:
            _pool.close()
        except Exception:
            pass
        _pool = None
        _saver = None


atexit.register(_close_pool)


def get_checkpointer():
    if settings.TESTING:
        raise RuntimeError(
            "Tests must patch get_checkpointer() with InMemorySaver: "
            "the real Postgres checkpointer must never run in tests."
        )
    global _saver
    if _saver is None:
        with _lock:
            if _saver is None:
                _pool = ConnectionPool(
                    conninfo=_conninfo(), min_size=1, max_size=5, open=True,
                    kwargs={"autocommit": True, "row_factory": dict_row},
                )
                _saver = PostgresSaver(_pool)
    return _saver