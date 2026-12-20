# Fase 1.1 · Revisión conjunta

Base `ea70ca8` de `fase0-calidad`. Cada rama conserva su informe original.
La integración reúne las pruebas de voz de T1 y T4, y las de montaje de T2 y T3.

| Rama | Commit | Resultado |
| --- | --- | --- |
| f11-duracion | 36c6858 | Una segunda oportunidad para el guion generado si la voz supera 35 s. El plan estima ambos intentos y la generación visual espera al resultado. |
| f11-hoja | 4e75704 | Hoja a 1 fps por montaje nuevo. Un fallo conserva el vídeo y evita mostrar una hoja anterior. |
| f11-sfx | 9fdfab1 | Whoosh entre frases, volumen 0,15. La caché responde a cambios del audio y las pruebas generan sus propios recursos. |
| f11-alineador | b59cf38 | Reparto proporcional solo ante HTTP 401 de ElevenLabs con missing_permissions para forced_alignment. |

## Verificación local

Pasaron Ruff, formato, mypy, TypeScript y las 122 pruebas con `pytest -q -m 'integration or not integration'`, incluido un render de Remotion a 1080 × 1920. Se usaron proveedores falsos y audio de prueba. Queda para revisión editorial escuchar el efecto definitivo en un reel real.

Para comparar el conjunto, usa `git diff ea70ca8 f11-integracion`. Para revisar una tarea aislada, sustituye la rama por la de la tabla. El recurso opcional `assets/sfx/whoosh_1.mp3` se instala localmente. El límite de duración es un objetivo y el segundo intento puede superarlo.
