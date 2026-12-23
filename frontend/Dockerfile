# The built app is the same for every type of processor, so build it on the processor of this
# computer. Only the last stage is made for the processor that the image is for.
FROM --platform=$BUILDPLATFORM node:26-alpine AS deps

WORKDIR /app

COPY package.json package-lock.json ./
# Patches must be present before `npm ci` so the `patch-package` postinstall
# can apply them to the freshly installed dependencies.
COPY patches ./patches
RUN npm ci --no-audit --no-fund


FROM --platform=$BUILDPLATFORM node:26-alpine AS dev

WORKDIR /app

COPY --from=deps /app/node_modules ./node_modules
COPY . .
# Safety net: ensure patches are applied even if the deps-stage postinstall was skipped.
RUN [ -d patches ] && ./node_modules/.bin/patch-package || true

EXPOSE 9000

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "9000"]


FROM --platform=$BUILDPLATFORM node:26-alpine AS build

WORKDIR /app

COPY --from=deps /app/node_modules ./node_modules
COPY . .
# Safety net: ensure patches are applied even if the deps-stage postinstall was skipped.
RUN [ -d patches ] && ./node_modules/.bin/patch-package || true

RUN npm run build


FROM nginx:1.31-alpine AS production

COPY --from=build /app/dist/pwa /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
# No RUN here: it would need an emulator when the image is for another type of processor.
COPY --chmod=755 docker-entrypoint.d/40-env-config.sh /docker-entrypoint.d/40-env-config.sh

EXPOSE 9000

CMD ["nginx", "-g", "daemon off;"]
