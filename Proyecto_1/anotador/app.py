"""
app.py — Anotador interactivo de SVGs para dataset GNN v2
==========================================================
Nuevas funciones: descartar archivos, subir nuevos SVGs.

INSTALACION:
  pip install flask svgpathtools numpy

USO:
  python app.py
  Abre: http://localhost:5000
  Segundo anotador en red: http://TU_IP:5000
  
"""

import os, json, math, collections, shutil
from datetime import datetime
from flask import Flask, render_template, jsonify, request, send_file, redirect, url_for
from werkzeug.utils import secure_filename

try:
    from svgpathtools import svg2paths2, Line
except ImportError:
    print("ERROR: pip install flask svgpathtools numpy")
    exit(1)

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max upload

DATASET_DIR    = "../dataset"
ETIQUETAS_DIR  = "../etiquetas"
DESCARTADOS_DIR = "../descartados"
ESPESORES      = [3, 4, 5, 6]
CLASES         = ["finger_tab", "finger_slot", "t_slot_wall", "t_slot_base", "free_edge"]
COLORES = {
    "finger_tab":  "#00D4AA",
    "finger_slot": "#FF6B35",
    "t_slot_wall": "#A855F7",
    "t_slot_base": "#F59E0B",
    "free_edge":   "#475569",
}

# ─── HELPERS ──────────────────────────────────────────────────────────────────

def ruta_json(espesor, nombre_svg):
    return os.path.join(ETIQUETAS_DIR, f"{espesor}mm",
                        nombre_svg.replace(".svg", ".json"))

def cargar_etiquetas(espesor, nombre_svg):
    ruta = ruta_json(espesor, nombre_svg)
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    return None

