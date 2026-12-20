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
- [ ] 5 · Medición comparativa.
- [ ] 6 · Capas híbridas.
- [ ] 7 · Dirección visual opcional en el guion y presupuesto.
- [ ] 8 · Caché, telemetría y pruebas de compatibilidad.
- [ ] 9 · Reel de Dani, inspección de fotogramas y correcciones.

TypeScript y el render real de la composición `Demo2D` pasaron con la instalación local. El catálogo 3D renderizó con `--gl=swangle` en unos 12–13 s, sin cargar texturas remotas. Siguiente tarea: incorporar el control de recursos y las capas a la composición de producción.
