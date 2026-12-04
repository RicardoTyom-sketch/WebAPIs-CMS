import base64
import hashlib
import json
from dataclasses import replace
from datetime import date
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from .auth import require_session, require_write
from .editorial import blog, expect, first_blog_id
from .models import Build, BuildID, Metrics, Publication
from .publisher import MAX_ARCHIVE, archive_files, create_vercel_deployment, get_vercel_deployment, publish_locally

router = APIRouter(tags=["Generación y publicación"])
metrics_router = APIRouter(tags=["Analíticas"])
MAX_SNAPSHOT = 26 * 1024**2
PREVIEW_HEADERS = {
    "Content-Security-Policy": "sandbox allow-same-origin; default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "SAMEORIGIN",
    "Cache-Control": "private, no-store",
}
METRICS_QUERY = """
query Metricas($blogId: Int!, $desde: Date, $hasta: Date) {
    metricas(blogId: $blogId, desde: $desde, hasta: $hasta) {
        blogId visitas visitantesUnicos
    }
}
"""


def snapshot(conn, blog_id: int) -> dict:
    stored_blog = blog(conn, blog_id)
    landing = conn.execute("SELECT headline, summary, sections FROM landing WHERE blog_id = %s",
                           (blog_id,)).fetchone()
    portrait = conn.execute("SELECT image_data, alt FROM blog_portraits WHERE blog_id = %s",
                             (blog_id,)).fetchone()
    posts = []
    for row in conn.execute(
        """SELECT post_id, title, slug, content, c.image_data, c.alt
           FROM posts p LEFT JOIN covers c USING (post_id)
           WHERE p.blog_id = %s AND p.status = 'LISTO' ORDER BY p.post_id DESC""", (blog_id,)
    ):
        image_data, alt = row.pop("image_data"), row.pop("alt")
        if image_data is not None:
            row["cover"] = {"data": base64.b64encode(image_data).decode(), "alt": alt}
        posts.append(row)
    return {
        "blog_id": blog_id,
        "blog_name": stored_blog["name"],
        "blog_description": stored_blog["description"],
        "portrait": {"data": base64.b64encode(portrait["image_data"]).decode(),
                     "alt": portrait["alt"]} if portrait else None,
        "landing": landing,
        "posts": posts,
    }


def encoded_snapshot(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def neighbor(settings, name: str, method: str, path: str, *, timeout: float, missing=False, **kwargs):
    friendly = "el Builder" if name == "builder" else "Metrics"
    if not settings.service_token:
        raise HTTPException(503, "Falta configurar la comunicación entre los servicios.")
    base_url = settings.builder_url if name == "builder" else settings.metrics_url
    headers = {"Authorization": f"Bearer {settings.service_token}", **kwargs.pop("headers", {})}
    try:
        response = httpx.request(method, base_url + path, headers=headers, timeout=timeout, trust_env=False, **kwargs)
        if missing and response.status_code == 404:
            raise HTTPException(404, "La vista previa o el archivo ya no está disponible. Genera el sitio de nuevo.")
        response.raise_for_status()
        return response
    except httpx.TimeoutException as exc:
        raise HTTPException(504, f"No recibimos respuesta de {friendly} a tiempo. Inténtalo de nuevo.") from exc
    except httpx.HTTPError as exc:
        if name == "builder" and getattr(getattr(exc, "response", None), "status_code", None) == 409:
            raise HTTPException(502, "Ya se está generando el sitio. Espera e inténtalo de nuevo.") from exc
        raise HTTPException(502, f"No se pudo completar la operación con {friendly}. Inténtalo de nuevo.") from exc


@router.post("/blogs/{blog_id}/build", response_model=Build, dependencies=[Depends(require_write)])
def build_site(blog_id: int, request: Request):
    db = request.app.state.db
    with db.connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        value = snapshot(conn, blog_id)
    if not value["landing"] and not value["posts"]:
        raise HTTPException(409, "Guarda la landing o marca una entrada como lista antes de generar.")
    payload = encoded_snapshot(value)
    if len(payload) > MAX_SNAPSHOT:
        raise HTTPException(413, "El sitio supera el tamaño admitido. Reduce el número o tamaño de las portadas.")
    response = neighbor(
        request.app.state.settings, "builder", "POST", "/api/v1/builds", timeout=60,
        content=payload, headers={"Content-Type": "application/json"},
    )
    try:
        generated = response.json()
        result = Build.model_validate(generated)
        if generated.get("blog_id") != blog_id:
            raise ValueError("Build de otro blog")
    except (ValueError, TypeError) as exc:
        raise HTTPException(502, "El Builder devolvió un resultado inválido.") from exc
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO builds (build_id, blog_id, snapshot_digest, built_at) VALUES (%s, %s, %s, %s)",
            (result.build_id, blog_id, hashlib.sha256(payload).hexdigest(), result.built_at),
        )
    return result.model_copy(update={"preview_url": f"/api/v1/builds/{result.build_id}/preview/"})


@router.get("/builds/{build_id}/preview/{page_path:path}", dependencies=[Depends(require_session)],
            response_class=Response, responses={200: {"description": "HTML o recurso estático"}})
def preview(build_id: BuildID, page_path: str, request: Request):
    if len(page_path) > 400 or any(part in {".", ".."} for part in page_path.split("/")) or "\\" in page_path:
        raise HTTPException(404, "Página de vista previa no disponible.")
    with request.app.state.db.connect() as conn:
        expect(conn.execute("SELECT 1 FROM builds WHERE build_id = %s", (build_id,)).fetchone(),
               "La vista previa no existe.")
    encoded_path = quote(page_path, safe="/")
    response = neighbor(
        request.app.state.settings, "builder", "GET",
        f"/api/v1/builds/{build_id}/preview/{encoded_path}", timeout=10, missing=True,
    )
    mime = response.headers.get("content-type", "application/octet-stream")
    return Response(response.content, media_type=mime, headers=PREVIEW_HEADERS)


