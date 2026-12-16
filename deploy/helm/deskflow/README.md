# Deskflow Helm chart

Runs Deskflow on Kubernetes: the web app, admin (`/god-mode`), customer portal (`/spaces`), live editing
server, API, background worker, scheduler and a migration job, behind one Ingress on one hostname.
Postgres, Redis, RabbitMQ and MinIO come bundled for a quick start and can each be swapped for a managed
service.

## 1. Build and push the images

No public images are published yet. Build them from the repository root and push them to your registry:

```bash
REG=ghcr.io/your-org TAG=1.5.1
docker build -f apps/web/Dockerfile.web     -t $REG/deskflow-web:$TAG .
docker build -f apps/admin/Dockerfile.admin -t $REG/deskflow-admin:$TAG .
docker build -f apps/space/Dockerfile.space -t $REG/deskflow-space:$TAG .
docker build -f apps/live/Dockerfile.live   -t $REG/deskflow-live:$TAG .
docker build -f apps/api/Dockerfile.api     -t $REG/deskflow-backend:$TAG apps/api
for i in web admin space live backend; do docker push $REG/deskflow-$i:$TAG; done
```

The front-end images use same-origin URLs by default, so one image set works for any hostname.

## 2. Install

```bash
helm install deskflow deploy/helm/deskflow -n deskflow --create-namespace \
  --set host=deskflow.example.com \
  --set image.registry=ghcr.io/your-org \
  --set ingress.className=nginx \
  --set-string ingress.annotations."cert-manager\.io/cluster-issuer"=letsencrypt \
  --set-string ingress.annotations."nginx\.ingress\.kubernetes\.io/proxy-body-size"=10m
```

Then open `https://deskflow.example.com/god-mode/` to set up the instance admin.

Secrets (`SECRET_KEY`, the live server key, database, queue and storage passwords) are generated on the
first install and reused on every upgrade. The Secret is kept on `helm uninstall`, so a reinstall talks to
the same database.

## 3. Production: managed services

Turn off what you replace and point the chart at it:

```yaml
postgresql: { enabled: false }
externalDatabase:
  url: postgresql://deskflow:PASSWORD@db.internal:5432/deskflow?sslmode=require
redis: { enabled: false }
externalRedis: { url: rediss://cache.internal:6379/0 }
rabbitmq: { enabled: false }
externalRabbitmq: { host: mq.internal, username: deskflow, password: PASSWORD, vhost: deskflow }
minio: { enabled: false }
s3: { bucket: deskflow-uploads, region: eu-west-1, accessKeyId: AKIA..., secretAccessKey: ... }
```

Prefer `secrets.existingSecret` (for example from External Secrets or Sealed Secrets) over passwords in
values. The Secret must hold: `SECRET_KEY`, `LIVE_SERVER_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`,
`AMQP_URL`, and `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` unless the pods get S3 access another way.

Back up Postgres with WAL archiving (see `docs/ops/backup.md`).

## How it fits together

| Path                       | Service                      |
| -------------------------- | ---------------------------- |
| `/`                        | web                          |
| `/god-mode`                | admin                        |
| `/spaces`                  | space (customer portal)      |
| `/live`                    | live (real-time editing)     |
| `/api`, `/auth`, `/static` | api                          |
| `/<bucket>`                | minio (bundled storage only) |

- **Migrations** run in a Job named after the release revision. The API and workers wait for migrations
  before they start, so an upgrade never serves the new code on the old schema. (It is not a Helm hook:
  a pre-install hook would wait forever for the bundled Postgres, which Helm creates after hooks.)
- **beat** (the scheduler) always runs exactly one pod and is replaced with `Recreate`, so periodic tasks
  never run twice.
- Components with more than one replica get a PodDisruptionBudget (`podDisruptionBudget.minAvailable`).
- Pods restart when the ConfigMap or Secret changes (checksum annotation).

## Security headers

The Caddy proxy in Docker Compose adds HSTS, `X-Content-Type-Options`, `Referrer-Policy`,
`Permissions-Policy` and a `frame-ancestors` CSP. Add the same at your ingress controller; for
ingress-nginx, set them in the controller ConfigMap (`add-headers`) rather than per-Ingress snippets.

## Check the chart

```bash
helm lint deploy/helm/deskflow --set host=deskflow.example.com
helm template t deploy/helm/deskflow --set host=deskflow.example.com | kubeconform -strict -summary
```
