"""Rol -> ruxsatlar matritsasi. Har endpoint require_permission() bilan tekshiriladi."""
RESOURCES = ["vehicles", "drivers", "devices", "sim_cards", "geofences", "reports", "files", "fuel"]

_READ = {f"{r}.read" for r in RESOURCES} | {"live.read", "trips.read", "notifications.read", "analytics.read"}
_WRITE = {f"{r}.write" for r in RESOURCES} | {"notifications.manage"}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "viewer": set(_READ),
    "dispatcher": _READ | {"vehicles.write", "drivers.write", "geofences.write", "notifications.manage"},
    "manager": _READ | _WRITE | {"users.read", "audit.read"},
    "org_admin": _READ | _WRITE | {"users.read", "users.write", "audit.read", "settings.write"},
    "super_admin": set(),  # quyida to'ldiriladi
}
ROLE_PERMISSIONS["super_admin"] = set().union(*ROLE_PERMISSIONS.values()) | {
    "organizations.read", "organizations.write", "system.read"}


def has_permission(role: str, perm: str) -> bool:
    return perm in ROLE_PERMISSIONS.get(role, set())
