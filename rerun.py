import sys
from pathlib import Path
from reelgen import pipeline
from reelgen.config import cargar, cargar_secretos

carpeta = Path(sys.argv[1])
res = cargar(carpeta_video=carpeta)
ctx = pipeline.contexto(carpeta, res.cfg, cargar_secretos(), interactivo=False, verboso=False)
print(pipeline.ejecutar(ctx))
