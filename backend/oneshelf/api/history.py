"""E93-E95 reading history and stats (P5-4). Empty router registered by P5-0 (docs/plan/phase-5.md 4.5); the owning package adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["history"])
