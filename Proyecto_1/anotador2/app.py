"""
app.py — Anotador SVG v3
========================
- 6 clases: finger_tab, finger_slot, finger_joint_edge, t_slot_wall, t_slot_base, free_edge
- Selección inteligente: clic en finger_tab/slot propaga a finger_joint_edge vecinos
- Inferencia automática de tab vs slot por patrón de ángulos
- Soporte para descartar, subir SVGs y segundo anotador en red

INSTALACION:
  pip install flask svgpathtools numpy werkzeug

USO:
  python app.py  →  http://localhost:5000
"""

import os, json, math, re, collections, shutil
from datetime import datetime
from flask import Flask, render_template, jsonify, request, send_file
from werkzeug.utils import secure_filename
from xml.etree import ElementTree as ET

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024

DATASET_DIR     = "../dataset"
ETIQUETAS_DIR   = "../etiquetas"
DESCARTADOS_DIR = "../descartados"
ESPESORES       = [3, 4, 5, 6]
CLASES          = ["finger_tab","finger_slot","finger_joint_edge",
                   "t_slot_wall","t_slot_base","free_edge"]
COLORES = {
    "finger_tab":         "#00D4AA",
    "finger_slot":        "#FF6B35",
    "finger_joint_edge":  "#A855F7",
    "t_slot_wall":        "#F59E0B",
    "t_slot_base":        "#3B82F6",
    "free_edge":          "#475569",
}

TOL_T_STAR = 0.22
MIN_LONG   = 0.5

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
    segs = []
    tokens = re.findall(r'[MHVLZCmhvlzc]|[-+]?[0-9]*\.?[0-9]+', d)
    i = 0; cx,cy,sx,sy = 0.,0.,0.,0.; cmd = None
    while i < len(tokens):
        t = tokens[i]
        if t in 'MHVLZCmhvlzc':
            cmd=t; i+=1; continue
        try:
            if cmd=='M':
                cx,cy=float(tokens[i]),float(tokens[i+1]); sx,sy=cx,cy; i+=2
                segs.append({'type':'M','x':cx,'y':cy})
            elif cmd=='H':
                nx=float(tokens[i]); dx=round(nx-cx,4)
                segs.append({'type':'L','cmd':'H','x1':cx,'y1':cy,'x2':nx,'y2':cy,
                    'dx':dx,'dy':0,'long':round(abs(dx),4),
                    'ang':round(math.degrees(math.atan2(0,dx)))})
                cx=nx; i+=1
            elif cmd=='V':
                ny=float(tokens[i]); dy=round(ny-cy,4)
                segs.append({'type':'L','cmd':'V','x1':cx,'y1':cy,'x2':cx,'y2':ny,
                    'dx':0,'dy':dy,'long':round(abs(dy),4),
                    'ang':round(math.degrees(math.atan2(dy,0)))})
                cy=ny; i+=1
            elif cmd=='L':
                nx,ny=float(tokens[i]),float(tokens[i+1]); dx,dy=round(nx-cx,4),round(ny-cy,4)
                segs.append({'type':'L','cmd':'L','x1':cx,'y1':cy,'x2':nx,'y2':ny,
                    'dx':dx,'dy':dy,'long':round(math.hypot(dx,dy),4),
                    'ang':round(math.degrees(math.atan2(dy,dx)))})
                cx,cy=nx,ny; i+=2
            elif cmd=='Z':
                if abs(cx-sx)>0.01 or abs(cy-sy)>0.01:
                    dx,dy=round(sx-cx,4),round(sy-cy,4)
                    segs.append({'type':'L','cmd':'Z','x1':cx,'y1':cy,'x2':sx,'y2':sy,
                        'dx':dx,'dy':dy,'long':round(math.hypot(dx,dy),4),
                        'ang':round(math.degrees(math.atan2(dy,dx)))})
                cx,cy=sx,sy; segs.append({'type':'Z'})
            else: i+=1; continue
        except: i+=1
    return segs

