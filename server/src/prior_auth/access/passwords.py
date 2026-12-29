"""Password rules follow NIST SP 800-63B: long, not common, and no forced symbols or expiry."""

import hashlib
import threading
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LENGTH = 15
MAX_LENGTH = 128
COMMON = frozenset((Path(__file__).parent / "common_passwords.txt").read_text().split())

_hasher = PasswordHasher()
_unused_hash = _hasher.hash("nobody has this password")
# Each check uses 64 MB, so only a few run at once.
_slots = threading.BoundedSemaphore(4)


def problem_with(password: str) -> str | None:
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters. A few random words work well."
    if len(password) > MAX_LENGTH:
        return f"Use {MAX_LENGTH} characters or fewer."
    plain = "".join(c for c in password.lower() if c.isalnum())
    if len(set(plain)) < 5 or plain in COMMON or _repeats(plain):
        return "This password is too easy to guess. Try a few random words."
    return None


def _repeats(text: str) -> bool:
    """True for one short piece typed again and again, such as abcabcabcabcabc."""
    return bool(text) and text in (text + text)[1:-1]


def hash_password(password: str) -> str:
    with _slots:
        return _hasher.hash(password)


def matches(password_hash: str | None, password: str) -> bool:
    """Takes the same time when the account does not exist, so the answer gives nothing away."""
    with _slots:
        try:
            _hasher.verify(password_hash or _unused_hash, password[: MAX_LENGTH + 1])
        except (VerificationError, InvalidHashError):
            return False
    return password_hash is not None


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
