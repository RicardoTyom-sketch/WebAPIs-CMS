from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Status = Literal["BORRADOR", "LISTO"]
Slug = Annotated[str, StringConstraints(max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
BuildID = Annotated[str, StringConstraints(pattern=r"^build-[0-9a-f]{8}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class BlogInput(Input):
    name: str = Field(min_length=3, max_length=100)
    description: str | None = Field(default=None, max_length=300)


class Blog(BlogInput):
    blog_id: int
    created_at: datetime
    portrait_alt: str | None = None


class PostInput(Input):
    title: str = Field(min_length=5, max_length=150)
    slug: Slug
    content: str = Field(min_length=1, max_length=200_000)

    @field_validator("content", mode="wrap")
    @classmethod
    def preserve_markdown(cls, value, handler):
        result = handler(value)
        if isinstance(value, str) and len(value) > 200_000:
            raise ValueError("El contenido supera 200 000 caracteres.")
        return value if isinstance(value, str) else result


class PostCreated(BaseModel):
    post_id: int
    blog_id: int
    title: str
    slug: Slug
    status: Status
    created_at: datetime


class PostSummary(BaseModel):
    post_id: int
    title: str
    slug: Slug
    status: Status
    updated_at: datetime


class Post(PostCreated, PostSummary):
    content: str
    cover_alt: str | None = None


class PostList(BaseModel):
    items: list[PostSummary]
    total: int


class StatusChange(BaseModel):
    post_id: int
    status: Status
    updated_at: datetime


class Section(Input):
    title: str = Field(min_length=1, max_length=150)
    content: str = Field(min_length=1, max_length=20_000)
    order: int = Field(ge=1)


class LandingInput(Input):
    headline: str = Field(min_length=5, max_length=120)
    summary: str | None = Field(default=None, max_length=300)
    sections: list[Section] = Field(max_length=30)

    @model_validator(mode="after")
    def unique_orders(self):
        if len({section.order for section in self.sections}) != len(self.sections):
            raise ValueError("Las secciones deben tener órdenes distintos.")
        return self


class Landing(LandingInput):
    updated_at: datetime


class LegacyLandingInput(LandingInput):
    sections: list[Section] = Field(min_length=1, max_length=30)


class Build(BaseModel):
    build_id: BuildID
    built_at: datetime
    preview_url: str


class Publication(BaseModel):
    build_id: BuildID
    status: Literal["PENDING", "READY", "ERROR"]
    public_url: str | None = None
    published_at: datetime | None = None


class Metrics(BaseModel):
    blog_id: int = Field(ge=1)
    views_total: int = Field(ge=0)
    unique_visitors: int = Field(ge=0)

    @model_validator(mode="after")
    def consistent_counts(self):
        if self.unique_visitors > self.views_total:
            raise ValueError("Los visitantes únicos no pueden superar las visitas.")
        return self


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


class Session(BaseModel):
    username: str
    csrf_token: str


class Cover(BaseModel):
    alt: str
