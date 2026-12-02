# Materiales — Modern Send2UE 0.1.21

Actualizado: 2026-12-01. Implementación experimental probada con Blender 5.3.0 y Unreal simulado. Queda comprobar compilación, selección/asignación y aspecto en el Unreal Editor real del proyecto.

## Alcance de las dos direcciones

| Dirección | Qué pasa actualmente |
| --- | --- |
| Blender → Unreal, PBR automático | GLB lleva mallas, imágenes y el perfil PBR compatible; Interchange crea los assets |
| Blender → Unreal, grafo generado | El subconjunto documentado de nodos crea un maestro; las instancias permiten editar parámetros |
| Blender → Unreal, Existing | Asigna el Material/Material Instance elegido; no lo copia ni edita |
| Unreal → Blender, Read from Unreal | Recibe valores scalar/vector y referencias a assets de textura, además de overrides e identidad de la instancia |
| Unreal → Blender, vista previa | Aplica valores a nodos Value/RGB expuestos y entradas Principled mapeadas sin enlaces |

La vuelta **no descarga imágenes de Unreal ni reconstruye su Material Graph completo en Blender**. No es una conversión reversible de shaders arbitrarios. Los parámetros de textura son rutas de assets UE; un thumbnail o un shader equivalente en Blender necesitan otro flujo.

La 0.1.18 reorganiza la interfaz alrededor de la decisión por material. El panel persistente está en **Material Properties → Modern Send2UE** y **Shader Editor → N → Send2UE**; Settings → Materials ofrece además selector de slots. Cada material Blender conserva su opción On Push, compartida entre los objetos que usan ese material.

## Elegir el flujo

| Necesidad | Flujo |
| --- | --- |
| Principled con imágenes PBR habituales | Push normal: GLB incorpora PNG/JPEG e Interchange importa |
| El estudio tiene un maestro Unreal | Cargar maestro, crear instancia con Push y sincronizar sus parámetros |
| Crear un Material compartido desde Blender | On Push: Create material from Blender graph; desactivar Create instances per object / rig |
| Crear maestro e instancias para sus objetos | Mismo modo, activando Create instances per object / rig |
| Varios materiales Blender distintos comparten un maestro nuevo | En sus instancias, elegir el material original en Shared master source |
| Reutilizar un Material o Material Instance existente | On Push: Use existing Unreal material / instance; Use selected in Unreal o pegar ruta y verificar |

En los modos generados, el primer Push crea el maestro si falta. La ruta predeterminada es Content folder / `M_<material Blender>`. Con instancias activadas, cada grupo recibe `MI_<objeto/rig>_<material>`; sin ellas todos comparten el mismo Material. Los siguientes Push reutilizan el maestro. Cambiar topología o constantes después de crearlo requiere **Graph check / explicit rebuild → Rebuild generated master**; cambiar overrides requiere Send parameter changes only.

**Un maestro nuevo para materiales distintos, desde el primer Push:** configura el material Blender que aporta el grafo con Create material from Blender graph. En los otros materiales elige ese mismo modo, activa Create instances per object / rig y selecciona el original en **Shared master source**. No hace falta enviar primero el original ni asignarlo a una malla: cada solicitud incluye su grafo y lo crea solo si falta. Todos usan su ruta `M_...`, con instancias independientes `MI_<grupo>_<material>`. Deja Shared master source vacío para usar el grafo propio. Las instancias heredan los valores del original; después del primer Push puedes editar sus parámetros expuestos. Los nodos de los materiales hijos no se convierten automáticamente en overrides. No se admiten cadenas de instancias ni referencias circulares; selecciona directamente el original. Para reconstruir el maestro, selecciona ese material original. Cambiar de maestro tras crear una instancia requiere un destino/material nuevo.

**Elegir desde Unreal:** selecciona un único asset en su Content Browser y pulsa Use selected in Unreal. Se acepta Material o Material Instance y se asigna exactamente ese asset. Si pegas Copy Reference, pulsa Verify typed / pasted path. La selección se verifica de nuevo durante Push: si falta, cambió el proyecto o no corresponde al tipo esperado, se detiene sin sustituirlo por un material genérico. Este modo no crea copias, no edita parámetros y no importa la topología del shader UE a Blender.

