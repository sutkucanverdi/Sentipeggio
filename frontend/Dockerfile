# The panel: built once with Node, then served by nginx, which also passes /api to the API.
FROM node:26-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# This nginx never runs as root, so it listens on 8080 inside the container.
FROM nginxinc/nginx-unprivileged:stable-alpine
COPY security-headers.conf /etc/nginx/security-headers.conf
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
