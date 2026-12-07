import time

import jwt
import pytest
from fastapi import HTTPException

from cinemate.security import RateLimiter, clean_text, create_token, decode_token, hash_password, verify_password


def test_password_hash_is_argon2_and_salted():
    h1, h2 = hash_password("Sup3rSecret"), hash_password("Sup3rSecret")
    assert h1.startswith("$argon2id$") and h1 != h2
    assert verify_password("Sup3rSecret", h1) and not verify_password("wrong", h1)
    assert not verify_password("x", "not-a-hash")


def test_token_roundtrip_and_tamper():
    tok = create_token(7, 0)
    assert decode_token(tok)["sub"] == "7"
    forged = jwt.encode({"sub": "1", "tv": 0, "exp": int(time.time()) + 60}, "attacker-key", algorithm="HS256")
    assert decode_token(forged) is None
    none_alg = jwt.encode({"sub": "1", "exp": int(time.time()) + 60}, None, algorithm="none")
    assert decode_token(none_alg) is None
    assert decode_token(create_token(7, 0, minutes=-1)) is None  # expired


def test_rate_limiter():
    rl = RateLimiter()
    for _ in range(3):
        rl.check("k", 3, 60)
    with pytest.raises(HTTPException) as e:
        rl.check("k", 3, 60)
    assert e.value.status_code == 429


def test_clean_text_strips_control_chars():
    assert clean_text("  hi\x00\x07 there \n", 50) == "hi there"
    assert len(clean_text("a" * 500, 100)) == 100
