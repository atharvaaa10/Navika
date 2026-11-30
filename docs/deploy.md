# FolioPilot Production Deployment Guide

This guide covers building, running, backing up, updating, and rolling back FolioPilot on a single small Linux VM (AWS EC2 or any VPS) using Docker Compose and Caddy.

---

## 1. Architecture

```text
Internet Clients (HTTPS 443 / HTTP->HTTPS 80)
          │
          ▼
   ┌───────────────┐
   │     caddy     │  Only container publishing host ports 80 & 443
   │  (Let's Enc.) │  Security headers, gzip, 11 MB request_body cap
   └───────┬───────┘
           │  (edge network — same origin)
     ┌─────┴───────────────┐
     │                     │
     ▼ /api/*              ▼ /*
┌─────────┐           ┌─────────┐
│   api   │           │   web   │  Next.js standalone (non-root)
│ :8000   │           │ :3000   │  NEXT_PUBLIC_API_URL baked at build
└────┬────┘           └─────────┘
     │
     │  edge + internal networks
     ├───────────────┬───────────────┐
     ▼               ▼               │
┌─────────┐     ┌─────────┐          │
│ worker  │     │  beat   │          │
└────┬────┘     └────┬────┘          │
     │               │               │
     └───────┬───────┴───────────────┘
             │  internal network (`internal: true` — NO internet, NO host ports)
       ┌─────┴─────┐
       ▼           ▼
   ┌───────┐   ┌────────┐
   │  db   │   │ redis  │
   │ pg16  │   │ aof+pw │
   └───────┘   └────────┘
```

- **Single origin**: Caddy terminates TLS and proxies `/api/*` to `api:8000` and all other paths to `web:3000`, so `fp_refresh` (`HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth`) stays first-party.
- **No dev mounts or ports**: `docker-compose.prod.yml` exposes zero host ports on `db`, `redis`, `api`, `worker`, `beat`, or `web`, and mounts no source code.
- **Container hardening**: All application images run as non-root (`foliopilot` uid `10001` for `api`/`worker`/`beat`, `node` for `web`). `api`, `worker`, `beat`, `web`, `redis`, and `caddy` run with `read_only: true` plus `tmpfs: /tmp` (Caddy also mounts `caddy_data:/data` and `caddy_config:/config`, Beat stores its schedule at `/tmp/celerybeat-schedule`).
- **Build-time frontend URL**: `NEXT_PUBLIC_API_URL` is baked into client JavaScript bundles at `docker build` time (`apps/web/Dockerfile`). Changing your domain requires rebuilding the `web` image (or configuring `vars.NEXT_PUBLIC_API_URL` before running the CI build).

---

## 2. Prerequisites & Costs

- A Linux VM (Ubuntu 24.04 LTS or Debian 12 recommended) with Docker Engine and Docker Compose v2 plugin installed.
- A domain name whose DNS `A` record points to the VM's public IPv4 address (required for Caddy automatic Let's Encrypt HTTPS).
- **Cost note**: Infrastructure costs depend on the VM/instance size, root/data disk storage, outbound data transfer, snapshot storage, and any external LLM, embedding, or SMTP providers you choose to configure. Always check current AWS (or VPS) pricing calculators and free-tier terms directly before provisioning.

---

## 3. Single-VM Setup Step by Step

### A. Firewall & Security Group
1. Inbound rules:
   - `80/tcp` from `0.0.0.0/0` (HTTP redirect & ACME challenges)
   - `443/tcp` from `0.0.0.0/0` (HTTPS traffic to Caddy)
   - `22/tcp` restricted **strictly to your own IP / CIDR** (`x.x.x.x/32`, never `0.0.0.0/0`)
2. Also enable UFW on the host if available (`ufw allow 80,443/tcp`, `ufw allow from <YOUR_IP> to any port 22`, `ufw enable`).

