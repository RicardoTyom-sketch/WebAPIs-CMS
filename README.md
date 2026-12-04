# WebAPIs CMS

API de administración de blogs, perfiles, secciones, publicaciones e imágenes. Gestiona las sesiones del panel, solicita a Builder las vistas previas y coordina la publicación y la consulta de métricas.

## Instalación local

Requisitos: Python 3.12, PostgreSQL y una base con un usuario con permisos para aplicar las migraciones. Desde la raíz del repositorio, en Bash:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m cms_api hash-password
```

Configura `.env` con el hash generado, entre comillas simples para conservar sus signos de dólar. Luego ejecuta:

```bash
set -a
source ./.env
set +a
python -m cms_api migrate
python -m uvicorn cms_api.main:app --host 127.0.0.1 --port 8000
```

[Swagger local](http://127.0.0.1:8000/docs) · [OpenAPI](docs/openapi.json) · [API-First](docs/API-FIRST.md)

## Variables de entorno

- `DATABASE_URL`, `ADMIN_USERNAME` y `ADMIN_PASSWORD_HASH` configuran PostgreSQL y el acceso al panel.
- `PANEL_ORIGIN` debe coincidir con el origen del panel. En local es `http://127.0.0.1:5173`.
- `BUILDER_API_URL` y `METRICS_API_URL` apuntan a los servicios vecinos. Comparte `SERVICE_TOKEN` entre las tres APIs.
- `PUBLICATION_MODE` admite `disabled`, `local` y `vercel`. Para publicación local configura `PUBLICATION_DIR` y `LOCAL_PUBLIC_ORIGIN`. Para Vercel configura `VERCEL_ACCESS_TOKEN` y el destino mediante `VERCEL_PROJECT_ID` y `VERCEL_PROJECT_NAME` o `VERCEL_PROJECTS_BY_BLOG`. Usa `VERCEL_TEAM_ID` si aplica.

## Despliegue y comunicación

El panel se comunica con el CMS mediante un proxy del mismo origen para conservar la sesión y la protección CSRF. El CMS solicita la generación a Builder y consulta Metrics mediante GraphQL. En EC2, sirve el CMS por HTTPS, conserva PostgreSQL en red privada y guarda las credenciales en el servidor. [Plantillas de EC2](deploy/ec2/)
