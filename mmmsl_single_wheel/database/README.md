# PostgreSQL migration and sandbox verification

## Scope

These scripts add the independent `mmmsl` schema. They do not alter the upstream `public.vehicles`, `public.components`, `public.wear_records`, ORM models or old API routes. The migration targets PostgreSQL 15 or later and deliberately requires both database name `mmmsl_test` and session setting `mmmsl.sandbox=on`. This release provides an isolated validation migration; a production rollout and existing-data mapping require a separate reviewed migration.

The baseline initialization file and current ORM are structurally inconsistent. Consequently the sandbox creates a **minimal synthetic legacy contract**, not the whole upstream application. It never executes upstream `init.sql`, which includes connection switching, demo seeds and user grants.

## Files and execution

- `migrations/003_mmmsl_single_wheel.up.sql`: atomic, additive schema creation; repeated execution is refused before mutation.
- `migrations/003_mmmsl_single_wheel.down.sql`: atomic rollback only when every business table is empty; no `CASCADE` and no shared `btree_gist` removal.
- `tests/000_bootstrap_legacy.sql`: three minimal legacy tables and fingerprints of synthetic rows.
- `tests/010_regression.sql`: assertions and negative cases, with all test mutations rolled back.
- `../fixtures/import_simulated.sql`: the shared Python-generated dataset, used twice to check replay idempotency.

From the package directory on Windows:

```powershell
.\scripts\run_postgres_sandbox.ps1
```

On Linux:

```bash
bash scripts/run_postgres_sandbox.sh
```

The driver requires Python 3.10+ and local Docker Compose v2. It inspects the Docker context before contacting a daemon and refuses remote endpoints or an ambient `DOCKER_HOST`. It creates a unique project with only `postgres:15-alpine`, a private internal network and tmpfs storage. There are no host ports, bind mounts or persistent volumes. PostgreSQL TCP listening is disabled; all SQL is supplied on stdin to `psql` over the container's Unix socket. An explicit empty env file prevents loading repository `.env` files. Production database URL/PG variables are not forwarded.

The driver records its actual status in `results/postgres_execution.json` and its commands/results in `results/postgres_execution.log`. A missing Docker installation produces `NOT_RUN`, not `PASS`. Cleanup failure is a failed run. The image may need to be downloaded on the first run.

## Data integrity

All observations keep their raw decimal precision in unconstrained-scale `NUMERIC`. Geometry must be finite and positive, but values below 770 mm or 23 mm are deliberately recordable: limits are assessment rules, not input filters that conceal out-of-limit readings.

The model separates formations, physical wheels/wheelsets, installed segments, odometer epochs, inspections, import batches and measurements. Composite foreign keys keep their train, car, axle, side, physical identity, profile and simulated/observed context aligned. GiST exclusion constraints prevent overlapping assignments, overlapping train formations/epochs, and different wheelsets on the left/right sides of one simultaneous axle position. Source data marked `SIMULATED` must use `SIM-` identifiers.

Measurement history refuses UPDATE, DELETE and TRUNCATE. Referenced context cannot be reinterpreted. An open used segment may be closed once with bounds retaining every recorded observation. Used formation/odometer intervals may also close once, after all their segments have closed and all inspections fit. Other context changes require a separately reviewed correction/versioning process.

A BASELINE must equal its segment's starting time and mileage and is unique per segment. PRE_REPROFILE requires a closed segment, may lie exactly at its end, and prevents later records in that segment, including out-of-order imports. Occupancy intervals are half-open `[start,end)`; an old PRE observation and a new BASELINE can share a physical instant in separate inspections.

## Rate and current-value semantics

`v_interval_rates` evaluates adjacent records within each segment:

```
diameter rate = (previous diameter - current diameter) × 10,000 / mileage increment
flange rate   = (previous flange   - current flange)   × 10,000 / mileage increment
```

LAG includes every record. Quarantined points are barriers and are never removed to manufacture a longer usable interval. Nonpositive mileage increments and increasing dimensions remain visible as INVALID intervals, with NULL calculated rates. No negative loss is clamped to zero.

`v_latest_by_segment` is an all-time history view. `v_current_measurements` only considers measurements up to the current timestamp in currently active segments. It retains the latest quarantine, and new segments without measurements appear with NULL readings. Future measurements cannot leak into the current view.

A VALID interval means the local arithmetic checks passed; it is not an engineering approval of the segment, metrology or forecast. S1/S2 applicability, whole-formation completeness, forecast gates and control evidence are assessed by the offline Python layer.

## Legacy integration boundary

No old `wear_value` is automatically assigned a physical meaning; no current vehicle mileage is used to fill a historical measurement. Existing `wheelset_statistics` records need verified definitions of side, physical wheel and history before any mapping.

A future optional `legacy_vehicle_links` table should use the following minimal reviewed mapping:

| Field | Requirement |
| --- | --- |
| formation_id | FK to `mmmsl.formations`; identifies the dated formation version |
| legacy_vehicle_id | UUID FK to the stable existing `public.vehicles(id)` |
| mapping_source_ref | Controlled evidence identifying this legacy vehicle and formation |
| reviewed_by | Identified reviewer |
| reviewed_at | Timezone-aware review timestamp |
| review_evidence_ref | Traceable approval/evidence reference |

Only reviewed mappings should be inserted. Vehicle-number spelling, generated car names and old current-wear values are insufficient mapping evidence. This table is deliberately not included in the principal migration, so the new model does not assume that either conflicting legacy column naming convention has been repaired.

## Validation status

At authoring time, Python syntax, Bash syntax, configuration shape, selected source hashes and the isolated upstream UUID bug reproduction were checked. The driver was actually invoked in this workspace and returned **NOT_RUN because Docker is unavailable**; see `results/postgres_execution.json`. **PostgreSQL migration/constraint execution is unverified until the sandbox driver actually succeeds on a machine with Docker.** Do not interpret the presence of SQL assertions as a passing database test.

The script covers empty rollback, repeated-migration refusal, sandbox opt-in enforcement, repeated fixture import, 192 retained observations, 96 valid intervals, exact 1.2/1.0 mm per 10,000 km arithmetic, raw 769.9999/22.9999 storage, identity and overlap failures, quarantine barriers, reprofile boundaries, parent interval closure, future-value isolation, immutability, and nonempty rollback refusal. Every input is synthetic.

