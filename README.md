# Industflow TFM

Entrega autocontenida del Trabajo Fin de Master de Mario Garrido Martin.

Incluye el proyecto completo, la memoria academica, evidencias tecnicas
verificadas y los siete archivos historicos JSONL suministrados.

## Requisitos previos

- Windows 10 u 11 con PowerShell.
- Git y Git LFS.
- Python 3.11 o superior.
- Docker Desktop instalado.
- Al menos 8 GB de espacio libre.
- Ollama es opcional y puede instalarse mediante el asistente.

## Clonacion, instalacion y arranque

Ejecutar desde PowerShell:

```powershell
git lfs install
git clone https://github.com/capDAOIZ/industflow-tfm.git
cd industflow-tfm
git lfs pull

cd proyecto\industflow-analytics-starter
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\bootstrap.ps1 -ImportSource -DataPath ..\..\bundle\data
```

Los datos historicos utilizan Git LFS porque ocupan aproximadamente 849 MB.
No se recomienda utilizar **Download ZIP** de GitHub, ya que puede no incluir
el contenido real administrado mediante Git LFS.

El primer arranque puede tardar entre 15 y 30 minutos segun el equipo y la
conexion. El proceso prepara el entorno Python, inicia MongoDB, importa los
datos, configura la demostracion, verifica el sistema y arranca la aplicacion.

Cuando termine, abrir:

```text
http://127.0.0.1:8010/
```

## Configuracion opcional de Ollama

Durante el arranque se comprueba Ollama. Si no esta instalado, el asistente
pregunta antes de instalarlo mediante `winget` y antes de descargar los modelos
locales que falten.

No reinstala Ollama ni vuelve a descargar modelos existentes. Si se rechaza, el
proyecto continua mediante respuestas controladas y recuperacion lexica.

Modos disponibles:

```powershell
# Preguntar antes de instalar o descargar. Es el modo predeterminado.
.\scripts\bootstrap.ps1 -OllamaMode Ask

# Instalar Ollama y descargar modelos ausentes automaticamente.
.\scripts\bootstrap.ps1 -OllamaMode Install

# No instalar ni preparar Ollama.
.\scripts\bootstrap.ps1 -OllamaMode Skip
```

## Arranques posteriores

La importacion historica solo es necesaria durante la primera instalacion.
Para volver a iniciar el proyecto:

```powershell
cd industflow-tfm\proyecto\industflow-analytics-starter
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\start-demo.ps1
```

## Recorrido recomendado

1. Abrir **Ask** y formular una pregunta sobre perdidas de produccion.
2. Revisar **Priority** para consultar incidentes y hallazgos.
3. Abrir una investigacion y consultar su evidencia tecnica.
4. Consultar **Workforce Context**, que utiliza operadores sinteticos.
5. Revisar la memoria auditable y los planes operativos.

## Verificacion

Los resultados finales ya estan guardados en [`evidencias/`](evidencias/).
Para repetir las comprobaciones:

```powershell
.\scripts\verify-fast.ps1
.\scripts\verify-full.ps1
```

La verificacion completa puede tardar varios minutos. No es necesaria para
utilizar la aplicacion porque las evidencias finales ya estan incluidas.

## Bases de datos y seguridad

- `mip`: muestra historica protegida. La aplicacion solo realiza analisis de
  lectura y su importacion requiere confirmacion explicita.
- `mip_demo`: entorno modificable donde se almacenan simulacion, conversacion,
  incidentes, investigaciones y memoria operativa.

Ollama no genera ni ejecuta consultas MongoDB libres. Toda analitica utiliza
herramientas aprobadas y de solo lectura.

## Contenido principal

- [`memoria/TFM_Mario_Garrido_Martin.pdf`](memoria/TFM_Mario_Garrido_Martin.pdf):
  memoria academica.
- [`proyecto/industflow-analytics-starter/`](proyecto/industflow-analytics-starter/):
  codigo fuente y documentacion tecnica.
- [`bundle/data/`](bundle/data/): muestra historica administrada mediante Git LFS.
- [`evidencias/`](evidencias/): auditoria, evaluacion y hashes de integridad.
- [`LEEME_PRIMERO.md`](LEEME_PRIMERO.md): guia equivalente para la carpeta o
  entrega ZIP descargada fuera de GitHub.

## Limitaciones

- La conexion continua utiliza eventos sinteticos reproducibles; no existe una
  conexion con una fabrica real.
- El proyecto no ha sido validado en produccion industrial.
- Las correlaciones, hipotesis y recomendaciones no demuestran causalidad.
