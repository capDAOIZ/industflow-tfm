# Roadmap general: sistema de inteligencia de produccion

## Vision

Construir la capa de inteligencia de produccion descrita en el PDF:

- observa datos de produccion de forma persistente;
- detecta patrones, anomalias, perdidas y cuellos de botella;
- investiga hallazgos mediante herramientas y consultas read-only;
- genera informes, insights y recomendaciones para investigar;
- permite consultas abiertas en lenguaje natural;
- conserva memoria y auditoria de todos los analisis;
- comienza localmente con MongoDB y Ollama;
- queda preparada para recibir datos continuos y migrar a cloud.

El sistema se construira de abajo arriba. Cada paso debe quedar probado y ser
utilizable antes de anadir la siguiente capa.

## Principios de avance

1. **Mantener la vision completa.** Los primeros pasos son partes del sistema
   final, no demos desechables.
2. **Datos antes que IA.** El agente solo puede razonar correctamente si la
   capa de datos y las metricas son fiables.
3. **Evidencia antes que explicacion.** Todo hallazgo debe enlazar a consultas,
   parametros y resultados.
4. **Lectura segura.** Ningun agente modifica produccion ni ejecuta consultas
   sin validar.
5. **Incrementos verticales.** Al terminar cada paso debe existir una capacidad
   demostrable.
6. **No avanzar por calendario.** Se avanza cuando se cumple el criterio de
   salida del paso.

## Mapa de construccion

```text
Paso 1  Base reproducible
   |
Paso 2  Modelo de dominio y calidad de datos
   |
Paso 3  Motor analitico y herramientas
   |
Paso 4  Observador continuo y hallazgos
   |
Paso 5  Agente investigador
   |
Paso 6  Memoria, auditoria e informes
   |
Paso 7  Lenguaje natural e interfaz
   |
Paso 8  Evaluacion y seguridad
   |
Paso 9  Datos constantes y operacion real
```

## Paso 1. Base reproducible del proyecto

### Objetivo

Conseguir que cualquier desarrollador pueda levantar el sistema, importar el
bundle y verificar que los datos estan disponibles y sanos.

### Trabajo

- Mantener un unico repositorio de trabajo.
- Levantar MongoDB 7 mediante Docker Compose.
- Configurar el entorno Python y dependencias.
- Importar el bundle de manera reproducible.
- Crear indices.
- Ejecutar las consultas iniciales.
- Crear un comando de health check.
- Congelar los conteos esperados y documentar problemas conocidos.
- Preparar estructura de configuracion y variables de entorno.

### Entregable

Una base local reproducible con datos cargados y un diagnostico automatico.

### Criterio de salida

- La instalacion desde cero esta documentada.
- Las siete colecciones se importan correctamente.
- Las consultas iniciales funcionan.
- El health check detecta una importacion incompleta o inconsistente.

### Estado actual

- MongoDB 7 mediante Docker Compose: **completado**.
- Entorno Python local: **completado**.
- Importacion de 504.947 documentos e indices: **completado**.
- Ejecucion de consultas iniciales: **completado**.
- Health check, configuracion y tests reproducibles: **completado**.

**Estado del paso:** completado.

## Paso 2. Modelo de dominio y calidad de datos

### Objetivo

Ensenar al sistema que significan los datos y establecer que registros pueden
compararse de forma valida.

### Trabajo

- Definir formalmente producto, paso, intento, linea, estacion, turno, defecto
  y downtime.
- Documentar relaciones y reglas de join.
- Definir datos completos, incompletos, futuros y atipicos.
- Resolver casos como turnos creados pero aun no ejecutados.
- Definir KPI con formula, filtros, unidad y limitaciones:
  - output y fulfillment;
  - scrap rate;
  - First Pass Yield;
  - rework;
  - downtime;
  - cycle time.
- Crear perfiles y tests de calidad.
- Crear un catalogo semantico legible por codigo y por agentes.

### Entregable

Un contrato de datos y KPI probado que evita interpretaciones incorrectas.

### Criterio de salida

