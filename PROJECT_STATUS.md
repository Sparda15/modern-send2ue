# Estado del proyecto y hoja de ruta

Documento para el repositorio de **Modern Send2UE**, por **JMF**. Actualizado: **2026-12-02**, versión **0.1.21**.

## Objetivo

Ofrecer un flujo sencillo y modular de Blender a un Unreal Editor abierto: elegir los assets de una colección, comprobarlos, exportarlos mediante APIs públicas e importarlos mediante Interchange. El foco actual son las mallas estáticas/esqueléticas y una actualización repetible de sus assets.

## Estado actual

Las pruebas manuales reportadas han confirmado el flujo básico, el envío de varios rigs de 0.1.14 y la lectura de un maestro por ruta de 0.1.15. Esa evidencia no cubre toda la matriz de animaciones/retargeting. La versión 0.1.16 añade sincronización bidireccional de parámetros con conflictos, vista previa/captura y un traductor básico explícito de grafos. Estas ampliaciones están probadas con Blender 5.3.0 y Unreal simulado; necesitan aceptación real en el motor.

La 0.1.17 amplía ese traductor con Invert Color, Screen/Difference/Darken/Lighten y Map Range Smooth Step/Smoother Step. Las expresiones nuevas se contrastan además con 31 muestras renderizadas en Blender 5.3 real; no se atribuye esa prueba a Unreal.

La 0.1.18 distingue la asignación de un material existente de la generación de instancias. Separa los flujos por Material Blender, incorpora selección desde Content Browser, creación inicial automática del material generado y paneles persistentes. La selección/asignación nueva se prueba con Unreal simulado y GLB real; necesita aceptación en el motor.

No se presenta como una versión certificada para toda combinación Blender 5.2/5.3 y Unreal 5.6/5.7/5.8.

| Área | Implementado | Evidencia y límite |
| --- | --- | --- |
| Extensión y UI | Manifest moderno, N-panel, menú Pipeline, Settings y colección automática | Registro y operaciones básicos probados en Blender 5.3.0; UI anterior confirmada por el usuario |
| Transporte | Descubrimiento multicast, callback TCP, JSON, timeouts, worker | Test TCP local con editor simulado; Discover/Test y Push reales confirmados por el usuario |
| Mallas estáticas | GLB e importación Interchange; grupos automáticos por objeto | GLB real probado; importación básica real confirmada en versiones anteriores |
| Varios rigs | Grupo por armature y sus mallas; cola secuencial | GLB real probado y funcionamiento con varios rigs confirmado por el usuario en Unreal |
| Destinos y Skeletons | Nombre estable por grupo, reuso del Skeleton de su malla, override por rig | Pruebas del payload con dobles de Unreal; reuso en flujo anterior confirmado por el usuario |
| Jerarquías | Actualización delegada en Interchange y Data Validation | Usuario confirmó añadir/renombrar/reparentar huesos; no se verificaron todos los assets dependientes |
| Pesos | Validación y máximo de cuatro influencias, reducción opcional | GLB real: JOINTS/WEIGHTS, normalización y conservación del original |
| Morphs y clips | Shape keys, acciones activas, NLA, modo sin clips y solo animación | Datos GLB comprobados; queda aceptación visual completa en Unreal |
| Orientación | Frente/Arriba con seis ejes con signo, avanzado en grados y migración de .blend | 24 bases verificadas sin espejado; GLB real sin cambios y mismo giro en payload estático/skin/animación. Rotación anterior confirmada por el usuario; nueva UI pendiente de aceptación UE |
| Materiales | PBR, imágenes, diagnóstico por canal y política avisar/detener | GLB real: color/alpha, ORM, normal, emisión, Mapping 2D; aspecto completo pendiente en UE |
| Maestro Unreal | Leer escalares/vectores/texturas; crear y asignar instancias con overrides | Lectura por ruta confirmada por el usuario; scripts con dobles |
| Sincronización | Read/Send sin geometría; combinación de cambios y conflictos; resets individuales | Tests de cambios disjuntos, conflictos, herencia, respuesta tardía y materiales compartidos; pendiente aceptación UE |
| Preview Blender | Entradas Principled sin conectar y Value/RGB expuestos; captura explícita | Probado en Blender 5.3; no copia el grafo ni las texturas UE |
| Parser de materiales | 29 Math, Mix/Lerp ampliado, Invert, Combine/Separate, rangos lineales/suaves, vectoriales, UV/Mapping | Sockets reales Blender, pruebas numéricas y 31 muestras de shader CPU; solo subconjunto documentado |
| Grafo generado UE | Maestro propio con preflight transitorio y marca de propietario; compilación explícita | Payload con doble estricto; compilación GPU y aspecto real pendientes |
| Caché | Limpieza por grupo tras confirmación; retención en error | 151 finalizaciones simuladas sin acumulación; pruebas de conservación ante fallo |
| Errores de lote | Detención, informe de completados/fallo, fuentes retenidas | Fallo simulado en primer y segundo grupo; no hay rollback |
| Versiones | Mínimo Blender 5.2; test real 5.3.0; adaptación de combinación UE 5.6/5.8 | Guardas API comprobadas con dobles; falta matriz real de Unreal |

