# Deployment Guide

[繁體中文](deployment.md) | [English](deployment_en.md)

> Run AskMiao on one host (for example a VM) with the Docker Compose setup in `deploy/`: four containers for PostgreSQL, the backend, nginx serving the frontend, and SearXNG for web search. To develop or try it on your own computer, see [README: Quick Start](../README_en.md#quick-start); every setting is described in the [configuration reference](configuration_en.md).

## Contents

- [Architecture](#architecture)
- [Requirements](#requirements)
- [Deployment steps](#deployment-steps)
- [Serving over HTTPS](#serving-over-https)
- [Data and backups](#data-and-backups)
- [Updating to a new release](#updating-to-a-new-release)
- [Common commands](#common-commands)

## Architecture

| Service | Image | Role |
|---|---|---|
| `postgres` | `postgres:17.12` | The `chatbot` database. When the volume is first initialized it runs `backend/init.sql` (creates the tables) and then `backend/init-app-role.sh` (creates the non-superuser `POSTGRES_APP_USER` the backend connects as). No port is published to the host |
| `backend` | `deploy/Dockerfile.backend` (`python:3.12-slim` with the CPU build of PyTorch and `tzdata`) | The FastAPI backend, running as the `askmiao` account (uid 1000) in the `Asia/Taipei` time zone, which the research assistant uses to tell the current date and time. It starts after the `postgres` health check passes; the first start downloads the embedding and reranker models, so its health check (`GET /health`) allows 180 seconds before failures count |
| `searxng` | `searxng/searxng:2026.12.3-44427d4a8` | The SearXNG behind the backend's `web_search`. Its settings file `deploy/searxng/settings.yml` is mounted read-only, its secret comes from `SEARXNG_SECRET`, and it serves JSON only. No port is published to the host; searches reach the search engines from the host's public IP |
| `web` | `deploy/Dockerfile.frontend` (built with `oven/bun:1`, served by `nginx:1.30-alpine`) | Serves the frontend build and reverse-proxies `/api/` to `backend:8001`. The only service published to the host, on `WEB_PORT` |

The time zone of `postgres` and `backend` comes from `TZ` in `deploy/docker-compose.yml`; if your users are in another time zone, change both to the local IANA time zone name.

The four containers share the compose network `askmiao-net` (subnet `NETWORK_SUBNET`), and `web` always uses `WEB_CONTAINER_IP`. `deploy/nginx.conf` sets how nginx behaves:

- Request bodies may be at most 1 MiB; anything larger gets `413`. Only `/api/chat/send`, `/api/documents/upload`, `/api/skills/upload`, and `/api/skills/upload-folder` accept up to 120 MiB, passed on to the backend as they arrive instead of being stored in the container first. The backend sets the actual limit of each path; see [configuration reference: resource limits](configuration_en.md#resource-limits).
- SSE streams are not buffered, and the read and send timeouts are 900 seconds.
- The access log leaves out query strings, because preview URLs carry a short-lived token. It records at most 512 characters of the path and 256 characters of the User-Agent.
- nginx adds `X-Frame-Options: DENY` to the frontend pages; for `/api/` the anti-framing headers come from the backend, because the isolated preview of web page files (`/api/chat/files/{file_id}/view`) must be embeddable in an iframe by AskMiao itself.

Each container keeps at most five 10 MB files of its log output and deletes the oldest beyond that. This is set under `x-logging` in `deploy/docker-compose.yml` (the `json-file` logging driver), so the logging settings in the host's `daemon.json` do not apply to these four containers. `postgres` logs a summary of each error but not the SQL statement that caused it, because the statement contains user data.

## Requirements

- Docker Engine with Compose v2 (the `docker compose` command).
- bash and openssl to run `deploy/gen-env.sh`.
- A Linux kernel with Landlock enabled is recommended (the output of `cat /sys/kernel/security/lsm` contains `landlock`), because it isolates the document parsing processes from other files. AskMiao runs without it, but the backend log shows a warning. On Linux on x86-64 and ARM64 the parsing processes cannot use the network, with or without Landlock.
- The first start downloads about 1.2 GB of models into the `backend_data` volume, so the host must reach Hugging Face.
- Model endpoints and keys are not in the configuration file; they are set up as API connections in the UI after startup (step 5 of [Deployment steps](#deployment-steps)).

## Deployment steps

### 1. Get the source

```bash
git clone https://github.com/Scorpio-meow/AskMiao.git
cd AskMiao/deploy
```

### 2. Generate `deploy/.env`

```bash
PUBLIC_ORIGIN=https://askmiao.example.com \
WEB_PORT=127.0.0.1:8080 \
NETWORK_SUBNET=172.31.240.0/24 \
WEB_CONTAINER_IP=172.31.240.10 \
FRONT_PROXY_IP=172.31.240.1 \
BACKEND_MEMORY_LIMIT=6g \
./gen-env.sh
```

This example is for a reverse proxy on the same host that provides HTTPS. Without a reverse proxy in front, serving plain HTTP, use an `http://` address for `PUBLIC_ORIGIN` (for example `http://192.0.2.10:8080`), give only the port for `WEB_PORT` (for example `8080`), and leave out the `FRONT_PROXY_IP` line.

| Variable | Description |
|---|---|
| `PUBLIC_ORIGIN` | The origin (scheme, host, and port) users open AskMiao at in the browser. Written to `ALLOWED_ORIGINS` and `PUBLIC_URL` (the address used in the links of letters once email is turned on); when it starts with `https://`, `COOKIE_SECURE` is set to `true` |
| `WEB_PORT` | The host port mapped to port 80 of the `web` container, for example `8080`. Written as `127.0.0.1:8080`, only the host itself can connect |
| `NETWORK_SUBNET` | The subnet of the compose network. Pick a range that does not overlap the company network, a VPN, or other Docker networks on the host |
| `WEB_CONTAINER_IP` | The fixed IP of the `web` container inside that subnet, written to `FORWARDED_ALLOW_IPS` so the backend trusts the `X-Forwarded-For` header nginx sends |
| `FRONT_PROXY_IP` | The source address the reverse proxy in front uses when it connects to the `web` container. nginx trusts `X-Forwarded-For` and `X-Forwarded-Proto` only from this address. Required when `PUBLIC_ORIGIN` is `https://`; [Serving over HTTPS](#serving-over-https) explains what to fill in. Without a reverse proxy in front the value is empty, but the line must be present in `deploy/.env`, or `docker compose` refuses to start |
| `BACKEND_MEMORY_LIMIT` | The memory limit of the backend container; past it the system ends the container and it restarts. See below for how to estimate it |

For `BACKEND_MEMORY_LIMIT`, take the backend's usual memory use and add 5 GiB for document parsing (two chat attachments at 1 GiB each plus one admin upload at 2 GiB, parsed at the same time, and about 1 GiB for idle and spare parsing processes). Add more in these cases:

- 2 GiB for each further file that admins upload at the same time.
- 1 GiB if OpenAPI specs are imported while documents are being parsed; parsing a spec uses at most that much.
- The attachments themselves, when many people attach large files at the same time: chat requests with attachments held in memory are limited to 512 MiB for the whole site. With the copies made while handling them, that is an estimated 0.7 GiB when all of them are documents, and 1.7 GiB when all of them are images sent to models at the same time.

`gen-env.sh` copies `backend/.env.example` and appends the deployment settings: `HOST=0.0.0.0`, `ENVIRONMENT=production`, `COOKIE_SECURE`, a randomly generated `TOOL_SECRETS_KEY`, `POSTGRES_PASSWORD` and `POSTGRES_APP_PASSWORD`, `POSTGRES_APP_USER=askmiao_app`, a `DATABASE_URL` pointing at `postgres:5432`, `WEB_SEARCH_ENDPOINT` and `SEARXNG_SECRET` for the `searxng` container, and the six values above (`PUBLIC_ORIGIN` as `ALLOWED_ORIGINS` and `PUBLIC_URL`, and `WEB_CONTAINER_IP` also as `FORWARDED_ALLOW_IPS`). Email is off by default (`EMAIL_ENABLED=false`); to use it, see [Turn on email](#6-turn-on-email-optional). Only the owner can read or write the file, and the script refuses to overwrite an existing `deploy/.env`.

The file is both the source of compose variables and the environment of the backend container; `POSTGRES_PASSWORD`, `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD`, and `SEARXNG_SECRET`, which the backend does not need, are set to empty inside the backend container. Other settings (for example `MAX_FILE_SIZE_MB` or `ALLOW_REGISTRATION`) can be edited directly in `deploy/.env`; see the [configuration reference](configuration_en.md) for each one.

> [!IMPORTANT]
> Keep `deploy/.env` safe and separate from the database backups. If `TOOL_SECRETS_KEY` is lost or replaced, stored custom API tool credentials, MCP server credentials, and API connection keys can no longer be decrypted and must be entered again.

### 3. Build and start

```bash
docker compose up -d --build
```

`web` waits until the `backend` health check passes. Downloading the models on the first start takes a few minutes; follow the progress with `docker compose logs -f backend`.

### 4. Create the first admin

```bash
docker compose exec backend python scripts/create_user.py --username admin --email admin@example.com --admin
```

Enter the password twice when prompted. The template's `ALLOW_REGISTRATION=false` disables self-registration; create other accounts with the same command (leave out `--admin` for a regular user), or have an admin add them on the Admin page.

### 5. Set up models and upload documents

Open `PUBLIC_ORIGIN` in the browser and sign in as the admin. Create a connection under "Admin → Shared API connections", then upload documents on the knowledge base page; the steps are the same as in [README: Upload documents and ask](../README_en.md#5-upload-documents-and-ask).

### 6. Turn on email (optional)

To verify email addresses by letter when users register or change their address, you need a mail server (SMTP) that can send mail. Skip this step if you do not need it.

1. Edit `deploy/.env`: set `EMAIL_ENABLED` to `true` and fill in the mail server settings. `gen-env.sh` has already set `PUBLIC_URL` to `PUBLIC_ORIGIN`; a file generated by an earlier release does not have this line, so add it yourself. Put values that contain `$` or `#` in single quotes:

   ```bash
   EMAIL_ENABLED=true
   PUBLIC_URL=https://askmiao.example.com
   SMTP_HOST=smtp.example.com
   SMTP_PORT=587
   SMTP_SECURITY=starttls
   SMTP_USERNAME=askmiao@example.com
   SMTP_PASSWORD='your SMTP password'
   EMAIL_FROM=askmiao@example.com
   ```

2. Apply the settings. If they are incomplete, the backend does not start, and `docker compose logs backend` shows why:

   ```bash
   docker compose up -d
   ```

3. Send a test letter, with your own address:

   ```bash
   docker compose exec backend python scripts/send_test_email.py you@example.com
   ```

The backend container must be able to reach the mail server's port, so make sure the firewalls of the host and the network allow it. Do not set `SMTP_HOST` to `localhost`: inside the container that means the container itself. For each setting, how existing accounts are treated, and the limits, see [configuration reference: sending email](configuration_en.md#sending-email).

## Serving over HTTPS

The `web` container serves plain HTTP. To serve AskMiao over HTTPS, terminate TLS on the host or in a reverse proxy in front of it and forward to `WEB_PORT`:

- Set `PUBLIC_ORIGIN` to the `https://` address users actually open, so the refresh-token cookie is marked `Secure`.
- Set `FRONT_PROXY_IP` to the source address the reverse proxy uses when it connects to the `web` container:
  - The proxy runs on the same host: use the gateway address of `NETWORK_SUBNET`, which is the first address of the range (for example `172.31.240.1`). `WEB_PORT` must then be `127.0.0.1:8080`, so that only the host itself can connect, because connections passed from the host into the container appear to come from the gateway.
  - The proxy runs on another host: use that host's IP, and let a firewall accept connections to `WEB_PORT` only from it.
- The reverse proxy must fill in `X-Forwarded-For` (the real client address) and `X-Forwarded-Proto` (`https`) itself, never pass on the values the client sent, and forward the host name the user opened as `Host`. The rate limit and login throttling use this client address. The OAuth callback URL for MCP is built from the scheme and the host name without a port, so serve AskMiao on port 443 if you use OAuth for MCP.
- The reverse proxy should accept 120 MiB request bodies only on `/api/chat/send`, `/api/documents/upload`, `/api/skills/upload`, and `/api/skills/upload-folder`, with request buffering turned off on these four paths, and limit every other path to 1 MiB.
- The reverse proxy must not buffer SSE responses and needs a read timeout of at least 900 seconds, or long research runs are cut off.
- The reverse proxy must not add `X-Frame-Options: DENY` to every `/api/` response, or web pages made by the research assistant cannot be previewed in the conversation.

An example with nginx on the same host:

```nginx
server {
    listen 443 ssl;
    server_name askmiao.example.com;
    ssl_certificate /etc/nginx/certs/askmiao.crt;
    ssl_certificate_key /etc/nginx/certs/askmiao.key;

    client_max_body_size 1m;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_read_timeout 900s;
    proxy_send_timeout 900s;

    location / {
        proxy_pass http://127.0.0.1:8080;
    }

    location ~ ^/api/(chat/send|documents/upload|skills/upload|skills/upload-folder)/?$ {
        client_max_body_size 120m;
        proxy_request_buffering off;
        proxy_pass http://127.0.0.1:8080;
    }
}
```

Afterwards, open AskMiao from another computer and run `docker compose logs web`: in each access log line, that computer's address should follow the service name (`web-1  |`). If everyone shows up with the same address, that is the source address the reverse proxy really uses; put it in `FRONT_PROXY_IP` and run `docker compose up -d`. While the address is not set correctly, the rate limit and per-address login throttling are shared by all users; see [configuration reference: login throttling](configuration_en.md#login-throttling).

## Data and backups

| Volume | Path in the container | Contents |
|---|---|---|
| `postgres_data` | `/var/lib/postgresql/data` | Users, conversations, documents and chunks (`rag_chunks`), tools, skills, and API connections |
| `backend_data` | `/app/data` | Uploaded originals, the FAISS and BM25 indexes, Agent Skills files (`SKILLS_DIR`), and the model cache |
| `backend_keys` | `/app/keys` | The RSA keys that sign JWTs. If they are lost, everyone has to sign in again |
| `backend_logs` | `/app/logs` | `app.log`, `security.log` (security events of sign-ins and access), and `security-admin.log` (admin operations) |

Back up together:

1. The database: `docker compose exec postgres pg_dump -U postgres chatbot > askmiao.sql`.
2. `deploy/.env` (it holds `TOOL_SECRETS_KEY` and the database passwords).
3. The uploaded files and skill files in `backend_data`. The FAISS and BM25 indexes need no backup: at startup the backend fills in missing indexes from `rag_chunks` in the database (see [Document Processing & Retrieval: reconciliation at startup](retrieval_en.md#reconciliation-at-startup)), and the model cache can be downloaded again.

`docker compose down` keeps the volumes; `docker compose down -v` deletes them along with all data.

## Updating to a new release

1. Read every section of the [upgrade guide](upgrading_en.md) from your current release to the new one, and back up your data.
2. After updating the source, rebuild and start from `deploy/`. The backend waits at most 5 more seconds when it stops, and answers that are not finished by then are cut off and not saved, so update while nobody is using it:

   ```bash
   docker compose up -d --build
   ```

3. Add any required settings introduced by the new release to `deploy/.env` by hand (`gen-env.sh` does not overwrite an existing file), for example `EMAIL_ENABLED`, `LOG_DIR` from 8.0.0, or `WEB_SEARCH_ENDPOINT` and `SEARXNG_SECRET` from 9.0.0. Without them the backend does not start, and `docker compose logs backend` names the missing fields. When a variable used by `deploy/docker-compose.yml` is missing (such as `BACKEND_MEMORY_LIMIT` or `FRONT_PROXY_IP`), `docker compose` itself refuses to start and names it.

New table columns are added automatically when the backend starts; no separate migration step is needed. Documents whose indexing did not finish last time are indexed again in the background after the backend starts, and cannot be found by searches until that is done.

## Common commands

Run from `deploy/`:

| Command | Purpose |
|---|---|
| `docker compose ps` | Status and health check results of the four services |
| `docker compose logs -f backend` | Follow the backend log |
| `docker compose logs web` | Show the nginx access log; the client address follows the service name |
| `docker compose exec backend curl -s http://127.0.0.1:8001/health` | Show the backend's health. When `security_log` is `failing`, security events cannot be written to the log files; check the disk space and the permissions of `backend_logs` |
| `docker compose up -d` | Apply changes to `deploy/.env` by recreating the containers whose configuration changed (`restart` does not reread `deploy/.env`) |
| `docker compose exec backend python scripts/<script>` | Run a maintenance script; see [README: Maintenance scripts](architecture_en.md#maintenance-scripts) |
| `docker compose down` | Stop and remove the containers, keeping the volumes |