Cada KPI tiene definicion, consulta de referencia, test y ejemplo validado.

### Estado actual

- Granos de entidades y relaciones documentados: **completado**.
- Reglas de elegibilidad y formulas de KPI ejecutables: **completado**.
- Perfil de calidad y limitaciones machine-readable: **completado**.
- Consultas canonicas alineadas con el contrato: **completado**.
- Tests unitarios y de integracion: **completado**.

**Estado del paso:** completado.

## Paso 3. Motor analitico y herramientas

### Objetivo

Crear las capacidades que utilizaran tanto los agentes autonomos como las
preguntas de usuarios.

### Trabajo

- Parametrizar consultas por periodo, linea, estacion, turno, producto y paso.
- Crear herramientas para ranking, comparacion y drill-down.
- Calcular baselines historicas para grupos comparables.
- Implementar deteccion explicable de desviaciones y anomalias.
- Definir contratos tipados de entrada y salida.
- Aplicar limites de tiempo, rango y tamano de resultados.
- Probar que las herramientas son read-only.

### Entregable

Una libreria de analitica industrial capaz de investigar los datos sin LLM.

### Criterio de salida

El motor puede descubrir, cuantificar y explicar hallazgos relevantes usando
evidencia estructurada.

### Estado actual

- Registro extensible de herramientas y contratos: **completado**.
- Filtros por periodo, dimensiones y limites operativos: **completado**.
- Rankings de perdidas, fallos y rework: **completado**.
- Comparacion de turnos observados: **completado**.
- Senales explicables de anomalias de cycle time: **completado**.
- Validacion read-only, evidencia estructurada y tests: **completado**.

**Estado del paso:** completado.

## Paso 4. Observador continuo y generacion de hallazgos

### Objetivo

Pasar de analisis manual a un sistema persistente que decide cuando analizar.

### Trabajo

- Crear un ciclo programado de observacion.
- Detectar nuevos datos o ventanas aun no analizadas.
- Ejecutar una bateria inicial de analisis.
- Convertir desviaciones en objetos de hallazgo estructurados.
- Priorizar hallazgos por impacto, confianza y novedad.
- Evitar repetir hallazgos ya conocidos.
- Preparar una abstraccion de fuente de datos para sustituir el bundle por
  cambios continuos en el futuro.

### Entregable

Un observador que analiza periodicamente los datos y produce hallazgos sin que
un usuario tenga que preguntar.

### Criterio de salida

Una ejecucion programada produce hallazgos nuevos, trazables y sin duplicados.

### Estado actual

- Abstraccion reemplazable de fuente de datos: **completado**.
- Deteccion de cambios y checkpoint persistente: **completado**.
- Ciclo programado y recuperacion de fallos: **completado**.
- Conversion de senales en hallazgos estructurados: **completado**.
- Prioridad por impacto, confianza y novedad: **completado**.
- Deduplicacion, ejecuciones y evidencia persistidas: **completado**.
- CLI, documentacion y tests de integracion: **completado**.

**Estado del paso:** completado.

## Paso 5. Agente investigador

### Objetivo

Permitir que el sistema profundice automaticamente cuando encuentra una senal
relevante.

### Trabajo

- Configurar Ollama y seleccionar un modelo local.
- Implementar un flujo de investigacion controlado.
- Dar acceso al agente a las herramientas analiticas aprobadas.
- Permitir consultas MongoDB dinamicas solo mediante un validador read-only.
- Hacer que el agente formule hipotesis y seleccione comparaciones adicionales.
- Separar hechos observados, inferencias y limitaciones.
- Detener investigaciones sin evidencia suficiente.

### Entregable

Un agente que recibe un hallazgo, investiga posibles concentraciones o
relaciones y devuelve una conclusion respaldada por evidencia.

### Criterio de salida

El agente amplia hallazgos sin inventar cifras, ejecutar escrituras ni afirmar
causalidad no demostrada.

### Estado actual