def guardar_etiquetas(espesor, nombre_svg, datos):
    carpeta = os.path.join(ETIQUETAS_DIR, f"{espesor}mm")
    os.makedirs(carpeta, exist_ok=True)
    with open(ruta_json(espesor, nombre_svg), "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)

def parsear_svg(ruta_svg):
    try:
        paths, attrs, svg_attrs = svg2paths2(ruta_svg)
    except Exception as e:
        return None, str(e), {}
    viewbox = svg_attrs.get("viewBox", "0 0 200 200")
    segmentos = []
    seg_id = 0
    for path_idx, path in enumerate(paths):
        for seg in path:
            if not isinstance(seg, Line):
                seg_id += 1; continue
            longitud = abs(seg.length())
            if longitud < 0.5:
                seg_id += 1; continue
            x1, y1 = seg.start.real, seg.start.imag
            x2, y2 = seg.end.real,   seg.end.imag
            angulo  = math.degrees(math.atan2(y2-y1, x2-x1)) % 180
            segmentos.append({
                "id": seg_id,
                "x1": round(x1,3), "y1": round(y1,3),
                "x2": round(x2,3), "y2": round(y2,3),
                "longitud": round(longitud,3),
                "angulo":   round(angulo,2),
                "cx": round((x1+x2)/2,3),
                "cy": round((y1+y2)/2,3),
            })
            seg_id += 1
    return segmentos, None, {"viewBox": viewbox}

def estimar_espesor(segmentos, espesor_nominal):
    if not segmentos: return espesor_nominal
    longs   = [s["longitud"] for s in segmentos]
    conteos = collections.Counter(round(l/0.5)*0.5 for l in longs)
    t = max(conteos, key=conteos.get)
    if abs(t - espesor_nominal) > espesor_nominal * 0.5:
        t = espesor_nominal
    return round(t, 2)

def es_descartado(espesor, nombre):
    return os.path.exists(os.path.join(DESCARTADOS_DIR, f"{espesor}mm", nombre))

def listar_archivos(incluir_descartados=False):
    resultado = []
    for e in ESPESORES:
        carpeta = os.path.join(DATASET_DIR, f"{e}mm")
        if not os.path.isdir(carpeta): continue
        for nombre in sorted(os.listdir(carpeta)):
            if not nombre.endswith(".svg"): continue
            descartado = es_descartado(e, nombre)
            if descartado and not incluir_descartados: continue
            etiquetas  = cargar_etiquetas(e, nombre)
            resultado.append({
                "espesor":         e,
                "nombre":          nombre,
                "tiene_etiquetas": etiquetas is not None,
                "revisado":        etiquetas.get("revisado_manual", False) if etiquetas else False,
                "descartado":      descartado,
            })
    return resultado

def siguiente_numero(espesor):
    """Obtiene el siguiente número disponible para nombrar un SVG nuevo."""
    carpeta = os.path.join(DATASET_DIR, f"{espesor}mm")
    if not os.path.isdir(carpeta): return 1
    nums = []
    for f in os.listdir(carpeta):
        if f.startswith("svg_") and f.endswith(".svg"):
            try: nums.append(int(f[4:7]))
            except: pass
    return max(nums, default=0) + 1

# ─── RUTAS PRINCIPALES ────────────────────────────────────────────────────────

@app.route("/")
def index():
    archivos = listar_archivos()
    total        = len(archivos)
    con_etiquetas = sum(1 for a in archivos if a["tiene_etiquetas"])
    revisados    = sum(1 for a in archivos if a["revisado"])
    descartados  = sum(1 for a in listar_archivos(True) if a["descartado"])
    return render_template("index.html",
        archivos=archivos, total=total,
        con_etiquetas=con_etiquetas, revisados=revisados,
        descartados=descartados, clases=CLASES, colores=COLORES,
    )

@app.route("/detalle/<int:espesor>/<nombre>")
def detalle(espesor, nombre):
    ruta_svg = os.path.join(DATASET_DIR, f"{espesor}mm", nombre)
    if not os.path.exists(ruta_svg):
        return "Archivo no encontrado", 404
    segmentos, error, svg_meta = parsear_svg(ruta_svg)
    if error: return f"Error: {error}", 500

    etiquetas_json = cargar_etiquetas(espesor, nombre)
    t_estrella     = estimar_espesor(segmentos, espesor)
    mapa_eta = {}; mapa_conf = {}; mapa_manual = {}

    if etiquetas_json:
        for seg in etiquetas_json.get("segmentos", []):
            mapa_eta[seg["id"]]    = seg.get("etiqueta",  "free_edge")
            mapa_conf[seg["id"]]   = seg.get("confianza", 0.0)
            mapa_manual[seg["id"]] = seg.get("manual",    False)
        t_estrella = etiquetas_json.get("t_estrella", t_estrella)

    for seg in segmentos:
        seg["etiqueta"]  = mapa_eta.get(seg["id"],    "free_edge")
        seg["confianza"] = mapa_conf.get(seg["id"],   0.0)
        seg["manual"]    = mapa_manual.get(seg["id"], False)
        seg["color"]     = COLORES.get(seg["etiqueta"], "#475569")

    todos     = listar_archivos()
    idx       = next((i for i,a in enumerate(todos) if a["espesor"]==espesor and a["nombre"]==nombre), 0)
    anterior  = todos[idx-1] if idx > 0          else None
    siguiente = todos[idx+1] if idx < len(todos)-1 else None
    conteo    = collections.Counter(s["etiqueta"] for s in segmentos)
    revisado  = etiquetas_json.get("revisado_manual", False) if etiquetas_json else False
    descartado = es_descartado(espesor, nombre)

    return render_template("detalle.html",
        espesor=espesor, nombre=nombre, segmentos=segmentos,
        svg_meta=svg_meta, t_estrella=t_estrella, clases=CLASES,
        colores=COLORES, conteo=dict(conteo), anterior=anterior,
        siguiente=siguiente, revisado=revisado, descartado=descartado,
        total_segs=len(segmentos),
    )

@app.route("/descartados")
def ver_descartados():
    archivos = [a for a in listar_archivos(True) if a["descartado"]]
    return render_template("descartados.html",
        archivos=archivos, colores=COLORES)

# ─── APIs ─────────────────────────────────────────────────────────────────────

@app.route("/api/svg/<int:espesor>/<nombre>")
def api_svg_raw(espesor, nombre):
    ruta = os.path.join(DATASET_DIR, f"{espesor}mm", nombre)
    if not os.path.exists(ruta):
        return jsonify({"error": "no encontrado"}), 404
    return send_file(ruta, mimetype="image/svg+xml")

@app.route("/api/etiquetar", methods=["POST"])
def api_etiquetar():
    d        = request.get_json()
    espesor  = int(d["espesor"]); nombre = d["nombre"]
    seg_id   = int(d["seg_id"]); etiqueta = d["etiqueta"]
    anotador = d.get("anotador", "investigador")
    if etiqueta not in CLASES:
        return jsonify({"error": "clase invalida"}), 400

    datos = cargar_etiquetas(espesor, nombre)
    if not datos:
        ruta_svg = os.path.join(DATASET_DIR, f"{espesor}mm", nombre)
        segs, _, _ = parsear_svg(ruta_svg)
        t = estimar_espesor(segs, espesor)
        datos = {
            "archivo": nombre, "espesor_nominal": espesor, "t_estrella": t,
            "revisado_manual": False,
            "segmentos": [{"id":s["id"],"longitud":s["longitud"],"angulo":s["angulo"],
                           "cx":s["cx"],"cy":s["cy"],"etiqueta":"free_edge",
                           "confianza":0.0,"manual":False} for s in segs]
        }
    for seg in datos["segmentos"]:
        if seg["id"] == seg_id:
            seg.update({"etiqueta":etiqueta,"confianza":1.0,"manual":True,
                        "anotador":anotador,"timestamp":datetime.now().isoformat()})
            break
    guardar_etiquetas(espesor, nombre, datos)
    return jsonify({"ok": True})

@app.route("/api/marcar_revisado", methods=["POST"])
def api_marcar_revisado():
    d = request.get_json()
    espesor = int(d["espesor"]); nombre = d["nombre"]
    datos = cargar_etiquetas(espesor, nombre)
    if not datos: return jsonify({"error": "sin etiquetas"}), 400
    datos.update({"revisado_manual":True,
                  "anotador_revision":d.get("anotador","investigador"),
                  "timestamp_revision":datetime.now().isoformat()})
    guardar_etiquetas(espesor, nombre, datos)
    return jsonify({"ok": True})

@app.route("/api/descartar", methods=["POST"])
def api_descartar():
    """Mueve el SVG a la carpeta de descartados (no lo elimina)."""
    d = request.get_json()
    espesor = int(d["espesor"]); nombre = d["nombre"]
    motivo  = d.get("motivo", "sin especificar")
    anotador = d.get("anotador", "investigador")

    ruta_orig = os.path.join(DATASET_DIR, f"{espesor}mm", nombre)
    if not os.path.exists(ruta_orig):
        return jsonify({"error": "archivo no encontrado"}), 404

    # Crear carpeta de descartados
    carpeta_desc = os.path.join(DESCARTADOS_DIR, f"{espesor}mm")
    os.makedirs(carpeta_desc, exist_ok=True)

    # Copiar SVG a descartados (no mover, por seguridad)
    shutil.copy2(ruta_orig, os.path.join(carpeta_desc, nombre))

    # Guardar registro del descarte
    registro = {
        "archivo": nombre, "espesor": espesor,
        "motivo": motivo, "anotador": anotador,
        "timestamp": datetime.now().isoformat()
    }
    ruta_reg = os.path.join(carpeta_desc, nombre.replace(".svg", "_descarte.json"))
    with open(ruta_reg, "w", encoding="utf-8") as f:
        json.dump(registro, f, ensure_ascii=False, indent=2)

    return jsonify({"ok": True, "mensaje": f"{nombre} marcado como descartado"})

@app.route("/api/restaurar", methods=["POST"])
def api_restaurar():
    """Restaura un archivo descartado al dataset activo."""
    d = request.get_json()
    espesor = int(d["espesor"]); nombre = d["nombre"]

    ruta_desc = os.path.join(DESCARTADOS_DIR, f"{espesor}mm", nombre)
    ruta_reg  = ruta_desc.replace(".svg", "_descarte.json")

    if os.path.exists(ruta_desc): os.remove(ruta_desc)
    if os.path.exists(ruta_reg):  os.remove(ruta_reg)

    return jsonify({"ok": True})

@app.route("/api/subir_svg", methods=["POST"])
def api_subir_svg():
    """Recibe un SVG subido por el usuario y lo agrega al dataset."""
    if "archivo" not in request.files:
        return jsonify({"error": "sin archivo"}), 400

    archivo  = request.files["archivo"]
    espesor  = int(request.form.get("espesor", 3))
    anotador = request.form.get("anotador", "investigador")

    if not archivo.filename.endswith(".svg"):
        return jsonify({"error": "solo se aceptan archivos SVG"}), 400

    # Generar nombre seguro y único
    num      = siguiente_numero(espesor)
    nombre   = f"svg_{num:03d}_real.svg"
    carpeta  = os.path.join(DATASET_DIR, f"{espesor}mm")
    os.makedirs(carpeta, exist_ok=True)
    ruta_dest = os.path.join(carpeta, nombre)

    # Verificar que es un SVG válido antes de guardar
    contenido = archivo.read()
    if b"<svg" not in contenido.lower() and b"<?xml" not in contenido.lower():
        return jsonify({"error": "el archivo no parece un SVG válido"}), 400

    with open(ruta_dest, "wb") as f:
        f.write(contenido)

    # Registrar metadata del archivo subido
    meta = {
        "origen": "subida_manual",
        "nombre_original": secure_filename(archivo.filename),
        "anotador": anotador,
        "timestamp": datetime.now().isoformat()
    }
    ruta_meta = ruta_dest.replace(".svg", "_meta.json")
    with open(ruta_meta, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    return jsonify({"ok": True, "nombre": nombre, "espesor": espesor})

@app.route("/api/progreso")
def api_progreso():
    archivos = listar_archivos()
    return jsonify({
        "total":          len(archivos),
        "con_etiquetas":  sum(1 for a in archivos if a["tiene_etiquetas"]),
        "revisados":      sum(1 for a in archivos if a["revisado"]),
        "por_espesor": {
            str(e): {
                "total":     sum(1 for a in archivos if a["espesor"]==e),
                "revisados": sum(1 for a in archivos if a["espesor"]==e and a["revisado"]),
            } for e in ESPESORES
        }
    })

if __name__ == "__main__":
    print("\n" + "="*55)
    print("  ANOTADOR SVG v2 — Tesis Doctoral GNN Corte Láser")
    print("="*55)
    print(f"  Dataset:     {os.path.abspath(DATASET_DIR)}")
    print(f"  Etiquetas:   {os.path.abspath(ETIQUETAS_DIR)}")
    print(f"  Descartados: {os.path.abspath(DESCARTADOS_DIR)}")
    print(f"\n  → http://localhost:5000")
    print(f"  → http://TU_IP_LOCAL:5000  (segundo anotador)")
    print("="*55 + "\n")
    app.run(debug=True, host="0.0.0.0", port=5000)
