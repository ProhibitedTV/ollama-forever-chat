"""Read-only Blender scene integrity and rig preservation audit.

This is not a visual review or proof of animation correctness.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import bpy

ANCHORS=("HOST_ELIAS","HOST_GRANT")
CAMERAS=("CAM_WIDE","CAM_ELIAS","CAM_GRANT","CAM_BREAK")


def matrix(m):
    return [[round(float(v),6) for v in row] for row in m]


def hierarchy(scene, roots):
    found={}
    def visit(o):
        if o.name in found:
            return
        found[o.name]=o
        for child in o.children:
            if child.name in scene.objects:
                visit(child)
    for root in roots:
        if root not in scene.objects:
            raise ValueError("Missing protected object: "+root)
        visit(scene.objects[root])
    return found


def action_names(owner):
    animation=getattr(owner,"animation_data",None)
    if not animation:
        return []
    names=[]
    if animation.action:
        names.append(animation.action.name)
    for track in animation.nla_tracks:
        for strip in track.strips:
            if strip.action:
                names.append(strip.action.name)
    return sorted(names)


def object_signature(obj):
    data=obj.data
    result={"type":obj.type,"parent":obj.parent.name if obj.parent else None,
            "data":data.name if data else None,"actions":action_names(obj),
            "modifiers":[[m.name,m.type] for m in obj.modifiers]}
    if obj.type=="MESH":
        keys=data.shape_keys
        result.update(vertices=len(data.vertices),polygons=len(data.polygons),
            shape_keys=[k.name for k in keys.key_blocks] if keys else [],
            shape_actions=action_names(keys) if keys else [],
            materials=[m.name if m else None for m in data.materials])
    elif obj.type=="ARMATURE":
        result["bones"]=[[b.name,b.parent.name if b.parent else None] for b in data.bones]
    return result


def external_assets():
    missing=[]
    images=[]
    for im in bpy.data.images:
        if im.source!="FILE" or im.packed_file:
            continue
        raw=im.filepath
        path=Path(bpy.path.abspath(raw,library=im.library))
        exists=path.is_file()
        images.append({"name":im.name,"present":exists})
        if not exists:
            missing.append("image: "+im.name)
    for lib in bpy.data.libraries:
        if not Path(bpy.path.abspath(lib.filepath)).is_file():
            missing.append("library: "+lib.name)
    return {"images":sorted(images,key=lambda x:x["name"]),
            "missing":sorted(missing)}


def inspect(scene, extra_roots, frames):
    roots=tuple(dict.fromkeys((*ANCHORS,*extra_roots)))
    objects=hierarchy(scene,roots)
    for camera in CAMERAS:
        if camera not in scene.objects or scene.objects[camera].type!="CAMERA":
            raise ValueError("Missing camera: "+camera)
    signatures={name:object_signature(o) for name,o in sorted(objects.items())}
    original=scene.frame_current
    samples=[]
    try:
        for frame in frames:
            if not scene.frame_start<=frame<=scene.frame_end:
                raise ValueError("Sample frame outside timeline")
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            depsgraph=bpy.context.evaluated_depsgraph_get()
            transforms={}
            for name,o in sorted(objects.items()):
                e=o.evaluated_get(depsgraph)
                sample={"world":matrix(e.matrix_world)}
                if e.type=="ARMATURE":
                    sample["pose"]={b.name:matrix(b.matrix) for b in e.pose.bones}
                if o.type=="MESH" and o.data.shape_keys:
                    sample["shape_values"]={k.name:round(float(k.value),6)
                                            for k in o.data.shape_keys.key_blocks}
                transforms[name]=sample
            samples.append({"frame":frame,"objects":transforms,
                            "cameras":{n:matrix(scene.objects[n].matrix_world) for n in CAMERAS}})
    finally:
        scene.frame_set(original)
    assets=external_assets()
    return {"schema":1,"roots":list(roots),"signatures":signatures,
            "samples":samples,"frame_range":[scene.frame_start,scene.frame_end],
            "markers":[[m.name,m.frame,m.camera.name if m.camera else None] for m in scene.timeline_markers],
            "external_assets":assets,"protected_object_count":len(objects),
            "protected_mesh_count":sum(o.type=="MESH" for o in objects.values()),
            "protected_armature_count":sum(o.type=="ARMATURE" for o in objects.values())}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--root",action="append",default=[],help="Additional exact character root name")
    p.add_argument("--frame",type=int,action="append",default=[])
    p.add_argument("--require-rigs",action="store_true")
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise ValueError("Open an existing studio and choose a new report")
    scene=bpy.context.scene
    frames=sorted(set(a.frame or [scene.frame_start,(scene.frame_start+scene.frame_end)//2,scene.frame_end]))
    report=inspect(scene,a.root,frames)
    with Path(bpy.data.filepath).open("rb") as f:
        report["source_sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2)
    if report["external_assets"]["missing"]:
        raise RuntimeError("Missing external image/library assets; inspect report")
    if a.require_rigs and (report["protected_armature_count"]<2 or report["protected_mesh_count"]<2):
        raise RuntimeError("Two protected human rigs and meshes required; supply actual root names")
    print("Protected scene audit written:",a.output)


if __name__=="__main__":
    main()
