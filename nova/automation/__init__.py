"""Desktop automation package."""

from nova.automation.common.base import CapabilitySet, DesktopBackend, WindowInfo
from nova.automation.common.detect import build_backend, display_server
from nova.automation.service import AutomationService

__all__ = [
    "AutomationService",
    "CapabilitySet",
    "DesktopBackend",
    "WindowInfo",
    "build_backend",
    "display_server",
]
