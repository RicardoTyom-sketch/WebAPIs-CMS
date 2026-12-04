# Diseño API-First · Blog personal y profesional

El contrato base es el CMS sencillo. Las 19 operaciones de referencia son 14 de CMS, tres de Builder y dos de Metrics. La implementación conserva esas operaciones y agrega las extensiones necesarias para sesión, portada, descubrimiento de blog, vista previa mediada y despliegue explícito. Los 23 endpoints originales siguen sin confirmar. Core v1 queda como referencia de un diseño de plantillas y revisión editorial.

## 1. Contexto y objetivo

| Servicio | Propósito | Consumidores y límites |
|---|---|---|
| CMS | Administrar blog, entradas y landing en PostgreSQL. Coordinar la generación, la vista previa, la publicación y la consulta analítica. | El panel es el consumidor administrativo. Builder genera el contenido y Metrics calcula los agregados. |
| Builder | Recibir una instantánea y producir un sitio estático versionado con Astro. | CMS autenticado. Entrega HTML, recursos y ZIP. Cada artefacto contiene una sola instantánea. |
| Metrics | Registrar visitas en MongoDB y calcular visitas totales y visitantes únicos. | El sitio público registra visitas. El CMS consulta por GraphQL. Cada servicio conserva sus propios datos. |

El flujo del profesor separa generación, revisión y «Subir». El CMS retransmite el resultado de Builder al panel. La publicación se pidió explícitamente desde el panel y se ejecuta en el servidor del CMS. El registrador de visitas del sitio público corre de forma independiente de la generación.

## 2. Glosario del dominio

| Entidad | Identificador | Dueño |
|---|---|---|
| Blog | `blog_id`, numérico | CMS |
| Entrada | `post_id`, numérico | CMS |
| Landing | Una por `blog_id` en `/blogs/{blog_id}/landing` | CMS |
| Sección | `order`, posición dentro de la landing | CMS |
| Fotografía de perfil | `blog_id`, binario WebP y texto alternativo | CMS |
| Portada | `post_id`, una imagen opcional | CMS |
| Build | `build_id`, versión inmutable del sitio | Builder |
| Publicación | Par `blog_id`, `build_id` | CMS |
| Visita | `visit_id`, ObjectId en texto | Metrics |
| Visitante | `visitor_id`, código aleatorio del navegador | Sitio público |
| Agregado analítico | Blog y rango inclusivo | Metrics |
| Sesión | Cookie opaca y hash del lado servidor | CMS |

## 3. Modelo e invariantes

- Un blog tiene muchas entradas. `blog_id` de la entrada es inmutable y `slug` es único dentro del blog. Crear produce `BORRADOR`. Las transiciones explícitas llevan a `LISTO` o devuelven a `BORRADOR`. Editar conserva el estado.
- La landing es independiente por blog. Requiere titular y admite de 0 a 30 secciones con órdenes únicos. El CMS guarda las secciones en orden. El acceso histórico `/landing` conserva su contrato y resuelve la landing del primer blog.
- Una foto de perfil pertenece a un solo blog y se redimensiona y codifica como WebP. La instantánea incluye solo la foto, secciones, entradas listas e imágenes de ese blog. Cambiar su nombre, descripción, foto o contenido público invalida una vista previa anterior pendiente de subir.
- El build recibe una instantánea completa. Contiene solo entradas `LISTO` y cada portada vigente. Un build tiene un directorio inmutable identificado por `build_id`. El Builder conserva cinco por defecto y serializa la generación por proceso. El CMS guarda el hash de la instantánea para bloquear la subida de contenido obsoleto.
- La publicación local copia el mismo ZIP que se revisó y confirma `READY`. En Vercel la solicitud se registra como `PENDING` hasta confirmar `READY` o `ERROR`. Repetir la solicitud de una versión pendiente o publicada reutiliza su registro.
- Las visitas se añaden y conservan la hora asignada por el servidor. El conteo agrupa por identificadores de visitante. Los únicos son como máximo iguales a las visitas. En un periodo vacío ambos valores son cero.
- La imposición de un enlace de portada interno permite entregar el archivo dentro del artefacto. Se valida y normaliza la imagen a WebP y se requiere texto alternativo.

## 4. Diccionario de datos

`!` obligatorio, `?` opcional, `#` generado por sistema, `@` inmutable.

