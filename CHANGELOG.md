# Cambios

## 0.1.21 — 2026-12-01; revisión visual 2026-12-02

- Capture conserva la herencia de los parámetros sin editar y rechaza mappings ambiguos.
- Las lecturas de Unreal y actualizaciones de preview conservan ediciones de nodos pendientes de Capture.
- Resolver un conflicto ya no puede restablecer silenciosamente un destino anterior si cambió el campo Instance.
- Los maestros externos guardan su proyecto y se verifican antes de crear instancias, también en el primer Push.
- Documentación del alcance real de vuelta: parámetros y referencias de textura, sin descargar imágenes ni reconstruir todo el shader Unreal.
- Nuevas regresiones: seis casos con RNA real en Blender 5.3 y protección de proyecto en el payload Unreal simulado.
- Guía de orientación Blender/Unreal con flechas de frente/arriba y resultado para las 24 combinaciones de ejes. Acceso desde el N-panel; los ángulos arbitrarios muestran solo referencias.
- Corregido el ajuste del texto de Orientation al abrir Settings desde un panel estrecho. Sin cambios en los giros exportados ni en materiales; se conserva 0.1.21.
- Primera publicación en GitHub: enlaces reales de proyecto/soporte en el manifiesto y documentación, con JMF como autor.

## 0.1.20 — 2026-11-30

- Autor y mantenedor público: **JMF**; copyright y licencia alineados con el manifiesto.
- Texto completo GPL-3.0 y créditos incluidos en el paquete instalable.
- Declaración del permiso de portapapeles utilizado para copiar informes.
- Documentación de contribución/publicación, plantillas para GitHub y exclusión de logs/cachés.
- Opción `python tools/package.py --source` para crear un ZIP limpio del repositorio.
- Sin cambios funcionales en exportación, red, materiales u orientación respecto a 0.1.19.

## 0.1.19

- Orientación global mediante Forward/Up con seis ejes con signo; grados conservados en modo avanzado.
- Configuración antigua reconocida sin redondear giros arbitrarios.
- Conexión, caché e informes plegables; orientación accesible desde el N-panel.

## 0.1.18

- Decisión por material: PBR automático, grafo generado, instancias o asignación exacta de un asset Unreal existente.
- Selección desde Content Browser y verificación de rutas.
- Maestro compartido creado en el primer Push, también entre materiales Blender distintos.
- Paneles persistentes de materiales y comprobación de la asignación en los slots importados.

Las pruebas, límites y antecedentes de versiones anteriores se detallan en [PROJECT_STATUS.md](PROJECT_STATUS.md).
