import json
import os
from dataclasses import dataclass, field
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
    vercel_projects_by_blog: dict[int, tuple[str, str]] = field(default_factory=dict)

    @property
    def secure_cookie(self) -> bool:
        return self.panel_origin.startswith("https://")

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        publisher = env.get("PUBLICATION_MODE", "disabled")
        panel_origin = env.get("PANEL_ORIGIN", "http://127.0.0.1:5173").rstrip("/")
        targets = {}
        try:
            for key, target in json.loads(env.get("VERCEL_PROJECTS_BY_BLOG") or "{}").items():
                blog_id = int(key)
                project, name = target["id"], target["name"]
                if blog_id < 1 or str(blog_id) != key or not all(
                    isinstance(value, str) and value.strip() == value and value for value in (project, name)
                ) or project in {item[0] for item in targets.values()}:
                    raise ValueError()
                targets[blog_id] = (project, name)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError("VERCEL_PROJECTS_BY_BLOG requiere IDs de blog y proyectos distintos.") from exc
        if publisher not in {"disabled", "local", "vercel"}:
            raise ValueError("PUBLICATION_MODE debe ser disabled, local o vercel.")
        if not panel_origin.startswith(("https://", "http://127.0.0.1:", "http://localhost:")):
            raise ValueError("El origen administrativo requiere HTTPS fuera del entorno local.")
        if publisher == "vercel" and (
            not panel_origin.startswith("https://")
            or not env.get("VERCEL_ACCESS_TOKEN")
            or not (env.get("VERCEL_PROJECT_ID") or targets)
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
            vercel_projects_by_blog=targets,
        )
