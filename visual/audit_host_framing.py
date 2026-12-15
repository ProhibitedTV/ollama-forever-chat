"""Read-only face landmark framing and external occlusion diagnostics.

Requires explicit tracked eye/face landmarks; does not infer human geometry.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view

sys.path.insert(0,str(Path(__file__).resolve().parent))
from framing_checks import classify,summarize

CAMERAS=("CAM_WIDE","CAM_ELIAS","CAM_GRANT","CAM_BREAK")


def children(root):
    result={root.name}
    for obj in root.children_recursive:
        result.add(obj.name)
    return result


def inspect(scene,hosts,frames):
    rows=[]
    for frame in frames:
        if not scene.frame_start<=frame<=scene.frame_end:
            raise ValueError("Frame outside timeline")
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        depsgraph=bpy.context.evaluated_depsgraph_get()
        for camera in CAMERAS:
            cam=scene.objects[camera]
            if cam.type!="CAMERA" or cam.data.type!="PERSP":
                raise ValueError("Expected perspective camera: "+camera)
            cam=cam.evaluated_get(depsgraph)
            origin=cam.matrix_world.translation
            for host,(root,landmark) in hosts.items():
                point=landmark.evaluated_get(depsgraph).matrix_world.translation
                projection=world_to_camera_view(scene,cam,point)
                framing=classify(projection.x,projection.y,projection.z)
                delta=point-origin
                distance=delta.length
                external=None
                first=None
                # Raycast toward the landmark, with a small tolerance for
                # numerical error and the surface of the face itself.
                if distance>.005 and projection.z>0:
                    hit,loc,normal,index,obj,mat=scene.ray_cast(
                        depsgraph,origin,delta.normalized(),distance=distance-.005)
                    if hit and obj:
                        first=obj.original.name
                        if first not in children(root):
                            external=first
                rows.append({"frame":frame,"camera":camera,"host":host,
                    "landmark":landmark.name,
                    "ndc":[round(float(v),6) for v in projection],
                    "framing":framing,"first_hit":first,"external_occluder":external})
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    for name in ("elias","grant"):
        p.add_argument("--"+name+"-root",required=True)
        p.add_argument("--"+name+"-landmark",required=True)
    p.add_argument("--frame",type=int,action="append",required=True)
    p.add_argument("--strict",action="store_true")
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or a.output.exists():
        raise ValueError("Open saved studio and choose new report")
    scene=bpy.context.scene
    hosts={}
    for name in ("elias","grant"):
        root=scene.objects[getattr(a,name+"_root")]
        marker=scene.objects[getattr(a,name+"_landmark")]
        if marker.type!="EMPTY":
            raise ValueError("Use an explicit tracked face landmark EMPTY")
        if root==marker or marker.name not in children(root):
            raise ValueError("Landmark must be a descendant of its host root")
        hosts[name]=(root,marker)
    if children(hosts["elias"][0]) & children(hosts["grant"][0]):
        raise ValueError("Host hierarchies must be distinct")
    rows=inspect(scene,hosts,sorted(set(a.frame)))
    issues=summarize(rows)
    with Path(bpy.data.filepath).open("rb") as f:
        sha=hashlib.file_digest(f,"sha256").hexdigest()
    report={"schema":1,"source_sha256":sha,"rows":rows,"issues":issues,
            "status":"diagnostic only; inspect actual renders"}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2)
    if a.strict and issues:
        raise RuntimeError("Framing/occlusion candidates found; inspect report")


if __name__=="__main__":
    main()
