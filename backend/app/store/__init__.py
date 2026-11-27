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
        if not url.startswith(("https://", "http://")):
            raise RuntimeError("SUPABASE_URL must be the project URL (https://<project-ref>.supabase.co), "
                               "not the postgresql:// connection string")
        if key.startswith("sb_publishable_"):
            raise RuntimeError("SUPABASE_KEY is the publishable key, which cannot write. Use the secret key "
                               "(sb_secret_...) from Project Settings -> API Keys")
        return SupabaseStore(url, key)
    return LocalStore(os.environ.get("RUNS_DIR") or BACKEND / "runs")


__all__ = ["ACTIVE", "Store", "StoreError", "LocalStore", "SupabaseStore", "make_store"]
