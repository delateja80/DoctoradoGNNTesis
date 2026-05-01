"""
generar_dataset_svg.py  (v4)
Genera 240 archivos SVG sinteticos para dataset GNN corte laser.
"""
import subprocess, os, sys, csv, random, itertools, tempfile

# ─── EDITA ESTA LINEA ─────────────────────────────────────────────────────────
RUTA_BOXES = r"c:\Users\lenovo\Desktop\Doctorado\00 tesis_doctorado\Scripts_programas\Proyecto_1\.venv\Scripts\boxes.exe"

ESPESORES = [3, 4, 5, 6]
ARCHIVOS_POR_ESPESOR = 60
DIRECTORIO_SALIDA = "./dataset"
SEMILLA = 42
DIMENSIONES_X = [60, 80, 100, 120, 150, 180, 200]
DIMENSIONES_Y = [60, 80, 100, 120, 150, 180, 200]
DIMENSIONES_H = [40, 50, 60, 80, 100, 120]
FINGER_MULTIPLIERS = [1.0, 1.5, 2.0, 2.5, 3.0]
GENERADORES = ["UniversalBox", "ClosedBox", "OpenBox", "ABox", "TypeTray"]


def verificar_boxes():
    """Verifica Boxes.py generando un SVG de prueba."""
    if not os.path.exists(RUTA_BOXES):
        print(f"  No existe: {RUTA_BOXES}")
        return False
    try:
        with tempfile.NamedTemporaryFile(suffix=".svg", delete=False) as tmp:
            ruta_tmp = tmp.name
        res = subprocess.run(
            [RUTA_BOXES, "ClosedBox",
             "--x=50", "--y=50", "--h=30", "--thickness=3",
             "--format=svg", f"--output={ruta_tmp}"],
            capture_output=True, text=True, timeout=20
        )
        exito = os.path.exists(ruta_tmp) and os.path.getsize(ruta_tmp) > 500
        if os.path.exists(ruta_tmp):
            os.remove(ruta_tmp)
        return exito
    except Exception as e:
        print(f"  Excepcion: {e}")
        return False


def generar_combinaciones(espesor):
    random.seed(SEMILLA + espesor * 100)
    todas = list(itertools.product(
        DIMENSIONES_X, DIMENSIONES_Y, DIMENSIONES_H, FINGER_MULTIPLIERS
    ))
    random.shuffle(todas)
    resultado = []
    for i, (x, y, h, fm) in enumerate(todas[:ARCHIVOS_POR_ESPESOR]):
        resultado.append({
            "generador": GENERADORES[i % len(GENERADORES)],
            "x": x, "y": y, "h": h,
            "thickness": espesor,
            "finger_size": round(fm * espesor, 2)
        })
    return resultado


def generar_svg(config, ruta_salida):
    for gen in [config["generador"], "ClosedBox", "ABox"]:
        cmd = [
            RUTA_BOXES, gen,
            f"--x={config['x']}",
            f"--y={config['y']}",
            f"--h={config['h']}",
            f"--thickness={config['thickness']}",
            "--format=svg",
            f"--output={ruta_salida}",
        ]
        if gen != "TypeTray":
            cmd.append(f"--FingerJoint_finger={config['finger_size']}")
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if os.path.exists(ruta_salida) and os.path.getsize(ruta_salida) > 500:
                return True, gen
        except Exception:
            continue
    return False, None


def main():
    print("\n" + "="*60)
    print("  GENERADOR DE DATASET SVG v4")
    print("  Tesis Doctoral - Framework GNN corte laser")
    print("="*60)

    print("\n[1/3] Verificando Boxes.py...")
    if not verificar_boxes():
        print("  ERROR: Boxes.py no funciona correctamente.")
        print(f"  Ruta configurada: {RUTA_BOXES}")
        sys.exit(1)
    print("  OK")

    print("\n[2/3] Creando directorios...")
    for e in ESPESORES:
        ruta = os.path.join(DIRECTORIO_SALIDA, f"{e}mm")
        os.makedirs(ruta, exist_ok=True)
        print(f"  {ruta}")

    print("\n[3/3] Generando archivos SVG...")
    registros = []
    total_ok = 0
    total_fallo = 0

    for espesor in ESPESORES:
        print(f"\n  Espesor {espesor}mm:")
        carpeta = os.path.join(DIRECTORIO_SALIDA, f"{espesor}mm")
        ok = 0

        for i, cfg in enumerate(generar_combinaciones(espesor), 1):
            ruta_svg = os.path.join(carpeta, f"svg_{i:03d}.svg")
            exito, gen = generar_svg(cfg, ruta_svg)

            if exito:
                ok += 1; total_ok += 1; estado = "OK"
            else:
                total_fallo += 1; estado = "FALLO"; gen = cfg["generador"]

            registros.append({
                "archivo": f"{espesor}mm/svg_{i:03d}.svg",
                "espesor_nominal": espesor,
                "generador_usado": gen,
                "x": cfg["x"], "y": cfg["y"], "h": cfg["h"],
                "finger_size": cfg["finger_size"],
                "estado": estado
            })

            if i % 15 == 0 or i == ARCHIVOS_POR_ESPESOR:
                print(f"    {i}/{ARCHIVOS_POR_ESPESOR} procesados — {ok} OK")

        print(f"  Resultado {espesor}mm: {ok}/{ARCHIVOS_POR_ESPESOR}")

    campos = ["archivo","espesor_nominal","generador_usado","x","y","h","finger_size","estado"]
    with open("dataset_registro.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(registros)

    print("\n" + "="*60)
    print("  RESUMEN FINAL")
    print("="*60)
    print(f"  Generados: {total_ok}/240")
    print(f"  Fallidos:  {total_fallo}/240")
    print(f"  Directorio: {os.path.abspath(DIRECTORIO_SALIDA)}")
    print(f"  Registro:   {os.path.abspath('dataset_registro.csv')}")
    print("="*60)
    if total_fallo > 0:
        print(f"\n  AVISO: {total_fallo} fallidos. Revisa dataset_registro.csv")
    else:
        print("\n  Dataset generado correctamente.")

if __name__ == "__main__":
    main()