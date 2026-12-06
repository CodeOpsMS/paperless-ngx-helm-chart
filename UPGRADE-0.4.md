# Upgrade to chart 0.4.4 and Paperless-ngx 3.5.1

Chart `0.4.4` deploys Paperless-ngx 3.5.1. Supported starting points include
the Paperless 2 baseline, the Paperless 3 preview, and stable charts
`0.4.0` and `0.4.3`.
Pin `--version 0.3.23` until the migration from Paperless 2 is prepared;
unversioned upgrades can cross this application/database migration boundary.
The historical Paperless 2 chart remains available, but is not a
recommendation to run outdated application or database images in production.
PostgreSQL stays on 17.6 for the bundled legacy upgrade rehearsal, and Valkey
uses 9.0.5. Keeping those engines on the same major versions isolates the
Paperless migrations from a database-engine major upgrade.

This procedure is mandatory for existing installations. Test it with a restored
copy of production data before scheduling the production change.

## Supported starting points

| Starting chart | Starting Paperless | Upgrade path |
|----------------|--------------------|--------------|
| `0.3.23` | `2.20.15` | Full v2-to-v3 migration, including values, checksums, and search index |
| `0.4.0-experimental.1` | `3.0.5` | Existing v3 database upgrade; retain its completed v3 migrations, Secrets, and PVCs |
| `0.4.0` | `3.1.3` | Existing stable v3 database upgrade; retain Secrets and PVCs |
| `0.4.3` | `3.3.4` | Direct upgrade with tag and note migrations and stricter HTTP host validation |

- Only an existing **Paperless 2** installation must first reach exactly
  `2.20.15`. Its migration
  `documents.1075_workflowaction_order` must already be applied. Paperless 3
  refuses to start from any other Paperless 2 migration state.
- An existing valid Paperless 3 database can upgrade directly to `3.5.1`.
- Upgrade the existing database and PVCs in place. Upstream only recommends
  import between matching Paperless versions, and an import must target a fully
  empty installation. Treat a Paperless 2 export as supplemental backup, not as
  a guaranteed Paperless 3 migration or rollback path.
- Upgrade directly to `3.5.1` to skip the broken `3.0.1` migration.
- Do not combine this change with an additional PostgreSQL/Valkey major-version,
  storage-class, ingress, or authentication-provider migration.
- Ensure Kubernetes is at least `1.34`. On amd64, x86-64-v2 is required for the
  NumPy-backed classifier; see the restricted old-CPU configuration below.

Kubernetes 1.34 is an intentional support-policy floor aligned with the tested
1.34-1.36 matrix, not the technical introduction version of every rendered API.
Clusters below that maintained/tested floor are unsupported and rejected by the
chart metadata.

Upgrade older **Paperless 2** installations to 2.20.15 first and validate them
before continuing. On that v2 baseline, confirm the required migration before
the maintenance window:

```bash
kubectl exec deployment/paperless-ngx -n paperless-ngx -- \
  python3 manage.py showmigrations documents | \
  grep -F '[X] 1075_workflowaction_order'
```

For an existing 3.0.5, 3.1.3 or 3.3.4 installation, confirm `manage.py migrate --check`
succeeds before maintenance instead. Follow the same backup, queue drain,
complete application shutdown, and acceptance procedure below. The v2-only
encryption removal, variable renames, task-history clearing, SHA-256 conversion,
and Whoosh migration should already be complete. Paperless 3.1 adds database
migrations for saved-view icons, workflow actions, and remote OCR settings.

## Upgrading from Paperless 3.3.4

Chart `0.4.4` pins the official Paperless 3.5.1 image index for linux/amd64
and linux/arm64 at `sha256:8508853b8a0f8394074260957d0be186c8c64f346973b24a7583de4580f306b9`.
The bundled PostgreSQL and Valkey versions are the same as in chart `0.4.3`.

- Set `config.url` to an HTTP(S) origin, such as `https://docs.example.com`,
  or leave it empty to derive the origin from the chart values. Omit the
  trailing slash and set any URL subpath in `env.PAPERLESS_FORCE_SCRIPT_NAME`.
  Paperless now accepts the public hostname and `localhost` by default.
  List other names used by scanners, proxies
  and in-cluster clients in `env.PAPERLESS_ALLOWED_HOSTS`, for example
  `"scan.example.com,paperless.internal"`. Specify a concrete public URL for
  wildcard-only routes or ingress. Use `localhost` for direct port-forwards.