### B. Install Docker & Clone Files
```bash
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-plugin
sudo usermod -aG docker "$USER"
# Log out and back in, then prepare deployment directory:
sudo mkdir -p /opt/foliopilot && sudo chown "$USER":"$USER" /opt/foliopilot
cd /opt/foliopilot
```
Copy `docker-compose.prod.yml`, `deploy/caddy/Caddyfile`, `scripts/backup.sh`, `scripts/restore.sh`, and `.env.prod.example` into `/opt/foliopilot`. Make scripts executable:
```bash
chmod +x scripts/backup.sh scripts/restore.sh
```

### C. Configure Production Environment
```bash
cp .env.prod.example .env
chmod 600 .env
```
Generate unique `>= 32` character random secrets for `JWT_SECRET`, `WEBHOOK_SIGNING_KEY`, `POSTGRES_PASSWORD`, and `REDIS_PASSWORD`:
```bash
openssl rand -hex 32
```
Edit `.env` (`DOMAIN`, `IMAGE_PREFIX`, `TAG`, `CORS_ORIGINS=https://your.domain`, `NEXT_PUBLIC_API_URL=https://your.domain`, `TRUST_PROXY_HEADERS=true`, and your generated secrets). Leave `LLM_*`, `EMBEDDING_*`, and `EMAIL_*` empty if not needed yet.

### D. First Deploy, Config Check & Migrations
If pulling from GHCR, authenticate first (`docker login ghcr.io`).
```bash
docker compose -f docker-compose.prod.yml --env-file .env pull

# Run fail-fast production configuration check (prints only setting names & errors, never values):
docker compose -f docker-compose.prod.yml --env-file .env run --rm --no-deps api python -m app.cli check-config

# Start database and Redis, run migrations, then bring up the full stack:
docker compose -f docker-compose.prod.yml --env-file .env up -d db redis
docker compose -f docker-compose.prod.yml --env-file .env run --rm api alembic upgrade head
docker compose -f docker-compose.prod.yml --env-file .env up -d
```

### E. Verify Health
```bash
docker compose -f docker-compose.prod.yml --env-file .env ps
curl -fsS -I "https://${DOMAIN}/api/v1/health/ready"
# Confirm interactive OpenAPI docs remain disabled (HTTP 404):
curl -s -o /dev/null -w "%{http_code}\n" "https://${DOMAIN}/docs"
```

---

## 4. Backups, Retention & Restore

### Daily Backups
`scripts/backup.sh` takes a custom-format PostgreSQL dump (`pg_dump -Fc`) plus SHA-256 checksum, prunes dumps older than `BACKUP_KEEP_DAYS` (default `14`), and optionally uploads to S3 only when **both** `BACKUP_S3_URI` is set and the `aws` CLI is installed.

#### Option 1: Host Cron
```cron
30 2 * * * cd /opt/foliopilot && BACKUP_DIR=/var/backups/foliopilot ./scripts/backup.sh >> /var/log/foliopilot-backup.log 2>&1
```

#### Option 2: Systemd Service & Timer

`/etc/systemd/system/foliopilot-backup.service`:
```ini
[Unit]
Description=FolioPilot PostgreSQL Backup
Requires=docker.service
After=docker.service

[Service]
Type=oneshot
WorkingDirectory=/opt/foliopilot
Environment=BACKUP_DIR=/var/backups/foliopilot
Environment=BACKUP_KEEP_DAYS=14
ExecStart=/opt/foliopilot/scripts/backup.sh
```

`/etc/systemd/system/foliopilot-backup.timer`:
```ini
[Unit]
Description=Daily FolioPilot PostgreSQL Backup

[Timer]
OnCalendar=*-*-* 02:30:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
```
Enable via `sudo systemctl daemon-reload && sudo systemctl enable --now foliopilot-backup.timer`.

### Safe Restore Verification
`scripts/restore.sh` restores into a **new verification database** by default and refuses to overwrite `POSTGRES_DB` unless `--confirm-overwrite` is explicitly passed:
```bash
# Verify dump integrity into a temporary verification DB:
./scripts/restore.sh /var/backups/foliopilot/foliopilot_20261130T023000Z.dump --target-db foliopilot_verify

# Explicit live overwrite (stop api/worker/beat first):
./scripts/restore.sh /var/backups/foliopilot/foliopilot_20261130T023000Z.dump --target-db "$POSTGRES_DB" --confirm-overwrite
```

