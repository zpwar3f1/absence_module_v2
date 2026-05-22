"""Pluggable connectors: DataStore, Notifier, ChatSurface.

The engine depends only on the Protocols in `base`. Concrete impls
(CSV, Telegram, Gmail, etc.) sit alongside as separate modules.
"""
from .base import ChatSurface, DataStore, Notifier  # noqa: F401
