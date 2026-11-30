r"""Lector de archivos .SVN del sonómetro Svantek SVAN 959, sin abrir SvanPC++.

Lee los archivos de resultados (@nombre.svn) y los de logger (&nombre.svn) y devuelve
los niveles por perfil (A, C, Z), los percentiles, el espectro en tercios de octava y
el registro segundo a segundo.

Uso desde la consola (arma un Excel con todo lo de una carpeta):
    python leer_svn.py "ruta\a\la\carpeta\sonometro"
    python leer_svn.py "ruta\a\la\carpeta\sonometro" salida.xlsx

Uso desde Python:
    from leer_svn import leer
    m = leer(r"...\@PS2.svn")      # resultados
    m["perfiles"]["A"]["Leq"]      # LAeq
    g = leer(r"...\&PS2.svn")      # logger
    g["logger"]["A"]["Leq"]        # lista de LAeq,1s

Formato. Cada archivo es una serie de bloques de palabras de 16 bits (little-endian).
La primera palabra de cada bloque es [largo en palabras, identificador]. Sale del
Apéndice B del manual del SVAN 958A (misma familia), ajustado al 959 comparando los
archivos de resultados con sus loggers:
  0x01 encabezado (nombre, tipo, archivo asociado)   0x04 fecha, hora y ajustes
  0x05 perfiles (filtro, detector, qué guarda el logger)
  0x07 resultados por perfil, en décimas de dB
       [PEAK, sin identificar, MAX, MIN, SPL, LEQ, Lden, Ltm3, Ltm5]
  0x17 percentiles, en décimas de dB                 0x10 / 0x28 / 0x29 espectro Leq / mín / máx
  0x0F encabezado del logger (paso, bytes, registros); después vienen los registros
Registro del logger: por perfil [PEAK, MAX, MIN, LEQ] (15 bits altos en décimas de dB,
el bit bajo avisa sobrecarga), una palabra sin uso, y el espectro con sus tres totales.
El SEL no está guardado: se calcula como Leq + 10 log10(T).
"""
import math
import struct
import sys
from pathlib import Path

FILTROS = {0: "Z", 1: "Z", 2: "A", 3: "C"}
DETECTORES = {0: "Impulse", 1: "Fast", 2: "Slow"}  # códigos de la tabla del 958A
BANDAS = [0.8, 1, 1.25, 1.6, 2, 2.5, 3.15, 4, 5, 6.3, 8, 10, 12.5, 16, 20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250,
          315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000]
BF = (20, 200)  # banda de bajas frecuencias [Hz], con los extremos incluidos
RES = ["Lpeak", None, "Lmax", "Lmin", "SPL", "Leq", "Lden", "Ltm3", "Ltm5"]


def _fecha(d, t):
    s = t * 2
    return f"{2000 + ((d >> 9) & 0x7F)}-{(d >> 5) & 15:02d}-{d & 31:02d} {s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"


def _bandas(mas_baja_x100, n):
    i = min(range(len(BANDAS)), key=lambda k: abs(BANDAS[k] - mas_baja_x100 / 100))
    return BANDAS[i:i + n]


def _espectro(w):
    n, ntot = w[3], w[4]
    v = [x / 10 for x in w[5:5 + n + ntot]]
    return dict(zip(_bandas(w[2], n), v[:n])), dict(zip("ACZ", v[n:]))


