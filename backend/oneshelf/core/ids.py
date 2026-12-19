from __future__ import annotations

import uuid


def new_id() -> str:
    """Opaque UUIDv4 text id (ARCHITECTURE 5.2)."""
    return str(uuid.uuid4())
