import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str
    panel_origin: str
    admin_username: str
    password_hash: str
    builder_url: str
    metrics_url: str
    service_token: str
    publisher: str
    publication_dir: Path
    local_public_origin: str
    vercel_token: str
    vercel_project: str
    vercel_project_name: str
    vercel_team: str

    @property
    def secure_cookie(self) -> bool:
        return self.panel_origin.startswith("https://")

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        publisher = env.get("PUBLICATION_MODE", "disabled")
        panel_origin = env.get("PANEL_ORIGIN", "http://127.0.0.1:5173").rstrip("/")
        if publisher not in {"disabled", "local", "vercel"}:
            raise ValueError("PUBLICATION_MODE debe ser disabled, local o vercel.")
        if not panel_origin.startswith(("https://", "http://127.0.0.1:", "http://localhost:")):
            raise ValueError("El origen administrativo requiere HTTPS fuera del entorno local.")
        if publisher == "vercel" and (
            not panel_origin.startswith("https://")
            or not env.get("VERCEL_ACCESS_TOKEN")
            or not env.get("VERCEL_PROJECT_ID")
        ):
            raise ValueError("La publicación en Vercel requiere HTTPS, token e ID de proyecto.")
        return cls(
            database_url=env.get("DATABASE_URL", "postgresql://127.0.0.1:5432/webapis"),
            panel_origin=panel_origin,
            admin_username=env.get("ADMIN_USERNAME", "admin"),
            password_hash=env.get("ADMIN_PASSWORD_HASH", ""),
            builder_url=env.get("BUILDER_API_URL", "http://127.0.0.1:8001").rstrip("/"),
            metrics_url=env.get("METRICS_API_URL", "http://127.0.0.1:8002").rstrip("/"),
            service_token=env.get("SERVICE_TOKEN", ""),
            publisher=publisher,
            publication_dir=Path(env.get("PUBLICATION_DIR", "runtime/public")).resolve(),
            local_public_origin=env.get("LOCAL_PUBLIC_ORIGIN", "http://127.0.0.1:8000").rstrip("/"),
            vercel_token=env.get("VERCEL_ACCESS_TOKEN", ""),
            vercel_project=env.get("VERCEL_PROJECT_ID", ""),
            vercel_project_name=env.get("VERCEL_PROJECT_NAME", "bitacora-profesional"),
            vercel_team=env.get("VERCEL_TEAM_ID", ""),
        )