## Cambios de 0.1.21

Revisión visual del 2 de diciembre: comparación de ejes Blender/Unreal y resultado de la orientación elegida, con imágenes ligeras incluidas y acceso desde el N-panel. No cambia la conversión, ni la exportación, ni la base local de los huesos. La guía usa un ejemplo de frente −Y en Blender, no una detección del frente artístico. Se vuelven a ejecutar los cuatro tests de orientación y el script Blender 5.3 de orientación/GLB/persistencia; la UI se revisa en Blender real.

Revisión de materiales en ambas direcciones. Se reprodujeron y corrigieron la activación innecesaria de overrides con Capture, la pérdida de ediciones de nodos al recibir una lectura, la captura con mappings ambiguos y la resolución sobre una ruta de instancia cambiada. También se bloquea crear instancias de un maestro verificado en otro proyecto. Los valores capturados y los pendientes se distinguen en la vista previa.

La sincronización inversa sigue limitada a parámetros y referencias de textura. No hay descarga de imágenes UE ni reconstrucción general de su grafo. Las pruebas nuevas se ejecutan con Blender 5.3 real y Unreal simulado; la aceptación de estas correcciones dentro de Unreal está pendiente.

## Cambios de 0.1.20

Preparación de publicación por JMF: autoría, copyright, texto GPL completo, permiso de portapapeles, créditos, guías, plantillas y ZIP de fuentes limpio. No cambia la lógica de importación/exportación respecto a 0.1.19. No se ha inicializado ni publicado un repositorio remoto.

## Cambios de 0.1.19

- Orientación global por Forward/Up con +X/−X, +Y/−Y, +Z/−Z; ajuste del otro selector para evitar ejes paralelos. Se conserva el mecanismo de giro de Interchange.
- Modo Advanced angles para giros arbitrarios; las configuraciones guardadas se reconocen sin redondearlas. Se comprueba persistencia al guardar/reabrir .blend.
- Acceso a Orientation desde el N-panel; conexión configurada, caché e informes plegables. Paths muestra opciones según el tipo de asset y los detalles no ocultan el estado ni los avisos.
- No se modifican las bases locales de huesos. La orientación se congela por lote y se registra en su informe.

## Cambios de 0.1.18

- On Push por material: PBR automático, Material generado compartido, maestro generado con instancias, instancia de maestro externo o asignación de un asset existente.
- Shared master source permite instancias de materiales Blender distintos con un maestro creado en el primer Push, sin depender del orden de los objetos. Se rechazan ciclos/cadenas y se analiza una vez cada grafo por lote.
- Use selected in Unreal y verificación de Copy Reference/rutas; distingue Material de Material Instance y proyecto.
- Primer Push crea el material generado si no existe; los siguientes lo reutilizan. Reconstrucción posterior explícita.
- Panel persistente Material Properties/Shader Editor y selector de slots en Settings; vista previa y diagnóstico plegados.
- Se desactiva la importación genérica cuando todos los slots del grupo usan materiales explícitos; en grupos mixtos se impiden colisiones con los assets elegidos.
- Se verifica la asignación mediante lectura del array de slots y se incluye el destino exacto en el informe.
- Los materiales existentes se asignan sin crear copias ni guardar/editar el asset externo. Compatibilidad con la configuración de los .blend anteriores.

## Cambios de 0.1.17