**New instance of an Unreal master** es una opción diferente: necesita un Material padre y crea una instancia propia. Una Material Instance elegida por error en este modo produce una indicación para usar Existing; no se asciende silenciosamente a su padre perdiendo sus overrides. Para cambiar de padre cuando ya existe una instancia vinculada, usa un material Blender/destino nuevo; para asignar directamente otro asset usa Existing.

Cuando todos los slots del grupo tienen un flujo explícito, el importador no crea materiales/texturas GLB genéricos. En grupos mixtos el flujo Automatic Blender PBR sigue activo para los automáticos; no se borran sus assets de respaldo y se bloquean destinos que colisionen con el material elegido. El informe del Push muestra los slots y rutas asignados, comprobados después de escribir el array de materiales de la malla.

Los archivos .blend anteriores conservan su comportamiento: `enabled` se interpreta como el flujo de instancias de maestro hasta que cambies On Push. Los objetos que comparten un material comparten su decisión; crea una copia del material si necesitas opciones distintas por objeto. Las configuraciones se guardan al guardar el .blend.

## Primer ejemplo: Lerp con parámetros

1. En Blender conecta dos nodos RGB a A/B de un **Mix** de tipo Color, modo Mix. Conecta un **Value** al Factor y el resultado a Base Color del Principled. Conecta el Principled a Material Output.
2. En Shader Editor → N → Send2UE, selecciona Value y escribe `Blend` en **Expose parameter**. Selecciona cada RGB y escribe `ColorA` / `ColorB`.
3. Un nombre vacío mantiene la constante. Un nombre convierte Value en **Scalar Parameter**, RGB en **Vector Parameter** de cuatro componentes lineales; el grafo de color utiliza RGB. No hace falta inventar un tipo nuevo de nodo Blender.
4. Con Discover/Test funcionando, elige On Push → **Create material from Blender graph**, con **Create instances per object / rig** activado. Puedes revisar el subconjunto con Graph check / explicit rebuild → Check graph. Deja la ruta vacía para usar `/Game/ModernSend2UE/M_<material>` con el destino predeterminado.
5. Haz Push: crea el maestro si falta y asigna `MI_<grupo>_<material>`. La ruta de instancia y los parámetros se rellenan al recibir la confirmación.
6. Marca Override de `Blend`, cambia su valor y pulsa **Send material changes**. Solo se actualiza la instancia seleccionada; no se exporta la malla.
7. En Unreal cambia `ColorA` en esa instancia. En Blender pulsa **Read instance** y activa **Preview parameter values**: el nodo RGB expuesto recibe el valor leído.
8. Para editar directamente Value/RGB en Blender, cambia sus valores, pulsa **Capture preview values** y después Send. Capture los convierte en overrides locales. Haz Capture antes de Read si quieres conservar esos cambios en los nodos.

Nombres: letras/dígitos/guion bajo, hasta 64 caracteres, empezando por letra o guion bajo. Unreal no distingue mayúsculas: dos parámetros con el mismo nombre y distinto tipo/default se rechazan. Renombrar un parámetro cambia su identidad y puede dejar overrides antiguos sin uso.

## Operaciones admitidas

Solo se recorre lo conectado a las salidas admitidas del Principled activo. Un nodo procedural desconectado no impide compilar.