- Back up the database, files and Secrets together, drain queued work, and
  stop the old application as described below. Django migrates tag tree
  metadata, workflow types and note formats. After startup, verify nested
  tags and existing notes alongside a document upload and download.
- Poppler generates PDF thumbnails. Upstream deprecated
  `PAPERLESS_CONVERT_BINARY`, `PAPERLESS_CONVERT_TMPDIR`,
  `PAPERLESS_CONVERT_MEMORY_LIMIT` and `PAPERLESS_GS_BINARY`. Remove obsolete
  overrides and check a representative thumbnail.
- Bulk document edits now run in Celery. API clients that depend on the result
  must wait for the returned task ID to succeed before reading the change.
  API versions 9 and 10 are supported. Version 10 is the default.

See the [3.5.1 release](https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.5.1),
[configuration reference](https://github.com/paperless-ngx/paperless-ngx/blob/v3.5.1/docs/configuration.md#PAPERLESS_ALLOWED_HOSTS)
and [bulk API documentation](https://github.com/paperless-ngx/paperless-ngx/blob/v3.5.1/docs/api.md#bulk-editing).

## Changes from Paperless 3.1.3 to 3.3.4

[Paperless 3.3.4](https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.3.4)
was published on 2026-10-22. This security maintenance release updates certifi/uv
for the eMudhra/emSign certificate incident and includes Pillow and aiohttp
security updates. Chart 0.4.1 pins the official amd64/arm64 image index at
`sha256:9bc6e8248891bcfa6f52fffe8b81e4ea8cae75790c3ec1b9906961a7ba55c969`.

No new mandatory environment variable is required for an existing 3.1.3
installation. Keep the same database, broker, application Secret and PVCs.
Follow the backup, queue-drain and complete shutdown procedure below; new
application migrations and search-index work still require a maintenance
window. A Helm rollback does not reverse those migrations.

Review the cumulative [3.2 and 3.3 changelog](https://github.com/paperless-ngx/paperless-ngx/blob/v3.3.4/docs/changelog.md)
and [tagged configuration guide](https://github.com/paperless-ngx/paperless-ngx/blob/v3.3.4/docs/configuration.md):

- Paperless 3.2 adds Whoosh-compatible advanced query parsing and improves
  fuzzy/CJK search. Search indexes can rebuild automatically when files are
  missing or a previous rebuild was interrupted. Budget storage and startup
  time, and retest saved searches against representative documents.
- Broker result keys now honor `PAPERLESS_REDIS_PREFIX`. Keep all web/worker
  processes on the same Paperless version and prefix. Do not rely on old task
  result keys remaining visible after the upgrade.
- Mail processing uses a self-expiring overlap lock. The consumer fixes
  empty-file tracking after the stability window; validate scanner delivery
  and `PAPERLESS_CONSUMER_STABILITY_DELAY` on the actual storage.
- The classifier now applies `PAPERLESS_CLASSIFIER_MATCH_THRESHOLD` (default
  `0.3`) to correspondent, document-type and storage-path assignments. Review
  automated classification results. `PAPERLESS_MATCH_REGEX_TIMEOUT_SECONDS`
  defaults to `0.1` and can be raised for slow, valid matching rules.
- `PAPERLESS_CONSUMER_STORE_BARCODE_VALUES` defaults to `false`. Enable it
  explicitly to retain detected barcode contents.
- `PAPERLESS_SCRATCH_DIR` defaults to `/tmp/paperless`. Its workspace must be
  writable and have sufficient capacity for ingestion, editing and exports.
- AI remains opt-in. `PAPERLESS_AI_LLM_EMBEDDING_API_KEY` can reference a
  separate Kubernetes Secret; when omitted it falls back to the main LLM key.
  `PAPERLESS_AI_LLM_EXTRA_PARAMS` accepts a JSON object encoded as a YAML
  string and overrides provider request parameters without upstream validation.
  Test the selected provider and embeddings separately when using these options.
- Document-version authorization, bulk operations, exporter filenames and
  subpath redirects receive fixes in 3.3. Retest integrations that use them.
  API versions remain 9 and 10.

Use the existing `env` mapping for these optional settings; commented examples
are in `values.yaml`. Increment `config.secretRevision` when changing scalar
settings or the contents of referenced Secrets. Never store API keys inline
in a published values file. The release tests cover upgrades from stable
0.4.0/3.1.3 as well as both older baselines; external AI/OCR providers remain
an installation-specific rehearsal.

## Earlier changes since Paperless 3.0.5

The [3.1.3 release](https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.1.3)
includes the security fix introduced in 3.1.2 for
[GHSA-2jhj-xqrq-rmrq](https://github.com/paperless-ngx/paperless-ngx/security/advisories/GHSA-2jhj-xqrq-rmrq).
The advisory lists versions through 3.1.1 as affected by path traversal when
`PAPERLESS_FILENAME_FORMAT_REMOVE_NONE` is enabled and a user can influence the
filename template or relevant metadata. Upgrade to the patched release.
Historical chart 0.4.0 promoted the reviewed 3.1.3 image to stable.
Chart 0.4.1 updated the application image to 3.3.4.

The [3.1.0 release](https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.1.0)
fixes explicit search-language startup, orphaned Tantivy segment growth, and
workflow custom-field assignment. Version 3.1.3 also contains remote-OCR URL
validation, signed classifier-cache payloads, and ImageMagick hardening. The
API still supports versions 9 and 10, with version 10 as the default. There is
no additional mandatory Helm environment setting for the 3.0.5-to-3.1.3 step.

Review these optional integrations when used:

- Remote OCR now honors the archive-generation setting. With
  `PAPERLESS_ARCHIVE_FILE_GENERATION=never`, or `auto` for a born-digital PDF,
  the remote engine is skipped and locally extracted text is used. New
  `PAPERLESS_REMOTE_OCR_MODE` accepts `always` (default) or `workflow_only`.
- `PAPERLESS_REMOTE_OCR_ALLOW_INTERNAL_ENDPOINTS` defaults to `true`. When
  internal requests are disabled for remote OCR, AI, or webhooks, validation
  also treats CGNAT `100.64.0.0/10` and NAT64 `64:ff9b::/96` as non-public.
  Check any affected in-cluster endpoints against the chosen policy.
- New OIDC settings `PAPERLESS_SOCIAL_ACCOUNT_SYNC_SUPERUSER_GROUP` and
  `PAPERLESS_SOCIAL_ACCOUNT_SYNC_STAFF_GROUP` are opt-in. When configured, they
  synchronize roles on every login and can revoke the last administrator's
  access if the identity-provider group claim is missing. Validate the claim
  and retain a local recovery account before enabling role synchronization.
- The default mail polling interval remains ten minutes but now has an
  installation-specific minute offset. An explicit
  `PAPERLESS_EMAIL_TASK_CRON` remains unchanged.

See the [tagged 3.1.3 configuration guide](https://github.com/paperless-ngx/paperless-ngx/blob/v3.1.3/docs/configuration.md)
for the exact settings and defaults.

## Paperless 3 preflight

Review the official [v3 migration guide for 3.5.1](https://github.com/paperless-ngx/paperless-ngx/blob/v3.5.1/docs/migration-v3.md)
and resolve every applicable item. The v2 migration changes below apply only
when crossing from Paperless 2; existing v3 installations should verify the
resulting settings and data rather than repeat already completed migrations:

- Preserve `PAPERLESS_SECRET_KEY` across every Paperless pod. Rotating it
  invalidates existing sessions and signed tokens, and Paperless 3 also uses it
  for signed Celery messages.
- Decrypt documents and thumbnails before upgrading; Paperless 3 removes the
  deprecated encryption support.
- Drain document consumption, email fetching, workflows, and Celery tasks, and
  confirm the broker queue is empty. Paperless 3 changes the Celery serializer
  and no longer accepts queued Paperless 2 messages. Task results also move from
  the database to Redis/Valkey and expire after one hour.
- Replace `PAPERLESS_CONSUMER_POLLING` with
  `PAPERLESS_CONSUMER_POLLING_INTERVAL`.
- Replace `PAPERLESS_CONSUMER_INOTIFY_DELAY` with
  `PAPERLESS_CONSUMER_STABILITY_DELAY`.
- Remove `PAPERLESS_CONSUMER_POLLING_DELAY`,
  `PAPERLESS_CONSUMER_POLLING_RETRY_COUNT`, and
  `PAPERLESS_CONSUMER_BARCODE_SCANNER`.
- Convert consumer ignore patterns from fnmatch syntax to JSON lists of regular
  expressions and use `PAPERLESS_CONSUMER_IGNORE_DIRS` for directories. File
  expressions are evaluated with Python `re.search()` against the filename only,
  and both lists extend immutable built-in rules. Do not copy a glob unchanged:
  for example, `._*` as a regex matches nearly every non-empty filename.
- Decide whether duplicate documents should remain accepted. Paperless 3 accepts
  them by default. `PAPERLESS_CONSUMER_DELETE_DUPLICATES=true` rejects and
  deletes the duplicate input file; this is not identical to Paperless 2's
  default, which rejected it but retained the input file.
- Replace deprecated database SSL, timeout, and pool variables with a single
  `PAPERLESS_DB_OPTIONS` string.
- Replace removed OCR/archive combinations with `PAPERLESS_OCR_MODE` values
  `auto`, `force`, `redo`, or `off` and `PAPERLESS_ARCHIVE_FILE_GENERATION`.
  If the Paperless 2 installation depended on an archive copy being generated
  for every document, explicitly set `PAPERLESS_OCR_MODE=auto` and
  `PAPERLESS_ARCHIVE_FILE_GENERATION=always`; the Paperless 3 defaults may omit
  an archive for born-digital PDFs.
- Update pre- and post-consume scripts to use the documented environment
  variables instead of positional arguments.
- Update API clients to version 9 or 10; Paperless 3 no longer supports API
  versions below 9 and unversioned requests now use version 10. Review clients
  that consume Task or SavedView responses. The automated acceptance test uses
  API version 10.
- `PAPERLESS_SEARCH_LANGUAGE` is supported again: the 3.0.5 startup failure is
  fixed in 3.1.0 by
  [fix #13768](https://github.com/paperless-ngx/paperless-ngx/pull/13768).
  Leave it unset to infer the search language from the OCR language, or use a
  supported two-letter code such as `de`/`en` or a lowercase name such as
  `german`/`english`. Invalid languages fail startup; changing the language
  automatically rebuilds the index on the next start.
- Review OIDC `token_auth_method`, reverse-proxy trusted proxy settings, and
  login rate-limit client-IP handling.
- If the remote OCR parser is used, test the changed archive behavior described
  above against representative scanned and born-digital documents.
- Record that task history is cleared and the old database-backed Celery result
  tables are removed during the migration.
- Review saved searches using notes or custom fields. Tantivy uses
  `notes.note:` and `custom_fields.value:` field names. Explicit old field names
  are migrated, but unqualified search terms cannot be rewritten reliably and
  must be validated manually. Inventory and test complex Whoosh queries too:
  saved views using wildcards or regex-like character classes could remain invalid
  in 3.1.3 before the 3.2 query-parser update (see upstream
  [issue #13568](https://github.com/paperless-ngx/paperless-ngx/issues/13568)).
- Budget time and storage I/O for the first start: Paperless converts every
  present original/archive file checksum from MD5 to SHA-256 sequentially and
  rebuilds the incompatible Whoosh index as Tantivy. A missing media file is
  only warned about and retains its old MD5 value. Update integrations that
  assume a 32-character checksum.
- Ensure the data PVC has generous free space and monitor Tantivy index growth.
  [Fix #13682](https://github.com/paperless-ngx/paperless-ngx/pull/13682), included
  since 3.1.0, prevents the multi-process bookkeeping error that orphaned segment
  files in 3.0.5. It does not guarantee recovery of files already orphaned by
  the old release. For an affected existing index, plan a controlled rebuild
  after backup and verify disk use and search results.
- Retest workflow actions that assign custom-field values. Since 3.1.0,
  [fix #13630](https://github.com/paperless-ngx/paperless-ngx/pull/13630) ignores
  empty assignments and permits `false` and `0`. Previously overwritten values
  are not automatically restored; review affected documents against backups.
- Check amd64 nodes for the `sse4_2` CPU flag. The classifier's NumPy dependency
  still needs x86-64-v2. For CPUs lacking it, the upstream restricted setup is
  `PAPERLESS_TRAIN_TASK_CRON=disable`, which gives up classifier-based matching.
  The separate 3.0.5 OCR consumption failure despite disabling the classifier
  ([issue #13429](https://github.com/paperless-ngx/paperless-ngx/issues/13429))
  is fixed in the 3.1 line. Prefer compatible nodes for full functionality and
  test consumption on the actual hardware before upgrading.
- Review mail rules whose `maximum_age` exceeds 32767. Paperless clamps those
  values to 32767 during the database migration.
- For SQLite, verify WAL/locking behavior on the actual PVC and keep a single
  replica, especially on NFS/RWX storage. For MariaDB with binary logging, use
  `binlog_format=ROW`. The chart's default PostgreSQL path is unaffected.
- Rebuild and retest custom images and native extensions. Paperless 3 requires
  Python 3.11 or newer; the official 3.5.1 image uses Python 3.14 on Debian
  Trixie. A ZIP export using the new `zstd` compression option requires Python
  3.14 or newer on both export and import runtimes; `deflated` remains the
  portable default.
- If an external Tika service is configured, pin `apache/tika:3.3.1.0`; do not
  use `latest`, which now resolves to Tika 4 and breaks Office/EML consumption
  with Paperless 3.1.3 (confirmed by the maintainer in
  [discussion #13995](https://github.com/paperless-ngx/paperless-ngx/discussions/13995)).
- Test network-scanner deliveries into the consume directory. Historical reports
  describe 3.1.3 trying to consume an initial zero-byte file
  and not retrying when the scanner finishes writing it
  ([discussion #13969](https://github.com/paperless-ngx/paperless-ngx/discussions/13969)).
  Paperless 3.2 fixes empty-file tracking after the stability window.
  Prefer atomically moving a completed file into that directory. When the
  scanner cannot do that, validate `PAPERLESS_CONSUMER_STABILITY_DELAY` and,
  where needed, `PAPERLESS_CONSUMER_POLLING_INTERVAL` against its delivery
  behavior. Do not restore the removed v2 polling variables.

The chart sets the now-required `PAPERLESS_DBENGINE=postgresql` explicitly for
its default database. Before shutting down Paperless 2, run its documented
`decrypt_documents` management command if document or thumbnail encryption was
ever enabled, and verify that no encrypted files remain.

The `0.4.4` values schema rejects chart-managed settings and
removed Paperless 2 variables when they are supplied through `env`.
`env.PAPERLESS_ENABLE_FLOWER` must be a YAML boolean. `false` is rendered as
an empty environment value so the image actually disables Flower; a quoted
`"false"` is rejected. `prometheus.servicemonitor.enabled=true` requires
`env.PAPERLESS_ENABLE_FLOWER=true`.

## Values migration

Create a reviewed values file from the `0.4.4` defaults. For
chart `0.3.23`, apply the mappings below. For the Paperless 3 baselines, retain the
already migrated Secret references and storage configuration, revalidate the
values against the new schema, and review the 3.1 changes above. Do not use
`--reuse-values`.

| Chart 0.3.x | Chart 0.4.4 |
|-------------|----------------------------|
| `config.database.pass` for an external database | `config.database.password` or, preferably, `config.database.existingSecret` |
| `config.database.name` / `user` for the bundled database | Keep their new defaults and configure `postgresql.auth.database` / `username` |
| `config.database.pass` for the bundled database | Remove it; Paperless now reads the exact PostgreSQL dependency Secret/key |
| Static bundled `postgresql.auth.password` / `postgresPassword` defaults | Empty values generate random credentials on fresh installs and preserve the existing PostgreSQL Secret during an in-cluster upgrade |
| `config.database.existingSecret.passKey` | `config.database.existingSecret.passwordKey` |
| `config.database.sslmode: require` | `config.database.options: sslmode=require` |
| `env.PAPERLESS_SECRET_KEY` | `config.secretKey.existingSecret` or the preserved chart-generated Secret |
| `config.redis.url` containing credentials | Prefer `config.redis.existingSecret.name` and `.urlKey` |
| `env.<NAME>.valuesFrom` | `env.<NAME>.valueFrom` |
| Inline `config.oidcProviders` containing credentials | Prefer `env.PAPERLESS_SOCIALACCOUNT_PROVIDERS.valueFrom.secretKeyRef`; the schema rejects configuring both sources |
| `env.PAPERLESS_CONSUMER_INOTIFY_DELAY` | `env.PAPERLESS_CONSUMER_STABILITY_DELAY` |
| `env.PAPERLESS_SEARCH_LANGUAGE` | Supported again; use a valid language such as `de` or `en`, or leave unset to infer it from OCR |
| String or indirect `env.PAPERLESS_ENABLE_FLOWER` | Use the YAML boolean `true` or `false`; ServiceMonitor requires `true` |
| API clients using versions 1-8 | API version 9 or 10 |
| Default rolling Deployment update | Zero-surge `RollingUpdate` (`maxSurge: 0`, `maxUnavailable: 100%`); the required scale-to-zero step below is what prevents mixed v2/v3 processes during the major migration |
| `serviceAccount.automount: true` default | Default is now `false`; enable it explicitly only if an integration in the Paperless pod needs the Kubernetes API token |
| `persistence.enabled: true` | Chart-managed Paperless PVCs now default to `persistence.retain: true` and survive Helm uninstall |
| Dependency-wide registry/OpenShift values | `global.imageRegistry`, `global.security.allowInsecureImages`, and `global.compatibility.openshift.adaptSecurityContext` remain supported; `global.image.registry` controls the Paperless image |
| `livenessProbe.httpGet.path` | `livenessProbe.enabled: true` and `livenessProbe.path` |
| `readinessProbe.httpGet.path` | `readinessProbe.enabled: true` and `readinessProbe.path` |
| `livenessProbe.httpGet.port` / `readinessProbe.httpGet.port` | Remove; both probes now use the fixed named port `http` |
| Empty or omitted legacy probe object | Set the corresponding `enabled: false` only when the probe should be disabled; otherwise start from the current chart defaults |

Validate the migrated file before touching the cluster:

```bash
candidate=/tmp/paperless-ngx-0.4.4.tgz
helm pull paperless/paperless-ngx \
  --version 0.4.4 \
  --destination /tmp

helm lint "$candidate" \
  --strict \
  --values paperless-0.4-values.yaml

helm template paperless-ngx "$candidate" \
  --namespace paperless-ngx \
  --values paperless-0.4-values.yaml \
  >/tmp/paperless-0.4-rendered.yaml
```

If an external Secret is not configured, the chart preserves its generated
`PAPERLESS_SECRET_KEY` using a Kubernetes lookup. A GitOps renderer without
cluster access cannot perform that lookup; production GitOps installations
should use `config.secretKey.existingSecret`.

The bundled PostgreSQL credentials follow the same upgrade-safety principle,
but their source is exclusively `postgresql.auth`. With empty password values,
the Bitnami dependency looks up and reuses the existing PostgreSQL Secret during
an in-cluster Helm upgrade; on a fresh install it generates random values.
Paperless references that dependency Secret directly. For offline GitOps
rendering, set `postgresql.auth.existingSecret` and provide the configured
`postgresql.auth.secretKeys`. Do not copy a bundled password into
`config.database.password`; the schema rejects that ambiguous configuration.

Do not increment `postgresql.credentialsRevision` during this Paperless-only
upgrade: with unchanged credentials the revision must remain `0` (or retain its
previous value). For a separate, planned credential rotation, update the
database or externally managed Secret first, increment
`postgresql.credentialsRevision` in the same reviewed Helm change, and verify
the Paperless rollout. The revision is deliberately non-sensitive; never put a
password or password hash in it or in another pod-template annotation.

Pod annotations no longer contain deterministic hashes of the complete
`config` or `env` blocks because those values may include low-entropy
credentials. Instead, set the non-sensitive `config.secretRevision` to a new
integer whenever another `config` value changes data in the chart-managed
Secret (including `config.oidcProviders`), a scalar `env` value changes, or an
externally managed Secret is updated in place. Keep it at `0` for this upgrade
unless such a change is part of the reviewed values migration. Never copy a
credential or credential hash into the revision.

The bundled Valkey integration supports neither authentication nor TLS because
the parent chart constructs an unauthenticated in-cluster URL. If either is
required, use a separately managed broker, set `valkey.internal=false`, and
reference its complete `redis://` or `rediss://` URL with
`config.redis.existingSecret`. Do not enable `valkey.auth.enabled` or
`valkey.tls.enabled` on the bundled dependency. Likewise,
`postgresql.namespaceOverride` is unsupported: Paperless and the bundled
PostgreSQL credential Secret must remain in the Helm release namespace.

## Backup and restore rehearsal

Take a storage- and database-consistent backup after the task queue is empty.
Keep backup files encrypted and outside the cluster.

1. Export the release and values:

   ```bash
   helm get values paperless-ngx -n paperless-ngx --all \
     >paperless-values-before-0.4.yaml
   helm get manifest paperless-ngx -n paperless-ngx \
     >paperless-manifest-before-0.4.yaml
   ```

2. Back up the application Secret. This file contains credentials and must be
   protected accordingly:

   ```bash
   kubectl get secret paperless-ngx -n paperless-ngx -o yaml \
     >paperless-secret-before-0.4.yaml
   ```

3. Create a PostgreSQL logical dump from the existing PostgreSQL 17 pod:

   ```bash
   POSTGRES_POD=$(kubectl get pod -n paperless-ngx \
     -l app.kubernetes.io/name=postgresql,app.kubernetes.io/instance=paperless-ngx \
     -o jsonpath='{.items[0].metadata.name}')

   kubectl exec -n paperless-ngx "$POSTGRES_POD" -- \
     env PGPASSWORD='<database-password>' \
     pg_dump -U paperless -d paperless --no-owner --no-privileges \
     >paperless-postgresql-17.sql
   ```

4. Snapshot or back up the Paperless data/media/consume/export PVC and the
   PostgreSQL PVC using storage-provider tooling. A database dump alone is not
   a complete Paperless backup.

5. Produce and retain document checksums from the media volume.

6. Restore the database dump into a temporary PostgreSQL 17 database or
   instance and verify that it contains the expected users and documents. The
   automated upgrade test performs this logical restore rehearsal for its
   synthetic dataset with a clean `psql` session, stop-on-error behavior, and a
   single transaction. Create the empty target from `template0`, and use the
   same fail-closed options for a manual rehearsal:

   ```bash
   PGPASSWORD='<database-password>' createdb \
     -U paperless -T template0 paperless_restore
   PGPASSWORD='<database-password>' psql \
     -X --set=ON_ERROR_STOP=1 --single-transaction \
     -U paperless -d paperless_restore \
     <paperless-postgresql-17.sql
   ```

   Before the dump and after the restore, compare exact row counts for at least
   `auth_user`, `documents_document`, `documents_tag`,
   `documents_correspondent`, `documents_documenttype`,
   `documents_customfield`, and `documents_savedview`. A successful `psql`
   process alone is not sufficient restore evidence.

Do not proceed until both the database restore and persistent-file restore have
been rehearsed.

## Controlled upgrade

First inventory every workload sharing the database, broker, or media/search
storage. Separate web Deployments, workers, CronJobs, and Fleet/GitOps releases
are not stopped by this chart. Suspend their reconciliation and autoscaling,
drain tasks, and stop **all** old Paperless processes before migration. Upgrade
every component to the same reviewed application version before resuming it.
The single-Deployment commands below are insufficient for a split installation.
Preserve existing external database/Sentinel settings, custom Django settings,
Secrets, and PVCs. Test custom broker/result-backend configuration and NFS/RWX
storage on an isolated restored copy; the bundled-backend acceptance test does
not validate those integrations.

1. Announce maintenance and stop all new consumers and integrations.
2. Confirm that uploaded documents are processed and no relevant task remains
   pending or running. Confirm the Redis/Valkey broker queue is empty.
3. Disable autoscaling in the migration values (`autoscaling.enabled: false`,
   `replicaCount: 1`) and remove the old HPA before scaling down. Otherwise its
   controller can scale the old Paperless Deployment back up during migration.
   Leave PostgreSQL and Valkey running:

   ```bash
   paperless_old_pods=$(kubectl get pod -n paperless-ngx \
     -l app.kubernetes.io/instance=paperless-ngx,app.kubernetes.io/name=paperless-ngx \
     -o name)
   test -n "$paperless_old_pods"
   kubectl delete hpa paperless-ngx -n paperless-ngx --ignore-not-found
   kubectl scale deployment paperless-ngx -n paperless-ngx --replicas=0
   kubectl rollout status deployment/paperless-ngx -n paperless-ngx --timeout=5m
   for pod in $paperless_old_pods; do
     kubectl wait --for=delete "$pod" -n paperless-ngx --timeout=5m
   done
   remaining=$(kubectl get pod -n paperless-ngx \
     -l app.kubernetes.io/instance=paperless-ngx,app.kubernetes.io/name=paperless-ngx \
     --field-selector='status.phase!=Succeeded,status.phase!=Failed' \
     -o name)
   test -z "$remaining"
   ```

   The chart defaults to a zero-surge, fully unavailable `RollingUpdate` so it
   remains compatible with Helm 4 server-side apply and does not create an
   extra application pod. It does **not** replace this explicit shutdown: only
   scaling to zero and waiting for completion proves that no old Paperless
   process remains when the new version starts. This matters for all upgrade
   baselines when applying database migrations.

4. Upgrade with the reviewed values file and the exact validated chart package:

   ```bash
   candidate=/tmp/paperless-ngx-0.4.4.tgz
   test -f "$candidate"
   helm upgrade paperless-ngx "$candidate" \
     --namespace paperless-ngx \
     --reset-values \
     --values paperless-0.4-values.yaml \
     --wait \
     --timeout 40m
   kubectl rollout status deployment/paperless-ngx \
     -n paperless-ngx --timeout=40m
   kubectl wait pod -n paperless-ngx \
     -l app.kubernetes.io/instance=paperless-ngx,app.kubernetes.io/name=paperless-ngx,app.kubernetes.io/component=web \
     --for=condition=Ready --timeout=40m
   ```

   Do not use `--reuse-values`, `--atomic`, or `--cleanup-on-fail`. An automatic
   Helm rollback cannot reverse Paperless database migrations safely.
   The explicit rollout and readiness waits are required because a fully
   unavailable RollingUpdate can satisfy Helm's availability threshold before
   the new Paperless pod is ready.

   The zero-surge, fully unavailable settings remain active after this upgrade
   and cause downtime on every later application rollout. After accepting the
   completed migration, availability-oriented values such as `maxSurge: 1` and
   `maxUnavailable: 0` may be tested and applied for subsequent upgrades.

5. Follow the Paperless logs. All baselines apply any new database migrations.
   The first upgrade from Paperless 2 additionally converts document checksums
   and rebuilds the incompatible Whoosh search index as Tantivy. An already
   migrated 3.0.5 database does not repeat those conversions; an intentional
   search-language change can still trigger an index rebuild. The startup probe
   permits up to 30 minutes; increase the probe, Helm timeout, and both explicit
   `kubectl` wait timeouts together before upgrading a very large archive rather
   than interrupting these operations.

## Acceptance checks

Before ending maintenance, verify:

- the Paperless pod is Ready and all probes are healthy;
- `/api/status/` reports Paperless 3.5.1, PostgreSQL status `OK`, no unapplied
  migrations, a healthy Redis/Valkey connection, and a healthy search index;
- the bundled legacy rehearsal still reports PostgreSQL 17.6 and uses the
  original PVC; an externally managed database retains its reviewed version
  and storage configuration;
- Valkey still reports version 9.0.5;
- every pre-upgrade PVC name and Kubernetes UID is unchanged;
- ownership and modes of the Paperless data, media, consume, and export mount
  roots are unchanged (or any deliberate correction is reviewed and recorded);
- users and authentication providers still work;
- document counts, tags, correspondents, document types, notes, custom fields,
  saved views, and permissions match the pre-upgrade inventory;
- representative documents download with their original hashes;
- every present original/archive file has a 64-character SHA-256 checksum and
  every integration that consumes it has been updated; investigate any remaining
  32-character value as evidence of a missing media file;
- new documents can be consumed through the API and consume-directory path;
  validate the actual scanner's partial-file delivery separately when used;
- Tantivy returns expected document, note, and custom-field search results;
- pre-/post-consume scripts work without positional arguments;
- `helm test paperless-ngx -n paperless-ngx --logs` succeeds;
- Kubernetes events and Paperless logs contain no repeated errors.

Keep autoscaling disabled until every acceptance check has passed. Re-enable the
HPA only in a separate reviewed Helm change.

## Recovery

Do not run `helm rollback` against a database already changed by the new
Paperless migrations, including the 3.3.4-to-3.5.1 upgrade.

If acceptance fails:

1. Stop Paperless 3 immediately.
2. Preserve diagnostics from pods, events, and logs.
3. Restore the PostgreSQL 17 database from the validated pre-upgrade dump or
   storage snapshot.
4. Restore the Paperless persistent volume from the matching backup.
5. Restore the original Secret, especially the exact `PAPERLESS_SECRET_KEY`.
6. Reinstall the exact original chart and Paperless version with the saved
   pre-upgrade values: `0.3.23`/`2.20.15` for the v2 baseline,
   `0.4.0-experimental.1`/`3.0.5` for the preview, or the matching stable
   pair (`0.4.0`/`3.1.3` or `0.4.3`/`3.3.4`). Only use the matching
   restored database and files, never the database migrated by the failed upgrade.
7. Re-run document-count, authentication, search, and file-hash checks before
   reopening the service.

The bundled `bitnamilegacy/postgresql` 17.6 image remains in this release only
to keep the historical database baseline unchanged during isolated upgrade
tests. It is an archived image, not a current PostgreSQL security release.
New and production deployments should use a maintained external PostgreSQL 17
service ([17.11 at this review](https://www.postgresql.org/docs/17/release-17-11.html))
with `postgresql.enabled=false`, an explicit
`config.database.host`, and externally managed credentials. This PR does not
perform an automatic PostgreSQL 18 migration; that requires a separate,
rehearsed database upgrade after Paperless 3 is stable. The Docker Official
PostgreSQL image is not a drop-in replacement for the Bitnami dependency:
entrypoints, environment variables, directory layout, and ownership differ.
Use a separately tested database deployment and restore/migration procedure
instead of merely changing `postgresql.image.repository`.
