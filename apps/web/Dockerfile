FROM node:24-alpine AS build
WORKDIR /src
COPY package*.json ./
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; \
    npm ci
COPY index.html tsconfig.json vite.config.js ./
COPY public public
COPY src src
COPY scripts scripts
COPY --from=alan_shared / /shared
COPY --from=alan_workbook / /workbook-src
ENV ALAN_SHARED_ROOT=/shared ALAN_WORKBOOK_ROOT=/workbook-src
RUN npm run build
FROM nginx:stable-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html
