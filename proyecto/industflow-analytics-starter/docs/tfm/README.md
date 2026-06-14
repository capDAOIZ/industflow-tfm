# Memoria del proyecto en LaTeX

Título propuesto:

> Sistema local de inteligencia de producción asistido por IA: análisis continuo, lenguaje natural y trazabilidad auditable

## Uso en Overleaf

1. Comprimir el contenido de `docs/tfm/` en un archivo ZIP.
2. Crear un proyecto nuevo en Overleaf mediante **Upload Project**.
3. Subir el ZIP.
4. Configurar `main.tex` como documento principal.
5. Compilar con pdfLaTeX.

El ZIP puede generarse automáticamente desde la raíz del proyecto:

```powershell
.\scripts\package-tfm.ps1
```

## Compilación local

Con una distribución LaTeX instalada:

```powershell
.\scripts\build-tfm.ps1
```

## Datos pendientes de completar

- Nombre del tutor o tutora.
- Logo oficial de Euroformac FP, si se desea incluir.
- Normativa específica de formato o extensión exigida por el centro.
- Capturas finales de la interfaz, si se desean añadir como figuras.

La memoria distingue explícitamente los resultados técnicos verificados de las
limitaciones: la conexión continua es sintética y no existe validación
industrial real.
