import io

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from .auth import require_session, require_write
from .models import Blog, BlogInput, Cover, Landing, LandingInput, Post, PostCreated, PostInput, PostList, PostSummary, Status, StatusChange

router = APIRouter()
MAX_COVER_BYTES = 4 * 1024 * 1024


def expect(row, message: str):
    if row is None:
        raise HTTPException(404, message)
    return row


def blog(conn, blog_id):
    return expect(conn.execute("SELECT * FROM blogs WHERE blog_id = %s", (blog_id,)).fetchone(), "El blog no existe.")


@router.post("/blogs", response_model=Blog, status_code=201, dependencies=[Depends(require_write)], tags=["Blog"])
def create_blog(data: BlogInput, request: Request):
    try:
        with request.app.state.db.connect() as conn:
            return conn.execute(
                "INSERT INTO blogs (name, description) VALUES (%s, %s) RETURNING *",
                (data.name, data.description),
            ).fetchone()
    except UniqueViolation as exc:
        raise HTTPException(409, "Ya existe un blog con ese nombre.") from exc


@router.get("/blogs", response_model=list[Blog], dependencies=[Depends(require_session)], tags=["Blog"])
def list_blogs(request: Request):
    with request.app.state.db.connect() as conn:
        return conn.execute("SELECT * FROM blogs ORDER BY blog_id").fetchall()


@router.get("/blogs/{blog_id}", response_model=Blog, dependencies=[Depends(require_session)], tags=["Blog"])
def get_blog(blog_id: int, request: Request):
    with request.app.state.db.connect() as conn:
        return blog(conn, blog_id)


@router.put("/blogs/{blog_id}", response_model=Blog, dependencies=[Depends(require_write)], tags=["Blog"])
def update_blog(blog_id: int, data: BlogInput, request: Request):
    try:
        with request.app.state.db.connect() as conn:
            return expect(conn.execute(
                "UPDATE blogs SET name = %s, description = %s WHERE blog_id = %s RETURNING *",
                (data.name, data.description, blog_id),
            ).fetchone(), "El blog no existe.")
    except UniqueViolation as exc:
        raise HTTPException(409, "Ya existe un blog con ese nombre.") from exc


@router.post("/blogs/{blog_id}/posts", response_model=PostCreated, status_code=201,
             dependencies=[Depends(require_write)], tags=["Entradas"])
def create_post(blog_id: int, data: PostInput, request: Request):
    try:
        with request.app.state.db.connect() as conn:
            blog(conn, blog_id)
            return conn.execute(
                "INSERT INTO posts (blog_id, title, slug, content) VALUES (%s, %s, %s, %s) RETURNING *",
                (blog_id, data.title, data.slug, data.content),
            ).fetchone()
    except UniqueViolation as exc:
        raise HTTPException(409, "Ese enlace ya se usa en el blog. Prueba otro slug.") from exc


@router.get("/blogs/{blog_id}/posts", response_model=PostList,
            dependencies=[Depends(require_session)], tags=["Entradas"])