- Plan de investigacion determinista por tipo de hallazgo: **completado**.
- Acceso exclusivo a herramientas analiticas aprobadas: **completado**.
- Filtros de profundizacion por paso y estacion: **completado**.
- Persistencia de ejecuciones, evidencia e investigaciones: **completado**.
- Separacion de hechos, hipotesis y limitaciones: **completado**.
- Parada por evidencia insuficiente: **completado**.
- Narrativa opcional con Ollama y fallback determinista: **completado**.
- Consultas MongoDB dinamicas: **bloqueadas por seguridad hasta disponer de un
  contrato restringido y credencial read-only a nivel servidor**.

**Estado del paso:** completado con consultas dinamicas deliberadamente
bloqueadas.

## Paso 6. Memoria, auditoria e informes automaticos

### Objetivo

Convertir analisis aislados en un sistema persistente, explicable y util para
operaciones.

### Trabajo

- Guardar ejecuciones, consultas, resultados, hallazgos e investigaciones.
- Versionar prompts, herramientas y modelos.
- Relacionar hallazgos actuales con hallazgos historicos.
- Generar informes automaticos por turno, dia y periodo.
- Crear recomendaciones redactadas como acciones de investigacion.
- Mantener evidencia enlazada desde cada afirmacion.

### Entregable

Una memoria auditable y un generador de informes automaticos verificables.

### Criterio de salida

Cada informe puede reconstruirse desde los datos, herramientas y prompts que
lo generaron.

### Estado actual

- Memoria de hallazgos, investigaciones y ejecuciones enlazada: **completado**.
- Relacion de hallazgos actuales, relacionados e historial de investigaciones:
  **completado**.
- Informes por turno, dia y periodo: **completado**.
- Recomendaciones como acciones de investigacion verificables: **completado**.
- Evidencia, contratos de herramientas, prompts y modelos versionados:
  **completado**.
- Instantanea autosuficiente y hash SHA-256 de integridad: **completado**.
- Comando de reconstruccion y verificacion de referencias: **completado**.

**Estado del paso:** completado.

## Paso 7. Lenguaje natural e interfaz

### Objetivo

Permitir que usuarios no tecnicos consulten el sistema y exploren hallazgos.

### Trabajo

- Crear API para preguntas, informes, hallazgos y auditoria.
- Resolver intenciones, fechas, entidades y filtros.
- Permitir preguntas abiertas mediante herramientas y consultas validadas.
- Mostrar respuesta, evidencia, filtros y limitaciones.
- Permitir continuar una investigacion desde un hallazgo.
- Crear una interfaz inicial de chat y exploracion.

### Entregable

Una interfaz donde el usuario puede preguntar, verificar y profundizar.

### Criterio de salida

Usuarios no tecnicos obtienen respuestas verificables sin conocer MongoDB.

### Estado actual

- API local para salud, hallazgos, investigaciones, informes y auditoria:
  **completado**.
- Resolucion controlada de intenciones en espanol e ingles: **completado**.
- Preguntas analiticas mediante herramientas aprobadas: **completado**.
- Rechazo de consultas desconocidas o destructivas sin ejecutar herramientas:
  **completado**.
- Persistencia de preguntas, intenciones, evidencia y limitaciones:
  **completado**.
- Continuacion de investigaciones desde hallazgos mediante API: **completado**.
- Interfaz inicial de consulta y exploracion: **completado**.

**Estado del paso:** completado.

## Paso 8. Evaluacion, seguridad y fiabilidad

### Objetivo

Medir si el sistema es correcto, seguro y suficientemente util.

### Trabajo

- Crear conjuntos de evaluacion de preguntas e investigaciones.
- Medir seleccion de herramientas, fidelidad numerica y calidad de hallazgos.
- Probar ataques de prompt y consultas prohibidas.
- Evaluar falsos positivos y ruido de alertas.
- Medir latencia, estabilidad y uso de recursos.
- Incorporar feedback de responsables de produccion.

### Entregable

Una evaluacion repetible con riesgos y calidad cuantificados.

### Criterio de salida

El sistema cumple umbrales acordados de seguridad, precision y utilidad.

