import hashlib
import hmac
import secrets
from typing import Tuple

KEY_PREFIX = "an_live_"


def generate_agent_key() -> Tuple[str, str, str]:
    """Generate a new API key returning (plaintext_key, display_prefix, sha256_hash)."""
    raw_secret = secrets.token_urlsafe(32)
    plaintext = f"{KEY_PREFIX}{raw_secret}"
    prefix = plaintext[:16]
    key_hash = hash_agent_key(plaintext)
    return plaintext, prefix, key_hash


def hash_agent_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def verify_agent_key_hash(plaintext: str, expected_hash: str) -> bool:
    actual = hash_agent_key(plaintext)
    return hmac.compare_digest(actual, expected_hash)
