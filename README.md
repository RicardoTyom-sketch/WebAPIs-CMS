# CMS API

API FastAPI que persiste el blog, la landing, las portadas y las sesiones en PostgreSQL. Es el punto de entrada del panel. Coordina Builder, Metrics y la acción de publicación solicitada por el administrador.

La migración de blogs independientes asigna la landing anterior al primer blog existente. Cada blog administra su propia landing en `/api/v1/blogs/{blog_id}/landing` y su retrato en `/api/v1/blogs/{blog_id}/portrait`. La ruta histórica `/api/v1/landing` sigue disponible para el primer blog.

## Desarrollo

Crea un entorno virtual Python 3.12 e instala `requirements.txt`. Configura las variables de `.env.example` en tu entorno y una base PostgreSQL accesible. Genera el hash inicial con `python -m cms_api hash-password`, aplica `python -m cms_api migrate` y arranca `python -m uvicorn cms_api.main:app --host 127.0.0.1 --port 8000`.

La cookie usa HttpOnly, SameSite Lax, caducidad y Secure en el origen HTTPS. El navegador debe enviar `X-CSRF-Token` en escrituras. El token de servicio compartido se mantiene fuera del frontend y del sitio estático.

- Swagger local en [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).
- [OpenAPI para importar](docs/openapi.json).
- El [contrato API-First](docs/API-FIRST.md) cubre los tres servicios.
- [Configuración EC2](deploy/ec2/README.md).
- `PUBLICATION_MODE=disabled` es el valor predeterminado. `local` habilita una demostración por build en loopback. `vercel` requiere HTTPS y credenciales del proyecto público.