- Invert Color con Factor conectado y posibilidad de extrapolación.
- Screen, Difference, Darken y Lighten en Mix Color y MixRGB; conserva factor y clamps.
- Map Range escalar Smooth Step/Smoother Step, con rangos invertidos y de ancho cero comprobados en Blender 5.3.
- Clamp Result de Mix se aplica solo a Color; cambiar ese nodo a Float/Vector no arrastra el clamp inactivo.
- Comprobación de 31 muestras reales de shader mediante render CPU y EXR lineal de 32 bits, además de pruebas numéricas/payloads.
- Guía, README y paquete actualizados. No añade grupos, funciones complejas ni nuevos tipos de parámetros.

## Cambios de 0.1.16

- Read instance y Send material changes; referencia por instancia/proyecto/padre, valores efectivos y flags de override.
- Combinación de cambios locales/remotos; conflicto explícito para ediciones diferentes del mismo parámetro.
- Actualización de overrides individuales sin limpiar switches, capas u otros parámetros. Push completo también respeta cambios remotos.
- Vista previa opcional y captura de entradas Principled vinculadas y nodos Value/RGB expuestos.
- Parser modular del subconjunto de [MATERIALS.md](MATERIALS.md), con tipos explícitos, índice de conexiones y reutilización de expresiones.
- Maestro generado con nombre del material Blender; Build/rebuild explícito, protección de maestros ajenos y prueba transitoria de propiedades/conexiones.
- Scalar/Vector/Texture parameters opcionales en Value/RGB/Image Texture. Texturas del grafo generado por ruta a assets UE existentes.
- README y guía de materiales actualizados. La migración de instancias 0.1.15 requiere una primera lectura, no borrado de assets.

## Cambios de 0.1.15

- Pestaña Materials y Check materials independiente de la conexión.
- Comprobación previa del lote con avisos por defecto o detención opcional.
- Detección de imágenes ausentes, color spaces de datos/color, UVs y normales; diagnóstico del tipo/operación de nodos fuera del perfil.
- Lectura de materiales compartidos una vez por lote, sin escanear polígonos ni copiar buffers de píxeles.
- Maestro opcional por material de Blender, parámetros cargados desde el editor seleccionado y overrides guardados en el .blend.
- Instancias propias por grupo/material; asignación a slots de estáticas y esqueléticas después de Interchange.
- Al desmarcar overrides se heredan los valores del maestro; los maestros y las instancias ajenas no se modifican.
- Regresiones para PBR completo, revisión estricta antes de exportar, parámetros refrescados, destinos ajenos y errores de asignación.

## Cambios de 0.1.14

- Planificación antes de exportar: un rig no puede compartir accidentalmente el GLB de otro.
- Mallas del mismo rig agrupadas; solicitud explícita de combinación por Skeleton en Interchange.
- En automático, nombre del objeto para estáticas y de la armature para skeletal, con prefijos configurables.
- Detección anticipada de colisiones de nombres y de varios Armature targets en una malla.
- Override de Skeleton en cada armature; rechazo de un Skeleton global ambiguo en lotes.
- Resolución automática del Skeleton para Animations only a partir del SkeletalMesh correspondiente.
- Nombres de clips exportados con prefijo de grupo, sin renombrar acciones del .blend.
- Exportación/importación secuencial y progreso por grupo; el trabajo con bpy continúa en el hilo principal.
- Verificación de la ruta/tipo del mesh principal y de Skeleton asignado antes de confirmar el grupo.
- Informe copiable, limpieza individual y conservación del grupo fallido.
- Detención del seguimiento local al cargar otro .blend.
- README reorganizado como guía de uso y este documento como estado/plan de trabajo.
- Descripción del permiso de red acortada para cumplir el límite del validador de Extensions.