def extraer_segmentos(ruta_svg):
    try:
        tree = ET.parse(ruta_svg)
        root = tree.getroot()
    except Exception as e:
        return None, str(e), {}
    for el in root.iter():
        if '}' in el.tag: el.tag = el.tag.split('}')[1]
    viewbox = root.get('viewBox','0 0 200 200')
    segmentos = []; seg_id = 0
    for p_idx, path_el in enumerate(root.findall('.//path')):
        d      = path_el.get('d','')
        stroke = path_el.get('stroke','')
        if not d: continue
        raw    = parse_path_d(d)
        segs_l = [s for s in raw if s['type']=='L' and s['long']>=MIN_LONG]
        if not segs_l: continue
        # ¿Es gap azul?
        es_gap = False
        if '0,0,255' in stroke and len(segs_l)==5:
            x0,y0 = segs_l[0]['x1'],segs_l[0]['y1']
            xf,yf = segs_l[-1]['x2'],segs_l[-1]['y2']
            es_gap = abs(x0-xf)<0.5 and abs(y0-yf)<0.5
        for j,s in enumerate(segs_l):
            segmentos.append({
                'id':       seg_id,
                'path_idx': p_idx,
                'seg_local':j,
                'cmd':      s.get('cmd','L'),
                'x1':s['x1'],'y1':s['y1'],'x2':s['x2'],'y2':s['y2'],
                'cx':round((s['x1']+s['x2'])/2,4),
                'cy':round((s['y1']+s['y2'])/2,4),
                'longitud': s['long'],
                'angulo':   s['ang'],
                'es_gap':   es_gap,
            })
            seg_id += 1
    return segmentos, None, {'viewBox': viewbox}

def estimar_t_star(segmentos, espesor_nominal):
    longs = [s['longitud'] for s in segmentos if not s.get('es_gap')]
    if not longs: return float(espesor_nominal)
    conteo = collections.Counter(round(l/0.1)*0.1 for l in longs)
    t = max(conteo, key=conteo.get)
    if abs(t-espesor_nominal) > espesor_nominal*0.4: t=float(espesor_nominal)
    return round(t,2)

# ─── LÓGICA DE SELECCIÓN INTELIGENTE ─────────────────────────────────────────

def inferir_clase_por_angulos(seg_id, segmentos, t_star):
    """
    Dado un segmento, busca si pertenece a un patrón de 5 ángulos
    y retorna la clase inferida (finger_tab o finger_slot) o None.
    """
    # Agrupar segmentos del mismo path
    seg_actual = next((s for s in segmentos if s['id']==seg_id), None)
    if not seg_actual: return None

    pi = seg_actual['path_idx']
    path_segs = sorted([s for s in segmentos if s['path_idx']==pi],
                       key=lambda s: s['seg_local'])
    angulos = [s['angulo']  for s in path_segs]
    longs   = [s['longitud'] for s in path_segs]
    idx_local = seg_actual['seg_local']

    # Buscar en ventanas de 5 que incluyan este segmento
    for i in range(max(0, idx_local-4), min(len(path_segs)-4, idx_local+1)):
        v_ang  = angulos[i:i+5]
        v_long = longs[i:i+5]
        pos    = idx_local - i  # posición dentro de la ventana

        edge1_ok = abs(v_long[1]/t_star-1) <= TOL_T_STAR if t_star>0 else False
        edge2_ok = abs(v_long[3]/t_star-1) <= TOL_T_STAR if t_star>0 else False

        if not (edge1_ok and edge2_ok): continue

        for _, patron in PATRONES_TAB.items():
            if v_ang == patron and pos == 2:
                return 'finger_tab'
        for _, patron in PATRONES_SLOT.items():
            if v_ang == patron and pos == 2:
                return 'finger_slot'

    return None

