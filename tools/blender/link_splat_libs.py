"""Liaison des bibliothèques de scènes splat dans le fichier Blender ouvert.

À exécuter dans blender/integration.blend (éditeur de texte, ou via MCP).
Prérequis : tools/build_splat_libs.sh (bibliothèques dans blender/splats/).
Idempotent : bibliothèques, collections et instances existantes réutilisées.

Résultat dans l'outliner :
  Decors
  ├── decor_<nom>        une sous-collection par scène
  │   └── DECOR_<nom>    empty instanciant la collection liée SPLAT_<nom>
  └── ...
Changer de décor : cocher la case de decor_<nom> (inclusion dans le calque de
vue), décocher la précédente. Une collection exclue n'est ni affichée, ni
rendue, ni évaluée. Déplacer DECOR_<nom> affine le calage sans toucher la
bibliothèque.
"""
import json
from pathlib import Path

import bpy

SCENES = ["capitoline-courtyard", "small-garden", "reading-room", "pantheon-interior", "apartment-07"]
# Décor actif ; surchargeable en définissant ACTIVE avant l'exécution.
ACTIVE = globals().get("ACTIVE", "capitoline-courtyard")

blend_dir = Path(bpy.data.filepath).parent
lib_dir, align_dir = blend_dir / "splats", blend_dir.parent / "assets" / "splats"
scene, view_layer = bpy.context.scene, bpy.context.view_layer


def ensure_child(parent, name):
    """Retourner la collection `name`, créée et rattachée à `parent` si besoin."""
    coll = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if coll.name not in parent.children:
        parent.children.link(coll)
    return coll


def find_layer_collection(layer, name):
    if layer.collection.name == name:
        return layer
    for child in layer.children:
        found = find_layer_collection(child, name)
        if found:
            return found
    return None


decors = ensure_child(scene.collection, "Decors")
report = []
for name in SCENES:
    cname = f"SPLAT_{name}"
    linked = next((c for c in bpy.data.collections if c.name == cname and c.library), None)
    if linked is None:
        with bpy.data.libraries.load(str(lib_dir / f"{name}.blend"), link=True, relative=True) as (src, dst):
            dst.collections = [cname]
        linked = dst.collections[0]

    sub = ensure_child(decors, f"decor_{name}")
    inst = bpy.data.objects.get(f"DECOR_{name}")
    if inst is None:
        inst = bpy.data.objects.new(f"DECOR_{name}", None)
        inst.instance_type = "COLLECTION"
        inst.instance_collection = linked
        inst.empty_display_size = 0.5
    # Placer l'instance dans sa seule sous-collection.
    for c in list(inst.users_collection):
        if c != sub:
            c.objects.unlink(inst)
    if inst.name not in sub.objects:
        sub.objects.link(inst)

    # Attribution CC BY portée par l'instance.
    align = align_dir / f"{name}.align.json"
    if align.is_file():
        meta = json.loads(align.read_text())
        for key in ("titre", "auteur", "licence", "source"):
            inst[key] = meta[key]

    # Visibilité pilotée uniquement par l'inclusion de la sous-collection.
    lc = find_layer_collection(view_layer.layer_collection, sub.name)
    lc.exclude = False
    inst.hide_viewport = inst.hide_render = False
    inst.hide_set(False)
    lc.exclude = name != ACTIVE
    report.append((name, "actif" if name == ACTIVE else "exclu", linked.library.filepath))

for line in report:
    print(*line)
