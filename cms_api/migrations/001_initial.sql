CREATE TABLE blogs (
    blog_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (char_length(name) BETWEEN 3 AND 100),
    description text CHECK (char_length(description) <= 300),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE posts (
    post_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    blog_id bigint NOT NULL REFERENCES blogs (blog_id),
    title text NOT NULL CHECK (char_length(title) BETWEEN 5 AND 150),
    slug text NOT NULL CHECK (char_length(slug) <= 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    content text NOT NULL CHECK (length(btrim(content)) > 0),
    status text NOT NULL DEFAULT 'BORRADOR' CHECK (status IN ('BORRADOR', 'LISTO')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (blog_id, slug)
);
CREATE INDEX posts_blog_updated ON posts (blog_id, updated_at DESC, post_id DESC);

CREATE TABLE landing (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    headline text NOT NULL,
    summary text,
    sections jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE covers (
    post_id bigint PRIMARY KEY REFERENCES posts (post_id) ON DELETE CASCADE,
    content_type text NOT NULL CHECK (content_type = 'image/webp'),
    image_data bytea NOT NULL,
    alt text NOT NULL
);

CREATE TABLE sessions (
    token_hash text PRIMARY KEY,
    expires_at timestamptz NOT NULL
);

CREATE TABLE login_attempts (
    client_hash text PRIMARY KEY,
    attempts integer NOT NULL,
    reset_at timestamptz NOT NULL
);

CREATE TABLE builds (
    build_id text PRIMARY KEY,
    blog_id bigint NOT NULL REFERENCES blogs (blog_id),
    snapshot_digest text NOT NULL,
    built_at timestamptz NOT NULL,
    deployment_id text,
    publication_status text CHECK (publication_status IN ('PENDING', 'READY', 'ERROR')),
    public_url text,
    published_at timestamptz
);