| Familia | Soporte |
| --- | --- |
| Constantes/parámetros | Value escalar; RGB vector/color; Image Texture opcional como Texture Parameter |
| Math: aritmética | Add, Subtract, Multiply, Divide, Multiply Add, Power |
| Math: funciones | Square Root, Inverse Square Root, Exponent, Absolute |
| Math: comparación | Minimum, Maximum, Less Than, Greater Than, Compare, Sign |
| Math: redondeo | Round, Floor, Ceil, Truncate, Fraction |
| Math: repetición | Modulo, Floored Modulo, Snap |
| Math: ángulos | Sine, Cosine, Tangent, To Radians, To Degrees |
| Mix/Lerp | Mix Float/Vector/Color, factor uniforme o vectorial; clamp del factor y, en Color, del resultado; modos de color Mix, Add, Subtract, Multiply, Screen, Difference, Darken, Lighten |
| Invert Color | Invierte RGB con Factor; admite factores conectados fuera de 0–1 sin imponer clamp |
| Vector Math | Add/Subtract/Multiply/Divide/Multiply Add/Scale, Dot/Cross Product, Length/Distance/Normalize, Minimum/Maximum/Absolute, Floor/Ceil/Fraction, Sine/Cosine/Tangent; Power/Sign/Round cuando la versión Blender los expone |
| Canales | Combine/Separate Color en RGB; Combine/Separate XYZ; sin HSV/HSL ni propagación general de alpha RGBA |
| Rango | Clamp MinMax/Range; Map Range escalar Linear con clamp opcional, Smooth Step y Smoother Step |
| Coordenadas | Texture Coordinate UV0; Mapping Point con escala, traslación y rotación Z constante |
| PBR | Base Color, Metallic, Roughness, Alpha, Emission Color × Strength |

El parser comprueba la operación y los sockets activos. No basta con que el nodo se llame Math. Grupos, funciones, Noise/Voronoi, ColorRamp, Fresnel/Layer Weight, mezclas de shaders, Map Range vectorial/Stepped, normal/bump, volumen y displacement no se traducen. Una conexión a una entrada Principled no admitida provoca error. Los lóbulos adicionales no nulos se rechazan.

Los casts de color/vector a escalar requieren Separate Color/XYZ o Dot Product explícito; no se adivina si el artista quiere luminancia, media o un canal. Un escalar puede expandirse a un vector. El material Unreal usa Default Lit: IOR/especular y gestión de color no son idénticos al Principled. Alpha conectado o menor que 1 selecciona Translucent; esta versión no ofrece modos Masked ni ajustes avanzados de transparencia.

### Diferencias matemáticas controladas

- Divide devuelve cero para divisor cero. Los divisores muy pequeños no nulos siguen el límite numérico del shader de Unreal.
- Power controla bases negativas: exponentes enteros conservan el signo/paridad; los fraccionarios fuera del dominio real devuelven cero. Para base cero se trata `0^0` como 1 y otros exponentes como 0. Bases diminutas, exponentes extremos y redondeos GPU pueden diferir.
- Sine/Cosine usan un período de `2π` para mantener las entradas en radianes de Blender.
- Round usa `floor(x + 0.5)`; Modulo y Floored Modulo conservan la diferencia con valores negativos.
- Normalize de vector cero produce cero. No se hacen afirmaciones de equivalencia bit a bit entre motores.
- Map Range Smooth Step/Smoother Step limita siempre su coordenada normalizada a 0–1; esto también ocurre cuando el nodo conserva Clamp desactivado de un modo Linear anterior. Admite rangos invertidos. Con From Min = From Max devuelve To Min, comprobado en Blender 5.3.
- Invert Color mezcla el color original con `1 - color` según Factor. Screen combina usando los complementos; Difference usa la diferencia absoluta; Darken/Lighten eligen mínimo/máximo por canal antes de aplicar Factor. No se fuerza el resultado a 0–1 salvo que esté activado Clamp Result.

### Uso de las ampliaciones

Para invertir una máscara RGB, inserta **Invert Color** antes de la salida del canal; si necesitas llevarla a una entrada escalar utiliza **Separate Color** y elige el canal. Para transiciones de color menos lineales, conecta un **Map Range** Smooth Step o Smoother Step al Factor de Mix. Screen, Difference, Darken y Lighten están disponibles tanto en el Mix moderno de tipo Color como en MixRGB.

Después de cambiar estos nodos en un maestro ya creado, usa **Graph check / explicit rebuild → Check graph → Rebuild generated master**. Son cambios del grafo, por lo que Send parameter changes only por sí solo no los transmite. La 0.1.17 también evita que Clamp Result de un Mix Color afecte al resultado si cambias posteriormente ese nodo a Float/Vector.

