"""Apply reviewed photographic maps and optional restrained broadcast lens optics."""
import argparse
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from material_manifest import load_materials
from refine_control_room import snapshot, stem

COLLECTION="11 Photographic material and lens detail"


def target_objects(scene, slot):
    if slot=="desk_walnut":
        return [scene.objects["Main desk top"]]
    if slot=="corkboard":
        return [scene.objects["Cork insert"]]
    names = {"acoustic_fabric":{"Side acoustic fabric","Suspended ceiling absorber"},
             "cabinet_walnut":{"Vintage low cabinet carcass","Cabinet top","Cabinet drawer front"}}
    return [o for o in scene.objects if stem(o) in names[slot]]


def pbr(entry):
    m=bpy.data.materials.new("Photographic / "+entry["slot"])
    m.use_nodes=True
    nodes, links=m.node_tree.nodes,m.node_tree.links
    b=nodes.get("Principled BSDF")
    coords=nodes.new("ShaderNodeTexCoord")
    scale=nodes.new("ShaderNodeVectorMath")
    scale.operation="SCALE"
    scale.inputs["Scale"].default_value=1/entry["tile_m"]
    links.new(coords.outputs["Object"],scale.inputs[0])
    # Box projection for scalar/color maps, which avoids existing cube UV seams.
    # Tangent-space normal maps require a consistent UV basis; they are not
    # applied automatically to box-projected geometry.
    for role,socket in (("base_color","Base Color"),("roughness","Roughness")):
        node=nodes.new("ShaderNodeTexImage")
        node.image=bpy.data.images.load(str(entry["maps"][role]),check_existing=False)
        if max(node.image.size)>4096:
            raise ValueError("Use texture maps at 4K or less")
        node.image.colorspace_settings.name="sRGB" if role=="base_color" else "Non-Color"
        node.projection="BOX"
        node.projection_blend=.12
        links.new(scale.outputs["Vector"],node.inputs["Vector"])
        links.new(node.outputs["Color"],b.inputs[socket])
    m["source"]=entry["source"]
    m["license"]=entry["license"]
    m["credit"]=entry["credit"]
    m["tile_m"]=entry["tile_m"]
    m["normal_status"]="not applied: requires authored UV tangent basis" if "normal" in entry["maps"] else "not supplied"
    return m


def lenses(scene):
    # Keep established camera transforms/lens focal lengths. Focus on seated
    # eye plane, not on the microphone. Wide shot stays comparatively deep.
    settings={"CAM_WIDE":((0,.50,1.53),8.0),
              "CAM_ELIAS":((-1.2,.50,1.53),5.6),
              "CAM_GRANT":((1.2,.50,1.53),5.6),
              "CAM_BREAK":((0,1.8,1.50),8.0)}
    result={}
    for name,(point,stop) in settings.items():
        obj=scene.objects[name]
        direction=obj.matrix_world.to_quaternion() @ Vector((0,0,-1))
        distance=(Vector(point)-obj.matrix_world.translation).dot(direction)
        if distance<=0:
            raise ValueError("Camera points away from focus target: "+name)
        # Copy data to avoid changing another camera sharing the same datablock.
        obj.data=obj.data.copy()
        dof=obj.data.dof
        dof.use_dof=True
        dof.focus_object=None
        dof.focus_distance=distance
        dof.aperture_fstop=stop
        dof.aperture_blades=9
        result[name]={"focus_distance_m":distance,"fstop":stop,"lens_mm":obj.data.lens}
    return result


def apply(scene,entries,*,optics=False):
    if scene.get("closeup_detail_version")!=1:
        raise ValueError("Apply close-up detail pass first")
    if scene.get("photographic_detail_version"):
        raise ValueError("Already refined; use a fresh source copy")
    bpy.context.view_layer.update()
    before=snapshot(scene)
    assignments={}
    for slot,entry in entries.items():
        targets=target_objects(scene,slot)
        if not targets or any(o.type!="MESH" or not o.data.materials or len(o.data.materials)!=1 for o in targets):
            raise ValueError("Material targets changed: "+slot)
        if any(any(abs(v-1)>1e-5 for v in o.scale) for o in targets):
            raise ValueError("Apply object scale before physical texture mapping: "+slot)
        mat=pbr(entry)
        for obj in targets:
            obj.data=obj.data.copy()
            obj.data.materials[0]=mat
        assignments[slot]={"objects":[o.name for o in targets],
                           "source":entry["source"],"license":entry["license"],
                           "normal_status":mat["normal_status"]}
    lens_report=lenses(scene) if optics else {}
    bpy.context.view_layer.update()
    if snapshot(scene)!=before:
        raise RuntimeError("Protected camera/host/timeline state changed")
    scene["photographic_detail_version"]=1
    scene["environment_review"]="Native visual acceptance pending"
    return {"schema":1,"materials":assignments,"lenses":lens_report,
            "protected_state_unchanged":True}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--manifest",type=Path)
    p.add_argument("--optics",action="store_true")
    p.add_argument("--report",type=Path)
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not a.manifest and not a.optics:
        raise ValueError("Specify --manifest or --optics")
    if not bpy.data.filepath or a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise ValueError("Use a saved input and a new output blend")
    if a.report and (a.report.exists() or a.report.resolve()==a.output.resolve()):
        raise FileExistsError(a.report)
    report=apply(bpy.context.scene,load_materials(a.manifest) if a.manifest else {},optics=a.optics)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True)
        with a.report.open("x",encoding="utf-8") as f:
            json.dump(report,f,indent=2)
    print(json.dumps(report))


if __name__=="__main__":
    main()
