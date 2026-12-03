import hashlib
import io
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import httpx
from fastapi import HTTPException

MAX_ARCHIVE = 32 * 1024**2
VERCEL_API = "https://api.vercel.com"


def archive_files(data: bytes) -> dict[str, bytes]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = [item for item in archive.infolist() if not item.is_dir()]
            if len(members) > 3000 or sum(item.file_size for item in members) > MAX_ARCHIVE:
                raise ValueError("Artefacto demasiado grande")
            files = {}
            for item in members:
                path = PurePosixPath(item.filename)
                if (path.is_absolute() or any(
                    part in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9_.-]+", part)
                    for part in item.filename.split("/")
                ) or item.filename in files):
                    raise ValueError("Ruta de artefacto inválida")
                files[item.filename] = archive.read(item)
            if "index.html" not in files:
                raise ValueError("Falta la página principal")
            return files
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        raise HTTPException(502, "El Builder devolvió un artefacto inválido.") from exc


def publish_locally(settings, build_id: str, files: dict[str, bytes]):
    target = settings.publication_dir / build_id
    if not target.is_dir():
        with tempfile.TemporaryDirectory(prefix=".upload-", dir=settings.publication_dir.parent) as work:
            stage = Path(work) / "site"
            for name, content in files.items():
                file = stage / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
            stage.rename(target)
    return {"deployment_id": None, "status": "READY",
            "public_url": f"{settings.local_public_origin}/published/{build_id}/"}


def _vercel_request(settings, method: str, path: str, **kwargs):
    params = {"teamId": settings.vercel_team} if settings.vercel_team else {}
    headers = {"Authorization": "Bearer " + settings.vercel_token, **kwargs.pop("headers", {})}
    try:
        response = httpx.request(
            method, VERCEL_API + path, params=params, timeout=12,
            headers=headers, **kwargs,
        )
        response.raise_for_status()
        return response
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "Vercel tardó demasiado. Comprueba el estado antes de reintentar.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Vercel rechazó la operación o no estuvo disponible.") from exc


def create_vercel_deployment(settings, build_id: str, files: dict[str, bytes]):
    manifest = []
    uploaded = set()
    for name, content in sorted(files.items()):
        digest = hashlib.sha1(content).hexdigest()
        if digest not in uploaded:
            _vercel_request(settings, "POST", "/v2/files", content=content, headers={
                "Content-Type": "application/octet-stream", "x-vercel-digest": digest,
                "x-vercel-size": str(len(content)),
            })
            uploaded.add(digest)
        manifest.append({"file": name, "sha": digest, "size": len(content)})
    body = {
        "name": settings.vercel_project_name,
        "project": settings.vercel_project,
        "target": "production",
        "projectSettings": {"framework": None, "buildCommand": None, "outputDirectory": None},
        "files": manifest,
        "meta": {"webapisBuildId": build_id},
    }
    response = _vercel_request(settings, "POST", "/v13/deployments", json=body)
    return parse_deployment(response)


def get_vercel_deployment(settings, deployment_id: str):
    return parse_deployment(_vercel_request(settings, "GET", "/v13/deployments/" + quote(deployment_id, safe="")))


def parse_deployment(response):
    try:
        data = response.json()
        deployment_id = data["id"]
        state = data["readyState"]
        if not isinstance(deployment_id, str) or not deployment_id:
            raise ValueError("Identificador inválido")
        status = "READY" if state == "READY" else "ERROR" if state in {"ERROR", "CANCELED"} else "PENDING"
        aliases = data.get("alias") or []
        hostname = data.get("url", "")
        public_url = f"https://{hostname}" if re.fullmatch(r"[a-zA-Z0-9.-]+\.vercel\.app", hostname) else None
        for alias in aliases:
            if isinstance(alias, str) and re.fullmatch(r"[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", alias):
                public_url = f"https://{alias}"
                break
        if status == "READY" and not public_url:
            raise ValueError("URL inválida")
        return {"deployment_id": deployment_id, "status": status, "public_url": public_url if status == "READY" else None}
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(502, "Vercel devolvió una respuesta incompleta.") from exc
