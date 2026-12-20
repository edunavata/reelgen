# Generación audiovisual procedural

Rama de trabajo `visual/animacion-procedural`. Los MP4 se guardan en `videos/demos-visuales/` y las carpetas de los reels en `videos/`, fuera del índice de Git.

## 2 · Investigación y preparación

- Revisados README, SPEC, PLAN, el historial y los siete pasos actuales. El PLAN incluye experimentos de etapas anteriores. El flujo activo usa el guion por frases, con generación de retrato e imágenes, clips opcionales y una sola composición Remotion con voz, subtítulos y efectos.
- Comprobados Remotion 4.0.550, React 19.2 y Node 22. Codex y Claude están instalados. Las pruebas anteriores verificaron `events.jsonl`, `reel costes` y la reanudación. Los cambios de esa ampliación quedaron en su propio commit.
- El contrato visual será opcional por frase. El montaje conserva el reloj de las palabras y compone capas declarativas con el mismo Remotion. Los medios se seleccionarán antes de llamar a los proveedores. Los componentes tendrán versiones individuales.
- La guía oficial organiza las reglas de markup, animación, captions y render. Las secuencias ya ofrecen el fotograma local y sirven para sincronizar las entradas con la narración. [Skills de Remotion](https://github.com/remotion-dev/skills) · [Sequence](https://www.remotion.dev/docs/sequence) · [interpolate](https://www.remotion.dev/docs/interpolate)
- La colección de CloudAI-X cubre geometría, materiales, iluminación y partículas. El plugin oficial de pmndrs remite a ejemplos completos y las reglas de R3F recomiendan reutilizar geometría y materiales. Para vídeo, la animación se deriva de `useCurrentFrame` y se dibuja con ThreeCanvas. [Skills de Three.js](https://github.com/CloudAI-X/threejs-skills) · [Ejemplos de pmndrs](https://github.com/pmndrs/claude-code-plugin/blob/main/skills/examples/SKILL.md) · [Rendimiento de R3F](https://r3f.docs.pmnd.rs/advanced/scaling-performance) · [ThreeCanvas](https://www.remotion.dev/docs/three-canvas)
- Dependencias compatibles seleccionadas según sus peers. Fiber 9 para React 19 y `@remotion/three` 4.0.550 para la misma versión del motor. [Compatibilidad de Fiber](https://r3f.docs.pmnd.rs/getting-started/installation)

## Estado

- [x] 2 · Inventario y referencias.
- [x] 3 · Biblioteca 2D y MP4 de 18 s, 1080 × 1920. Inspeccionados seis fotogramas de la [hoja 2D](videos/demos-visuales/hoja-2d.png). [MP4 de motion graphics](videos/demos-visuales/motion-2d.mp4).
- [x] 4 · ThreeCanvas y cámara por fotograma, calendario con páginas y texturas locales, pila con caída y rebotes analíticos, giro de objetos y partículas reproducibles. Inspeccionada la [hoja 3D](videos/demos-visuales/hoja-3d.png). [MP4 de 14 s a 720 × 1280](videos/demos-visuales/motion-3d.mp4).
- [x] 5 · Comparación renderizada, aislada y medida. [Fotogramas comparados](videos/demos-visuales/experimento/hoja.png).
- [x] 6 · Contrato validado por frase y composición de imagen, vídeo local y capas 2D/3D en el reloj de los subtítulos. La escena acepta un fondo y un segundo medio insertado.
- [x] 7 · Direcciones `clasico`, `local` y `mixto` en la CLI. El guionista recibe catálogo e inventario, y el pipeline comprueba los medios solicitados y el presupuesto estimado. Los proveedores de imagen y vídeo se omiten cuando la escena usa solo recursos locales.
- [ ] 8 · Caché, telemetría y pruebas de compatibilidad.
- [ ] 9 · Reel de Dani, inspección de fotogramas y correcciones.

TypeScript y el render real de la composición `Demo2D` pasaron con la instalación local. El catálogo 3D renderizó con `--gl=swangle` en unos 12–13 s, sin cargar texturas remotas. Siguiente tarea: incorporar el control de recursos y las capas a la composición de producción.

## 5 · Comparación reproducible

Tres variantes del mismo pedido. Cada render duró 3 s a 540 × 960 y 30 fps. El tiempo incluye el arranque y empaquetado de Remotion. Los tokens son el tamaño de las salidas representativas calculado localmente con `o200k_base`; se excluyen el catálogo compartido y el prompt.

| Técnica | Tiempo | Tokens | Resultado observado |
| --- | ---: | ---: | --- |
| [Código por escena](videos/demos-visuales/experimento/Personalizada.mp4) | 8,08 s | 537 | Control de silueta y encuadre. Necesita revisar, mantener y aislar cada programa. |
| [Componentes JSON](videos/demos-visuales/experimento/Parametrizada.mp4) | 7,94 s | 124 | Tipografía y recibo legibles, parámetros reutilizables y validables. Sin volumen. |
| [Composición híbrida](videos/demos-visuales/experimento/Hibrida.mp4) | 9,30 s | 106 | La pizza tridimensional distingue el remate y el sello comunica la acción. Requiere WebGL y encuadre de capas. |

Las tres ejecuciones produjeron MP4. El render aislado detectó que Chromium intentaba descargarse si faltaba una ruta explícita. El script ahora recibe el ejecutable ya instalado y usa un namespace sin red, directorios de código y dependencias de solo lectura y un entorno vacío. La composición de producción recibe JSON validado. El código de prueba queda en `remotion/experimentos/`.

Siguiente tarea: materializar las escenas declarativas como clips con huella individual, permitir su regeneración y validar con una narración local de Dani.
