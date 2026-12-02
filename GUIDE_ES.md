# Modern Send2UE — guía completa

[Volver al resumen / Back to overview](README.md)

**Autor y mantenedor: JMF** · [GPL-3.0-or-later](LICENSE) · [Cambios](CHANGELOG.md) · [Contribuir](CONTRIBUTING.md)

[Descargas / Releases](https://github.com/Sparda15/modern-send2ue/releases) · [Informar de un problema](https://github.com/Sparda15/modern-send2ue/issues) · [Repositorio](https://github.com/Sparda15/modern-send2ue)

Extensión para enviar mallas estáticas, mallas esqueléticas y animaciones desde Blender a un Unreal Editor abierto. Usa GLB, la API pública de Blender e Interchange; no depende de FBX legacy, `io_scene_fbx`, `FbxImportUI` ni paquetes Python externos.

**Versión: 0.1.21 — desarrollo activo / prerelease.** Mínimo declarado: Blender 5.2.0. Pruebas automatizadas ejecutadas con Blender **5.3.0 en Windows**. Objetivo Unreal: 5.6–5.8+, sujeto a comprobación en cada versión. Consulta [PROJECT_STATUS.md](PROJECT_STATUS.md) para distinguir lo probado de lo pendiente y [MATERIALS.md](MATERIALS.md) para las decisiones por material y la sincronización de parámetros.

Proyecto independiente de JMF, inspirado en el flujo de Send to Unreal; no es una publicación oficial de Epic Games ni de Blender Foundation. [Autoría y créditos](AUTHORS.md). La guía [PUBLISHING.md](PUBLISHING.md) documenta el repositorio, las releases y la presentación en foros.

## Instalación y conexión

1. En Unreal activa **Python Editor Script Plugin**, **Editor Scripting Utilities**, **Data Validation** y los componentes de importación Interchange/glTF disponibles en tu versión. Reinicia si el editor lo solicita.
2. En **Project Settings → Plugins → Python**, activa **Enable Remote Execution**. Para ambos programas en el mismo equipo utiliza Multicast Group Endpoint `239.0.0.1:6766` y Multicast Bind Address `127.0.0.1`.
3. Descarga `modern_send2ue-0.1.21.zip` de [Releases](https://github.com/Sparda15/modern-send2ue/releases). En Blender instálalo mediante **Preferences → Extensions → Install from Disk** y activa la extensión. El ZIP `-source-` y los archivos automáticos **Source code** de GitHub son código para desarrollo, no instaladores. Al actualizar, espera a que termine cualquier Push; reiniciar Blender permite asegurar que no queda cargada una versión anterior.
4. En **View 3D → N → Send2UE**, deja Local IPv4 en `127.0.0.1`, pulsa **Discover editors**, selecciona el proyecto y pulsa **Test connection**. El Output Log de Unreal mostrará la conexión y su versión.
5. La colección `Export` se crea automáticamente. Añade allí tus objetos o utiliza **Pipeline → Add Selection to Export**, que los enlaza sin quitarlos de sus colecciones originales.
6. Configura **Settings**, elige el tipo de asset y pulsa **Push Assets** en el N-panel o en el menú superior **Pipeline**.

Loopback no exige Allow Online Access de Blender; una interfaz LAN sí. El protocolo no transmite el archivo GLB: ambos procesos deben poder leer **la misma ruta**. Un equipo remoto necesita una carpeta compartida accesible con esa ruta; no hay traducción automática entre rutas locales y remotas. Remote Execution no incorpora autenticación ni cifrado; el valor predeterminado mantiene la conexión en el equipo local.

## Envíos por grupos

El modo predeterminado de **Settings → Naming** es **Object / Armature names**:

| Tipo | Unidad de exportación | Nombre base |
| --- | --- | --- |
| Static meshes | Un objeto Mesh sin rig | Nombre del objeto Mesh |
| Skeletal mesh | Una armature y todas sus mallas de Export | Nombre del objeto Armature |
| Animations only | El mismo grupo de armature y mallas | Nombre del objeto Armature |

Ejemplo: una armature `Robot` con las mallas `Body` y `Eyes` genera `SK_Robot.glb` y solicita un único SkeletalMesh `SK_Robot`. Otra armature `DoorRig` genera otro grupo independiente. Interchange combina las partes que comparten el esqueleto del grupo; no se mezclan rigs independientes en un GLB.

- Se recorre la colección y sus subcolecciones. Las mallas de otro tipo se omiten y aparecen en el informe: Static meshes omite las riggeadas; los modos skeletal omiten las estáticas.
- El vínculo se obtiene de la relación Armature de cada malla, no solo de su posición en el Outliner. Una malla con modificadores que apuntan a distintos rigs detiene la planificación.
- Se incluyen el rig y los padres Empty necesarios, aunque no estén enlazados directamente en Export. Las mallas deben pertenecer a Export. Un padre Mesh/Armature ajeno al grupo se rechaza para evitar incluir geometría o rigs inesperados.
- Todos los objetos necesarios deben estar visibles en la View Layer activa. La colección debe pertenecer a la escena activa. Cámaras y luces no se envían.
- Los grupos se procesan por nombre, uno tras otro. El siguiente se exporta cuando Unreal ha confirmado importación y guardado del anterior.
- Un error detiene el lote. Los grupos completados permanecen importados; no hay rollback. **Settings → Copy last Push report** copia los nombres en cola, completados y el motivo del fallo.
- Push recorre los objetos correspondientes de Export, **no solo la selección del usuario**. `use_selection=True` es interno: el addon selecciona temporalmente cada grupo y después restaura selección y objeto activo.

## Nombres y actualización desde 0.1.13

Los prefijos predeterminados son `SM_` para StaticMesh y `SK_` para SkeletalMesh, editables en **Naming**. No se añade dos veces un prefijo ya presente. No hay un nombre fijo como «Hero».

En modo automático se sustituyen espacios y puntuación por guiones bajos y se normalizan acentos: `Rig.001` → `SK_Rig_001`. Si dos nombres terminan siendo iguales, incluso sin distinguir mayúsculas, el lote se rechaza antes de exportar. Los nombres que no pueden generar un identificador válido necesitan renombrarse.

Los modos existentes se conservan como alternativas explícitas:

- **Unreal / Custom prefixes**: nombre base manual y prefijo. Solo un grupo.
- **Previous names (Export)**: mantiene `Export` / `Export_Skeletal`. Un rig; en estáticas conserva el archivo único del flujo anterior.

Si un archivo .blend tiene guardado el modo manual, selecciona **Object / Armature names** para enviar varios rigs. Cambiar modo, prefijo o nombre cambia el destino; **no renombra ni elimina los assets anteriores**.

Los Skeleton y PhysicsAsset siguen el nombrado de Interchange. El prefijo SK_ corresponde a la malla esquelética, no al asset Skeleton.

## Skeletons, pesos y jerarquías

Al actualizar un SkeletalMesh, se recupera el Skeleton asociado a la malla en su ruta destino. Si aún no existe, Interchange crea el necesario. El nombre y la ruta estables permiten actualizar el mismo asset en sucesivos Push.

Para especificar otro Skeleton:

- Con un único rig puedes utilizar **Paths → Skeleton (single rig)**.
- Selecciona una armature o una malla vinculada a ella y utiliza **Paths → This rig's Skeleton override**. Este valor se guarda en el objeto Armature y tiene prioridad.
- Para varios rigs, deja vacío el campo global. Cada grupo resuelve su Skeleton de forma independiente o usa su override. Una ruta explícita debe apuntar a un asset `Skeleton`, por ejemplo `/Game/Rigs/Robot_Skeleton.Robot_Skeleton`.

Las jerarquías se actualizan mediante Interchange. Se han comprobado manualmente en el proyecto del usuario cambios de nombres, padres y adición de huesos. Esto **no garantiza** que cualquier modificación preserve animaciones antiguas, retarget settings o assets que compartan Skeleton. El addon comprueba el tipo de asset, la referencia de Skeleton y Data Validation; no implementa su propio reconstructor ni una comparación exhaustiva de toda la jerarquía.

La validación previa inspecciona huesos deformantes, modificadores y pesos de la malla fuente. Se rechazan pesos negativos/no finitos, ausencia total de pesos válidos y configuraciones inválidas. Se avisa de vértices sin pesos, sumas sin normalizar y raíces múltiples.

El flujo usa **cuatro influencias por vértice**. Más de cuatro bloquean el envío salvo que actives **Export → Allow reduction to 4 influences**. En ese caso el exportador conserva las mayores y normaliza sin editar los grupos originales. La revisión no evalúa toda pila arbitraria de modificadores ni certifica la deformación final.

## Shape Keys, poses y animaciones

En **Settings → Export**:

| Opción | Comportamiento |
| --- | --- |
| Shape Keys / Morph Targets | Exporta shape keys y solicita su importación como morph targets |
| Mesh only | Geometría, skin, pose de reposo y morphs, sin clips |
| Active actions | Acciones activas de los objetos del grupo |
| NLA tracks | Pistas NLA como clips |
| Animations only, en Asset type | Importa clips usando un Skeleton existente |

Para **Animations only**, envía primero la malla esquelética con los mismos nombres y Content folder. El addon obtiene automáticamente su Skeleton; también admite los overrides anteriores. Las mallas siguen incluidas en el GLB como soporte del skin: todavía no es un envío mínimo de datos.

En modo automático, los nombres de clips del GLB incluyen el nombre del grupo: dos pistas `Walk` de rigs distintos se convierten, por ejemplo, en `SK_Robot_Walk` y `SK_DoorRig_Walk`. Las acciones/NLA originales no se renombran. Interchange puede añadir su propio contexto de nombre al generar el asset final.

**Animation folder** se utiliza solo en Animations only. Los clips enviados junto a Skeletal mesh van a **Content folder**. Cambiar entre carpetas crea otros destinos; no mueve los clips anteriores.

La pose de referencia es la pose de reposo del armature. Una pose artística necesita keyframes para viajar como animación. No se convierten automáticamente Pose Assets, controles IK o constraints en controles de Unreal/Control Rig. Los canales soportados se muestrean como animación; no hay retargeting automático.

## Orientación y transformaciones

En **Settings → Orientation** o **View 3D → N → Send2UE → Orientation**, el modo **Axis directions** ofrece dos desplegables con `+X`, `−X`, `+Y`, `−Y`, `+Z`, `−Z`:

- **Forward (+X) to:** destino del eje +X del asset que llega a Unreal.
- **Up (+Z) to:** destino de su eje +Z.

| Forward | Up | Resultado respecto a la importación sin giro adicional |
| --- | --- | --- |
| +X | +Z | Conserva la orientación anterior, equivalente a 0° / 0° / 0° |
| +Y | +Z | Giro horizontal +90°, manteniendo arriba |
| −Y | +Z | Giro horizontal −90°, manteniendo arriba |
| −X | +Z | Media vuelta horizontal |
| +Z | −X | +X pasa a apuntar arriba y +Z hacia −X |

Son **ejes de destino en Unreal, después de la conversión glTF**, no una declaración del frente artístico del objeto Blender. Si el modelo ya llegaba mirando en otra dirección, usa el eje del asset importado como referencia. Los tooltips explican esta referencia; el addon no detecta automáticamente la dirección artística. Los dos ejes deben ser perpendiculares: al elegir el mismo eje en ambos campos, el otro selector se ajusta a uno válido. Las 24 combinaciones son rotaciones; no introducen espejado.

**Guía visual:** Settings → Orientation incluye tres diagramas: un ejemplo Blender mirando a −Y con +Z arriba, la referencia Unreal +X/+Z y el resultado de los desplegables. Los ejes X/Y/Z usan rojo/verde/azul; la flecha blanca representa el frente y la dorada la parte superior del ejemplo. El tercer diagrama cambia con cualquiera de las 24 combinaciones, incluidos ejes negativos. Si tu modelo llega mirando a otro eje, la flecha blanca no representa automáticamente su frente: representa el +X importado. Blender no impone que todos los modelos miren a −Y y esta guía no añade una conversión automática −Y → +X.

El N-panel ofrece **Visual axis guide** para abrir la comparación a tamaño completo. Con ángulos avanzados no cardinales se muestran solo los dos diagramas de referencia, sin inventar una previsualización redondeada. Las imágenes son ilustraciones de ejes, no una previsualización de la malla seleccionada. Están incluidas en la extensión, sin conexiones ni cambios en la escena o en la caché de exportación.

La rotación afecta conjuntamente a malla, rig y clips; no cambia los ejes locales ni el roll individual de cada hueso y no modifica los objetos de Blender. Usa la misma configuración para la malla esquelética y sus animaciones. Esto no sustituye un conversor de bases locales de huesos ni un sistema de retargeting.

**Advanced angles** conserva Yaw/Z, Pitch/Y y Roll/X para giros que no coinciden con ejes. Los .blend anteriores mantienen su orientación: se muestran como ejes si representan una combinación exacta; los ángulos arbitrarios quedan en avanzado, sin redondear. Pasar de ejes a avanzado conserva el giro. Al volver a ejes, los ángulos cardinales se reconocen; si son arbitrarios se recupera la última selección de ejes (o +X/+Z si no existía). El informe del Push registra los ejes y los grados enviados a Interchange.

La UI principal mantiene visibles Push y Settings. La conexión se puede plegar después de seleccionar un editor; en Paths, **Source files / cache** agrupa las opciones de fuentes, y **Last Push details** despliega el informe. Los avisos y el estado del envío siguen visibles. Las rutas de Skeleton/animaciones aparecen solo cuando corresponden al tipo de asset.

Antes de enviar rigs, las diferencias relevantes de rotación/escala abren un diálogo de revisión. OK envía tal como está; Cancel permite revisarlo. No se ejecuta Ctrl+A automáticamente. Orígenes o traslaciones distintos, por sí solos, no provocan el aviso. Esta comprobación indica riesgos posibles, no que el rig esté necesariamente mal.

## Materiales y texturas

El flujo actual utiliza los canales PBR reconocidos por glTF del Principled BSDF. Las imágenes compatibles se incorporan al GLB como PNG/JPEG mediante el exportador público, sin modificar los archivos fuente.

- Probado localmente en GLB: JPG, PNG, TGA e imágenes empaquetadas; Base Color/alpha, metallic y roughness empaquetados mediante Separate Color RGB, Normal Map con fuerza, emisión y Mapping 2D con traslación/escala/rotación Z.
- Usa sRGB para color y Non-Color para datos como normal, roughness y metallic.
- Otros formatos dependen de que Blender pueda decodificarlos. DDS no tiene garantía universal; una extensión `.ddl` no se interpreta automáticamente como DDS.
- HDR/EXR, UDIM, secuencias y transformaciones Mapping complejas necesitan pruebas o un flujo específico; esta ruta no garantiza preservar sus características.
- Interchange puede crear Material Instances basadas en sus materiales. Este flujo GLB reconoce su perfil PBR; para operaciones matemáticas existe ahora un traductor básico opcional a Material Expressions.
- Procedurales y nodos fuera de los perfiles admitidos necesitan bake o una conversión específica.

### Revisión de materiales

**Settings → Materials → Check materials** revisa los materiales asignados a los grupos de Export sin conectarse a Unreal ni exportar. Push también realiza esta revisión una vez antes de iniciar el lote.

- **Warn and continue**, predeterminado: registra los avisos y permite enviar.
- **Stop on warnings**: detiene todo el lote antes de exportar si la revisión encuentra avisos.

Los mensajes identifican material y canal: imagen sin asignar, archivo ausente/inaccesible, color space posiblemente incorrecto, UV inexistente, normal fuera de Tangent Space, UDIM/secuencias, rango HDR y conexiones fuera del perfil comprobado. Una imagen empaquetada no necesita su archivo original; una imagen cargada puede seguir exportándose aunque ese archivo falte, y el aviso lo explica.

El perfil revisado cubre un Principled conectado a Material Output, imágenes directas, constantes RGB/Value, Separate Color RGB para mapas de datos, Normal Map tangente y UV → Mapping Point 2D → Image Texture. Los nodos desconectados se ignoran. Math, Combine Color, Vector Math, grupos y otros nodos conectados se identifican por nombre/tipo/operación cuando procede: un aviso de **GRAPH_PROFILE** significa «fuera del perfil comprobado», no que glTF necesariamente sea incapaz de exportarlo.

La inspección no cambia nodos, imágenes, UVs ni espacios de color. Recorre slots y conexiones, sin copiar píxeles ni recorrer polígonos. Incluye los materiales de slots asignados aunque algún slot no se utilice en caras. Los materiales que usan un maestro Unreal omiten el diagnóstico de su grafo GLB de respaldo: se validan sus bindings de maestro/instancia por separado. El informe completo se obtiene con **Copy last Push report**. No equivale a certificar el aspecto visual final en Unreal ni implementa bake automático.

### Maestro de Unreal y parámetros desde Blender

En **Material Properties → Modern Send2UE** o **Shader Editor → N → Send2UE** tienes un panel persistente. También está en Settings → Materials, con selector de slots. Selecciona el material de Blender y decide **On Push**:

| Elección | Qué se asigna en Unreal |
| --- | --- |
| Automatic Blender PBR (GLB) | Flujo anterior; Interchange puede crear una instancia genérica |
| Create material from Blender graph, instancias desactivadas | Un `M_<material>` compartido directamente por todos sus objetos |
| Create material from Blender graph, instancias activadas | Ese maestro compartido y una `MI_<objeto/rig>_<material>` por grupo |
| New instance of an Unreal master | Instancias propias con un Material padre elegido del proyecto |
| Use existing Unreal material / instance | Exactamente el Material o Material Instance elegido, sin copiarlo ni editarlo |

La decisión pertenece al **Material de Blender**, no solo al objeto activo: los objetos que lo comparten comparten esta configuración. Puedes elegir un flujo diferente para cada material de un objeto. Si necesitas configuraciones independientes para dos objetos que comparten material, haz una copia de ese material en Blender.

Para que materiales Blender distintos tengan instancias de un mismo maestro nuevo, elige **Create material from Blender graph** con instancias activadas y selecciona el original en **Shared master source**. El original también debe usar el modo de grafo generado. El primer Push crea su maestro aunque aún no exista en Unreal o el original no esté asignado a una malla. Las instancias heredan sus defaults y reciben sus parámetros editables al terminar. Deja Shared master source vacío para usar el grafo propio. Solo se admiten referencias directas al original, sin cadenas.

**Reutilizar uno existente:** elige Use existing, selecciona un único Material/Material Instance en el Content Browser de Unreal y pulsa **Use selected in Unreal**. También puedes pegar Copy Reference en UE asset y pulsar **Verify typed / pasted path**. Se muestra el tipo y se comprueba el proyecto. Push asigna ese asset exacto. La vista previa Blender no reproduce automáticamente su shader o sus texturas.

**Crear instancias de un maestro externo:** los parámetros se sincronizan en ambas direcciones mediante botones; el grafo del maestro del artista no se modifica.

1. Conecta con Unreal mediante Discover/Test. Selecciona el objeto y el slot/material activo de Blender.
2. En **On Push**, elige **New instance of an Unreal master**. Usa **Use selected Unreal master**, o pega la ruta del maestro, por ejemplo `/Game/Materials/M_Master.M_Master`.
3. Si pegaste la ruta, pulsa **Load master parameters**. Se leen escalares, vectores y texturas. El asset elegido debe ser **Material**; para reutilizar una instancia usa el modo Existing.
4. Marca **Override** en los parámetros que quieras cambiar y selecciona cada fila para editar su valor. Los demás heredarán el valor del maestro. Haz **Push Assets** para crear/asignar la instancia.
5. Su ruta se rellena en **Instance to synchronize**. **Read instance (Unreal -> Blender)** recibe sus valores actuales; **Send material changes** envía los cambios sin exportar geometría.

Los vectores tienen cuatro componentes RGBA/XYZW en valores lineales, admitiendo valores fuera de 0–1. Las texturas se indican mediante rutas de assets que **ya existan en Unreal**, no rutas JPG/PNG de disco. No hay asignación automática de Image Texture de Blender a parámetros del maestro en esta entrega.

Se crea una instancia `MI_<grupo>_<material>` en Content folder y se asigna a sus slots. Un nuevo Push vuelve a utilizarla. Desmarcar un override restablece solo ese parámetro, conservando los demás overrides, switches y capas. Se comparan la última lectura, los cambios locales y los valores actuales de Unreal: cambios en parámetros diferentes se combinan; cambios distintos en el mismo parámetro detienen el envío para que elijas **Use Unreal conflicts** o **Keep Blender conflicts** tras leer de nuevo.

Al actualizar desde 0.1.15, pega la ruta de la instancia existente y pulsa **Read instance** antes de actualizarla. La versión anterior no guardaba la referencia necesaria para combinar cambios. No se borra esa instancia. Para refrescar un material que ya tiene instancia vinculada, usa Read instance en lugar de Load master defaults.

**Preview parameter values** actualiza nodos Value/RGB expuestos por nombre y, opcionalmente, entradas Principled sin conexión que asignes a cada parámetro. Si cambias valores directamente en esos nodos/entradas, pulsa **Capture preview values** antes de Send. No copia el grafo Unreal ni sus texturas; el aspecto PBR es aproximado. Al desactivar la vista previa se restauran los valores anteriores que aún coinciden con la última escritura del addon.

El maestro externo no se edita. Las instancias creadas por el addon llevan una marca de propietario: un asset ajeno que ya tenga el nombre de destino provoca error. Cuando todos los slots del grupo usan materiales explícitos o generados, se desactiva la importación de materiales/texturas genéricos en Unreal. El GLB conserva los nombres reales de slots. Si mezclas materiales automáticos y explícitos en un grupo, Interchange sigue importando los automáticos; se bloquean colisiones de destino con los assets elegidos. No se borran materiales genéricos creados por versiones anteriores.

Tras asignar, se vuelve a leer el array de slots de la malla. **Copy last Push report** incluye `malla / slot → asset Unreal`, y el panel muestra la última asignación confirmada. Un fallo de asignación no se presenta como éxito con un material genérico.

Alcance: parámetros globales escalares/vectoriales/texturas. Static switches se enumeran como heredados, sin edición; Material Layers, funciones complejas y parámetros especializados no tienen editor dedicado. El maestro debe estar preparado para el tipo de malla y texturas que utiliza el proyecto. Animations only no modifica las instancias. Los valores se guardan en el material del .blend; comparten configuración los objetos que comparten ese material.

El usuario confirmó la lectura de un maestro por ruta en 0.1.15. La sincronización, conflictos y nuevo traductor requieren ahora aceptación en Unreal real. Los scripts UE se prueban con dobles; exportación, sockets y propiedades se prueban en Blender 5.3.0 real.

### Traductor básico de nodos

Elige **Create material from Blender graph**. El primer Push crea `M_<nombre del material Blender>` en Content folder si no existe. **Create instances per object / rig** decide entre asignarlo directamente a todos los objetos o crear instancias propias por grupo. Los siguientes Push reutilizan ese maestro. **Graph check / explicit rebuild** contiene Check graph y Rebuild para aplicar cambios posteriores de topología/defaults. No hace falta reconstruir manualmente antes del primer Push.

Incluye Mix/Lerp, 29 operaciones Math, varias Vector Math, Combine/Separate RGB/XYZ, Clamp, Map Range lineal/Smooth Step/Smoother Step, UV y Mapping Point 2D. La 0.1.17 añade **Invert Color** y los modos **Screen, Difference, Darken y Lighten** de Mix/MixRGB. Los nodos Value y RGB son constantes salvo que les pongas un nombre en **Shader Editor → N → Send2UE → Expose parameter**: se convierten en Scalar Parameter y Vector Parameter respectivamente. Image Texture usa un Texture2D existente de Unreal por ruta; el flujo GLB normal conserva su envío automático de imágenes.

**Rebuild reemplaza el grafo del maestro generado, incluidas las ediciones hechas en Unreal.** Solo permite hacerlo si la marca de propietario coincide; no reconstruye un maestro externo. No hay traducción de vuelta de su topología. Grupos, funciones, procedurales y normal-map reconstruction quedan fuera de esta primera versión. Tabla completa, límites matemáticos, ejemplos y prueba de ida/vuelta: [MATERIALS.md](MATERIALS.md).

## Caché y rendimiento

Cada grupo usa una carpeta propia `send_<uuid>`. El GLB se borra **tras confirmar importación y guardado** en Unreal, salvo que actives **Keep sources for Unreal reimport**. Una sesión de Push exitosos no acumula una fuente por actualización.

Errores, timeouts o cierre durante un envío conservan la fuente, porque Unreal podría seguir leyéndola. No hay limpieza indiscriminada al cerrar Blender ni purga de cachés antiguas. **Settings → Paths → Source files / cache → Last exported source** permite localizar la última fuente. Sin conservar GLB, actualiza mediante Push; el Reimport manual de Unreal necesitará una fuente accesible.

La caché predeterminada está en los datos de usuario de Blender. Puedes elegir otra carpeta en **Source cache folder**. Se usan directorios con permisos heredados en Windows; no se cambian ACLs ni permisos de archivos existentes.

La exportación y las llamadas a `bpy` permanecen en el hilo principal. Mallas grandes pueden pausar la UI mientras se genera cada GLB. La red y la espera del comando usan un worker. El lote cede el control entre grupos, muestra el estado antes de exportar y mantiene el timeout de **300 segundos por comando**. No hay caché incremental ni envío solo de objetos modificados.

No abras otro .blend, cambies de escena/View Layer ni edites los objetos pendientes durante un lote. Cargar otro archivo detiene el seguimiento local y conserva fuentes en curso; no garantiza cancelar una importación ya iniciada en Unreal. Puedes trabajar desde varias instancias de Blender, pero espera a que termine un Push antes de enviar el siguiente al mismo Unreal: no existe bloqueo entre procesos. Las escenas pueden compartir la colección Export; no se aíslan automáticamente sus contenidos.

## Estructura y desarrollo

```text
modern_send2ue/
  blender_manifest.toml   # Blender Extension; mínimo 5.2.0
  __init__.py             # UI, propiedades, registro y timers
  planning.py             # Agrupación por rig/objeto y detección de conflictos
  batch.py                # Cola secuencial y resultados parciales
  exporter.py             # GLB, contexto, nombres de clips y caché
  validation.py           # Transformaciones y pesos de malla fuente
  naming.py               # Prefijos, normalización y validación
  orientation.py          # Ejes con signo y conversión a rotación Unreal
  orientation_ui.py       # Guía visual de ejes; imágenes precalculadas
  assets/orientation/     # 25 diagramas originales PNG incluidos en ambos ZIP
  materials.py            # Diagnóstico del grafo y configuración de maestros
  ue_materials.py         # Lectura de parámetros y asignación de instancias UE
  material_sync.py        # Combinación de cambios compartida entre Blender/UE
  material_bridge.py      # Referencias por instancia y resolución de conflictos
  material_preview.py     # Vista previa/captura de parámetros en Blender
  material_graph.py       # Parser tipado y expresiones comunes reutilizadas
  ue_graph.py             # Creación explícita de maestros generados en Unreal
  remote_execution.py     # Descubrimiento UDP y comandos TCP
  ue_scripts.py           # Scripts Interchange y confirmación de resultados
tests/
  test_core.py
  test_payload.py
  test_master_materials.py
  test_material_sync.py
  test_material_graph.py
  test_material_assignment.py
  test_orientation.py
  blender_smoke.py
  blender_batch_smoke.py
  blender_skeletal_smoke.py
  blender_material_smoke.py
  blender_material_checks.py
  blender_material_sync.py
  blender_material_graph.py
  blender_material_graph_extended.py
  blender_material_workflows.py
  blender_material_roundtrip.py
  blender_orientation.py
tools/package.py
tools/build_orientation_art.ps1
tools/preview_material_ui.py
README.md
GUIDE_ES.md
PROJECT_STATUS.md
MATERIALS.md
AUTHORS.md
LICENSE
CHANGELOG.md
CONTRIBUTING.md
PUBLISHING.md
```

Construir desde la raíz con Python 3.11+:

```powershell
python -m unittest discover -s tests -v
python tools/package.py
python tools/package.py --source
```

Pruebas dentro del Blender objetivo, usando su ejecutable explícito:

```powershell
$blender = 'D:\Blender\5.3\blender.exe'
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_smoke.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_batch_smoke.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_skeletal_smoke.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_material_smoke.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_material_checks.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_material_sync.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_material_graph.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_material_graph_extended.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_material_workflows.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_material_roundtrip.py
& $blender --background --factory-startup --offline-mode --python-exit-code 1 --python tests/blender_orientation.py
```

Las pruebas con Blender generan GLB reales e inspeccionan sus datos. Las pruebas de grafos dejan IR en test_cache para verificarlo también con el doble UE al repetir los tests unitarios. La prueba extendida compara 31 muestras renderizadas por Cycles CPU con la evaluación de las expresiones traducidas, usando EXR lineal de 32 bits. Las respuestas de importación y compilación de los tests de payload son simuladas; no sustituyen una prueba en Unreal. No se debe usar Blender 4.x como evidencia de compatibilidad con esta extensión.

## Alcance y referencias

Esta entrega exporta GLB exclusivamente. El constructor de payload admite también rutas glTF/FBX con traductor Interchange, pero no ofrece exportador FBX. No incluye LOD, UCX, sockets, groom, publicación de proyectos ni retargeting. Los operadores públicos se verifican mediante RNA; no se depende de que su implementación sea C++ o Python.

Documentación técnica:

- [Operadores públicos de exportación Blender](https://docs.blender.org/api/current/bpy.ops.export_scene.html).
- [InterchangeManager UE 5.6](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/InterchangeManager?application_version=5.6).
- [MaterialEditingLibrary UE 5.6](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/MaterialEditingLibrary?application_version=5.6): lectura de parámetros y edición de instancias del maestro.
- [TRotator UE](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Core/TRotator?application_version=5.8): convención y signos de yaw, pitch y roll usados al traducir los selectores de ejes.
- [Sistema de coordenadas UE](https://dev.epicgames.com/documentation/en-us/unreal-engine/coordinate-system-and-spaces-in-unreal-engine?application_version=5.6): referencia +X delante, +Z arriba y sistema de mano izquierda de los diagramas.
- [Pipeline de mallas UE 5.6](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/InterchangeGenericMeshPipeline?application_version=5.6): combinación de partes por Skeleton.
- [Pipeline de mallas UE 5.8](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/InterchangeGenericMeshPipeline?application_version=5.8) y [enum de combinación](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/InterchangeCombineSkeletalMeshesBehavior): adaptación al nuevo selector de combinación.

Copyright © 2026 **JMF**. Licencia: **GPL-3.0-or-later**; texto completo en [LICENSE](LICENSE). El manifiesto declara archivos para las fuentes GLB, red para descubrir/conectar con Unreal y portapapeles para copiar informes. No se publica un correo personal.
