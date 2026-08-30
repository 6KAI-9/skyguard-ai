# syntax=docker/dockerfile:1.7
#
# ---------------------------------------------------------------------------
# NOT YET EXERCISED. Read this before trusting it.
# ---------------------------------------------------------------------------
# `frontend/` is scaffolded at P8 (ROADMAP §17.2, from Day 8). This file is
# written now so the compose topology is complete and reviewable, but it has
# never built anything — there is no `package.json` yet. Its service in
# `docker-compose.yml` therefore sits behind the `frontend` profile so that
# `docker compose build` does not fail on a directory that holds only this file.
#
# Two preconditions it assumes, which whoever scaffolds the app must satisfy:
#
#   1. `next.config.ts` sets `output: "standalone"`. Without it `.next/standalone`
#      is never emitted and the runtime stage copies a path that does not exist.
#   2. `public/` exists, even if empty. `COPY` fails on a missing source, and a
#      Next.js app without a favicon still needs the directory.
#
# When the app lands: remove `profiles:` from the frontend service in
# `docker-compose.yml`, and delete the guard in the Makefile's `docker-build`
# target that enforces this note. `make docker-build` fails loudly until you do,
# because ROADMAP §17.2 P9 promises a literal `docker compose up --build` and a
# profile-gated service is silently not in it.
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Dependencies — from the lockfile only.
# ---------------------------------------------------------------------------
FROM node:22-bookworm-slim AS deps

WORKDIR /app

# `npm ci` requires the lockfile and installs exactly it, which is the whole
# point; `npm install` would resolve fresh versions inside the image.
COPY package.json package-lock.json ./
RUN npm ci

# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------
FROM node:22-bookworm-slim AS builder

WORKDIR /app

ENV NEXT_TELEMETRY_DISABLED=1

COPY --from=deps /app/node_modules ./node_modules
COPY . .

RUN npm run build

# ---------------------------------------------------------------------------
# Runtime — the standalone server only. No source, no full node_modules.
# ---------------------------------------------------------------------------
FROM node:22-bookworm-slim AS runtime

WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

RUN useradd --create-home --uid 10001 skyguard

# The standalone output carries its own minimal node_modules; static assets and
# public/ are not included in it and must be copied alongside.
COPY --from=builder --chown=skyguard:skyguard /app/.next/standalone ./
COPY --from=builder --chown=skyguard:skyguard /app/.next/static ./.next/static
COPY --from=builder --chown=skyguard:skyguard /app/public ./public

USER skyguard

EXPOSE 3000

HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=6 \
    CMD node -e "require('http').get('http://127.0.0.1:3000/', r => process.exit(r.statusCode === 200 ? 0 : 1)).on('error', () => process.exit(1))"

CMD ["node", "server.js"]
