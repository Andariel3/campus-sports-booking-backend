"""IP-81 / TC-PEN-01: limitarea login-ului, timp constant si headere de securitate."""

from pwdlib.hashers.bcrypt import BcryptHasher

from app.core.rate_limit import LoginLimiter
from app.models.user import UserRole
from app.services import auth_service


def login(client, email, password):
    return client.post("/api/v1/auth/login", data={"username": email, "password": password})


def test_sixth_failed_login_gets_429(client, make_user):
    user, _ = make_user(UserRole.STUDENT)
    for _ in range(5):
        assert login(client, user.email, "gresita").status_code == 401

    response = login(client, user.email, "gresita")

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    # nici parola corecta nu trece cat timp contul e limitat
    assert login(client, user.email, "parola-buna-123").status_code == 429


def test_successful_login_resets_the_counter(client, make_user):
    user, _ = make_user(UserRole.STUDENT)
    for _ in range(4):
        login(client, user.email, "gresita")

    assert login(client, user.email, "parola-buna-123").status_code == 200
    for _ in range(4):
        assert login(client, user.email, "gresita").status_code == 401


def test_limit_is_per_email(client, make_user):
    blocked, _ = make_user(UserRole.STUDENT)
    other, _ = make_user(UserRole.STUDENT)
    for _ in range(6):
        login(client, blocked.email, "gresita")

    assert login(client, other.email, "parola-buna-123").status_code == 200


def test_limiter_window_expires(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr("app.core.rate_limit.time.monotonic", lambda: clock[0])
    limiter = LoginLimiter(max_failures=2, window=60)
    limiter.failed("k")
    limiter.failed("k")
    assert limiter.retry_after("k") > 0

    clock[0] += 61

    assert limiter.retry_after("k") == 0


def test_unknown_email_still_verifies_a_hash(db, monkeypatch):
    calls = []
    monkeypatch.setattr(
        auth_service, "verify_password", lambda password, hashed: calls.append(hashed) or False
    )

    assert auth_service.authenticate(db, "nimeni@student.usv.ro", "orice") is None
    assert calls == [auth_service._DUMMY_HASH]


def test_security_headers_on_api_responses(client):
    response = client.get("/api/v1/health")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]


def test_swagger_ui_keeps_working_without_strict_csp(client):
    response = client.get("/docs")

    assert response.status_code == 200
    assert "Content-Security-Policy" not in response.headers
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_bcrypt_seed_hash_is_upgraded_to_argon2_on_login(client, db, make_user):
    user, _ = make_user(UserRole.STUDENT)
    user.password_hash = BcryptHasher().hash("parola-buna-123")
    db.commit()

    assert login(client, user.email, "parola-buna-123").status_code == 200

    db.refresh(user)
    assert user.password_hash.startswith("$argon2")
    assert login(client, user.email, "parola-buna-123").status_code == 200
