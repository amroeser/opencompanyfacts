# Open Company Facts web app (TanStack Start, Nitro node server). Build from the repository root:
#   docker build -f docker/web.Dockerfile --build-arg VITE_API_URL=http://localhost:8765 -t opencompanyfacts-web .
# VITE_API_URL is baked in at build time: it is the API address as the *browser* sees it.
FROM node:24.9.0-bookworm-slim AS build
WORKDIR /build
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
    TANSTACK_CLI_TELEMETRY_DISABLED=1
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
ARG VITE_API_URL=http://localhost:8765
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

FROM node:24.9.0-bookworm-slim AS run
ENV NODE_ENV=production \
    PORT=3000 \
    HOST=0.0.0.0
WORKDIR /srv/web
# .output is self-contained (server bundle + its own node_modules + public assets)
COPY --from=build --chown=node:node /build/.output ./.output
USER node
EXPOSE 3000
# every 60 s: each probe starts a node process (~60 MB, ~0.05 CPU-s)
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s --start-interval=3s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", ".output/server/index.mjs"]