def vecinos_estructurales(seg_id, etiqueta, segmentos, t_star):
    """
    Dado un segmento y su etiqueta asignada, retorna los IDs de
    segmentos vecinos que deben actualizarse automáticamente.

    Retorna: lista de (id, etiqueta_nueva)
    """
    seg_actual = next((s for s in segmentos if s['id']==seg_id), None)
    if not seg_actual: return []

    pi = seg_actual['path_idx']
    path_segs = sorted([s for s in segmentos if s['path_idx']==pi],
                       key=lambda s: s['seg_local'])
    angulos  = [s['angulo']   for s in path_segs]
    longs    = [s['longitud'] for s in path_segs]
    ids      = [s['id']       for s in path_segs]
    idx_local = seg_actual['seg_local']
    n = len(path_segs)

    cambios = []

    # ── finger_tab o finger_slot: propagar a finger_joint_edge vecinos ────────
    if etiqueta in ('finger_tab', 'finger_slot'):
        # Buscar ventana de 5 que contenga este segmento en posición central [2]
        for i in range(max(0, idx_local-4), min(n-4, idx_local+1)):
            v_ang  = angulos[i:i+5]
            v_long = longs[i:i+5]
            pos    = idx_local - i

            if pos != 2: continue

            edge1_ok = abs(v_long[1]/t_star-1) <= TOL_T_STAR if t_star>0 else False
            edge2_ok = abs(v_long[3]/t_star-1) <= TOL_T_STAR if t_star>0 else False

            patron_ok = False
            for _, patron in {**PATRONES_TAB, **PATRONES_SLOT}.items():
                if v_ang == patron:
                    patron_ok = True; break

            if patron_ok and edge1_ok and edge2_ok:
                cambios.append((ids[i+1], 'finger_joint_edge'))
                cambios.append((ids[i+3], 'finger_joint_edge'))
                break

    # ── t_slot_wall o t_slot_base: propagar estructura completa del gap ───────
    elif etiqueta in ('t_slot_wall', 't_slot_base') and seg_actual.get('es_gap'):
        # El gap tiene exactamente 5 segmentos → asignar estructura completa
        if n == 5:
            roles = ['free_edge','t_slot_wall','t_slot_base','t_slot_wall','free_edge']
            for j, rol in enumerate(roles):
                if ids[j] != seg_id:
                    cambios.append((ids[j], rol))

    return cambios

# ─── HELPERS GENERALES ────────────────────────────────────────────────────────

def ruta_json(espesor, nombre):
    return os.path.join(ETIQUETAS_DIR, f"{espesor}mm", nombre.replace('.svg','.json'))

def cargar_etiquetas(espesor, nombre):
    r = ruta_json(espesor, nombre)
    if os.path.exists(r):
        with open(r, encoding='utf-8') as f: return json.load(f)
    return None

def guardar_etiquetas(espesor, nombre, datos):
    carpeta = os.path.join(ETIQUETAS_DIR, f"{espesor}mm")
    os.makedirs(carpeta, exist_ok=True)
    with open(ruta_json(espesor, nombre), 'w', encoding='utf-8') as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)

def es_descartado(espesor, nombre):
    return os.path.exists(os.path.join(DESCARTADOS_DIR, f"{espesor}mm", nombre))

def listar_archivos(incluir_descartados=False):
    resultado = []
    for e in ESPESORES:
        carpeta = os.path.join(DATASET_DIR, f"{e}mm")
        if not os.path.isdir(carpeta): continue
        for nombre in sorted(os.listdir(carpeta)):
            if not nombre.endswith('.svg'): continue
            desc = es_descartado(e, nombre)
            if desc and not incluir_descartados: continue
            eta  = cargar_etiquetas(e, nombre)
            resultado.append({
                'espesor': e, 'nombre': nombre,
                'tiene_etiquetas': eta is not None,
                'revisado': eta.get('revisado_manual', False) if eta else False,
                'descartado': desc,
            })
    return resultado

