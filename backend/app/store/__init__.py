import os

from ..config import BACKEND
from .base import ACTIVE, Store
from .local import LocalStore
from .supabase import StoreError, SupabaseStore


def make_store() -> Store:
    """Supabase when SUPABASE_URL and SUPABASE_KEY are set, otherwise local files."""
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY")
    if bool(url) != bool(key):
        raise RuntimeError("set both SUPABASE_URL and SUPABASE_KEY, or neither")
    if url:
        return SupabaseStore(url, key)
    return LocalStore(os.environ.get("RUNS_DIR") or BACKEND / "runs")


__all__ = ["ACTIVE", "Store", "StoreError", "LocalStore", "SupabaseStore", "make_store"]
