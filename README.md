# Industflow TFM

Entrega autocontenida del Trabajo Fin de Máster de Mario Garrido Martín.

Incluye:

- proyecto completo;
- memoria PDF;
- evidencias técnicas verificadas;
- siete archivos históricos JSONL.

Los datos históricos utilizan **Git LFS** porque ocupan aproximadamente
849 MB. Para obtenerlos al clonar:

```powershell
git lfs install
git clone https://github.com/capDAOIZ/industflow-tfm.git
cd industflow-tfm
git lfs pull
```

Después, seguir las instrucciones de [LEEME_PRIMERO.md](LEEME_PRIMERO.md).

El arranque comprueba Ollama automáticamente. Si no está instalado, pregunta
antes de instalarlo mediante `winget` y antes de descargar los modelos locales
que falten. También puede continuar con los fallbacks controlados sin instalarlo.

La fuente histórica `mip` permanece protegida. La simulación y las operaciones
modificables utilizan exclusivamente bases `mip_demo*`.
