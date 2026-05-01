"""
etiquetador_svgs_v2.py
======================
Etiquetador heurístico basado en análisis de secuencias de ángulos.

CLASES (6):
  finger_tab        — saliente del finger joint
  finger_slot       — ranura del finger joint  
  finger_joint_edge — pared lateral del finger joint (long ≈ t*)
  t_slot_wall       — pared del gap/hueco (long ≈ t*)
  t_slot_base       — base del gap/hueco (independiente de t*)
  free_edge         — segmento libre sin clasificar

LÓGICA:
  - Parser directo de comandos SVG (H, V, L, M, Z)
  - Ventana deslizante de 5 segmentos para finger joints
  - Validación: solo finger_joint_edge y t_slot_wall deben medir ~t*
  - Gaps azules: 5 segmentos cerrados, wall1 y wall2 ≈ t*

USO:
  pip install numpy
  python etiquetador_svgs_v2.py --dataset ./dataset --salida ./etiquetas
"""

import os, sys, re, json, csv, math, collections, argparse
from xml.etree import ElementTree as ET

# ─── CONFIGURACIÓN ────────────────────────────────────────────────────────────

ESPESORES        = [3, 4, 5, 6]
TOL_T_STAR       = 0.22   # ±22% para considerar longitud ≈ t*
MIN_LONG         = 0.5    # ignorar segmentos menores a 0.5mm
CLASES           = ["finger_tab","finger_slot","finger_joint_edge",
                    "t_slot_wall","t_slot_base","free_edge"]

# Los 8 patrones de ángulos (tab vs slot × 4 direcciones)
PATRONES_TAB = {
    "↑": [-90, 180, -90,   0, -90],
    "↓": [ 90,   0,  90, 180,  90],
    "→": [  0, -90,   0,  90,   0],
    "←": [180,  90, 180, -90, 180],
}
PATRONES_SLOT = {
    "↑": [-90,   0, -90, 180, -90],
    "↓": [ 90, 180,  90,   0,  90],
    "→": [  0,  90,   0, -90,   0],
    "←": [180, -90, 180,  90, 180],
}

# ─── PARSER SVG ───────────────────────────────────────────────────────────────

def parse_path_d(d):
    """
    Parsea el atributo 'd' de un path SVG y retorna lista de segmentos.
    Maneja comandos H, V, L, M, Z (mayúsculas = absoluto).
    Retorna segmentos con: type, cmd, x1, y1, x2, y2, dx, dy, long, ang
    """
    segs = []
    tokens = re.findall(r'[MHVLZCmhvlzc]|[-+]?[0-9]*\.?[0-9]+', d)
    i = 0
    cx, cy, sx, sy = 0., 0., 0., 0.
    cmd = None

    while i < len(tokens):
        t = tokens[i]
        if t in 'MHVLZCmhvlzc':
            cmd = t; i += 1; continue
        try:
            if cmd == 'M':
                cx, cy = float(tokens[i]), float(tokens[i+1])
                sx, sy = cx, cy
                segs.append({'type': 'M', 'x': cx, 'y': cy})
                i += 2
            elif cmd == 'H':
                nx = float(tokens[i])
                dx = round(nx - cx, 4)
                segs.append({
                    'type': 'L', 'cmd': 'H',
                    'x1': cx, 'y1': cy, 'x2': nx, 'y2': cy,
                    'dx': dx, 'dy': 0,
                    'long': round(abs(dx), 4),
                    'ang':  round(math.degrees(math.atan2(0, dx)))
                })
                cx = nx; i += 1
            elif cmd == 'V':
                ny = float(tokens[i])
                dy = round(ny - cy, 4)
                segs.append({
                    'type': 'L', 'cmd': 'V',
                    'x1': cx, 'y1': cy, 'x2': cx, 'y2': ny,
                    'dx': 0, 'dy': dy,
                    'long': round(abs(dy), 4),
                    'ang':  round(math.degrees(math.atan2(dy, 0)))
                })
                cy = ny; i += 1
            elif cmd == 'L':
                nx, ny = float(tokens[i]), float(tokens[i+1])
                dx, dy = round(nx-cx, 4), round(ny-cy, 4)
                l = round(math.hypot(dx, dy), 4)
                segs.append({
                    'type': 'L', 'cmd': 'L',
                    'x1': cx, 'y1': cy, 'x2': nx, 'y2': ny,
                    'dx': dx, 'dy': dy, 'long': l,
                    'ang': round(math.degrees(math.atan2(dy, dx)))
                })
                cx, cy = nx, ny; i += 2
            elif cmd == 'Z':
                if abs(cx-sx) > 0.01 or abs(cy-sy) > 0.01:
                    dx, dy = round(sx-cx, 4), round(sy-cy, 4)
                    l = round(math.hypot(dx, dy), 4)
                    segs.append({
                        'type': 'L', 'cmd': 'Z',
                        'x1': cx, 'y1': cy, 'x2': sx, 'y2': sy,
                        'dx': dx, 'dy': dy, 'long': l,
                        'ang': round(math.degrees(math.atan2(dy, dx)))
                    })
                cx, cy = sx, sy
                segs.append({'type': 'Z'})
            else:
                i += 1; continue
        except (IndexError, ValueError):
            i += 1

    return segs


