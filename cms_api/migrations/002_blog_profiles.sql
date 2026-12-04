ALTER TABLE landing ADD COLUMN blog_id bigint REFERENCES blogs (blog_id) ON DELETE CASCADE;
UPDATE landing SET blog_id = (SELECT min(blog_id) FROM blogs);
ALTER TABLE landing DROP COLUMN singleton;
ALTER TABLE landing ADD UNIQUE (blog_id);
CREATE UNIQUE INDEX landing_legacy_unassigned ON landing ((true)) WHERE blog_id IS NULL;

CREATE TABLE blog_portraits (
    blog_id bigint PRIMARY KEY REFERENCES blogs (blog_id) ON DELETE CASCADE,
    image_data bytea NOT NULL,
    alt text NOT NULL CHECK (char_length(alt) BETWEEN 1 AND 180)
);