def siguiente_numero(espesor):
    carpeta = os.path.join(DATASET_DIR, f"{espesor}mm")
    if not os.path.isdir(carpeta): return 1
    nums = []
    for f in os.listdir(carpeta):
        if f.startswith('svg_') and f.endswith('.svg'):
            try: nums.append(int(f[4:7]))
            except: pass
    return max(nums, default=0) + 1

# ─── RUTAS PRINCIPALES ────────────────────────────────────────────────────────

@app.route('/')
def index():
    archivos = listar_archivos()
    total         = len(archivos)
    con_etiquetas = sum(1 for a in archivos if a['tiene_etiquetas'])
    revisados     = sum(1 for a in archivos if a['revisado'])
    descartados   = sum(1 for a in listar_archivos(True) if a['descartado'])
    return render_template('index.html',
        archivos=archivos, total=total,
        con_etiquetas=con_etiquetas, revisados=revisados,
        descartados=descartados, clases=CLASES, colores=COLORES)

@app.route('/detalle/<int:espesor>/<nombre>')
def detalle(espesor, nombre):
    ruta_svg = os.path.join(DATASET_DIR, f"{espesor}mm", nombre)
    if not os.path.exists(ruta_svg): return 'Archivo no encontrado', 404

    segmentos, error, svg_meta = extraer_segmentos(ruta_svg)
    if error: return f'Error: {error}', 500

    eta_json   = cargar_etiquetas(espesor, nombre)
    t_estrella = estimar_t_star(segmentos, espesor)

    mapa_eta = {}; mapa_conf = {}; mapa_manual = {}
    if eta_json:
        for seg in eta_json.get('segmentos', []):
            mapa_eta[seg['id']]    = seg.get('etiqueta',  'free_edge')
            mapa_conf[seg['id']]   = seg.get('confianza', 0.0)
            mapa_manual[seg['id']] = seg.get('manual',    False)
        t_estrella = eta_json.get('t_estrella', t_estrella)

    for seg in segmentos:
        seg['etiqueta']  = mapa_eta.get(seg['id'],    'free_edge')
        seg['confianza'] = mapa_conf.get(seg['id'],   0.0)
        seg['manual']    = mapa_manual.get(seg['id'], False)
        seg['color']     = COLORES.get(seg['etiqueta'], '#475569')

    todos     = listar_archivos()
    idx       = next((i for i,a in enumerate(todos)
                      if a['espesor']==espesor and a['nombre']==nombre), 0)
    anterior  = todos[idx-1] if idx > 0          else None
    siguiente = todos[idx+1] if idx < len(todos)-1 else None
    conteo    = collections.Counter(s['etiqueta'] for s in segmentos)
    revisado  = eta_json.get('revisado_manual', False) if eta_json else False
    descartado = es_descartado(espesor, nombre)

    return render_template('detalle.html',
        espesor=espesor, nombre=nombre, segmentos=segmentos,
        svg_meta=svg_meta, t_estrella=t_estrella,
        clases=CLASES, colores=COLORES, conteo=dict(conteo),
        anterior=anterior, siguiente=siguiente,
        revisado=revisado, descartado=descartado,
        total_segs=len(segmentos))

@app.route('/descartados')
def ver_descartados():
    archivos = [a for a in listar_archivos(True) if a['descartado']]
    return render_template('descartados.html', archivos=archivos, colores=COLORES)

# ─── APIs ─────────────────────────────────────────────────────────────────────

@app.route('/api/svg/<int:espesor>/<nombre>')
def api_svg_raw(espesor, nombre):
    ruta = os.path.join(DATASET_DIR, f"{espesor}mm", nombre)
    if not os.path.exists(ruta): return jsonify({'error':'no encontrado'}), 404
    return send_file(ruta, mimetype='image/svg+xml')