| Campo | Tipo y regla | Ejemplo |
|---|---|---|
| `blog_id`, `post_id` | Entero positivo `!#@` | `1` |
| `name`, `description` | Nombre de 3 a 100 caracteres `!`, descripción hasta 300 `?` | `Mi bitácora` |
| `title` | Texto de 5 a 150 caracteres `!` | `Mi primer proyecto` |
| `slug` | Minúsculas, números y guiones internos, hasta 100 `!` | `mi-primer-proyecto` |
| `content` | Markdown, hasta 200 000 caracteres en entradas y 20 000 por sección `!` | `## Aprendizaje` |
| `status` | `BORRADOR` o `LISTO` `!#` | `LISTO` |
| `headline`, `summary` | Titular de 5 a 120 caracteres `!`, resumen hasta 300 `?` | `Blog profesional` |
| `sections` | Lista de hasta 30 objetos de título, contenido y `order` entero positivo `!` | `order: 1` |
| `portrait`, `portrait_alt` | Imagen de perfil opcional en WebP base64 en la instantánea. Texto alternativo en la respuesta administrativa. | `Fotografía del autor` |
| `cover` | Portada opcional, JPEG/PNG/WebP hasta 4 MB antes de normalizar. Snapshot interno como WebP base64 y `alt`. | `alt: Diagrama de mi proyecto` |
| `build_id`, `built_at` | `build-` más ocho hexadecimales `!#@`, instante UTC `!#@` | `build-3f9a12cd` |
| `preview_url` | Ruta de vista previa en el CMS `!#` | `/api/v1/builds/build-3f9a12cd/preview/` |
| `created_at`, `updated_at`, `published_at`, `visited_at` | ISO 8601 UTC `#`. `published_at` aparece al confirmar la publicación. | `2026-12-03T17:00:00Z` |
| `date_from`, `date_to` | Fecha AAAA-MM-DD, extremos inclusivos UTC `?` | `2026-12-03` |
| `page_path`, `visitor_id` | Ruta del sitio hasta 200. Identificador de 8–64 letras, dígitos y guiones. | `/blog/mi-primer-proyecto/` |
| `views_total`, `unique_visitors` | Enteros no negativos, calculados `!#` | `3`, `2` |
| `limit`, `offset` | Paginación. Límite 1–100, por defecto 20. Desplazamiento no negativo, por defecto 0. | `20`, `0` |

## 5. Contratos de operación

Prefijo REST `/api/v1`. Las escrituras administrativas requieren sesión y `X-CSRF-Token`. Las lecturas administrativas requieren sesión. Las operaciones privadas del Builder y GraphQL requieren `Authorization: Bearer`. FastAPI publica los detalles REST en `/openapi.json` y Swagger en `/docs`.

| Servicio | Método y ruta | Entrada → salida | Errores de dominio u operación |
|---|---|---|---|
| CMS | POST `/blogs` | Nombre y descripción opcional → blog, 201 | 409 nombre duplicado, 422 validación |
| CMS | GET `/blogs/{blog_id}` | ID → blog, 200 | 404 |
| CMS | PUT `/blogs/{blog_id}` | Nombre y descripción → blog, 200 | 404, 409, 422 |
| CMS | POST `/blogs/{blog_id}/posts` | Título, slug, Markdown → ID, datos y estado borrador, 201 | 404, 409 slug duplicado, 422 |
| CMS | GET `/blogs/{blog_id}/posts` | Estado, límite y desplazamiento opcionales → `items`, `total`, 200 | 404, 422 |
| CMS | GET `/posts/{post_id}` | ID → detalle, 200 | 404 |
| CMS | PUT `/posts/{post_id}` | Título, slug y contenido → resumen actualizado, 200 | 404, 409, 422 |
| CMS | POST `/posts/{post_id}/mark-ready` | ID → estado listo, 200 | 404, 409 |
| CMS | POST `/posts/{post_id}/back-to-draft` | ID → estado borrador, 200 | 404, 409 |
| CMS | DELETE `/posts/{post_id}` | ID → respuesta vacía, 204 | 404 |
| CMS | GET `/landing` | Compatibilidad con el primer blog → landing, 200 | 404 |
| CMS | PUT `/landing` | Titular, resumen y al menos una sección, compatibilidad con el primer blog → landing, 200 | 422 |
| CMS | POST `/blogs/{blog_id}/build` | ID → build, fecha y URL de vista previa, 200 | 404, 409 sin contenido, 413 tamaño, 502, 504 a 60 s |
| CMS | GET `/blogs/{blog_id}/metrics` | Fechas opcionales → totales, 200 | 404, 422 rango, 502, 504 a 15 s |
| Builder | POST `/builds` | Instantánea de landing y entradas → metadatos, 201 | 409 ocupado, 411 longitud, 413 tamaño, 422, 500 Astro |
| Builder | GET `/builds/{build_id}/preview/{page_path}` | ID y ruta opcional → HTML o recurso, 200 | 404 |
| Builder | GET `/builds/{build_id}/archive` | ID → ZIP, 200 | 404 |
| Metrics | POST `/graphql` | Consulta `metricas(blogId, desde?, hasta?)` → `blogId`, `visitas`, `visitantesUnicos` | Errores de consulta en `errors`, autenticación HTTP 401 |
| Metrics | POST `/visits` | ID, ruta y visitante → `visit_id` y UTC, 201 | 403 origen, 411 longitud, 413 tamaño, 422, 429 límite |

