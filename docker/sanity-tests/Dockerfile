# Participant Registry sanity image: a thin extension of the platform suite.
#
# The registry platform publishes openg2p-registry-sanity-tests: the whole test
# harness (signing, DCI envelope building, PM/CM/Keycloak/AWE seeding, DB helpers,
# step logging, conftest banners), the register-independent tests (smoke and the
# fail-closed negative cases) and the entrypoint. All of that is inherited from
# the base image and runs unchanged here.
#
# This image overlays only:
#   - tests/test_smoke.py              the partner-api's DCI routes on this version
# The register's own fixture, data seed and e2e tests (DCI search, change
# request) are not written yet: until they are, the chart's sanity hooks stay
# off (registry.sanity.enabled), since the inherited ones are the reference
# registry's.
#
# RP_VERSION pins the base sanity image; keep it in lockstep with the other
# images and the openg2p-registry chart dependency.
#
# Build context = repo root.
ARG RP_VERSION=1.2.2-rc.614
FROM openg2p/openg2p-registry-sanity-tests:${RP_VERSION}

COPY test/sanity/tests/test_smoke.py               /app/tests/test_smoke.py
