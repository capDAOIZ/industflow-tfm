# Demostracion de produccion simulada en directo

## Objetivo

La demostracion sustituye una conexion empresarial real por una fabrica
sintetica reproducible. Parte de la muestra entregada, pero trabaja siempre
sobre una base aislada llamada `mip_demo`.

El simulador no inventa un esquema alternativo. Calcula un perfil historico y
reutiliza documentos reales como plantillas para conservar:

- tipos BSON y documentos anidados;
- DBRefs y relaciones entre productos y pasos;
- lineas, estaciones, definiciones de pasos y codigos de defecto validos;
- probabilidades historicas de scrap, fallo y reintento;
- distribuciones historicas de tiempos de ciclo.

Cada documento sintetico recibe identificadores y fechas nuevos. Con la misma
semilla y fecha inicial se obtiene exactamente el mismo resultado.
Repetir exactamente la misma ejecucion es idempotente; usar otra fecha inicial
crea documentos nuevos aunque se conserve la semilla.

## Seguridad

- `mip` es la muestra original y nunca recibe escrituras del simulador.
- `mip_demo` se puede eliminar y reconstruir en cualquier momento.
- `demo init` solo permite nombres que empiecen por `mip_demo`.
- Los documentos generados entran mediante `IncrementalIngestor`.
- Se mantienen checkpoints, idempotencia, reintentos y dead letters.

## Preparacion

```powershell
.\.venv\Scripts\mip.exe demo init --database mip_demo
.\.venv\Scripts\mip.exe demo status --database mip_demo
```

La inicializacion copia las siete colecciones y sus indices, y guarda el perfil
historico en `_mip_demo_state`.

## Escenarios

| Escenario | Comportamiento |
|---|---|
| `normal` | Scrap, fallos, reintentos y ciclos cercanos al perfil historico |
| `defect_spike` | Probabilidad de producto NOK elevada |
| `station_slowdown` | Ciclos, fallos y reintentos elevados en una estacion objetivo |
| `shift_underperformance` | Produccion final y cumplimiento del turno reducidos |
| `mixed` | Combina las tres desviaciones anteriores |

Los resultados de `station_slowdown` y `mixed` incluyen `target_station_id`
para identificar la estacion afectada.

## Ejecucion

Produccion normal reproducible:

```powershell
.\.venv\Scripts\mip.exe demo run --database mip_demo `
  --scenario normal --cycles 3 --products 20 --seed 42 `
  --start-at 2026-06-10T08:00:00+00:00
```

Anomalia mixta:

```powershell
.\.venv\Scripts\mip.exe demo run --database mip_demo `
  --scenario mixed --cycles 1 --products 50 --seed 2026
```

`--interval 2` introduce dos segundos entre ciclos. `--no-observer` permite
generar datos sin lanzar la observacion automatica.

## Interfaz y consultas sobre la demo

Los comandos existentes aceptan la URI de `mip_demo`:

```powershell
.\.venv\Scripts\mip.exe --uri mongodb://localhost:27017/mip_demo observe findings
.\.venv\Scripts\mip.exe --uri mongodb://localhost:27017/mip_demo analyze step_failure_ranking
```

Para abrir la API y la interfaz contra la simulacion:

```powershell
$env:MONGO_URI="mongodb://localhost:27017/mip_demo"
.\.venv\Scripts\mip.exe serve
```

Al terminar, se puede volver a la muestra original:

```powershell
$env:MONGO_URI="mongodb://localhost:27017/mip"
```

## Perfil actual de la muestra

La inicializacion realizada el 10 de junio de 2026 obtuvo:

- scrap historico aproximado: `4,12 %`;
- reintentos historicos aproximados: `2,08 %`;
- mediana de ciclo operacional: `4,77 s`;
- percentil 90 de ciclo operacional: `31,07 s`.

Estos valores se recalculan cada vez que se reinicializa la demo.