## Texturas del grafo generado

En cada Image Texture utilizado, pega **Unreal Texture2D path**. Debe existir en Unreal; puedes usar la imagen importada previamente mediante el flujo GLB normal. No se lee la ruta del JPG/PNG como si fuese un asset Unreal.

Esta ruta inicial admite Flat / Repeat / Linear y un Texture2D convencional. El muestreo efectivo depende de los ajustes del asset en Unreal. Selecciona **Color (sRGB)** para albedo/emisión o **Data (linear)** para máscaras, concordando con la configuración del Texture2D. Un nombre en Expose parameter crea un Texture Parameter; sin nombre queda una referencia fija. Se admite la salida Color y la salida Alpha de Image Texture. Las UV generadas compensan la convención de origen Blender/glTF; verificar visualmente Mapping en el motor sigue formando parte de la aceptación.

No se envían píxeles ni se replica una textura Unreal hacia Blender en esta ruta. El flujo normal GLB sigue exportando imágenes JPG/PNG/TGA y formatos que Blender decodifique a PNG/JPEG. Normal maps, UDIM, virtual textures y bake requieren ampliaciones aparte del traductor básico.

## Sincronización en ambas direcciones

Esta sección corresponde a los modos que crean instancias propias. La instancia debe ser creada por el addon y tener un Material como padre directo. Se puede leer una instancia ajena, pero no se adopta ni sobrescribe automáticamente. Existing permite asignarla directamente sin entrar en este editor. Las rutas admiten Copy Reference. Los parámetros y la última referencia por instancia se guardan en el Material del .blend; guarda el archivo para conservarlos entre sesiones.

**Read from Unreal** lee valores efectivos, overrides, proyecto, padre y propietario. **Send parameter changes only** vuelve a leer el estado de Unreal antes de escribir. Se comparan tres estados: última lectura, local y remoto.

| Situación | Resultado |
| --- | --- |
| Solo cambió Blender | Se envía ese parámetro |
| Solo cambió Unreal | Se conserva y se recibe en Blender |
| Cambió el default del maestro y se hereda | Se actualiza el valor mostrado |
| Cambió Blender Roughness y Unreal Tint | Se combinan ambos cambios |
| Ambos cambiaron distinto el mismo parámetro | Se detiene el envío; Read muestra el conflicto |
| Elegir Use Unreal conflicts | Descarta solo los valores locales en conflicto |
| Elegir Keep Blender conflicts | Conserva esos valores locales; Send los aplica después |
| Cambió el proyecto/padre/propietario con cambios locales | Pide resolver el cambio de destino; no lo trata como la misma instancia |

Desmarcar Override elimina solo ese override global. No se usa una limpieza global que borre switches, capas u otros parámetros. Los static switches y parámetros de Material Layers no tienen edición dedicada en Blender.

Cuando eliges crear instancias y varios objetos comparten el material Blender, cada grupo mantiene su instancia. **Send parameter changes only** afecta solo a la ruta seleccionada. Un Push completo propaga las ediciones locales a los grupos del lote, conservando las diferencias de parámetros que no se hayan editado entre sus instancias conocidas. La primera instancia enviada queda seleccionada automáticamente; para revisar otra, copia su ruta y pulsa Read.

Los cambios en la lista de parámetros hechos mientras llega una respuesta se conservan cuando no entran en conflicto. Cambios en nodos necesitan Capture para entrar en esa lista. Desde 0.1.21, una lectura o actualización de preview conserva las ediciones de sockets/Value/RGB que no se hayan capturado, y muestra un aviso y acceso a Capture. **Capture recoge solo valores editados**: no activa overrides en parámetros que siguen heredando y no han cambiado. Si varios parámetros se asignan al mismo socket, detiene la captura y pide corregir esa ambigüedad. La vista previa no cambia enlaces y puede restaurar valores al desactivarla, pero no es una reconstrucción del render de Unreal.