def extraer_paths_svg(ruta_svg):
    """
    Extrae todos los paths de un SVG con su color de stroke.
    Retorna lista de dicts: {stroke, segs, es_gap}
    """
    try:
        tree = ET.parse(ruta_svg)
        root = tree.getroot()
    except Exception as e:
        return None, str(e)

    # Eliminar namespaces
    for el in root.iter():
        if '}' in el.tag:
            el.tag = el.tag.split('}')[1]

    # ViewBox para escala
    vb = root.get('viewBox', '0 0 100 100')

    paths_out = []
    for path_el in root.findall('.//path'):
        d      = path_el.get('d', '')
        stroke = path_el.get('stroke', '')
        if not d:
            continue
        segs = parse_path_d(d)
        # Solo segmentos lineales con longitud mínima
        segs_l = [s for s in segs if s['type'] == 'L' and s['long'] >= MIN_LONG]
        if not segs_l:
            continue

        # ¿Es un gap azul? (cierra en donde empieza)
        es_gap = False
        if 'rgb(0,0,255)' in stroke or '0,0,255' in stroke:
            if len(segs_l) == 5:
                x0, y0 = segs_l[0]['x1'], segs_l[0]['y1']
                xf, yf = segs_l[-1]['x2'], segs_l[-1]['y2']
                es_gap = abs(x0 - xf) < 0.5 and abs(y0 - yf) < 0.5

        paths_out.append({
            'stroke': stroke,
            'segs':   segs_l,
            'es_gap': es_gap,
            'viewbox': vb,
        })

    return paths_out, None


# ─── ESTIMACIÓN DEL ESPESOR ───────────────────────────────────────────────────

def estimar_t_star(paths, espesor_nominal):
    """
    Estima t* como la moda del histograma de longitudes de segmentos
    de los paths negros (contornos). Solo usa paths negros.
    """
    longs = []
    for p in paths:
        if 'rgb(0,0,0)' in p['stroke'] or p['stroke'] == '':
            for s in p['segs']:
                longs.append(s['long'])

    if not longs:
        return float(espesor_nominal)

    # Redondear a 0.1mm para histograma fino
    conteo = collections.Counter(round(l / 0.1) * 0.1 for l in longs)
    t = max(conteo, key=conteo.get)

    # Sanidad: no alejarse más del 40% del nominal
    if abs(t - espesor_nominal) > espesor_nominal * 0.4:
        t = float(espesor_nominal)

    return round(t, 2)


# ─── CLASIFICACIÓN ────────────────────────────────────────────────────────────

def es_aprox_t(longitud, t_star):
    """Verifica si una longitud es aproximadamente t*."""
    return abs(longitud / t_star - 1.0) <= TOL_T_STAR