@app.route('/api/etiquetar', methods=['POST'])
def api_etiquetar():
    """
    Etiqueta un segmento. Si propagar=True, aplica cambios a vecinos estructurales.
    Retorna la lista completa de cambios calculados (frontend filtra según modo).
    """
    d        = request.get_json()
    espesor  = int(d['espesor']); nombre = d['nombre']
    seg_id   = int(d['seg_id']); etiqueta = d['etiqueta']
    anotador = d.get('anotador', 'investigador')
    propagar = d.get('propagar', True)  # por defecto propaga

    if etiqueta not in CLASES:
        return jsonify({'error': 'clase inválida'}), 400

    # Cargar o crear JSON de etiquetas
    datos = cargar_etiquetas(espesor, nombre)
    if not datos:
        ruta_svg = os.path.join(DATASET_DIR, f"{espesor}mm", nombre)
        segs, _, _ = extraer_segmentos(ruta_svg)
        t = estimar_t_star(segs, espesor)
        datos = {
            'archivo': nombre, 'espesor_nominal': espesor,
            't_estrella': t, 'revisado_manual': False,
            'segmentos': [{'id':s['id'],'path_idx':s['path_idx'],
                           'seg_local':s['seg_local'],
                           'longitud':s['longitud'],'angulo':s['angulo'],
                           'cx':s['cx'],'cy':s['cy'],'es_gap':s['es_gap'],
                           'etiqueta':'free_edge','confianza':0.0,'manual':False}
                          for s in segs]
        }

    t_star    = datos.get('t_estrella', espesor)
    segs_json = datos['segmentos']

    # Inferir clase si es free_edge entre finger_joint_edges
    etiqueta_final = etiqueta
    if etiqueta == 'free_edge':
        inferida = inferir_clase_por_angulos(seg_id, segs_json, t_star)
        if inferida:
            etiqueta_final = inferida

    # Calcular vecinos estructurales (siempre, frontend decide si aplicar)
    cambios_vecinos = vecinos_estructurales(seg_id, etiqueta_final, segs_json, t_star)

    # Construir mapa de todos los cambios posibles
    ids_cambiados = {seg_id: etiqueta_final}
    if propagar:
        for vid, veta in cambios_vecinos:
            ids_cambiados[vid] = veta

    ts = datetime.now().isoformat()
    for seg in segs_json:
        if seg['id'] in ids_cambiados:
            nueva = ids_cambiados[seg['id']]
            seg.update({'etiqueta': nueva, 'confianza': 1.0,
                        'manual': True, 'anotador': anotador, 'timestamp': ts})

    guardar_etiquetas(espesor, nombre, datos)

    # Retornar TODOS los cambios posibles (incluyendo vecinos aunque propagar=False)
    # El frontend filtra según el modo elegido
    todos_cambios = {seg_id: etiqueta_final}
    for vid, veta in cambios_vecinos:
        todos_cambios[vid] = veta

    return jsonify({
        'ok': True,
        'seg_id': seg_id,
        'etiqueta_aplicada': etiqueta_final,
        'inferida': etiqueta_final != etiqueta,
        'propagar': propagar,
        'cambios': [{'id': k, 'etiqueta': v} for k, v in todos_cambios.items()]
    })

@app.route('/api/marcar_revisado', methods=['POST'])
def api_marcar_revisado():
    d = request.get_json()
    espesor = int(d['espesor']); nombre = d['nombre']
    datos = cargar_etiquetas(espesor, nombre)
    if not datos: return jsonify({'error': 'sin etiquetas'}), 400
    datos.update({'revisado_manual': True,
                  'anotador_revision': d.get('anotador','investigador'),
                  'timestamp_revision': datetime.now().isoformat()})
    guardar_etiquetas(espesor, nombre, datos)
    return jsonify({'ok': True})