def publication_row(conn, blog_id: int, build_id: str):
    return expect(conn.execute(
        "SELECT * FROM builds WHERE build_id = %s AND blog_id = %s FOR UPDATE",
        (build_id, blog_id),
    ).fetchone(), "La versión no existe en este blog.")


def publication_view(row) -> Publication:
    return Publication(
        build_id=row["build_id"], status=row["publication_status"],
        public_url=row["public_url"], published_at=row["published_at"],
    )


def save_publication(conn, build_id: str, result: dict):
    return conn.execute(
        """UPDATE builds SET deployment_id = %(deployment_id)s, publication_status = %(status)s,
           public_url = %(public_url)s,
           published_at = CASE WHEN %(status)s = 'READY' THEN COALESCE(published_at, now()) ELSE NULL END
           WHERE build_id = %(build_id)s RETURNING *""",
        {"build_id": build_id, **result},
    ).fetchone()


def vercel_settings_for_blog(settings, conn, blog_id: int):
    target = settings.vercel_projects_by_blog.get(blog_id)
    if target:
        return replace(settings, vercel_project=target[0], vercel_project_name=target[1])
    legacy_project_in_use = any(item[0] == settings.vercel_project for item in settings.vercel_projects_by_blog.values())
    if blog_id == first_blog_id(conn) and settings.vercel_project and not legacy_project_in_use:
        return settings
    raise HTTPException(503, "Este blog necesita su propio proyecto de Vercel antes de publicarse.")


@router.post("/blogs/{blog_id}/builds/{build_id}/publish", response_model=Publication,
             dependencies=[Depends(require_write)], responses={202: {"description": "Despliegue en curso"}})
def publish(blog_id: int, build_id: BuildID, request: Request, response: Response):
    settings = request.app.state.settings
    if settings.publisher == "disabled":
        raise HTTPException(503, "La publicación está desactivada en este entorno.")
    with request.app.state.db.connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        row = publication_row(conn, blog_id, build_id)
        if row["publication_status"] in {"PENDING", "READY"}:
            if row["publication_status"] == "PENDING":
                response.status_code = 202
            return publication_view(row)
        current_digest = hashlib.sha256(encoded_snapshot(snapshot(conn, blog_id))).hexdigest()
        if row["snapshot_digest"] != current_digest:
            raise HTTPException(409, "El contenido cambió. Genera y revisa una vista previa nueva.")
        if settings.publisher == "vercel":
            settings = vercel_settings_for_blog(settings, conn, blog_id)
        artifact = neighbor(
            settings, "builder", "GET", f"/api/v1/builds/{build_id}/archive", timeout=10, missing=True,
        ).content
        if len(artifact) > MAX_ARCHIVE:
            raise HTTPException(502, "El artefacto supera el límite de publicación.")
        files = archive_files(artifact)
        result = (
            publish_locally(settings, build_id, files) if settings.publisher == "local"
            else create_vercel_deployment(settings, build_id, files)
        )
        saved = save_publication(conn, build_id, result)
        if result["status"] == "PENDING":
            response.status_code = 202
        return publication_view(saved)


@router.get("/blogs/{blog_id}/builds/{build_id}/publication", response_model=Publication,
            dependencies=[Depends(require_session)])
def publication_status(blog_id: int, build_id: BuildID, request: Request):
    settings = request.app.state.settings
    with request.app.state.db.connect() as conn:
        row = publication_row(conn, blog_id, build_id)
        if not row["publication_status"]:
            raise HTTPException(404, "Todavía no se ha iniciado la publicación.")
        if row["publication_status"] == "PENDING" and settings.publisher == "vercel":
            result = get_vercel_deployment(settings, row["deployment_id"])
            if result["status"] != "PENDING":
                row = save_publication(conn, build_id, result)
        return publication_view(row)


@router.get("/blogs/{blog_id}/publication", response_model=Publication, dependencies=[Depends(require_session)])
def current_publication(blog_id: int, request: Request):
    with request.app.state.db.connect() as conn:
        blog(conn, blog_id)
        return publication_view(expect(conn.execute(
            """SELECT * FROM builds WHERE blog_id = %s AND publication_status = 'READY'
               ORDER BY published_at DESC, build_id DESC LIMIT 1""", (blog_id,),
        ).fetchone(), "Este blog todavía no tiene un sitio publicado."))


@metrics_router.get("/blogs/{blog_id}/metrics", response_model=Metrics, dependencies=[Depends(require_session)])
def get_metrics(blog_id: int, request: Request, date_from: date | None = None, date_to: date | None = None):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "La fecha inicial debe ser anterior o igual a la final.")
    with request.app.state.db.connect() as conn:
        blog(conn, blog_id)
    response = neighbor(
        request.app.state.settings, "metrics", "POST", "/graphql", timeout=15,
        json={"query": METRICS_QUERY, "variables": {
            "blogId": blog_id, "desde": date_from.isoformat() if date_from else None,
            "hasta": date_to.isoformat() if date_to else None,
        }},
    )
    try:
        payload = response.json()
        if payload.get("errors"):
            raise ValueError("Error GraphQL")
        data = payload["data"]["metricas"]
        if data["blogId"] != blog_id:
            raise ValueError("Métricas de otro blog")
        return Metrics(blog_id=blog_id, views_total=data["visitas"], unique_visitors=data["visitantesUnicos"])
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(502, "Las analíticas no están disponibles por el momento.") from exc
