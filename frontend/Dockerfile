# syntax=docker/dockerfile:1.7
#
# ---------------------------------------------------------------------------
# Two preconditions this file depends on, both asserted by
# `backend/tests/unit/test_frontend_preconditions.py`:
#
#   1. `next.config.ts` sets `output: "standalone"`. Without it `.next/standalone`
#      is never emitted and the runtime stage copies a path that does not exist.
#   2. `public/` exists, even if empty. `COPY` fails on a missing source, and a
#      Next.js app without a favicon still needs the directory.
#
# `.dockerignore` keeps the host's node_modules out of the context: it holds
# platform-native binaries built for the host OS (ADR-0075).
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

# Inlined into the client bundle by `npm run build`, so it must be present here;
# setting it at runtime does nothing. Compose passes the published backend port.
ARG NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_BASE_URL=${NEXT_PUBLIC_API_BASE_URL}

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
