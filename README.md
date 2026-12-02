# Modern Send2UE

By **JMF** · [GPL-3.0-or-later](LICENSE) · **0.1.21 prerelease**

[English](#english) · [Español](#español) · [Downloads / Descargas](https://github.com/Sparda15/modern-send2ue/releases) · [Issues](https://github.com/Sparda15/modern-send2ue/issues)

## English

A Blender extension that sends static meshes, skeletal meshes, animations and materials to a running Unreal Editor through **GLB and Interchange**.

- Export by object or rig, including multiple independent rigs, shape keys and animation clips.
- Configure asset names and orientation with signed axes and a visual Blender/Unreal guide.
- Use Blender PBR materials, existing Unreal materials or new instances. Includes a limited basic-node translator and two-way material parameter synchronization.

### Quick start

1. In Unreal, enable **Python Editor Script Plugin**, **Editor Scripting Utilities**, **Data Validation** and Interchange/glTF import support. Enable **Remote Execution** in the Python project settings.
2. Download **modern_send2ue-0.1.21.zip** from [Releases](https://github.com/Sparda15/modern-send2ue/releases) and install it through Blender's **Preferences → Extensions → Install from Disk**. Choose the installable ZIP, not the source-code archives.
3. Open **View 3D → N → Send2UE**, use **Discover editors** and **Test connection**, add your objects to the **Export** collection, then **Push Assets**.

The default connection is local (`127.0.0.1`). Both editors must be able to read the same exported file path. See the [full setup guide (Spanish)](GUIDE_ES.md#instalación-y-conexión) for network settings.

**Status:** active development. Declared minimum: Blender 5.2; tested locally with **Blender 5.3 on Windows**. Targets Unreal 5.6–5.8+, with validation still required per version. Material synchronization returns parameters and texture references; it does not reconstruct arbitrary Unreal shaders or download texture images.

[Full guide (Spanish)](GUIDE_ES.md) · [Materials (Spanish)](MATERIALS.md) · [Project status](PROJECT_STATUS.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

An independent project by JMF, inspired by Send to Unreal. Not an official Epic Games or Blender Foundation release.

## Español

Extensión de Blender para enviar mallas estáticas, mallas esqueléticas, animaciones y materiales a un Unreal Editor abierto mediante **GLB e Interchange**.

- Exportación por objeto o rig, con varios rigs independientes, shape keys y clips de animación.
- Nombres y orientación configurables mediante ejes con signo y una guía visual Blender/Unreal.
- Materiales PBR de Blender, materiales existentes de Unreal o instancias nuevas. Incluye un traductor limitado de nodos básicos y sincronización bidireccional de parámetros de material.

### Inicio rápido

1. En Unreal, activa **Python Editor Script Plugin**, **Editor Scripting Utilities**, **Data Validation** y el soporte de importación Interchange/glTF. Activa **Remote Execution** en los ajustes Python del proyecto.
2. Descarga **modern_send2ue-0.1.21.zip** de [Releases](https://github.com/Sparda15/modern-send2ue/releases) e instálalo en Blender desde **Preferences → Extensions → Install from Disk**. Elige el ZIP instalable, no los archivos de código fuente.
3. Abre **View 3D → N → Send2UE**, utiliza **Discover editors** y **Test connection**, añade tus objetos a la colección **Export** y pulsa **Push Assets**.

La conexión predeterminada es local (`127.0.0.1`). Ambos editores deben poder leer la misma ruta del archivo exportado. Consulta la [configuración completa](GUIDE_ES.md#instalación-y-conexión) para los ajustes de red.

**Estado:** desarrollo activo. Mínimo declarado: Blender 5.2; probado localmente con **Blender 5.3 en Windows**. Objetivo Unreal 5.6–5.8+, pendiente de validación por versión. La sincronización de materiales recibe parámetros y referencias de textura; no reconstruye cualquier shader de Unreal ni descarga sus imágenes.

[Guía completa](GUIDE_ES.md) · [Materiales](MATERIALS.md) · [Estado del proyecto](PROJECT_STATUS.md) · [Cambios](CHANGELOG.md) · [Contribuir](CONTRIBUTING.md)

Proyecto independiente de JMF, inspirado en Send to Unreal. No es una publicación oficial de Epic Games ni de Blender Foundation.
