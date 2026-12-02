# Contribuir a Modern Send2UE

Mantenedor: **JMF**. Código bajo [GPL-3.0-or-later](LICENSE).

## Informar de un problema

Incluye versión exacta de la extensión, Blender, Unreal y sistema operativo; pasos mínimos para reproducirlo; resultado esperado y resultado observado. Adjunta el informe de **Settings → Copy last Push report** y el fragmento relevante del Output Log de Unreal. Revisa las rutas y datos del proyecto antes de compartirlos. No hacen falta assets de producción: es preferible una escena mínima propia que puedas redistribuir.

Abre el informe en [GitHub Issues](https://github.com/Sparda15/modern-send2ue/issues). Las propuestas de cambios se envían mediante pull requests al [repositorio](https://github.com/Sparda15/modern-send2ue).

## Cambios de código

- Usa operadores y API públicas. No añadas dependencias de FBX legacy, monkey-patching ni importadores obsoletos de Unreal.
- Las operaciones `bpy` siguen en el hilo principal; la espera de red puede usar el worker existente.
- Mantén mensajes de error accionables y el tratamiento de fallos que conserva fuentes cuando Unreal podría seguir leyéndolas.
- Añade pruebas relevantes para cambios funcionales y conserva la licencia y atribuciones de cualquier código incorporado. No copies código de terceros sin verificar su licencia y registrar su procedencia.

## Comprobaciones

Python 3.11 o posterior:

```console
python -m unittest discover -s tests -v
python tools/package.py
```

Los tests de integración del parser se omiten si aún no existen sus fixtures generados. Para una comprobación completa, ejecuta primero los scripts Blender 5.3 indicados en la [guía de desarrollo](GUIDE_ES.md#estructura-y-desarrollo), y repite después los unitarios. Blender 4.x no sirve como validación de esta extensión.

Valida el ZIP con el ejecutable de Blender objetivo:

```console
blender --command extension validate dist/modern_send2ue-0.1.21.zip
```

Las pruebas con una API Unreal simulada comprueban los payloads; no verifican una importación o compilación de shaders real. Declara por separado los resultados obtenidos en el motor.

Los ZIP de `dist/`, los logs y `test_cache/` no se versionan. Los ZIP instalables se adjuntan a una release; el código fuente se mantiene en Git.

Los PNG de `modern_send2ue/assets/orientation/` sí se versionan y se incluyen en ambos paquetes. Para redibujarlos, ejecuta `./tools/build_orientation_art.ps1` en Windows con PowerShell y System.Drawing. Es una herramienta opcional de desarrollo; la extensión no depende de PowerShell y no genera imágenes durante el uso.
