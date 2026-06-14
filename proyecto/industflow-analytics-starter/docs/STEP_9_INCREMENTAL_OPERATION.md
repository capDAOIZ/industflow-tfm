# Paso 9: datos incrementales y operacion continua

## Alcance implementado

El sistema acepta lotes JSONL o llamadas API con el contrato
`incremental_event_v1`. Cada evento identifica fuente, particion, secuencia,
coleccion, operacion y documento. La escritura se realiza exclusivamente sobre
la base analitica configurada en `MONGO_URI`.

La fuente productiva se configura por separado mediante
`MIP_SOURCE_MONGO_URI`. Debe usar credenciales de solo lectura y nunca puede
ser igual a `MONGO_URI`. El adaptador externo de Change Streams, CDC o
exportacion incremental debe transformar sus cambios al contrato definido.

## Garantias

- Identidad determinista e idempotencia por evento.
- Checkpoint independiente por fuente y particion.
- Deteccion de huecos de secuencia y reintento posterior.
- Upsert y borrado logico controlados solo en colecciones permitidas.
- Registro de ejecuciones, eventos, errores y dead letters.
- Activacion del observador solo cuando se aplican cambios.
- Lotes correctos archivados en `processed/`; lotes incompletos en `failed/`.
- Estado operativo disponible por CLI y API.

## Contrato de evento

```json
{
  "source": "factory-cdc",
  "partition": "products",
  "sequence": 1,
  "collection": "products",
  "operation": "upsert",
  "document": {"_id": "product-id"},
  "occurred_at": "2026-06-09T10:00:00Z"
}
```

Las colecciones y operaciones ajenas a la lista aprobada se rechazan y quedan
registradas para diagnostico.

## Operacion

```bash
.venv/Scripts/mip stream ingest events.jsonl
.venv/Scripts/mip stream retry
.venv/Scripts/mip stream status
.venv/Scripts/mip stream loop incoming --interval 10
```

API:

- `GET /api/stream/status`
- `POST /api/stream/events`
- `POST /api/stream/retry`

## Limite actual

El repositorio contiene la capa fiable de recepcion y procesamiento, pero no
se conecta por defecto a una base productiva real. Para operacion directa hace
falta elegir y configurar el adaptador de origen, credenciales de solo lectura,
red, alertas externas y despliegue. Esta dependencia externa no cambia el
motor analitico ni el contrato incremental.
