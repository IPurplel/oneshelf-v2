"""E60-E64 and E69: follows of the calling profile (P4-2; docs/plan/phase-4.md §4.3).

Registered by app.py from P4-0 on; the owning package adds the routes. Handlers stay thin (CLAUDE.md)."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
