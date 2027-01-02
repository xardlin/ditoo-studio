"""Optional Windows Toast Notification listener (WinRT UserNotificationListener)."""
from __future__ import annotations

from dataclasses import dataclass

try:
    from winrt.windows.ui.notifications import (
        KnownNotificationBindings,
        NotificationKinds,
    )
    from winrt.windows.ui.notifications.management import (
        UserNotificationListener,
        UserNotificationListenerAccessStatus,
    )

    WINRT_NOTIF_AVAILABLE = True
except Exception:
    KnownNotificationBindings = None  # type: ignore[assignment]
    NotificationKinds = None  # type: ignore[assignment]
    UserNotificationListener = None  # type: ignore[assignment]
    UserNotificationListenerAccessStatus = None  # type: ignore[assignment]
    WINRT_NOTIF_AVAILABLE = False


@dataclass
class ToastAlert:
    notif_id: int
    app_name: str
    title: str
    body: str

    @property
    def summary_text(self) -> str:
        parts = [p.strip() for p in (self.title, self.body) if p and p.strip()]
        if not parts:
            return self.app_name.strip() or "Уведомление"
        return " — ".join(parts)[:48]


class NotificationsMonitor:
    """Polls new Windows toast notifications when permission is granted."""

    def __init__(self) -> None:
        self._listener = None
        self._init_failed = False
        self._permission_state = "unknown"  # unknown | allowed | denied | unspecified | unavailable
        self._seen_ids: set[int] = set()
        self._primed = False
        self._last_error = ""

    @property
    def available(self) -> bool:
        return WINRT_NOTIF_AVAILABLE and not self._init_failed

    def reset_permission_cache(self) -> None:
        if self._permission_state in ("denied", "unspecified"):
            self._permission_state = "unknown"

    async def _ensure_listener(self) -> bool:
        if not self.available:
            self._permission_state = "unavailable"
            return False
        if self._permission_state == "allowed" and self._listener is not None:
            return True
        if self._permission_state in ("denied", "unspecified"):
            return False
        try:
            if self._listener is None:
                self._listener = UserNotificationListener.current
            status = await self._listener.request_access_async()
            if status == UserNotificationListenerAccessStatus.ALLOWED:
                self._permission_state = "allowed"
            elif status == UserNotificationListenerAccessStatus.DENIED:
                self._permission_state = "denied"
            else:
                self._permission_state = "unspecified"
        except Exception as exc:
            self._init_failed = True
            self._permission_state = "unavailable"
            self._last_error = str(exc) or exc.__class__.__name__
            return False
        return self._permission_state == "allowed"

    async def poll_new(self) -> ToastAlert | None:
        if not await self._ensure_listener():
            return None
        try:
            items = await self._listener.get_notifications_async(NotificationKinds.TOAST)
            current_ids: set[int] = set()
            newest: ToastAlert | None = None
            for notif in items:
                nid = int(getattr(notif, "id", 0) or 0)
                if nid <= 0:
                    continue
                current_ids.add(nid)
                if not self._primed or nid in self._seen_ids:
                    continue
                app_info = getattr(notif, "app_info", None)
                display_info = getattr(app_info, "display_info", None) if app_info else None
                app_name = str(getattr(display_info, "display_name", "") or "").strip()
                title = ""
                body = ""
                visual = getattr(getattr(notif, "notification", None), "visual", None)
                if visual is not None and KnownNotificationBindings is not None:
                    binding = visual.get_binding(KnownNotificationBindings.toast_generic)
                    if binding is not None:
                        texts = list(binding.get_text_elements() or [])
                        if texts:
                            title = str(getattr(texts[0], "text", "") or "").strip()
                        if len(texts) > 1:
                            body = str(getattr(texts[1], "text", "") or "").strip()
                newest = ToastAlert(notif_id=nid, app_name=app_name, title=title, body=body)
            self._seen_ids = current_ids
            self._primed = True
            self._last_error = ""
            return newest
        except Exception as exc:
            self._last_error = str(exc) or exc.__class__.__name__
            return None

    def status_dict(self, enabled: bool) -> dict:
        if not self.available:
            state = "unavailable"
        elif not enabled:
            state = "disabled"
        elif self._permission_state == "denied":
            state = "permission_needed"
        elif self._last_error:
            state = "error"
        elif self._permission_state == "allowed":
            state = "active"
        else:
            state = "idle"
        return {
            "available": self.available,
            "enabled": bool(enabled),
            "permission": self._permission_state,
            "status": state,
        }
