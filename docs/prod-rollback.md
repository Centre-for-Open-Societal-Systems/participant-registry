# Production rollback

Production is release `participant-reg` in namespace `participant-registry` on ATI's oan-cluster. A push to `main`
deploys the chart that build made; the operator actions on `main` deploy the pinned chart
([deployment](deployment.md#production)). This page is what to do before either, and when a release has to go back.

## What a Helm rollback does and does not undo

| Changed by an upgrade | Undone by `--atomic` or `helm rollback` |
| --- | --- |
| Kubernetes objects, images, values | Yes |
| Tables, columns and indexes added at staff API startup (`create_migrate`, `startup_migration.py`: e.g. the Staff register's tables, `reports_to_reason`, the unique Fayda ID, email and phone indexes) | No. Additive; older images ignore them. A unique index also binds older images: drop it if a rollback must accept duplicates again. |
| Seed and data changes of the db-seed hook (`meta_data/`, `awe_meta_data/`, e.g. `zz-oan/97e_gender_gen1_codes.sql` moves stored `MALE`/`FEMALE` to `Male`/`Female`) | **No.** Rows are rewritten in place. |
| Keycloak accounts made for approved records, and the IAM registration (hooks) | No |

So when an upgrade's startup or hooks changed the database, going back needs the database backup as well.

## Before the pull request into `main` is merged, and before `prod-deploy`

A merge into `main` deploys without asking, so the backup comes before the merge.

1. Record the revision to return to: `helm -n participant-registry history participant-reg --max 3`. Use the last revision with
   status `deployed`. A `failed` revision cannot be a rollback target.
2. Back up `participant_reg` and `participant_reg_idgenerator` (`pg_dump -Fc` on the registry database host), with a checksum,
   copied off the host. Note the reference.
3. Review the changes between the running chart's source commit (`oan.org/source-commit` of its chart) and the one
   to be deployed (the head of `staging` for a merge into `main`; `sourceCommit` in
   `ci/deploy/oan-chart-prod.json` for the pinned chart): `git log` and
   `git diff --stat` of `participant-extension/src/openg2p_registry_participant_extension/{app.py,startup_migration.py,meta_data,awe_meta_data}`
   and the `CHANGELOG.md` entries between them, which name what a cluster needs first (Master Data lists, Keycloak
   settings). Mark each change as additive or one-way.
4. Merge the pull request into `main`: the main build runs a server dry run, then the upgrade. For the pinned chart
   run `prod-dry-run`, then `prod-deploy` with `PROD_BACKUP_REF` set to the reference from step 2.

## Going back

| Situation | What to do |
| --- | --- |
| The deploy failed (a main build or `prod-deploy`) | `--atomic` already restored the previous revision. Check `helm -n participant-registry history participant-reg` and the pods. If the db-seed hook had started, check the one-way changes from step 3; if any ran, continue as in the last row. |
| Deployed, bad, no one-way change | Run the operator action `prod-rollback` ([`ci/deploy/rollback-prod.sh`](../ci/deploy/rollback-prod.sh)): it returns to the newest earlier revision that ran, with that revision's chart, images and values. Then fix forward through `develop` and `staging`; the next main build must not be older than the chart production then runs. To go back to a chart that is not the previous revision, pin it in `oan-chart-prod.json` (with the running one in `upgradeFrom`) through a pull request to `main`, then `prod-dry-run` and `prod-deploy`. |
| Deployed, bad, a one-way change ran | Close intake. Restore the backup from step 2, then run `prod-rollback` (by hand: `helm -n participant-registry rollback participant-reg <revision> --wait --timeout 15m`), then revert the change in git. Keycloak accounts made in between stay; remove them in Keycloak if their records are gone. |

Do not use the "Return to this version" commands of oan-helm `releases/history/staging/`: they apply the staging
values and `--reset-values`, which would replace ATI's settings.

## After any rollback

- The running image digests equal those of the previous chart (`kubectl -n participant-registry get pods -o jsonpath=...imageID`).
- The db-seed hook finished (`kubectl -n participant-registry logs job/participant-reg-db-seed`; the chart has no sanity hook),
  and a staff user can sign in at `https://participant-registry-oan.ati.gov.et`.
- Record the rollback, the backup reference and the revisions in the release ticket.
