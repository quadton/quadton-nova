"""HTTP client and worker threads for the desktop app.

The desktop UI speaks to the local NOVA API. It contains no business logic:
everything goes through the same routes the remote dashboard uses.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any

import httpx
from PySide6.QtCore import QThread, Signal


def base_url() -> str:
    return os.environ.get("NOVA_API_URL", "http://127.0.0.1:8765").rstrip("/")


def api_token() -> str | None:
    return os.environ.get("NOVA_API_TOKEN") or None


class NovaClient:
    def __init__(self, base: str | None = None, token: str | None = None, timeout: float = 120.0) -> None:
        self.base = (base or base_url()).rstrip("/")
        self.token = token if token is not None else api_token()
        self.timeout = timeout

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base}{path}"
        with httpx.Client(timeout=self.timeout, headers=self.headers()) as client:
            response = client.request(method, url, **kwargs)
        if response.status_code >= 400:
            detail = response.text
            try:
                payload = response.json()
                error = payload.get("error") or payload.get("detail") or payload
                detail = error.get("message") if isinstance(error, dict) else str(error)
            except ValueError:
                pass
            raise ApiError(detail, response.status_code)
        if not response.content:
            return None
        return response.json()

    def get(self, path: str, **kwargs: Any) -> Any:
        return self._request("GET", path, **kwargs)

    def post(self, path: str, json_body: Any = None, **kwargs: Any) -> Any:
        return self._request("POST", path, json=json_body, **kwargs)

    def put(self, path: str, json_body: Any = None) -> Any:
        return self._request("PUT", path, json=json_body)

    def patch(self, path: str, json_body: Any = None) -> Any:
        return self._request("PATCH", path, json=json_body)

    def delete(self, path: str) -> Any:
        return self._request("DELETE", path)

    def healthy(self) -> bool:
        try:
            self.get("/api/health")
            return True
        except (ApiError, httpx.HTTPError):
            return False

    # ---- convenience views ----------------------------------------------
    def get_agents(self) -> Any:
        return self.get("/api/agents")

    def get_workflows(self) -> Any:
        return self.get("/api/workflows")

    def get_workflow_catalogue(self) -> Any:
        return self.get("/api/workflows/catalogue")

    def home_snapshot(self) -> dict[str, Any]:
        activity = self.get("/api/activity") or {}
        return {
            "system": self.get("/api/system") or {},
            "tasks": self.get("/api/tasks", params={"limit": 10}) or [],
            "tools": self.get("/api/tools") or [],
            "providers": self.get("/api/providers") or {},
            "conversations": self.get("/api/conversations") or [],
            "events": activity.get("events", []) if isinstance(activity, dict) else [],
        }


class ApiError(Exception):
    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class CallThread(QThread):
    """Run one blocking API call off the UI thread."""

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any], parent: Any = None) -> None:
        super().__init__(parent)
        self.fn = fn

    def run(self) -> None:  # pragma: no cover - needs an event loop in Qt
        try:
            self.done.emit(self.fn())
        except ApiError as exc:
            self.failed.emit(exc.message)
        except Exception as exc:  # noqa: BLE001 - surface any failure to the UI
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class StreamThread(QThread):
    """Stream one task from /api/chat/stream and emit parsed SSE events."""

    event = Signal(dict)
    failed = Signal(str)
    finished_stream = Signal()

    def __init__(
        self,
        client: NovaClient,
        payload: dict[str, Any],
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.client = client
        self.payload = payload
        self._stopped = False

    def stop(self) -> None:
        self._stopped = True

    def run(self) -> None:  # pragma: no cover - network loop
        url = f"{self.client.base}/api/chat/stream"
        try:
            with httpx.Client(timeout=None, headers=self.client.headers()) as http:
                with http.stream("POST", url, json=self.payload) as response:
                    if response.status_code >= 400:
                        body = response.read().decode("utf-8", "replace")
                        self.failed.emit(f"HTTP {response.status_code}: {body[:300]}")
                        return
                    event_type = ""
                    for line in response.iter_lines():
                        if self._stopped:
                            return
                        if line.startswith("event:"):
                            event_type = line[6:].strip()
                        elif line.startswith("data:"):
                            raw = line[5:].strip()
                            try:
                                data = json.loads(raw)
                            except json.JSONDecodeError:
                                continue
                            self.event.emit({"type": event_type, "data": data})
                        elif line.strip() == "":
                            event_type = ""
        except httpx.HTTPError as exc:
            self.failed.emit(f"Connection failed: {exc}. Is `nova serve` running?")
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self.finished_stream.emit()