def list_posts(blog_id: int, request: Request, status: Status | None = None,
               limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    with request.app.state.db.connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        blog(conn, blog_id)
        where = "WHERE blog_id = %s"
        values = [blog_id]
        if status:
            where += " AND status = %s"
            values.append(status)
        return {
            "total": conn.execute(f"SELECT count(*) AS n FROM posts {where}", values).fetchone()["n"],
            "items": conn.execute(
                f"""SELECT post_id, title, slug, status, updated_at FROM posts {where}
                    ORDER BY updated_at DESC, post_id DESC LIMIT %s OFFSET %s""",
                [*values, limit, offset],
            ).fetchall(),
        }


@router.get("/posts/{post_id}", response_model=Post, dependencies=[Depends(require_session)], tags=["Entradas"])
def get_post(post_id: int, request: Request):
    with request.app.state.db.connect() as conn:
        return expect(conn.execute(
            "SELECT p.*, c.alt AS cover_alt FROM posts p LEFT JOIN covers c USING (post_id) WHERE p.post_id = %s",
            (post_id,),
        ).fetchone(), "La entrada no existe.")


@router.put("/posts/{post_id}", response_model=PostSummary, dependencies=[Depends(require_write)], tags=["Entradas"])
def update_post(post_id: int, data: PostInput, request: Request):
    try:
        with request.app.state.db.connect() as conn:
            return expect(conn.execute(
                """UPDATE posts SET title = %(title)s, slug = %(slug)s, content = %(content)s,
                   updated_at = CASE WHEN (title, slug, content) IS DISTINCT FROM
                   (%(title)s, %(slug)s, %(content)s) THEN now() ELSE updated_at END
                   WHERE post_id = %(post_id)s RETURNING *""",
                {"post_id": post_id, **data.model_dump()},
            ).fetchone(), "La entrada no existe.")
    except UniqueViolation as exc:
        raise HTTPException(409, "Ese enlace ya se usa en el blog. Prueba otro slug.") from exc


def change_status(request: Request, post_id: int, status: Status):
    with request.app.state.db.connect() as conn:
        row = expect(conn.execute(
            "SELECT status FROM posts WHERE post_id = %s FOR UPDATE", (post_id,)
        ).fetchone(), "La entrada no existe.")
        if row["status"] == status:
            raise HTTPException(409, "La entrada ya tiene ese estado.")
        return conn.execute(
            "UPDATE posts SET status = %s, updated_at = now() WHERE post_id = %s RETURNING *", (status, post_id)
        ).fetchone()


@router.post("/posts/{post_id}/mark-ready", response_model=StatusChange,
             dependencies=[Depends(require_write)], tags=["Entradas"])
def mark_ready(post_id: int, request: Request):
    return change_status(request, post_id, "LISTO")


@router.post("/posts/{post_id}/back-to-draft", response_model=StatusChange,
             dependencies=[Depends(require_write)], tags=["Entradas"])
def back_to_draft(post_id: int, request: Request):
    return change_status(request, post_id, "BORRADOR")


@router.delete("/posts/{post_id}", status_code=204, dependencies=[Depends(require_write)], tags=["Entradas"])
def delete_post(post_id: int, request: Request):
    with request.app.state.db.connect() as conn:
        expect(conn.execute("DELETE FROM posts WHERE post_id = %s RETURNING post_id", (post_id,)).fetchone(),
               "La entrada no existe.")


@router.get("/landing", response_model=Landing, dependencies=[Depends(require_session)], tags=["Landing"])
def get_landing(request: Request):
    with request.app.state.db.connect() as conn:
        return expect(conn.execute("SELECT headline, summary, sections, updated_at FROM landing").fetchone(),
                      "Todavía no hay una landing.")


@router.put("/landing", response_model=Landing, dependencies=[Depends(require_write)], tags=["Landing"])
def save_landing(data: LandingInput, request: Request):
    sections = [section.model_dump() for section in sorted(data.sections, key=lambda section: section.order)]
    with request.app.state.db.connect() as conn:
        return conn.execute(
            """INSERT INTO landing (headline, summary, sections) VALUES (%s, %s, %s)
               ON CONFLICT (singleton) DO UPDATE SET headline = EXCLUDED.headline,
               summary = EXCLUDED.summary, sections = EXCLUDED.sections,
               updated_at = CASE WHEN (landing.headline, landing.summary, landing.sections) IS DISTINCT FROM
               (EXCLUDED.headline, EXCLUDED.summary, EXCLUDED.sections) THEN now() ELSE landing.updated_at END
               RETURNING headline, summary, sections, updated_at""",
            (data.headline, data.summary, Jsonb(sections)),
        ).fetchone()


def encode_image(raw: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"} or image.width * image.height > 16_000_000:
                raise ValueError("Formato o dimensiones inválidos.")
            normalized = ImageOps.exif_transpose(image).convert("RGBA" if "A" in image.getbands() else "RGB")
            normalized.thumbnail((1800, 1800))
            output = io.BytesIO()
            normalized.save(output, format="WEBP", quality=84, method=4)
            return output.getvalue()
    except (OSError, UnidentifiedImageError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "Usa una imagen JPEG, PNG o WebP válida de hasta 16 megapíxeles.") from exc


def store_cover(db, post_id: int, alt: str, raw: bytes):
    data = encode_image(raw)
    with db.connect() as conn:
        expect(conn.execute("UPDATE posts SET updated_at = now() WHERE post_id = %s RETURNING post_id",
                            (post_id,)).fetchone(), "La entrada no existe.")
        conn.execute(
            """INSERT INTO covers VALUES (%s, 'image/webp', %s, %s)
               ON CONFLICT (post_id) DO UPDATE SET image_data = EXCLUDED.image_data, alt = EXCLUDED.alt""",
            (post_id, data, alt),
        )
    return Cover(alt=alt)


@router.put(
    "/posts/{post_id}/cover", response_model=Cover, dependencies=[Depends(require_write)], tags=["Imágenes"],
    openapi_extra={"requestBody": {"required": True, "content": {
        mime: {"schema": {"type": "string", "format": "binary"}}
        for mime in ("image/jpeg", "image/png", "image/webp")
    }}},
)
async def put_cover(post_id: int, request: Request, alt: str = Query(min_length=1, max_length=180)):
    alt = alt.strip()
    if not alt:
        raise HTTPException(422, "Agrega una descripción de la portada.")
    if request.headers.get("content-type") not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(415, "Selecciona un archivo JPEG, PNG o WebP.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_COVER_BYTES:
            raise HTTPException(413, "La imagen supera el límite de 4 MB.")
        raw.extend(chunk)
    return await run_in_threadpool(store_cover, request.app.state.db, post_id, alt, bytes(raw))


@router.get("/posts/{post_id}/cover", dependencies=[Depends(require_session)], tags=["Imágenes"],
            responses={200: {"content": {"image/webp": {}}}})
def get_cover(post_id: int, request: Request):
    with request.app.state.db.connect() as conn:
        row = expect(conn.execute(
            "SELECT image_data FROM covers WHERE post_id = %s", (post_id,)
        ).fetchone(), "La entrada no tiene portada.")
    return Response(bytes(row["image_data"]), media_type="image/webp")


@router.delete("/posts/{post_id}/cover", status_code=204, dependencies=[Depends(require_write)], tags=["Imágenes"])
def delete_cover(post_id: int, request: Request):
    with request.app.state.db.connect() as conn:
        expect(conn.execute("UPDATE posts SET updated_at = now() WHERE post_id = %s RETURNING post_id",
                            (post_id,)).fetchone(), "La entrada no existe.")
        conn.execute("DELETE FROM covers WHERE post_id = %s", (post_id,))
