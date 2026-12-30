FROM node:26-trixie-slim AS build
WORKDIR /ui
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM caddy:2.11-alpine
# The site listens on a high port, so Caddy needs no special rights.
RUN apk upgrade --no-cache && apk del --no-cache curl && setcap -r /usr/bin/caddy && adduser -D -H -u 10001 app
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /ui/dist /srv
USER app
