"""Helpers for matching mounted ASGI request paths consistently."""

from __future__ import annotations

from typing import Any


def normalize_root_path(root_path: object) -> str:
    """Normalize ASGI mount paths without turning the root mount into ``/``."""
    value = str(root_path or "")
    stripped = value.strip("/")
    return f"/{stripped}" if stripped else ""


def canonical_request_path(scope: dict[str, Any]) -> str:
    """Return the app-relative path when the app is mounted below ``root_path``."""
    path = str(scope.get("path", ""))
    root_path = normalize_root_path(scope.get("root_path", ""))
    if root_path and (path == root_path or path.startswith(f"{root_path}/")):
        return path[len(root_path):] or "/"
    return path


class NormalizeRootPathMiddleware:
    """Make mounted FastAPI routing and pre-parse guards use the same path."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive, send) -> None:
        normalized_root_path = normalize_root_path(scope.get("root_path", ""))
        if scope.get("root_path", "") != normalized_root_path:
            scope = {**scope, "root_path": normalized_root_path}
        await self.app(scope, receive, send)