def leer(ruta):
    d = Path(ruta).read_bytes()
    if d[:6] != b"SvanPC":
        raise ValueError(f"{ruta} no es un archivo de Svantek")
    tipo = struct.unpack_from("<H", d, 0x2A)[0] >> 8
    b, i = {}, 0x20
    while i < len(d) - 1 and d[i + 1] and d[i] != 0xFF:
        bid, n = d[i], d[i + 1]
        b.setdefault(bid, struct.unpack_from(f"<{n}H", d, i))
        i += 2 * n
        if bid == 0x0F and tipo not in (1, 2):
            break  # después del encabezado del logger vienen los registros
    m = {"archivo": Path(ruta).name, "nombre": d[0x22:0x2A].split(b"\0")[0].decode("latin1").strip(),
         "tipo": {1: "resultados", 2: "setup"}.get(tipo, "logger"),
         "asociado": d[0x30:0x38].split(b"\0")[0].decode("latin1").strip()}
    if tipo == 2 or 0x04 not in b:
        return m
    m["inicio"] = _fecha(b[0x04][1], b[0x04][2])
    perf = [b[0x05][2 + 6 * k: 8 + 6 * k] for k in range(b[0x05][1] >> 8)]  # [id, ?, filtro, guarda, detector, ?]
    nombres = [FILTROS.get(p[2], f"filtro{p[2]}") for p in perf]
    m["detector"] = DETECTORES.get(perf[0][4], str(perf[0][4]))

    if tipo == 1:
        w = b[0x07]
        largo = w[2] >> 8
        m["duracion_s"] = w[3] + (w[4] << 16)
        m["perfiles"] = {}
        for k, nom in enumerate(nombres):
            r = w[2 + largo * k + 3: 2 + largo * k + 3 + len(RES)]
            p = {c: x / 10 for c, x in zip(RES, r) if c}
            p["SEL"] = round(p["Leq"] + 10 * math.log10(m["duracion_s"]), 1)
            m["perfiles"][nom] = p
        if 0x17 in b:
            s = b[0x17]
            m["percentiles"] = {f"L{s[3 + 4 * j]}": dict(zip(nombres, (x / 10 for x in s[4 + 4 * j: 7 + 4 * j])))
                                for j in range(s[2])}
        for bid, clave in ((0x10, "espectro_Leq"), (0x28, "espectro_min"), (0x29, "espectro_max")):
            if bid in b:
                m[clave], m[clave + "_totales"] = _espectro(b[bid])
        return m

    h = b[0x0F]
    m["paso_s"] = h[1] + h[2] / 1000
    nrec = h[8] + (h[9] << 16)
    nband, ntot = h[4], h[5]
    guarda = [[c for bit, c in enumerate(("Lpeak", "Lmax", "Lmin", "Leq")) if p[3] >> bit & 1] for p in perf]
    nres = sum(map(len, guarda))
    ws = struct.unpack_from(f"<{(h[6] + (h[7] << 16)) // 2}H", d, i)
    log = {nom: {c: [] for c in g} for nom, g in zip(nombres, guarda)}
    bandas = _bandas(h[3], nband)
    esp, sobrecarga, j = [], [], 0
    while len(esp) < nrec and j + nres + 1 + nband + ntot <= len(ws):
        if ws[j] >= 0x8000:  # marcador (1 palabra) o corte o pausa (4 palabras)
            j += 1 if ws[j] >> 12 == 8 else 4
            continue
        k = j
        for nom, g in zip(nombres, guarda):
            for c in g:
                log[nom][c].append((ws[k] >> 1) / 10)
                k += 1
        sobrecarga.append(any(x & 1 for x in ws[j:k]))
        esp.append([x / 10 for x in ws[k + 1: k + 1 + nband]])
        j = k + 1 + nband + ntot
    if len(esp) != nrec:
        raise ValueError(f"{ruta}: se esperaban {nrec} registros y se leyeron {len(esp)}")
    m.update(duracion_s=nrec * m["paso_s"], t_s=[n * m["paso_s"] for n in range(nrec)], logger=log,
             logger_bandas=bandas, logger_espectro=esp, sobrecarga=sobrecarga)
    return m


def promedio_energetico(niveles):
    return 10 * math.log10(sum(10 ** (x / 10) for x in niveles) / len(niveles))


def verificar(res, log):
    """Compara un archivo de resultados con su logger. Devuelve la mayor diferencia en dB."""
    dif = 0.0
    for nom, p in res["perfiles"].items():
        g = log["logger"][nom]
        dif = max(dif, abs(p["Lpeak"] - max(g["Lpeak"])), abs(p["Lmax"] - max(g["Lmax"])),
                  abs(p["Lmin"] - min(g["Lmin"])), abs(p["Leq"] - promedio_energetico(g["Leq"])))
    return dif


