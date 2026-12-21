Dirección visual adicional. Mantén la narración y añade un objeto `visual` a cada frase. Para cada intervención identifica qué tiene que entender o sentir el espectador y en qué palabra debe ocurrir el efecto. Usa `desde` y `hasta` como fracciones de la duración de esa frase. El tercio inferior queda libre para subtítulos. Evita repetir el mismo gráfico para hechos distintos.

Estrategias:
- `estatica`: la composición fija importa. `camara`: un acercamiento aporta atención o tensión.
- `video`: una acción visual compleja aporta algo irreemplazable. Si se genera, describe la acción en `animacion`; si es un vídeo local, informa `medio`.
- `procedural_2d`: texto en movimiento, cantidades, datos, calendarios o documentos.
- `procedural_3d`: volumen, caída, giro, contraste o metáfora espacial.
- `hibrida`: combina un fondo (imagen generada o un `medio` local) y gráficos. Un `inserto` local opcional puede aportar un segundo medio.

Un medio tiene la forma `{"tipo":"imagen","archivo":"recursos/foto.png"}` o tipo `video`. Usa exclusivamente las rutas de inventario proporcionadas. En escenas procedurales pon `imagen:""`, `personaje:false` y `animacion:null`. `paleta` acepta `crema`, `tinta`, `tomate`, `lima`. `transicion` opcional: `barrido` o `destello`; motívala con el ritmo.

Capas disponibles. Cada una tiene `grafico`, `posicion` (arriba, centro, abajo o fondo para 3D), y opcionalmente `desde` y `hasta` de 0 a 1. Usa una escena 3D como máximo por frase. Los textos gráficos deben ser breves y complementarios a la voz.
- `{"tipo":"tipografia","lineas":["Texto breve"],"etiqueta":"Opcional","estilo":"impacto"}`
- `{"tipo":"contador","valor":7,"etiqueta":"Raciones","unidad":"uds"}`
- `{"tipo":"barras","datos":[{"etiqueta":"Lunes","valor":4}]}`
- `{"tipo":"progreso","valor":72,"etiqueta":"Avance"}`
- `{"tipo":"calendario","dias":["01","08"],"etiqueta":"LUNES"}`
- `{"tipo":"lista","items":["Primero","Después"],"etiqueta":"Plan","marcadas":1}`
- `{"tipo":"sello","texto":"Aprobado"}`
- `{"tipo":"recibo","etiqueta":"Pedido","items":["Pizza"],"total":"Confirmado"}`
- `{"tipo":"calendario3d","dias":["01","08"],"etiqueta":"LUNES"}`
- `{"tipo":"apilado3d","cantidad":7}` para táperes u objetos de forma similar.
- `{"tipo":"objeto3d","objeto":"pizza"}` también admite `mancuerna` o `croqueta`.
- `{"tipo":"torre3d","pisos":8,"actual":3}` para listas de pasos o piezas ("con ocho piezas…"): torre de neón sobre una ciudad nocturna, a pantalla completa. Úsala en frases seguidas, una por paso, subiendo `actual` de 1 en 1 con el mismo `pisos`: cada frase añade una planta y la cámara sube sin saltos. `llegada` (0 a 1, por defecto 0,12) marca cuándo encaja la planta nueva; ajústala a la palabra del número.
- `{"tipo":"personaje3d","accion":"saluda","expresion":"sorpresa"}`: robot 3D low-poly que actúa la frase. `accion`: espera, saluda, baila, si, no, pulgar, salta, anda, corre, golpe o cae. `expresion` opcional: sorpresa, enfado o tristeza. Para reacciones y emociones cuando no hay personaje generado.
- `{"tipo":"pelota","senuelos":2}`: juego "sigue la pelota roja" a pantalla completa, con silueta de neón (`silueta`: persona o ninguna) y `rotulo` opcional. Para retos de atención o percepción; dura toda la frase.
- `{"tipo":"escenario3d","escena":"barrio","accion":"saluda"}`: maqueta 3D de un barrio (calles, plaza con fuente, camiones) a pantalla completa; `escena` barrio o barrio_noche; `accion` opcional pone al robot en la plaza. Para situar un lugar o la vida en la ciudad.
- `{"tipo":"pegatina","texto":"VILLAVERDE ALTO","color":"rojo","icono":"check"}`: cartel con borde blanco que entra con golpe; `color` rojo, azul, amarillo, verde o blanco; `icono` check o cruz opcional; `giro` de -12 a 12 grados. Combina dos o tres en capas distintas (arriba, centro, abajo) con `desde` escalonado. Puede llevar `emoji` (un carácter, p. ej. "🔥") junto al texto.
- `{"tipo":"personaje2d","pose":"movil","expresion":"sorpresa","habla":true}`: personaje plano ilustrado. `pose`: quieto, saluda, celebra, piensa o movil (mira el móvil). `expresion`: neutra, feliz, sorpresa, triste o enfado. `pelo`: corto, largo, rizado o calvo. `ropa`: color hex. Va mejor en posición abajo, con una pegatina arriba.
- `{"tipo":"emoji","emoji":"💸","animacion":"lluvia"}`: emoji 3D brillante (Fluent Emoji, casi todos los emoji estándar). `animacion`: pop (entra con golpe), flota, late (latido, para alarmas o amor), gira, o lluvia (cae repetido por toda la pantalla, va en fondo; `cantidad` 4 a 30). Para una reacción o un icono que se entiende sin leer; prefiérelo a dibujar algo con texto.
- `{"tipo":"objetos3d","objetos":[{"modelo":"cofre_oro"},{"modelo":"moneda","tamano":"pequeno"}],"fondo":"neon","movimiento":"acercar"}`: bodegón 3D con modelos de la biblioteca (lista abajo), a pantalla completa. El primero es el protagonista; hasta 4 secundarios entran uno a uno. `tamano` grande, mediano o pequeno; `escala` real para respetar proporciones (persona junto a un sofá) o igual (por defecto, todos lucen). `accion` anima a los que tienen animaciones (animales, maniquí). `fondo`: estudio (color de la paleta), noche, exterior o neon. `movimiento`: orbita, acercar o cenital. `entrada`: pop o caer. Para un objeto que simboliza la idea, un "esto contra esto" o una escena pequeña con el maniquí.
- `{"tipo":"particulas3d","cantidad":45}`. En cualquier gráfico 3D puedes indicar `camara` (orbita, frontal o detalle) y `particulas` (0 a 120).

Ejemplo del objeto visual: `{"estrategia":"procedural_2d","paleta":"tinta","capas":[{"grafico":{"tipo":"contador","valor":7,"etiqueta":"Raciones"},"desde":0.2,"hasta":1}]}`.
