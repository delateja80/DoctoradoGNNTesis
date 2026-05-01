"""
verificar_svgs_reales.py
========================
Verifica que los archivos SVG reales recopilados cumplen los
criterios de inclusión del dataset antes de agregarlos.

Uso:
  python verificar_svgs_reales.py --carpeta ./reales_3mm --espesor 3

Reporta:
  - Archivos válidos (pasan todos los criterios)
  - Archivos inválidos (con el motivo específico)
  - Resumen final
"""

import os
import sys
import argparse
from xml.etree import ElementTree as ET


# ─── Criterios de validación ──────────────────────────────────────────────────

DIMENSION_MINIMA_MM = 50      # mm mínimo en ancho o alto
MIN_PATHS = 4                 # mínimo de paths para tener uniones


def verificar_svg(ruta_archivo):
    """
    Verifica si un archivo SVG cumple los criterios de inclusión.
    Retorna (es_valido, lista_de_problemas)
    """
    problemas = []

    # 1. ¿Es un archivo SVG válido?
    try:
        tree = ET.parse(ruta_archivo)
        root = tree.getroot()
    except ET.ParseError as e:
        return False, [f"XML inválido: {e}"]

    # Namespace SVG
    ns = {"svg": "http://www.w3.org/2000/svg"}

    # 2. ¿Tiene viewBox o dimensiones?
    viewbox = root.get("viewBox")
    width = root.get("width", "")
    height = root.get("height", "")

    if not viewbox and not (width and height):
        problemas.append("Sin viewBox ni dimensiones definidas")

    # 3. ¿Tiene paths suficientes?
    paths = root.findall(".//svg:path", ns)
    if not paths:
        # Buscar sin namespace
        paths = root.findall(".//path")

    if len(paths) < MIN_PATHS:
        problemas.append(f"Muy pocos paths ({len(paths)}, mínimo {MIN_PATHS})")

    # 4. ¿Los paths tienen atributo 'd' bien formado?
    paths_vacios = [p for p in paths if not p.get("d", "").strip()]
    if paths_vacios:
        problemas.append(f"{len(paths_vacios)} paths con atributo 'd' vacío")

    # 5. ¿Tiene dimensiones razonables?
    if viewbox:
        try:
            partes = viewbox.strip().split()
            if len(partes) == 4:
                ancho = float(partes[2])
                alto = float(partes[3])
                # Boxes.py usa px, aproximadamente 3.78 px = 1 mm
                ancho_mm = ancho / 3.78
                alto_mm = alto / 3.78
                if ancho_mm < DIMENSION_MINIMA_MM and alto_mm < DIMENSION_MINIMA_MM:
                    problemas.append(
                        f"Dimensiones muy pequeñas: "
                        f"{ancho_mm:.1f}×{alto_mm:.1f}mm "
                        f"(mínimo {DIMENSION_MINIMA_MM}mm)"
                    )
        except (ValueError, IndexError):
            problemas.append("No se pudieron leer las dimensiones del viewBox")

    # 6. Estadísticas adicionales (informativas, no bloquean)
    lineas = root.findall(".//svg:line", ns) + root.findall(".//line")
    rects = root.findall(".//svg:rect", ns) + root.findall(".//rect")

    es_valido = len(problemas) == 0
    return es_valido, problemas, {
        "num_paths": len(paths),
        "num_lineas": len(lineas),
        "num_rects": len(rects),
    }


def procesar_carpeta(carpeta, espesor):
    """Procesa todos los SVG en una carpeta y reporta resultados."""

    if not os.path.isdir(carpeta):
        print(f"ERROR: La carpeta '{carpeta}' no existe.")
        sys.exit(1)

    archivos = [
        f for f in os.listdir(carpeta)
        if f.lower().endswith(".svg")
    ]

    if not archivos:
        print(f"No se encontraron archivos SVG en: {carpeta}")
        sys.exit(0)

    print("\n" + "="*60)
    print(f"  VERIFICACIÓN DE SVGs REALES — Espesor nominal: {espesor}mm")
    print(f"  Carpeta: {os.path.abspath(carpeta)}")
    print(f"  Archivos encontrados: {len(archivos)}")
    print("="*60)

    validos = []
    invalidos = []

    for nombre in sorted(archivos):
        ruta = os.path.join(carpeta, nombre)
        resultado = verificar_svg(ruta)

        es_valido = resultado[0]
        problemas = resultado[1]
        stats = resultado[2] if len(resultado) > 2 else {}

        if es_valido:
            validos.append(nombre)
            print(f"  ✓ {nombre:40s} "
                  f"paths={stats.get('num_paths', '?'):3d}")
        else:
            invalidos.append((nombre, problemas))
            print(f"  ✗ {nombre:40s} INVÁLIDO")
            for p in problemas:
                print(f"      → {p}")

    # Resumen
    print("\n" + "="*60)
    print(f"  RESUMEN")
    print("="*60)
    print(f"  Válidos para el dataset:  {len(validos)}/{len(archivos)}")
    print(f"  Inválidos (descartar):    {len(invalidos)}/{len(archivos)}")

    if len(validos) < 20:
        faltantes = 20 - len(validos)
        print(f"\n  AVISO: Faltan {faltantes} archivos para completar los 20 requeridos.")
        print("  Continúa buscando en Thingiverse o Instructables.")
    elif len(validos) >= 20:
        print(f"\n  OK: Tienes suficientes archivos para el espesor {espesor}mm.")
        print(f"  Usa los primeros 20 válidos para el dataset.")

    print("="*60)

    # Guardar reporte
    ruta_reporte = os.path.join(carpeta, f"reporte_verificacion_{espesor}mm.txt")
    with open(ruta_reporte, "w", encoding="utf-8") as f:
        f.write(f"Espesor nominal: {espesor}mm\n")
        f.write(f"Carpeta: {os.path.abspath(carpeta)}\n\n")
        f.write(f"VÁLIDOS ({len(validos)}):\n")
        for v in validos:
            f.write(f"  {v}\n")
        f.write(f"\nINVÁLIDOS ({len(invalidos)}):\n")
        for nombre, probs in invalidos:
            f.write(f"  {nombre}:\n")
            for p in probs:
                f.write(f"    - {p}\n")

    print(f"\n  Reporte guardado en: {ruta_reporte}")


# ─── Punto de entrada ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Verifica archivos SVG reales para el dataset de tesis"
    )
    parser.add_argument(
        "--carpeta",
        required=True,
        help="Carpeta con los archivos SVG reales descargados"
    )
    parser.add_argument(
        "--espesor",
        type=int,
        choices=[3, 4, 5, 6],
        required=True,
        help="Espesor nominal del material en mm (3, 4, 5 o 6)"
    )

    args = parser.parse_args()
    procesar_carpeta(args.carpeta, args.espesor)