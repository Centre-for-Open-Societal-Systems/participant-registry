# Native registry seeding with the extension's configuration.
#
# The image is the platform's db-seed with the extension's metadata, AWE
# policies and templates in place of the reference extension's. It has no
# sample loader, so leave LOAD_SAMPLE_DATA (dbSeed.loadSampleData) off.
# All data (geography and code lists) lives in
# openg2p-data: the COSS fork at a pinned commit replaces the upstream copy
# the base image carries (OPENG2P_DATA_REF is a commit SHA, never a branch).
ARG RP_VERSION=1.2.2-rc.614
FROM openg2p/openg2p-registry-db-seed:${RP_VERSION}
ARG OPENG2P_DATA_REPO=https://github.com/Centre-for-Open-Societal-Systems/openg2p-data.git
ARG OPENG2P_DATA_REF=b0ab8efe91384688b037bfd3f411fd420d3da461
RUN rm -rf /openg2p-data \
 && mkdir /openg2p-data && cd /openg2p-data \
 && git init -q \
 && git fetch -q --depth 1 "${OPENG2P_DATA_REPO}" "${OPENG2P_DATA_REF}" \
 && git checkout -q FETCH_HEAD \
 && rm -rf .git
RUN rm -rf /seed/meta_data/* /seed/awe_meta_data/* /seed/templates/* /seed/seed-data/*
COPY participant-extension/src/openg2p_registry_participant_extension/meta_data/ /seed/meta_data/
COPY participant-extension/src/openg2p_registry_participant_extension/awe_meta_data/ /seed/awe_meta_data/
COPY participant-extension/src/openg2p_registry_participant_extension/templates/ /seed/templates/
# OAN theme: the staff-portal theme (palette and background image) is data in
# openg2p-data (themes/oan_theme), rendered from the same pinned checkout into
# the seed tree; it runs after the registry configuration and points it at oan_theme.
RUN mkdir -p /seed/meta_data/zz-oan \
 && python3 /openg2p-data/scripts/themes/build_theme_sql.py da > /seed/meta_data/zz-oan/90_oan_theme.sql
ENTRYPOINT ["/seed/entrypoint.sh"]
