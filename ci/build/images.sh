#!/usr/bin/env bash
# Build the six images of this registry and push them to ECR: what the stage 'Build & Push' of ci/pipelines/dev.groovy
# does for every branch, as a script. ci/pipelines/main.groovy runs it to build prod's images from main's tree.
#
#   ECR_REGISTRY=<account>.dkr.ecr.<region>.amazonaws.com ci/build/images.sh <image tag>
#
# The tag is <version>-<branch>.<build> (ci/image_names.py tag). Needs docker logged in to ECR, and AWS credentials for
# ci/ecr_repository.py, which gives each repository the standard settings (and creates a missing one) before the push.
# ECR tags are immutable: a version is pushed once and there is no moving tag.
# Writes .build/image-digests.tsv (component<TAB>repository<TAB>sha256:<digest>), read from the push output, for
# ci/deploy/package-chart.sh.
set -euo pipefail
: "${ECR_REGISTRY:?Missing ECR registry}"
tag=${1:?usage: ci/build/images.sh <image tag>}
# Every platform Dockerfile's ARG RP_VERSION default equals this (test/test_image_names.py).
platform=$(python3 ci/image_names.py platform)
mkdir -p .build
rm -f .build/image-digests.tsv
for component in staff-api staff-ui partner-api celery db-seed sanity-tests; do
  repository=$(python3 ci/image_names.py repository "$component")
  legacy=$(python3 ci/image_names.py legacy "$component")
  image="$ECR_REGISTRY/$repository:$tag"
  python3 ci/ecr_repository.py ensure "$repository" "$legacy"
  # The staff UI is built from the same platform run, without the build argument.
  if [ "$component" = staff-ui ]; then
    docker build -f "docker/$component/Dockerfile" -t "$image" .
  else
    docker build --build-arg "RP_VERSION=$platform" -f "docker/$component/Dockerfile" -t "$image" .
  fi
  log=".build/push-$component.log"
  docker push "$image" > "$log" 2>&1 || { cat "$log"; exit 1; }
  cat "$log"
  digest=$(grep -oE 'digest: sha256:[0-9a-f]{64}' "$log" | tail -n 1 | cut -d' ' -f2 || true)
  case "$digest" in sha256:*) ;; *) echo "no digest in the push output of $component" >&2; exit 1 ;; esac
  printf '%s\t%s\t%s\n' "$component" "$repository" "$digest" >> .build/image-digests.tsv
done