@app.route('/api/descartar', methods=['POST'])
def api_descartar():
    d = request.get_json()
    espesor = int(d['espesor']); nombre = d['nombre']
    ruta_orig = os.path.join(DATASET_DIR, f"{espesor}mm", nombre)
    if not os.path.exists(ruta_orig):
        return jsonify({'error': 'archivo no encontrado'}), 404
    carpeta = os.path.join(DESCARTADOS_DIR, f"{espesor}mm")
    os.makedirs(carpeta, exist_ok=True)
    shutil.copy2(ruta_orig, os.path.join(carpeta, nombre))
    registro = {'archivo': nombre, 'espesor': espesor,
                'motivo': d.get('motivo','sin especificar'),
                'anotador': d.get('anotador','investigador'),
                'timestamp': datetime.now().isoformat()}
    with open(os.path.join(carpeta, nombre.replace('.svg','_descarte.json')),
              'w', encoding='utf-8') as f:
        json.dump(registro, f, ensure_ascii=False, indent=2)
    return jsonify({'ok': True})

@app.route('/api/restaurar', methods=['POST'])
def api_restaurar():
    d = request.get_json()
    espesor = int(d['espesor']); nombre = d['nombre']
    for ext in [nombre, nombre.replace('.svg','_descarte.json')]:
        p = os.path.join(DESCARTADOS_DIR, f"{espesor}mm", ext)
        if os.path.exists(p): os.remove(p)
    return jsonify({'ok': True})

@app.route('/api/subir_svg', methods=['POST'])
def api_subir_svg():
    if 'archivo' not in request.files:
        return jsonify({'error': 'sin archivo'}), 400
    archivo  = request.files['archivo']
    espesor  = int(request.form.get('espesor', 3))
    anotador = request.form.get('anotador', 'investigador')
    if not archivo.filename.endswith('.svg'):
        return jsonify({'error': 'solo archivos SVG'}), 400
    contenido = archivo.read()
    if b'<svg' not in contenido.lower() and b'<?xml' not in contenido.lower():
        return jsonify({'error': 'no parece un SVG válido'}), 400
    num    = siguiente_numero(espesor)
    nombre = f"svg_{num:03d}_real.svg"
    carpeta = os.path.join(DATASET_DIR, f"{espesor}mm")
    os.makedirs(carpeta, exist_ok=True)
    with open(os.path.join(carpeta, nombre), 'wb') as f: f.write(contenido)
    meta = {'origen':'subida_manual','nombre_original':secure_filename(archivo.filename),
            'anotador':anotador,'timestamp':datetime.now().isoformat()}
    with open(os.path.join(carpeta, nombre.replace('.svg','_meta.json')),
              'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return jsonify({'ok': True, 'nombre': nombre, 'espesor': espesor})

@app.route('/api/progreso')
def api_progreso():
    archivos = listar_archivos()
    return jsonify({
        'total':         len(archivos),
        'con_etiquetas': sum(1 for a in archivos if a['tiene_etiquetas']),
        'revisados':     sum(1 for a in archivos if a['revisado']),
        'por_espesor': {
            str(e): {'total':     sum(1 for a in archivos if a['espesor']==e),
                     'revisados': sum(1 for a in archivos if a['espesor']==e and a['revisado'])}
            for e in ESPESORES
        }
    })

if __name__ == '__main__':
    print("\n" + "="*55)
    print("  ANOTADOR SVG v3 — Tesis Doctoral GNN Corte Láser")
    print("="*55)
    print(f"  Dataset:     {os.path.abspath(DATASET_DIR)}")
    print(f"  Etiquetas:   {os.path.abspath(ETIQUETAS_DIR)}")
    print(f"  Descartados: {os.path.abspath(DESCARTADOS_DIR)}")
    print(f"\n  → http://localhost:5000")
    print(f"  → http://TU_IP_LOCAL:5000  (segundo anotador)")
    print("="*55 + "\n")
    app.run(debug=True, host='0.0.0.0', port=5000)