Flujo recomendado: **Read → editar parámetros**, o **editar nodos mapeados → Capture**, y después **Send parameter changes only**. Para recibir cambios hechos en el editor Unreal, pulsa Read de nuevo. La sincronización es manual, no un enlace en tiempo real.

Si cambias el campo Instance mientras hay un conflicto pendiente, no se puede resolver el conflicto anterior sobre la ruta nueva. Vuelve a su ruta o lee el nuevo destino. La carga de un maestro también registra el proyecto Unreal: crear su primera instancia en otro proyecto se bloquea, aunque exista allí un material con la misma ruta.

Al actualizar desde 0.1.20 o anterior, los maestros sin identidad de proyecto guardada necesitan **Load master parameters**; si ya hay una instancia vinculada, utiliza **Read from Unreal**. Las referencias de instancias que ya guardaban proyecto y padre siguen sirviendo. Un cambio de proyecto con overrides locales requiere revisarlos antes de volver a cargar el maestro.

### Actualizar desde 0.1.15

Las instancias anteriores no tienen todavía una referencia local de sincronización. Copia su ruta a Instance to synchronize y pulsa Read antes del siguiente Push/Send. Si tenías overrides locales distintos aparecerá una elección explícita. No hace falta borrar el asset.

## Reconstruir el maestro

Build/rebuild sustituye el grafo del **maestro generado**, incluyendo ediciones hechas a ese grafo en Unreal. Sus instancias se conservan, aunque parámetros eliminados/renombrados pueden necesitar revisión. Si ya hay una instancia vinculada, pulsa Read después de reconstruir para actualizar defaults y resolver parámetros que hayan cambiado.

El addon verifica la marca `ModernSend2UE.GraphOwner` y realiza una construcción transitoria con validación de clases, propiedades y conexiones antes de borrar el grafo anterior. Un maestro del artista con el mismo nombre se rechaza. Usa otra ruta si hay colisión. La transacción del editor facilita Undo; no hay rollback automático ante cualquier error posterior ni certificación de compilación GPU. Comprueba Output Log si Unreal muestra errores de shader.

Rebuild distingue los valores originales de los aplicados por la vista previa: un override mostrado en Blender no se convierte automáticamente en un nuevo default del maestro. Para editar defaults, desactiva la vista previa, edita los nodos y reconstruye; para editar la instancia, utiliza Capture/Send.

## Rendimiento y aceptación

El parser indexa enlaces una vez, memoriza cada socket, comparte expresiones equivalentes y elimina expresiones intermedias sin uso. En cada lote se analiza una sola vez cada material fuente, aunque lo utilicen muchos objetos o materiales. No copia buffers de imágenes ni recorre geometría. Hay un límite de 4096 expresiones generadas. La comprobación ocurre en el hilo principal de Blender; la espera de red es asíncrona. Build en Unreal puede tardar por compilación de shaders; no debe confundirse con el envío de parámetros, que evita reconstruir el maestro y exportar geometría.

La prueba extendida verifica 31 muestras de estos nodos en un render real de Blender 5.3/Cycles CPU y compara sus valores lineales con el grafo traducido. También comprueba sus payloads con el doble Unreal; sigue pendiente la compilación y evaluación GPU dentro de Unreal.

Prueba en Unreal antes de adoptar el flujo: ejemplo Lerp, un material con Multiply/Divide/Power, los nuevos modos de color/rango, una textura con Mapping, lectura de cambios remotos, envío de cambios locales, conflicto simultáneo, eliminación de un override y Push repetido que mantenga el mismo destino. Probar también static y skeletal con el mismo maestro. Las pruebas automatizadas no sustituyen esas verificaciones de aspecto/compilación.

Referencias de API: [MaterialEditingLibrary UE 5.6](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/MaterialEditingLibrary?application_version=5.6), [MaterialInstanceConstant](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/MaterialInstanceConstant?application_version=5.6), [Math Blender 5.3](https://docs.blender.org/manual/en/5.3/render/shader_nodes/utilities/math/math.html). Se utiliza la API pública de expresiones y parámetros; la importación de archivos sigue usando Interchange.