def clasificar_paths(paths, t_star):
    """
    Clasifica todos los segmentos de todos los paths.
    Retorna lista de segmentos con etiqueta asignada.
    """
    # Mapa global: (path_idx, seg_idx) → etiqueta
    resultado = []
    seg_global_id = 0

    for p_idx, path in enumerate(paths):
        segs   = path['segs']
        angulos = [s['ang']  for s in segs]
        longs   = [s['long'] for s in segs]
        n       = len(segs)

        # Etiquetas iniciales: todo free_edge
        etiquetas  = ['free_edge'] * n
        confianzas = [0.0]         * n
        manual     = [False]       * n

        # ── PATHS AZULES (gaps) ───────────────────────────────────────────────
        if path['es_gap'] and n == 5:
            wall1_ok = es_aprox_t(longs[1], t_star)
            wall2_ok = es_aprox_t(longs[3], t_star)
            if wall1_ok and wall2_ok:
                # seg0 y seg4: borde sobre la pieza → free_edge
                etiquetas[0]  = 'free_edge';   confianzas[0]  = 0.90
                etiquetas[1]  = 't_slot_wall'; confianzas[1]  = 0.90
                etiquetas[2]  = 't_slot_base'; confianzas[2]  = 0.90
                etiquetas[3]  = 't_slot_wall'; confianzas[3]  = 0.90
                etiquetas[4]  = 'free_edge';   confianzas[4]  = 0.90

        # ── PATHS NEGROS (contornos con finger joints) ────────────────────────
        elif 'rgb(0,0,0)' in path['stroke'] or path['stroke'] == '':
            # Ventana deslizante de 5 segmentos
            for i in range(n - 4):
                v_ang  = angulos[i:i+5]
                v_long = longs[i:i+5]

                # Condición: edge1 y edge2 deben ser ≈ t*
                edge1_ok = es_aprox_t(v_long[1], t_star)
                edge2_ok = es_aprox_t(v_long[3], t_star)
                center_ok = v_long[2] > MIN_LONG

                if not (edge1_ok and edge2_ok and center_ok):
                    continue

                # Verificar patrón TAB
                for dir_, patron in PATRONES_TAB.items():
                    if v_ang == patron:
                        # Asignar solo si no está ya etiquetado con más confianza
                        if confianzas[i] < 0.85:
                            etiquetas[i]   = 'free_edge';         confianzas[i]   = 0.85
                        if confianzas[i+1] < 0.90:
                            etiquetas[i+1] = 'finger_joint_edge'; confianzas[i+1] = 0.90
                        if confianzas[i+2] < 0.88:
                            etiquetas[i+2] = 'finger_tab';        confianzas[i+2] = 0.88
                        if confianzas[i+3] < 0.90:
                            etiquetas[i+3] = 'finger_joint_edge'; confianzas[i+3] = 0.90
                        if confianzas[i+4] < 0.85:
                            etiquetas[i+4] = 'free_edge';         confianzas[i+4] = 0.85
                        break

                # Verificar patrón SLOT
                for dir_, patron in PATRONES_SLOT.items():
                    if v_ang == patron:
                        if confianzas[i] < 0.85:
                            etiquetas[i]   = 'free_edge';         confianzas[i]   = 0.85
                        if confianzas[i+1] < 0.90:
                            etiquetas[i+1] = 'finger_joint_edge'; confianzas[i+1] = 0.90
                        if confianzas[i+2] < 0.88:
                            etiquetas[i+2] = 'finger_slot';       confianzas[i+2] = 0.88
                        if confianzas[i+3] < 0.90:
                            etiquetas[i+3] = 'finger_joint_edge'; confianzas[i+3] = 0.90
                        if confianzas[i+4] < 0.85:
                            etiquetas[i+4] = 'free_edge';         confianzas[i+4] = 0.85
                        break

        # Agregar al resultado global
        for j, seg in enumerate(segs):
            resultado.append({
                'id':         seg_global_id,
                'path_idx':   p_idx,
                'seg_local':  j,
                'cmd':        seg.get('cmd', seg['type']),
                'x1':         seg['x1'], 'y1': seg['y1'],
                'x2':         seg['x2'], 'y2': seg['y2'],
                'cx':         round((seg['x1']+seg['x2'])/2, 4),
                'cy':         round((seg['y1']+seg['y2'])/2, 4),
                'longitud':   seg['long'],
                'angulo':     seg['ang'],
                'etiqueta':   etiquetas[j],
                'confianza':  round(confianzas[j], 3),
                'manual':     False,
                'es_gap':     path['es_gap'],
            })
            seg_global_id += 1

    return resultado


# ─── PROCESAR UN ARCHIVO ──────────────────────────────────────────────────────

def procesar_svg(ruta_svg, espesor_nominal):
    paths, error = extraer_paths_svg(ruta_svg)
    if error:
        return None, error
    if not paths:
        return None, "Sin paths válidos"

    t_star   = estimar_t_star(paths, espesor_nominal)
    segmentos = clasificar_paths(paths, t_star)

    conteo = collections.Counter(s['etiqueta'] for s in segmentos)

    return {
        'archivo':          os.path.basename(ruta_svg),
        'espesor_nominal':  espesor_nominal,
        't_estrella':       t_star,
        'num_segmentos':    len(segmentos),
        'conteo_etiquetas': dict(conteo),
        'revisado_manual':  False,
        'segmentos':        segmentos,
    }, None


# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Etiquetador SVG v2 — ventana de ángulos + t* solo para edges"
    )
    parser.add_argument('--dataset', default='./dataset',
                        help='Carpeta raíz del dataset')
    parser.add_argument('--salida',  default='./etiquetas',
                        help='Carpeta de salida para JSONs')
    args = parser.parse_args()

    print("\n" + "="*60)
    print("  ETIQUETADOR SVG v2")
    print("  Lógica: ventana de 5 ángulos + t* solo para edges")
    print("="*60)

    if not os.path.isdir(args.dataset):
        print(f"\n  ERROR: No existe {args.dataset}")
        sys.exit(1)

    registros_csv = []
    resumen_csv   = []
    total_ok = 0
    total_err = 0

    for espesor in ESPESORES:
        carpeta_svg = os.path.join(args.dataset,  f"{espesor}mm")
        carpeta_sal = os.path.join(args.salida,   f"{espesor}mm")
        if not os.path.isdir(carpeta_svg):
            continue
        os.makedirs(carpeta_sal, exist_ok=True)

        archivos = sorted(f for f in os.listdir(carpeta_svg) if f.endswith('.svg'))
        print(f"\n  Espesor {espesor}mm ({len(archivos)} archivos):")
        ok = 0

        for nombre in archivos:
            ruta  = os.path.join(carpeta_svg, nombre)
            datos, err = procesar_svg(ruta, espesor)

            if err:
                total_err += 1
                print(f"    ERROR {nombre}: {err}")
                continue

            # JSON individual
            ruta_json = os.path.join(carpeta_sal, nombre.replace('.svg', '.json'))
            with open(ruta_json, 'w', encoding='utf-8') as f:
                json.dump(datos, f, ensure_ascii=False, indent=2)

            # CSV global
            for seg in datos['segmentos']:
                registros_csv.append({
                    'archivo':         f"{espesor}mm/{nombre}",
                    'espesor_nominal': espesor,
                    't_estrella':      datos['t_estrella'],
                    'seg_id':          seg['id'],
                    'longitud':        seg['longitud'],
                    'angulo':          seg['angulo'],
                    'cx':              seg['cx'],
                    'cy':              seg['cy'],
                    'es_gap':          seg['es_gap'],
                    'etiqueta':        seg['etiqueta'],
                    'confianza':       seg['confianza'],
                })

            # Resumen
            resumen_csv.append({
                'archivo':            f"{espesor}mm/{nombre}",
                'espesor_nominal':    espesor,
                't_estrella':         datos['t_estrella'],
                'num_segmentos':      datos['num_segmentos'],
                'finger_tab':         datos['conteo_etiquetas'].get('finger_tab', 0),
                'finger_slot':        datos['conteo_etiquetas'].get('finger_slot', 0),
                'finger_joint_edge':  datos['conteo_etiquetas'].get('finger_joint_edge', 0),
                't_slot_wall':        datos['conteo_etiquetas'].get('t_slot_wall', 0),
                't_slot_base':        datos['conteo_etiquetas'].get('t_slot_base', 0),
                'free_edge':          datos['conteo_etiquetas'].get('free_edge', 0),
            })

            ok += 1; total_ok += 1

        print(f"  Completado: {ok}/{len(archivos)}")

    # Guardar CSVs
    campos_g = ['archivo','espesor_nominal','t_estrella','seg_id',
                'longitud','angulo','cx','cy','es_gap','etiqueta','confianza']
    with open('etiquetas_global.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=campos_g)
        w.writeheader(); w.writerows(registros_csv)

    campos_r = ['archivo','espesor_nominal','t_estrella','num_segmentos',
                'finger_tab','finger_slot','finger_joint_edge',
                't_slot_wall','t_slot_base','free_edge']
    with open('etiquetas_resumen.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=campos_r)
        w.writeheader(); w.writerows(resumen_csv)

    # Estadísticas finales
    print("\n" + "="*60)
    print("  RESUMEN FINAL")
    print("="*60)
    print(f"  Archivos procesados: {total_ok}")
    print(f"  Errores:             {total_err}")

    if resumen_csv:
        total_segs = sum(r['num_segmentos'] for r in resumen_csv) or 1
        print(f"\n  Distribución de etiquetas ({total_segs:,} segmentos):")
        for clase in CLASES:
            cnt = sum(r.get(clase, 0) for r in resumen_csv)
            pct = 100 * cnt / total_segs
            bar = '█' * int(pct / 2)
            print(f"  {clase:<20} {cnt:>6,}  ({pct:5.1f}%)  {bar}")

    print(f"\n  etiquetas_global.csv  → {len(registros_csv):,} filas")
    print(f"  etiquetas_resumen.csv → {len(resumen_csv)} archivos")
    print("="*60)


if __name__ == '__main__':
    main()