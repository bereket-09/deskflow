# Production deployment notes

## docker compose (supported path)

`docker-compose.yml` + `apps/proxy/Caddyfile.ce` is the production layout: Caddy terminates TLS (automatic certificates),
proxies `/api`, `/auth`, `/static` to the API, `/god-mode` to admin, everything else to web.

Checklist before going live:

- `apps/api/.env`: set a real `SECRET_KEY` (the API refuses the example keys), `DEBUG=0`, `WEB_URL`, `CORS_ALLOWED_ORIGINS`
  with `https://` origins. With https URLs the session and CSRF cookies are `Secure` and HSTS (1 year) is sent
  automatically; set `SECURE_HSTS_SECONDS=0` to turn HSTS off.
- `NUM_PROXIES=1` so rate limits see the real client IP behind Caddy. Rate limits: sign-in
  `AUTHENTICATION_RATE_LIMIT` (default 10/minute/IP), anonymous API `API_ANON_RATE_LIMIT` (30/minute), signed-in users
  `API_USER_RATE_LIMIT` (1500/minute), API keys `API_KEY_RATE_LIMIT` (60/minute).
- Email: set SMTP in god-mode (Email). Do not point production at Mailpit (the Mailpit env vars exist only in
  `docker-compose-local.yml`).
- Postgres WAL archiving and the daily base backup (`backup.md`). Put `/backups` on another disk.
- Postgres/Redis/RabbitMQ/MinIO ports must not be published to the internet (only 80/443 on Caddy).
- Do not seed or load-test against production data; use `tools/loadtest/README.md` on a copy.

## Helm / Kubernetes

The chart is in [`deploy/helm/deskflow`](../../deploy/helm/deskflow); its README covers building the images, installing,
managed services and security headers. How the compose services map:

| Compose service          | Kubernetes object                                      | Notes                                                                                     |
| ------------------------ | ------------------------------------------------------ | ----------------------------------------------------------------------------------------- |
| api, worker, beat-worker | Deployment each                                        | same image, different `command`; beat always runs exactly 1 pod (`Recreate`)              |
| migrator                 | Job per release revision                               | not a Helm hook; API and workers wait for migrations themselves                           |
| web, admin, space, live  | Deployment each                                        | stateless; PodDisruptionBudget when replicas > 1                                          |
| plane-db                 | bundled StatefulSet, or managed Postgres (recommended) | enable WAL archiving to object storage; see `backup.md`                                   |
| plane-redis, plane-mq    | bundled StatefulSet, or managed                        | cache and queue only                                                                      |
| plane-minio              | bundled StatefulSet, or an S3 bucket                   | `minio.enabled=false` and the `s3.*` values                                               |
| Caddy                    | Ingress (any controller) + cert-manager                | same route table as `apps/proxy/Caddyfile.ce`; add its security headers at the controller |