---

## 5. CI/CD, Dependency Audits & Rollback

- **CI gate ([ci.yml](file:///e:/USER/Projects/FolioPilot/.github/workflows/ci.yml))**: Runs Ruff lint/format, `mypy app`, Alembic upgrade, `pytest`, deterministic `app.evals ci`, and frontend `lint`/`typecheck`/`vitest`/`next build`.
- **Advisory dependency audits**: `uvx pip-audit` (exported production deps) and `npm audit --omit=dev` run in CI with `continue-on-error: true` and upload JSON reports as build artifacts (`pip-audit-report`, `npm-audit-report`). **These checks are advisory**; review uploaded reports periodically.
- **Image builds**: On `main` pushes and `v*` tags after CI passes, GitHub Actions builds and pushes `ghcr.io/<owner>/foliopilot/api` and `ghcr.io/<owner>/foliopilot/web` with Buildx GHA cache.
- **Manual Deploy ([deploy.yml](file:///e:/USER/Projects/FolioPilot/.github/workflows/deploy.yml))**: Trigger `workflow_dispatch` with `image_tag` using repository secrets (`DEPLOY_SSH_KEY`, `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_KNOWN_HOSTS`). It runs `backup.sh`, pulls `TAG`, migrates `alembic upgrade head`, starts services, and polls `/api/v1/health/ready` until healthy.
- **Rollback**: Redeploy the previous known-good image tag via `workflow_dispatch` or `TAG=<prev_sha> docker compose -f docker-compose.prod.yml --env-file .env up -d`. **Database schema downgrades are NOT automatic** — always inspect Alembic changes or restore from the pre-deploy `.dump` backup explicitly before rolling back across schema-changing releases.

---

## 6. Managed Alternatives (AWS RDS & ElastiCache)

If migrating off self-hosted `db` / `redis` containers:
1. Override `DATABASE_URL` (pointing to RDS PostgreSQL 16+ with `pgvector` extension enabled) and `REDIS_URL` (using `rediss://` if ElastiCache in-transit encryption is enabled) in `.env`.
2. Remove or scale `db`/`redis` in Compose, and allow `api`/`worker`/`beat` egress to your VPC security group ports `5432` and `6379`.
3. Rely on RDS automated snapshots/PITR in addition to logical `pg_dump` exports if cross-region portability is desired.

---

## 7. "Before You Open It to Others" Checklist

- [ ] **Strong unique secrets**: `JWT_SECRET`, `WEBHOOK_SIGNING_KEY`, `POSTGRES_PASSWORD`, and `REDIS_PASSWORD` generated with `openssl rand -hex 32` (`chmod 600 .env`).
- [ ] **Zero startup warnings**: `python -m app.cli check-config` exits `0`, `ENVIRONMENT=production`, `TRUST_PROXY_HEADERS=true`, `/docs` and `/openapi.json` return `404`.
- [ ] **LLM keys optional**: Leave `LLM_PROVIDER=` and `EMBEDDING_PROVIDER=none` empty unless you explicitly want AI assistant / RAG enabled.
- [ ] **Rate limits active**: Redis-backed limits cover auth, imports, analytics, alerts, and AI endpoints.
- [ ] **Email caveat**: Self-registration does not verify email address ownership; leave `EMAIL_PROVIDER=none` unless users are trusted or email verification/bounce handling is added.
- [ ] **Factsheet privacy**: Upload **public fund factsheets only** when RAG is enabled — retrieved snippets sent to external LLM/embedding endpoints leave your VM.
- [ ] **Log rotation & disk**: Default Compose `json-file` (`10m` x `5` files per container) and cron/systemd backups are enabled and tested with `scripts/restore.sh`.