def ponderacion(banda_hz, tipo):
    """Ponderación A o C [dB] en una banda de tercio de octava (IEC 61672-1, ec. de las curvas, normalizada a 0 dB en 1 kHz).

    La banda nominal (por ejemplo 1,25 Hz) se pasa a su frecuencia central exacta, 1000 Hz * 10^(n/10).
    """
    f = 1000 * 10 ** (round(10 * math.log10(banda_hz / 1000)) / 10)

    def curva(f):
        f2 = f * f
        if tipo == "A":
            r = 12194.217 ** 2 * f2 * f2 / ((f2 + 20.598997 ** 2) * math.sqrt((f2 + 107.65265 ** 2) * (f2 + 737.86223 ** 2)) * (f2 + 12194.217 ** 2))
        else:
            r = 12194.217 ** 2 * f2 / ((f2 + 20.598997 ** 2) * (f2 + 12194.217 ** 2))
        return 20 * math.log10(r)

    return round(curva(f) - curva(1000.0), 1)


def leq_bf(m, tipo):
    """Nivel equivalente de la banda de bajas frecuencias (BF, 20 a 200 Hz): suma energética de las bandas de tercio del
    espectro Leq (Z) con la ponderación tipo (None = Z, "C" o "A")."""
    bf = [z + (ponderacion(b, tipo) if tipo else 0) for b, z in m["espectro_Leq"].items() if BF[0] <= b <= BF[1]]
    return round(10 * math.log10(sum(10 ** (x / 10) for x in bf)), 1)


def _hoja_espectro(xl, med):
    """Hoja espectro: por cada archivo tres columnas (Z, C y A) bajo un encabezado combinado, y a la derecha las
    ponderaciones C y A de cada banda. La C y la A salen de sumarle la ponderación al espectro en Z, banda por banda."""
    from openpyxl.styles import Alignment, Font

    def clave(m):
        n = "".join(c for c in m["nombre"] if c.isdigit())
        return int(n) if n else 0

    med = sorted((m for m in med if m["tipo"] == "resultados" and "espectro_Leq" in m), key=clave)
    bandas = sorted({b for m in med for b in m["espectro_Leq"]})
    ws = xl.book.create_sheet("espectro")
    negrita, centro = Font(bold=True), Alignment(horizontal="center")
    ws.cell(2, 1, "banda_Hz").font = negrita
    for fila, b in enumerate(bandas, start=3):
        ws.cell(fila, 1, b)
    for k, m in enumerate(med):
        c0 = 2 + 3 * k
        ws.merge_cells(start_row=1, start_column=c0, end_row=1, end_column=c0 + 2)
        t = ws.cell(1, c0, f'{m["archivo"]}  ({m["inicio"]})')
        t.font, t.alignment = negrita, centro
        for j, (nom, tipo) in enumerate((("Z", None), ("C", "C"), ("A", "A"))):
            ws.cell(2, c0 + j, nom).font = negrita
            ws.cell(2, c0 + j).alignment = centro
            for fila, b in enumerate(bandas, start=3):
                z = m["espectro_Leq"].get(b)
                if z is not None:
                    ws.cell(fila, c0 + j, round(z + (ponderacion(b, tipo) if tipo else 0), 1))
            tot = m["espectro_Leq_totales"]
            ws.cell(3 + len(bandas), c0 + j, tot[nom])  # LZeq, LCeq y LAeq del archivo, tal como los guardó el sonómetro
            ws.cell(4 + len(bandas), c0 + j, leq_bf(m, tipo))  # suma energética de las bandas de BF
    ws.cell(3 + len(bandas), 1, "Leq total [dB]").font = negrita
    ws.cell(4 + len(bandas), 1, "Leq_BF 20-200 Hz [dB]").font = negrita  # LZeq_BF, LCeq_BF y LAeq_BF
    c = 2 + 3 * len(med) + 1  # una columna vacía y a la derecha las ponderaciones
    ws.merge_cells(start_row=1, start_column=c, end_row=1, end_column=c + 1)
    t = ws.cell(1, c, "Ponderación [dB]")
    t.font, t.alignment = negrita, centro
    for j, tipo in enumerate("CA"):
        ws.cell(2, c + j, tipo).font = negrita
        ws.cell(2, c + j).alignment = centro
        for fila, b in enumerate(bandas, start=3):
            ws.cell(fila, c + j, ponderacion(b, tipo))
    ws.freeze_panes = "B3"


