# Publicación de Modern Send2UE

## Identidad pública

| Campo | Valor |
| --- | --- |
| Proyecto | Modern Send2UE |
| Identificador de extensión | `modern_send2ue` |
| Autor y mantenedor | JMF |
| Versión preparada | 0.1.21 |
| Licencia | GPL-3.0-or-later |
| Blender mínimo declarado | 5.2.0 |
| Entorno de pruebas local | Blender 5.3.0 en Windows |
| Unreal objetivo | 5.6–5.8+, con comprobación pendiente por versión |
| Correo público | No declarado |
| URL del proyecto | https://github.com/Sparda15/modern-send2ue |
| Descargas | https://github.com/Sparda15/modern-send2ue/releases |
| Soporte | https://github.com/Sparda15/modern-send2ue/issues |

El nombre público del autor y mantenedor es **JMF**. Los enlaces identifican la cuenta de alojamiento; no sustituyen esa autoría. El manifiesto incluye `website` y `support` con los destinos reales. No se publica un correo personal; los commits utilizan la dirección noreply de GitHub.

## Repositorio público

El repositorio público es [Sparda15/modern-send2ue](https://github.com/Sparda15/modern-send2ue), con rama principal `main`. El directorio contiene código, pruebas, documentación, licencia y reglas de exclusión. El remoto `origin` apunta a ese repositorio.

El nombre del repositorio es `modern-send2ue`; el identificador de instalación de Blender sigue siendo `modern_send2ue`. Descripción:

> EN: Send meshes, animations and materials from Blender to Unreal Engine via GLB/Interchange. | ES: Envía mallas, animaciones y materiales de Blender a Unreal Engine mediante GLB/Interchange. By / Por JMF.

Topics: `blender`, `blender-extension`, `unreal-engine`, `python`, `gltf`, `interchange`, `pipeline-tools`.

La identidad de Git se configura **solo para este repositorio** con el nombre `JMF` y el correo noreply de GitHub. No se cambia la configuración global. En nuevos clones, comprueba la identidad local antes de crear commits.

Revisa `git status --short` antes de añadir archivos. Se incluyen `modern_send2ue/` (también sus diagramas), `tests/`, `tools/`, `.github/`, los `.md`, `LICENSE`, `.gitignore` y `.gitattributes`. Se excluyen `dist/`, `test_cache/`, logs y configuración local. No añadas proyectos Unreal, fuentes GLB temporales, cachés ni escenas privadas.

Mantén alineados los enlaces del manifiesto, README y este documento. El README resume el proyecto primero en inglés y después en español; la documentación técnica completa se conserva en [GUIDE_ES.md](GUIDE_ES.md). No cambies `id = "modern_send2ue"` para una simple actualización: eso crearía otra identidad de extensión.

## Release instalable

1. Actualiza la versión del manifiesto y las referencias de documentación.
2. Ejecuta las comprobaciones de [CONTRIBUTING.md](CONTRIBUTING.md) y registra las versiones reales probadas en [PROJECT_STATUS.md](PROJECT_STATUS.md).
3. Genera el ZIP con `python tools/package.py`; valida con `blender --command extension validate dist/modern_send2ue-0.1.21.zip`, usando Blender 5.3.
4. Adjunta ese ZIP a una release marcada como **prerelease** mientras siga en desarrollo. El ZIP de código fuente que genera GitHub no tiene la estructura del ZIP instalable de esta extensión.
5. Incluye los cambios, instrucciones de actualización y límites de compatibilidad. El tag de esta entrega es `v0.1.21`. Para cambios futuros, crea una nueva versión en lugar de reemplazar una release publicada.

El paquete incluye la autoría y el texto GPL completo. La licencia declarada se mantiene; consulta CHANGELOG.md para las correcciones de esta entrega.

Para trasladar el código a un repositorio nuevo, `python tools/package.py --source` genera `dist/modern_send2ue-source-0.1.21.zip` con la estructura del proyecto, pruebas y documentación. Este archivo excluye cachés, logs, ZIP anteriores y datos de usuario. Extráelo antes de añadir sus archivos a Git; no lo instales como extensión Blender.

## Presentación en foros

Título sugerido: **Modern Send2UE — envío de mallas y animaciones de Blender a Unreal Engine, por JMF**.

Borrador breve en español:

> Soy JMF y estoy desarrollando Modern Send2UE, una extensión abierta para enviar mallas estáticas, mallas esqueléticas y animaciones desde Blender a una instancia abierta de Unreal Engine. Usa GLB e Interchange, con envío por objetos o rigs, orientación por ejes y opciones por material. Incluye asignación de materiales existentes de Unreal, instancias y un traductor limitado de nodos básicos. Está probada localmente con Blender 5.3 en Windows y sigue en desarrollo; busco pruebas reproducibles en Unreal con versiones concretas. El código se distribuye bajo GPL-3.0-or-later.

Borrador breve en inglés:

> I'm JMF, the author of Modern Send2UE, an open-source Blender extension for sending static meshes, skeletal meshes and animations to a running Unreal Editor through GLB and Interchange. It supports object/rig batches, signed-axis orientation and per-material workflows, including existing Unreal materials, instances and a limited basic-node translator. Local testing uses Blender 5.3 on Windows. The project is still in development, and reproducible feedback with exact Unreal versions is welcome. Licensed under GPL-3.0-or-later.

Enlaza el [repositorio](https://github.com/Sparda15/modern-send2ue) y sus [releases](https://github.com/Sparda15/modern-send2ue/releases); añade una captura del panel y una demostración breve que hayas comprobado en Unreal. Estos textos son borradores y no se han enviado a foros. Presenta el traductor de materiales como un subconjunto, no como una conversión universal de shaders. No anuncies compatibilidad certificada con todas las versiones 5.6–5.8+ o todos los sistemas operativos: esa matriz aún no está verificada.

## Blender Extensions

Publicar un repositorio o un mensaje en un foro no equivale a ser aprobado en el catálogo oficial. Revisa las [normas de extensiones](https://developer.blender.org/docs/handbook/addons/guidelines/), las [condiciones del catálogo](https://extensions.blender.org/terms-of-service/) y los [criterios de revisión](https://developer.blender.org/docs/features/extensions/moderation/guidelines/) vigentes antes de enviar la candidatura.

El manifiesto declara archivos, red y portapapeles con sus motivos. La comunicación con Unreal ejecuta Python remoto; describe la configuración local en la página pública igual que en el README. Para el catálogo harán falta la ficha, capturas y una demostración funcional, además del ZIP válido; aún no se ha enviado nada a revisión.
