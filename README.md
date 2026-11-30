# leer_sonometro_svan_py

Lector en Python de los archivos `.svn` del sonómetro **Svantek SVAN 959**, sin necesidad de SvanPC++.

Lee dos tipos de archivo:

- **Resultados** (`@nombre.svn`): Leq, máximo, mínimo y pico por perfil (A, C, Z), percentiles y espectro en tercios de octava.
- **Logger** (`&nombre.svn`): el registro segundo a segundo de cada perfil, con su espectro.

## Instalación

```
pip install -r requirements.txt
```

`leer()` usa solo la biblioteca estándar. `pandas` y `openpyxl` hacen falta solo para exportar a Excel.

## Uso

Desde la consola, arma un Excel con todas las mediciones de una carpeta:

```
python leer_svn.py "ruta\a\la\carpeta\sonometro"
python leer_svn.py "ruta\a\la\carpeta\sonometro" salida.xlsx
```

Desde Python:

```python
from leer_svn import leer, verificar
m = leer(r"...\@PS2.svn")      # resultados
m["perfiles"]["A"]["Leq"]      # LAeq
g = leer(r"...\&PS2.svn")      # logger
g["logger"]["A"]["Leq"]        # lista de LAeq,1s
verificar(m, g)                # diferencia en dB entre el Leq del archivo y el recalculado del logger
```

## Formato

El formato se reconstruyó a partir del Apéndice B del manual del SVAN 958A (misma familia) y se ajustó al 959 comparando los archivos de resultados con sus loggers. El detalle de cada bloque está en el encabezado de `leer_svn.py`.

Se usó para la medición del 31/10/2026 en el Parque Los Andes (Laboratorio de Acústica, UNTREF). Entre el LAeq del archivo de resultados y el recalculado desde el logger hay unos 0,03 dB de diferencia.
