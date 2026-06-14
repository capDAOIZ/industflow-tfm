# Step 2: domain model and data-quality contract

This step defines which records are eligible for each KPI and makes known data
limitations explicit. The contract is executable in
`industflow_starter/domain.py`; it is not only documentation.

## Commands

```powershell
.\.venv\Scripts\mip.exe catalog
.\.venv\Scripts\mip.exe catalog --json

.\.venv\Scripts\mip.exe quality
.\.venv\Scripts\mip.exe quality --json
```

`mip catalog` publishes entity grains, KPI formulas, eligibility rules, units,
and limitations. `mip quality` profiles the current data against those rules.

Quality findings have three severities:

- `INFO`: expected profile or usable denominator.
- `WARNING`: data remains available but must be excluded or interpreted with a
  documented limitation.
- `ERROR`: structural problem that makes the quality contract fail.

## Entity grains

| Entity | Grain | Primary analytical time |
| --- | --- | --- |
| Product | One serialized produced piece | `products.createdAt` |
| Step | One configured step instance on one product | `products.steps.createdAt` |
| Attempt | One item in a step's `stepData[]` history | `stepData[].createdAt` |
| Workshift | One line x shift date x shift number | `workshifts.startedAt` |
| Line | One production-line definition | configuration |
| Station | One terminal or station | configuration |
| Defect code | One controlled codebook entry | configuration |

## Canonical joins

References use different storage shapes and must not be treated as equivalent:

| Relationship | Source field | Target | Join rule |
| --- | --- | --- | --- |
| Workshift to line | `workshifts.line.$id` | `lines._id` | DBRef id |
| Product creation station | `products.createdFrom` | `stations._id` | plain ObjectId |
| Latest step station | `products.steps.lastData.createdFrom` | `stations._id` | plain ObjectId |
| Product to steps | `products.steps[]` | `products.steps._id` | array of plain ObjectIds |
| Product to defect history | `products._id` | `products.defect_history.productId` | convert ObjectId to string |
| Product defect to codebook | `products.productDefect.defectCode` | `defectcode.code` | string, active `entityType=product` |

Missing station and defect-code joins are preserved as quality warnings. A
failed join must not silently remove the originating product or step from a
different KPI.

## Canonical KPI rules

### Scrap rate

```text
completed NOK products / all completed products
```

Eligibility: `deleted=false` and `done=true`. Final product `status` is
authoritative. Missing defect attribution does not remove a NOK product from
scrap.

### First Pass Yield

```text
passed eligible first attempts / all eligible first attempts
```

Eligibility: `stepData[0]` exists, is non-skipped, and has a boolean status.
`done=true` is deliberately not required because this bundle contains recorded
failed first attempts whose `done` flag is false. This is step-level FPY, not
whole-product rolled throughput yield.

### Rework rate

```text
steps with more than one attempt / steps with attempt history
```

A repeated attempt is treated as a rework signal. It does not prove that a
formal rework order existed.

### Shift fulfillment

Creating fulfillment is `created / expectedCreatingOutput`. Packing fulfillment
is `finished / expectedPackingOutput`.

By default only **observed shifts** are comparable: a shift must contain created
output, finished output, or downtime. Shifts with no activity are classified as
`scheduled_only` because this static bundle cannot distinguish a scheduled
future shift from a completed shift with genuinely zero output.

### Downtime

Use non-cancelled entries with a positive calculated duration no greater than
the shift duration. Duration is computed from the stored hour/minute fields.

### Operational cycle time

Use `lastData.endAt - lastData.startAt` only when it is non-negative and no
longer than eight hours. Longer values and negative values remain visible as
quality exceptions but cannot enter operational baselines.

## Known limitations established from the supplied bundle

- NOK products without defect attribution exist. Scrap and defect-attribution
  analysis therefore have different denominators.
- Some OK products retain a defect code.
- Scheduled-only workshifts exist and are excluded from default comparisons.
- Negative and multi-day latest cycle durations exist.
- Some station references are absent from the redacted station collection.
- Some used product defect codes are absent from the active codebook.
- Operator identity, full tool definitions, recipes, and complete process
  telemetry are unavailable.

These are limitations, not reasons to mutate or silently discard source data.
The `mip` CLI configures UTF-8 output so non-ASCII step names are preserved.

## Supplied bundle profile

The current quality contract identifies:

- `17,073` completed products eligible for scrap rate;
- `217` completed NOK products without a defect code;
- `228` observed shifts and `120` scheduled-only shifts;
- `472,230` first attempts eligible for FPY;
- `9,839` step instances with more than one attempt;
- `28` negative and `50` over-shift latest cycle durations;
- `8` distinct used product defect codes absent from the active codebook.

Run `mip quality` after every import because these values belong to the current
bundle, not to the permanent KPI definitions.

## Completion contract

Step 2 is complete when:

- entity grains and joins are documented;
- every core KPI has formula, eligibility, unit, and limitation;
- canonical queries apply those eligibility rules;
- quality findings are machine-readable;
- the supplied bundle passes structural checks;
- tests protect the domain rules from accidental regression.
