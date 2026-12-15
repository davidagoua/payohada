
FROM oven/bun:1 as builder

WORKDIR /app

COPY ./frontend/package.json ./frontend/bun.lock* ./
RUN bun install
COPY ./frontend/ .
ARG NUXT_PUBLIC_API_BASE
ARG NUXT_PUBLIC_BUGSINK_DSN
ARG NUXT_PUBLIC_BUGSINK_ENVIRONMENT
ENV NUXT_PUBLIC_API_BASE=${NUXT_PUBLIC_API_BASE}
ENV NUXT_PUBLIC_BUGSINK_DSN=${NUXT_PUBLIC_BUGSINK_DSN}
ENV NUXT_PUBLIC_BUGSINK_ENVIRONMENT=${NUXT_PUBLIC_BUGSINK_ENVIRONMENT}
RUN bun run build
RUN ls /app/


FROM caddy:latest as production

COPY --from=builder /app/.output/public /srv

COPY Caddyfile /etc/caddy/Caddyfile

CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]