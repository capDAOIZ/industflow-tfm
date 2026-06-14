# Entrega del TFM de Mario Garrido Martín

Esta entrega contiene el código fuente, la memoria académica, los datos
históricos suministrados y las evidencias técnicas finales.

## Requisitos previos

- Windows 10 u 11 con PowerShell.
- Python 3.11 o superior.
- Docker Desktop.
- Ollama es opcional y puede instalarse mediante el asistente.
- Al menos 8 GB de espacio libre durante la instalación.

## Instalación y arranque

Desde la carpeta raíz de esta entrega:

```powershell
cd proyecto\industflow-analytics-starter
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\bootstrap.ps1 -ImportSource -DataPath ..\..\bundle\data
```

El primer arranque puede tardar entre 15 y 30 minutos según el equipo y la
conexión, porque instala dependencias, descarga modelos locales, importa los
datos y ejecuta la verificación técnica completa.

El asistente comprueba Ollama durante el arranque. Si no esta instalado,
pregunta antes de instalarlo mediante `winget` y antes de descargar los modelos
locales que falten. No reinstala Ollama ni descarga de nuevo modelos existentes.
Si se rechaza, el proyecto continua utilizando respuestas controladas.

Modos disponibles:

```powershell
.\scripts\bootstrap.ps1 -OllamaMode Install
.\scripts\bootstrap.ps1 -OllamaMode Skip
```

Cuando termine, abrir:

```text
http://127.0.0.1:8010/
```

## Recorrido recomendado

1. Abrir **Ask** y formular una pregunta sobre pérdidas de producción.
2. Revisar **Priority** para consultar incidentes y hallazgos.
3. Abrir una investigación y su evidencia técnica.
4. Consultar **Workforce Context**, que utiliza únicamente operadores sintéticos.
5. Revisar informes, memoria auditable y planes operativos.

## Verificación

Los resultados finales ya están guardados en `evidencias/`. Para repetirlos:

```powershell
.\scripts\verify-fast.ps1
.\scripts\verify-full.ps1
```

## Bases de datos y seguridad

- `mip`: muestra histórica protegida. La aplicación solo realiza análisis de
  lectura y únicamente la importación confirmada puede reemplazarla.
- `mip_demo`: entorno modificable donde se almacenan simulación, conversación,
  incidentes, investigaciones y memoria operativa.

Los modelos locales de Ollama no ejecutan consultas MongoDB libres. Toda
analítica se realiza mediante herramientas aprobadas y de solo lectura.

## Limitaciones

- La conexión continua utiliza eventos sintéticos reproducibles; no existe una
  conexión con una fábrica real.
- El proyecto no ha sido validado en producción industrial.
- Las correlaciones, hipótesis y recomendaciones no demuestran causalidad.