### Estado actual

- Conjuntos repetibles de preguntas, seguridad y reconciliacion numerica:
  **completado**.
- Medicion de seleccion de herramientas y fidelidad numerica: **completado**.
- Ataques destructivos y consultas no soportadas: **completado**.
- Validez, duplicados y volumen de hallazgos como proxy de ruido:
  **completado**.
- Verificacion de investigaciones, informes y estabilidad determinista:
  **completado**.
- Latencia y memoria Python maxima medidas contra umbrales: **completado**.
- Registro de feedback de responsables de produccion: **completado**.
- Falsos positivos reales: **pendientes de etiquetas de responsables de
  produccion; el sistema ya puede registrarlas e incorporarlas**.

**Estado del paso:** completado con validacion humana pendiente.

## Paso 9. Datos constantes y operacion real

### Objetivo

Sustituir el bundle estatico por datos continuos sin reescribir el sistema.

### Trabajo

- Implementar Change Streams, CDC o exportaciones incrementales.
- Gestionar checkpoints, duplicados, actualizaciones y reintentos.
- Separar la base analitica de la base productiva.
- Recalcular solo metricas afectadas.
- Activar observaciones mediante eventos.
- Anadir monitorizacion, alertas operativas y recuperacion ante fallos.
- Evaluar despliegue cloud cuando exista una razon medida.

### Entregable

Un servicio de inteligencia conectado a un flujo constante de produccion.

### Criterio de salida

El sistema procesa datos continuos de forma fiable sin afectar produccion.

### Estado actual

- Contrato incremental versionado para JSONL, API y adaptadores CDC:
  **completado**.
- Idempotencia, checkpoints por particion, huecos y reintentos:
  **completado**.
- Aplicacion controlada sobre la base analitica y borrado logico:
  **completado**.
- Activacion del observador tras cambios aplicados: **completado**.
- Registro de ejecuciones, estado, errores y dead letters: **completado**.
- Separacion configurable de la fuente productiva con credenciales de solo
  lectura: **preparada; pendiente de infraestructura y credenciales reales**.
- Adaptador directo Change Streams/CDC del sistema productivo:
  **pendiente de seleccionar la fuente real**.

**Estado del paso:** capa incremental completada y probada; conexion a
produccion pendiente de una fuente externa real.

### Demostracion academica sin conexion empresarial

### Asistente conversacional local

- Ollama y LangChain locales con Qwen 3B y fallback: **completado**.
- Contrato seguro, herramientas read-only y sesiones persistentes: **completado**.
- API con progreso e investigacion confirmada: **completado**.
- Dashboard para usuarios no tecnicos: **completado**.
- Evaluacion conversacional reproducible: **completado**.

### Planes operativos verificables

- Propuestas deterministas basadas en evidencia: **completado**.
- Creacion exclusivamente tras confirmacion explicita: **completado**.
- Seguimiento, validacion read-only e integridad: **completado**.
- Integracion con Priority, investigaciones, memoria auditable y chat:
  **completado**.

- Base `mip_demo` aislada y reconstruible: **completado**.
- Perfil estadistico calculado desde la muestra: **completado**.
- Generacion sintetica conservando BSON, DBRefs, relaciones y rangos:
  **completado**.
- Produccion normal y escenarios de anomalias controladas: **completado**.
- Entrada mediante el receptor incremental y activacion del observador:
  **completado**.
- Ejecucion reproducible mediante semilla y fecha inicial: **completado**.

Para el alcance del TFM, esta demostracion sustituye la conexion a una empresa
real.

## Orden inmediato de trabajo

El orden inmediato es:

1. Preparar el guion y la visualizacion final de la demostracion academica.

## Primer incremento vertical

El primer incremento que atraviesa varias capas sera:

> Detectar automaticamente una desviacion relevante de un turno, investigarla
> por linea, estacion, paso y defecto, guardar la evidencia y generar un informe.

Este incremento representa la vision inicial completa a pequena escala:
observacion, deteccion, investigacion, memoria e informe.
