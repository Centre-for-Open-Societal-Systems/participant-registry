# DA Registry — Celery worker and beat image.
ARG RP_VERSION=1.2.2-rc.614
FROM openg2p/openg2p-registry-celery:${RP_VERSION}

ENV REGISTRY_EXTENSION_MODULE=openg2p_registry_participant_extension

COPY participant-extension/ /app/participant-extension/
RUN pip install --no-cache-dir /app/participant-extension