Extensiones del CMS.

| Operación | Propósito |
|---|---|
| GET `/blogs` | Descubrir blogs al entrar al panel. |
| GET, PUT `/blogs/{blog_id}/landing` | Obtener o guardar la presentación y las secciones del blog activo. 404 cuando el blog o la landing consultada no existe. 422 por datos o secciones inválidas. |
| GET, PUT, DELETE `/blogs/{blog_id}/portrait` | Consultar, reemplazar o quitar la fotografía de perfil. El PUT recibe JPEG, PNG o WebP de hasta 4 MB y el parámetro `alt`. La respuesta de consulta es WebP. |
| GET `/blogs/{blog_id}/publication` | Obtener la última versión publicada del blog. 404 si todavía no tiene una publicación. |
| POST `/auth/login`, GET `/auth/session`, POST `/auth/logout` | Crear, recuperar y cerrar sesión. Login devuelve `username` y `csrf_token`. El servidor guarda un hash del token y vence la sesión en ocho horas. |
| PUT, GET, DELETE `/posts/{post_id}/cover` | Subir binario con parámetro `alt`, descargar WebP o quitar portada. Códigos 200, 204, 404, 413, 415, 422 según operación. |
| GET `/builds/{build_id}/preview/{page_path}` | Retransmitir el artefacto privado al iframe con scripts bloqueados. |
| POST `/blogs/{blog_id}/builds/{build_id}/publish` | Publicar la versión revisada. Responde 200 o 202 con el estado. Bloquea un build obsoleto con 409. |
| GET `/blogs/{blog_id}/builds/{build_id}/publication` | Verificar el estado de la publicación y obtener la URL cuando esté lista. |

Ejemplo de creación de entrada.

```json
{"title":"Mi primer proyecto","slug":"mi-primer-proyecto","content":"## Aprendizaje\nNotas del proyecto."}
```

Ejemplo de consulta exclusiva del CMS a Metrics.

```graphql
query {
  metricas(blogId: 1, desde: "2026-12-03", hasta: "2026-12-03") {
    blogId
    visitas
    visitantesUnicos
  }
}
```

Las escrituras editoriales con `PUT` reemplazan los campos indicados. Repetir una transición devuelve 409. Repetir una generación exitosa crea un build nuevo, sin disparar «Subir». Metrics acepta que una captura reenviada se cuente como una visita adicional. El CMS comprueba los errores GraphQL tanto con HTTP 200 como ante fallas de transporte.

## 6. Tabla de relevo y priorización

| Prioridad | Vecino | Obligación y aceptación |
|---|---|---|
| 1 · Productor | CMS → Builder | Proveer instantánea del blog seleccionado con su nombre, descripción, landing, retrato y únicamente entradas listas y sus portadas. |
| 1 · Productor | Sitio público → Metrics | Enviar captura desde el origen público autorizado con código anónimo. La vista previa queda fuera de la captura. |
| 2 · Apoyo | Builder → CMS | Ejecutar Astro con tope de 50 s, responder antes de 60 s, entregar artefacto para vista previa y publicación. |
| 2 · Apoyo | Metrics → CMS | Resolver GraphQL por blog y rango en el presupuesto de 15 s. Traducir `errors` a una falla de servicio en el CMS. |
| 2 · Apoyo | CMS → Vercel | Subir los archivos del build revisado tras la acción del administrador. Confirmar despliegue antes de mostrar su enlace. |
| 3 · Consumidor | Panel → CMS | Administrar sus tareas por REST, mostrar errores comprensibles y mantener la vista previa separada de la subida. |

El proyecto usa FastAPI y Pydantic para los contratos REST, PostgreSQL para contenido y sesiones, Astro para el artefacto y Strawberry/MongoDB para analíticas. La autenticación inicial contempla una cuenta administrativa configurada por entorno. La protección de HTTPS opera en el origen del panel. EC2 y Vercel tienen configuración de referencia y se validan en un despliegue autorizado.
