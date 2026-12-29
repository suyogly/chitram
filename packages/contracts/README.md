# Contracts

The HTTP contract is the FastAPI OpenAPI document served at `/openapi.json` and `/docs`.

The React app uses a typed client in `apps/web/src/api`. Later hosted clients should keep the same
paths and tenant header/seam rather than talking to job folders directly.
