"""
Five wrong passwords for one username lock password sign-in for that
username for 15 minutes.

Counts live in Django's cache, keyed on a hash of the lower-cased username
as typed, so unknown usernames count the same as real ones and the lock
says nothing about which accounts exist. The lock is enforced by the
authentication backends (``LockingModelBackend``, ``EmailAuthBackend``),
so the site login, the admin login and any other ``authenticate()`` caller
share it. A successful sign-in or a password reset clears it.
"""

import hashlib
import time

from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver

MAX_FAILURES = 5
LOCK_SECONDS = 15 * 60


def _key(kind: str, username: str) -> str:
    digest = hashlib.sha256(username.strip().lower().encode()).hexdigest()
    return f"sign-in-lock:{kind}:{digest}"


def is_locked(username) -> bool:
    if not username:
        return False
    locked_until = cache.get(_key("until", str(username)))
    return locked_until is not None and locked_until > time.time()


def raise_if_locked(username) -> None:
    """Raise PermissionDenied, which stops authenticate() trying other backends."""
    if is_locked(username):
        raise PermissionDenied


def record_failure(username) -> None:
    if not username or is_locked(username):
        return
    username = str(username)
    failures_key = _key("failures", username)
    # add + incr, so parallel failures each count (incr is atomic in Redis).
    cache.add(failures_key, 0, LOCK_SECONDS)
    try:
        failures = cache.incr(failures_key)
    except ValueError:  # the count expired between add and incr
        cache.add(failures_key, 1, LOCK_SECONDS)
        failures = 1
    if failures >= MAX_FAILURES:
        cache.set(_key("until", username), time.time() + LOCK_SECONDS, LOCK_SECONDS)
        cache.delete(failures_key)


def clear(*usernames) -> None:
    cache.delete_many(
        [_key(kind, str(u)) for u in usernames if u for kind in ("failures", "until")]
    )


def clear_for_user(user) -> None:
    clear(user.get_username(), user.email)


@receiver(user_login_failed, dispatch_uid="sign_in_lock_failure")
def _count_failure(sender, credentials, **kwargs):
    record_failure(credentials.get("username"))


@receiver(user_logged_in, dispatch_uid="sign_in_lock_success")
def _clear_on_sign_in(sender, user, **kwargs):
    clear_for_user(user)