def exportar(carpeta, salida=None):
    import pandas as pd

    carpeta = Path(carpeta)
    archivos = sorted((p for p in carpeta.iterdir() if p.suffix.lower() == ".svn"), key=lambda p: p.name.lower())
    med = [leer(p) for p in archivos]
    res = {m["nombre"]: m for m in med if m["tipo"] == "resultados"}
    logs = {m["nombre"]: m for m in med if m["tipo"] == "logger"}
    niveles, esp, logger = [], {}, []
    for nom, m in res.items():
        base = {"archivo": m["archivo"], "inicio": m["inicio"], "duracion_s": m["duracion_s"], "detector": m["detector"]}
        g = logs.get(m["asociado"])
        fila = dict(base, logger=g["archivo"] if g else "", dif_con_logger_dB=round(verificar(m, g), 2) if g else None)
        for f, p in m["perfiles"].items():
            fila.update({f"{c[:1]}{f}{c[1:]}": v for c, v in p.items() if c not in ("SPL", "Lden")})
        for ln, v in m.get("percentiles", {}).items():
            fila.update({f"L{f}{ln[1:]}": x for f, x in v.items()})  # LA10, LC10, LZ10...
        niveles.append(fila)
        if "espectro_Leq" in m:
            esp[m["archivo"]] = {**m["espectro_Leq"], **{f"L{f}eq": v for f, v in m["espectro_Leq_totales"].items()}}
    for g in logs.values():
        for n, t in enumerate(g["t_s"]):
            fila = {"archivo": g["archivo"], "inicio": g["inicio"], "t_s": t, "sobrecarga": g["sobrecarga"][n]}
            for f, cols in g["logger"].items():
                fila.update({f"{c[:1]}{f}{c[1:]}": v[n] for c, v in cols.items()})
            fila.update({f"{b:g} Hz": x for b, x in zip(g["logger_bandas"], g["logger_espectro"][n])})
            logger.append(fila)
    salida = Path(salida) if salida else carpeta / "sonometro_leido.xlsx"
    todo = pd.DataFrame(niveles).rename(columns={"SAEL": "SEL_A", "SCEL": "SEL_C", "SZEL": "SEL_Z"})
    uso = todo[["archivo", "inicio", "duracion_s", "LAeq", "LAmax"]].copy()  # lo que se usa en la validación y el análisis
    if {"LA10", "LA90"} <= set(todo):
        uso["LA10"], uso["LA90"], uso["LA10-LA90"] = todo["LA10"], todo["LA90"], (todo["LA10"] - todo["LA90"]).round(1)
    if {"LA5", "LA95"} <= set(todo):  # el detector del sonómetro es Fast, así que son LAF5 y LAF95
        uso["LAF5"], uso["LAF95"], uso["LAF5-LAF95"] = todo["LA5"], todo["LA95"], (todo["LA5"] - todo["LA95"]).round(1)
    if all("espectro_Leq" in m for m in res.values()):  # Leq de bajas frecuencias, del espectro de cada archivo
        bf = {m["archivo"]: (leq_bf(m, "A"), leq_bf(m, "C")) for m in res.values()}
        uso["LCeq"] = todo["LCeq"]
        uso["LAeq_BF"] = [bf[a][0] for a in todo["archivo"]]
        uso["LCeq_BF"] = [bf[a][1] for a in todo["archivo"]]
        uso["LCeq_BF-LAeq_BF"] = (uso["LCeq_BF"] - uso["LAeq_BF"]).round(1)
    uso["LCeq-LAeq"] = (todo["LCeq"] - todo["LAeq"]).round(1)
    with pd.ExcelWriter(salida) as xl:
        uso.to_excel(xl, sheet_name="para_analisis", index=False)
        todo.to_excel(xl, sheet_name="todos_los_niveles", index=False)
        _hoja_espectro(xl, med)
        pd.DataFrame(logger).to_excel(xl, sheet_name="logger_1s", index=False)
    return salida, todo


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    salida, tabla = exportar(*sys.argv[1:3])
    print(tabla[["archivo", "inicio", "duracion_s", "LAeq", "LCeq", "LZeq", "LAmax", "LAmin", "dif_con_logger_dB"]].to_string(index=False))
    print("guardado en", salida)
