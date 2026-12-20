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
- [x] 8 · Huellas individuales en `meta.json`, clips de escena en `escenas/`, versiones y tiempos locales en `events.jsonl`. `reel rehacer escena:4` regeneró solo un clip en una prueba real y reutilizó los otros seis.
- [x] 9 · Reel de Dani de 30,5 s, a 1080 × 1920 y 30 fps. [MP4 final](videos/demos-visuales/dani/reel.mp4) · [Selección de fotogramas](videos/demos-visuales/dani/seleccion.png).

TypeScript y el render real de la composición `Demo2D` pasaron con la instalación local. El catálogo 3D renderizó con `--gl=swangle` en unos 12–13 s, sin cargar texturas remotas.

## 5 · Comparación reproducible

Tres variantes del mismo pedido. Cada render duró 3 s a 540 × 960 y 30 fps. El tiempo incluye el arranque y empaquetado de Remotion. Los tokens son el tamaño de las salidas representativas calculado localmente con `o200k_base`; se excluyen el catálogo compartido y el prompt.

| Técnica | Tiempo | Tokens | Resultado observado |
| --- | ---: | ---: | --- |
| [Código por escena](videos/demos-visuales/experimento/Personalizada.mp4) | 8,08 s | 537 | Control de silueta y encuadre. Necesita revisar, mantener y aislar cada programa. |
| [Componentes JSON](videos/demos-visuales/experimento/Parametrizada.mp4) | 7,94 s | 124 | Tipografía y recibo legibles, parámetros reutilizables y validables. Sin volumen. |
| [Composición híbrida](videos/demos-visuales/experimento/Hibrida.mp4) | 9,30 s | 106 | La pizza tridimensional distingue el remate y el sello comunica la acción. Requiere WebGL y encuadre de capas. |

Las tres ejecuciones produjeron MP4. El render aislado detectó que Chromium intentaba descargarse si faltaba una ruta explícita. El script ahora recibe el ejecutable ya instalado y usa un namespace sin red, directorios de código y dependencias de solo lectura y un entorno vacío. La composición de producción recibe JSON validado. El código de prueba queda en `remotion/experimentos/`.


## 8 · Integración

El render por escena usa la misma composición que el montaje. Cachea los planos sin subtítulos y aplica la voz, los subtítulos y los efectos sobre los clips. La huella cubre los medios por contenido, los parámetros, los fotogramas y las versiones del catálogo. Los vídeos clásicos conservan la ruta existente. El inventario `--recursos` copia únicamente medios con extensiones admitidas de la carpeta indicada. Tanto la validación del guion como el cálculo de las peticiones de imagen y vídeo distinguen los planos locales.

La prueba con una ruta relativa detectó que Remotion buscaba las props desde su propio directorio. Se corrigió normalizando la carpeta al abrir el contexto. Una prueba unitaria cubre ese caso.

## 9 · Validación visual

Se inspeccionaron los tres MP4 de demostración y los fotogramas del reel final. Se redujo la altura de caída de los táperes, se bajó y redujo el calendario, se dibujó el reverso de sus páginas y se ajustó el recorte del clip del gimnasio. La última lista deja sin marcar el punto que Dani sigue aplazando. Los subtítulos se sincronizaron agrupando las marcas de fonema de Piper. El reel midió 30,50 s y −14,3 LUFS integrados. `reel costes` registró 0 USD de API y siete escenas locales. La ejecución del guion de prueba con `--visual local --recursos --dry-run` también pasó.

Los archivos de demostración se generaron sin inferencia remota. La voz española se ejecutó localmente con Piper; se descargó el modelo a la carpeta de artefactos. La música y los efectos proceden de los recursos locales. [Piper](https://github.com/OHF-Voice/piper1-gpl) · [Modelo de voz](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES/sharvard/medium)

### Comprobaciones finales

- Ruff, formato Ruff, mypy y TypeScript pasaron.
- Suite ordinaria de pytest: 138 pruebas superadas. La prueba marcada de integración con Remotion real pasó en una ejecución aparte.
- Se renderizó dos veces el fotograma 50 del calendario 3D en procesos separados. Los PNG coincidieron byte por byte.
- Reanudar el reel final con una ruta relativa comprobó la caché y devolvió el vídeo existente. Medios comprobados con `ffprobe`: 18 s de 2D a 1080 × 1920, 14 s de 3D a 720 × 1280 y 30,5 s de reel híbrido a 1080 × 1920, todos a 30 fps.

### Reproducción

```bash
mkdir -p videos/demos-visuales/voz-local
cd remotion
npm ci
npx remotion render src/index.ts Demo2D ../videos/demos-visuales/motion-2d.mp4
npx remotion render src/index.ts Demo3D ../videos/demos-visuales/motion-3d.mp4 --width=720 --height=1280 --gl=swangle
cd ..
uv run --no-project --python 3.13 --with piper-tts==1.9.2 python -m piper.download_voices es_ES-sharvard-medium --download-dir videos/demos-visuales/voz-local
uv run python scripts/demo_visual.py
uv run reel costes videos/demos-visuales/dani
scripts/experimento-visual.sh
```

Siguiente tarea al abrir otro encargo visual: generar una propuesta con `--visual local --recursos` y comprobar el ritmo con los medios y la narración de ese encargo.
