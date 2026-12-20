"""E89-E92 bookmarks and highlights (P5-3). Empty router registered by P5-0 (docs/plan/phase-5.md 4.5); the owning package adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["annotations"])