Los modos manual y Previous names siguen disponibles con las restricciones de la [guía completa](GUIDE_ES.md#nombres-y-actualización-desde-0113). La nueva nomenclatura no migra assets antiguos.

## Decisiones que se mantienen

- **Interchange como importador**; sin FbxImportUI ni modificaciones de scripts internos de exportadores.
- **GLB como formato de esta entrega**. No se añade FBX como solución automática ante errores.
- **bpy en el hilo principal**. No se traslada la exportación a threads para ocultar una pausa.
- **300 segundos por comando**. Las pausas dependen también del tamaño de los assets y de la carga de Blender/Unreal.
- **Push completo de los grupos correspondientes en Export**; no se promete detección incremental.
- **No aplicar transforms ni corregir pesos automáticamente**. Las reducciones requieren la opción explícita.
- **Reutilizar el destino existente** cuando nombre/ruta no cambian. Los grupos tienen que evitar destinos ambiguos.
- **Interchange mantiene la jerarquía**. No se duplica esa lógica mientras los casos probados funcionan; se investigará un fallo concreto si aparece.
- **Fallos sin rollback**. Una importación fallida puede haber modificado assets o seguir ejecutándose tras timeout.
- **Varias instancias de Blender, turnándose**. No hay exclusión mutua entre procesos ni arbitraje de dos Push simultáneos al mismo Unreal.

## Próxima aceptación en Unreal

Usar un proyecto de prueba y registrar las versiones exactas de Blender, Unreal y extensión.

**Orientación 0.1.19:** comparar +X/+Z con la versión anterior; probar +Y/+Z, −Y/+Z y un eje vertical en una malla asimétrica y un rig animado. Confirmar que malla, pose de reposo y clip coinciden usando los mismos selectores. Las pruebas locales verifican matrices y payloads; no sustituyen esa comprobación visual en Unreal. No confundir la orientación del asset completo con los ejes locales de cada hueso.

**Materiales 0.1.18:** seguir el ejemplo Lerp y la prueba de ida/vuelta de [MATERIALS.md](MATERIALS.md). Probar dos slots con decisiones distintas, seleccionar desde Content Browser un Material y una Material Instance, y comprobar que Use existing asigna exactamente ese asset sin crear otra instancia. En un primer Push, comprobar la creación de un maestro generado compartido por dos objetos y sus instancias; repetir con Create instances desactivado para asignar el maestro directamente. Un segundo Push debe reutilizarlo. Verificar los slots tanto en StaticMesh como en SkeletalMesh y que un grupo con todos sus materiales explícitos no importa materiales genéricos.

Repetir con dos materiales Blender distintos que seleccionen el mismo Shared master source, sin asignar el original a ningún objeto. Debe crearse un solo maestro y dos instancias; comprobar overrides independientes después del primer Push.

Comprobar escalar/vector/textura, cambios disjuntos, conflictos y reset de un override en instancias gestionadas. Comprobar que un Push conserva el grafo generado y que Build/rebuild lo sustituye solo por acción explícita. Probar un destino ajeno, un grafo no admitido y una colisión entre un material automático y uno elegido: deben detenerse antes de modificar ese material. La lectura inicial de un maestro por ruta ya fue confirmada; estas ampliaciones no.

La prueba básica de varios rigs ya está confirmada. La siguiente lista se conserva como matriz ampliada, no como una lista de fallos conocidos:

1. Crear dos rigs con nombres distintos en Export. Uno debe tener dos mallas vinculadas, el otro una.
2. Elegir Naming automático, Skeletal mesh, Animations → Mesh only y Skeleton global vacío.
3. Hacer Push: comprobar dos SkeletalMesh con los nombres previstos, cada uno con su Skeleton y sin huesos del otro rig; el de dos partes debe contener ambas.
4. Modificar un solo rig y hacer otro Push. Verificar que se actualizan los mismos destinos, sin nuevas copias por nombre, y que el otro rig mantiene su jerarquía.
5. Repetir con dos pistas NLA llamadas Walk, una por rig. Comprobar dos clips independientes, Skeleton correcto y reproducción.
6. Añadir una shape key animada y verificar el morph target y la curva en Unreal.
7. Probar Animations only con Skeleton vacío después del envío de mallas. Debe resolver el Skeleton de cada SkeletalMesh; comprobar la carpeta de animaciones.
8. Probar un override válido en un rig y un override inválido en el siguiente. Comprobar el resultado parcial, la fuente retenida y que no se declara éxito total.
9. Repetir con orientación adicional, distintos orígenes y un caso de transforms advertidos. Revisar deformación, no solo el árbol de huesos.
10. Confirmar que los Push exitosos eliminan sus carpetas de fuente y que Keep sources permite conservarlas.

La revisión automática de Data Validation es útil, pero no sustituye estas comprobaciones visuales ni la reproducción de animaciones.

## Prioridades siguientes

### 1. Cerrar el núcleo de mallas

- Ampliar la prueba de varios rigs ya confirmada con reimportación, clips y overrides.
- Comprobar animaciones antiguas y retarget settings tras cambios de jerarquía.
- Probar rigs con varias raíces, padres complejos y distintas escalas; definir soporte a partir de resultados.
- Comprobar morfos y animaciones en las versiones objetivo del motor.

### 2. Materiales

- Ampliar el perfil PBR comprobado a partir de resultados reales de Unreal.
- Comprobar normal, metallic/roughness, alpha, emisión y transformaciones UV/Mapping en Unreal.
- Validar la sincronización bidireccional en Unreal real: cambios disjuntos, conflictos, herencia y parámetros compartidos.
- Validar el traductor básico implementado: compilación real, aspecto, precisión matemática, UV/Mapping y muestras de textura.
- Ampliar importación automática de imágenes del grafo, normal maps y parámetros especializados según estas pruebas.
- Grupos/funciones complejas y topología UE → Blender permanecen fuera del alcance. El flujo bidireccional actual sincroniza parámetros.
- Diseñar bake para procedurales como una función separada; no asumir equivalencia automática entre grafos.

### 3. Rendimiento y organización

- Medir exportación, comprobación de pesos e importación con escenas representativas en Blender 5.3.
- Reducir asignaciones temporales en la comprobación de pesos si la medición lo justifica.
- Decidir el aislamiento de colecciones por escena.
- Considerar coordinación entre procesos y mapeo de rutas LAN solo si el flujo lo necesita.
- Optimizar Animations only para reducir geometría/materiales enviados, conservando el vínculo de skin.

## Fuera del alcance actual

LOD, colisiones UCX, sockets, groom, Control Rig, retargeting automático, traducción universal de materiales, conversión HDR/UDIM completa, envío binario por red, rollback transaccional y certificación de versiones futuras.

## Validación de esta entrega

- **59 tests unitarios**: protocolo, nombres, directorios, 24 orientaciones sin espejado, migración de ángulos, Skeletons, instancias, selección/asignación, combinación/conflictos, semántica matemática/color/rangos, identidad de proyecto del maestro y compilador con Unreal simulado.
- **11 scripts Blender 5.3.0** en la suite: registro/limpieza, lotes, skeletal/animación/pesos, materiales, revisión PBR/maestros, sincronización/preview, parser, comparación de 31 muestras de shader CPU, flujos por slot, seis regresiones de ida/vuelta y orientación con GLB real y persistencia de .blend. En 0.1.21 se repitieron los siete scripts de materiales; los otros cuatro mantienen la evidencia de 0.1.19 y no recibieron cambios funcionales.
- Los GLB de las pruebas Blender son archivos exportados por el operador real.
- El test de lotes espera Futures simulados; los tests de payload y compilación usan una API Unreal de prueba. Los tests de grafo verifican clases/propiedades/pins y fallos antes de reconstruir; no compilan shaders GPU reales.
- Ninguna de esas simulaciones se cuenta como una importación real del motor.
- Pruebas ejecutadas con Blender 5.3.0, build `02f0899d78e3` del 2026-11-10. Blender 4.3 no se utiliza para esta validación.

## Preparación del repositorio

El proyecto está publicado en [Sparda15/modern-send2ue](https://github.com/Sparda15/modern-send2ue), con una [prerelease v0.1.21](https://github.com/Sparda15/modern-send2ue/releases/tag/v0.1.21). El README ofrece un resumen en inglés y español; la guía de uso y desarrollo está en [GUIDE_ES.md](GUIDE_ES.md).

Mantenedor confirmado: **JMF**. Licencia GPL-3.0-or-later con texto completo en LICENSE, créditos en AUTHORS.md, manifiesto y cabeceras SPDX coherentes. Las guías CONTRIBUTING.md y PUBLISHING.md, el historial CHANGELOG.md y las plantillas GitHub acompañan al código. El empaquetador produce un instalador y, con `--source`, un ZIP limpio para Git.

Pendiente: completar la matriz real de Unreal. El repositorio, los enlaces y las releases ya están publicados; los commits usan JMF y el correo noreply de GitHub. No subir cachés de prueba ni archivos exportados.

Al actualizar este documento, separar siempre: implementación disponible, prueba automatizada local, prueba real en Unreal y trabajo pendiente.
