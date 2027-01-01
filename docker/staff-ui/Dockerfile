# DA Registry — Staff Portal UI image.
#
# The upstream staff-ui source is pinned in ui/staff-ui/deps.json. This image
# materializes that source and applies the empty DA override layer, so future
# DA UI additions have the standard OpenG2P extension point without editing
# generated files or the platform UI image.
FROM node:20-alpine AS builder

RUN apk add --no-cache git bash

WORKDIR /open/participant-registry/ui/staff-ui

COPY ui/staff-ui/package.json ui/staff-ui/.npmrc ui/staff-ui/deps.json ./
COPY ui/staff-ui/scripts ./scripts
COPY ui/staff-ui/overrides ./overrides

ENV NEXT_TELEMETRY_DISABLED=1
RUN npm install
# The sample files of the bulk uploads (Import from file -> Download sample file,
# overrides/src/oan/sampleFiles.ts) are copied here into ./.app/public/import-templates/,
# after npm install has materialized .app/: none while no register has a file import.
RUN bash ./scripts/build-with-font-retry.sh npm run build \
 && mkdir -p /out \
 && cp -a .app/.next/standalone/. /out/ \
 && cp -a .app/public /out/public \
 && mkdir -p /out/.next \
 && cp -a .app/.next/static /out/.next/static

FROM node:20-alpine AS runner
WORKDIR /app

ENV NODE_ENV=production
ENV PORT=3000
ENV HOSTNAME=0.0.0.0
ENV NEXT_TELEMETRY_DISABLED=1

RUN addgroup --system --gid 1001 nodejs \
    && adduser --system --uid 1001 nextjs

COPY --from=builder --chown=nextjs:nodejs /out ./

USER nextjs
EXPOSE 3000
CMD ["node", "server.js"]
