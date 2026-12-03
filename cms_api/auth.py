import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import APIKeyCookie, APIKeyHeader

from .models import Credentials, Session

COOKIE = "webapis_session"
TTL = timedelta(hours=8)
session_cookie = APIKeyCookie(name=COOKIE, auto_error=False)
csrf_header = APIKeyHeader(name="X-CSRF-Token", auto_error=False)
router = APIRouter(prefix="/auth", tags=["Sesión"])


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _csrf(token: str) -> str:
    return _digest("webapis-csrf:" + token)


def _derive(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2).hex()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${_derive(password, salt)}"


def verify_password(password: str, encoded_hash: str) -> bool:
    try:
        scheme, salt, expected = encoded_hash.split("$")
        return scheme == "scrypt" and secrets.compare_digest(_derive(password, bytes.fromhex(salt)), expected)
    except (ValueError, TypeError):
        return False


def require_session(request: Request, token: str | None = Depends(session_cookie)) -> str:
    if not token or len(token) != 43:
        raise HTTPException(401, "Inicia sesión para continuar.")
    with request.app.state.db.connect() as conn:
        session = conn.execute(
            "SELECT 1 FROM sessions WHERE token_hash = %s AND expires_at > now()", (_digest(token),)
        ).fetchone()
    if not session:
        raise HTTPException(401, "Tu sesión venció. Vuelve a iniciar sesión.")
    return token


def _check_origin(request: Request):
    origin = request.headers.get("origin")
    if origin and origin != request.app.state.settings.panel_origin:
        raise HTTPException(403, "Origen administrativo no autorizado.")


def require_write(
    request: Request,
    token: str = Depends(require_session),
    csrf_token: str | None = Depends(csrf_header),
) -> str:
    _check_origin(request)
    if not csrf_token or not secrets.compare_digest(csrf_token.encode(), _csrf(token).encode()):
        raise HTTPException(403, "Actualiza el panel y vuelve a intentar.")
    return token


@router.post("/login", response_model=Session)
def login(credentials: Credentials, request: Request, response: Response):
    settings = request.app.state.settings
    _check_origin(request)
    if not settings.password_hash:
        raise HTTPException(503, "El administrador aún no está configurado.")
    client = _digest(request.client.host if request.client else "unknown")
    now = datetime.now(timezone.utc)
    with request.app.state.db.connect() as conn:
        conn.execute("DELETE FROM login_attempts WHERE reset_at <= %s", (now,))
        row = conn.execute(
            """INSERT INTO login_attempts (client_hash, attempts, reset_at) VALUES (%s, 1, %s)
               ON CONFLICT (client_hash) DO UPDATE SET attempts = login_attempts.attempts + 1
               RETURNING attempts, reset_at""",
            (client, now + timedelta(minutes=15)),
        ).fetchone()
    if row["attempts"] > 8:
        wait = max(1, int((row["reset_at"] - now).total_seconds()))
        raise HTTPException(429, "Demasiados intentos. Inténtalo más tarde.", headers={"Retry-After": str(wait)})
    valid = verify_password(credentials.password, settings.password_hash)
    if not valid or not secrets.compare_digest(credentials.username.encode(), settings.admin_username.encode()):
        raise HTTPException(401, "Usuario o contraseña incorrectos.")
    token = secrets.token_urlsafe(32)
    with request.app.state.db.connect() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= now()")
        previous = request.cookies.get(COOKIE)
        if previous:
            conn.execute("DELETE FROM sessions WHERE token_hash = %s", (_digest(previous),))
        conn.execute("INSERT INTO sessions VALUES (%s, %s)", (_digest(token), now + TTL))
        conn.execute("DELETE FROM login_attempts WHERE client_hash = %s", (client,))
    response.set_cookie(
        COOKIE, token, max_age=int(TTL.total_seconds()), httponly=True,
        secure=settings.secure_cookie, samesite="lax", path="/api/v1",
    )
    return Session(username=settings.admin_username, csrf_token=_csrf(token))


@router.get("/session", response_model=Session)
def current_session(request: Request, token: str = Depends(require_session)):
    return Session(username=request.app.state.settings.admin_username, csrf_token=_csrf(token))


@router.post("/logout", status_code=204)
def logout(request: Request, token: str = Depends(require_write)):
    with request.app.state.db.connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = %s", (_digest(token),))
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/api/v1", secure=request.app.state.settings.secure_cookie)
    return response
