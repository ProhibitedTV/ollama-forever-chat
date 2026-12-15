"""Close-up prop refinement, applied to the saved heritage studio."""
import argparse
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
import build_night_signal as ns
from refine_control_room import snapshot, stem, PROTECTED

COLLECTION="10 Close-up hardware detail"


def ring(name, center, axis, radius, thickness, mat):
    bpy.ops.mesh.primitive_torus_add(major_segments=40,minor_segments=8,
        location=center,major_radius=radius,minor_radius=thickness)
    o=bpy.context.object
    o.rotation_euler=Vector(axis).to_track_quat("Z","Y").to_euler()
    for p in o.data.polygons:
        p.use_smooth=True
    return ns.place(o,name,mat)


def cup(name, center, material):
    """Lathed ceramic vessel with a physical interior, rounded lip and base."""
    profile=[(.045,.0),(.053,.003),(.057,.010),(.067,.120),
             (.070,.158),(.069,.165),(.065,.168),(.061,.165),
             (.060,.157),(.058,.125),(.048,.022),(.040,.016)]
    n=64
    verts=[]
    faces=[]
    x,y,z=center
    for r,h in profile:
        verts.extend((x+r*math.cos(i*math.tau/n),y+r*math.sin(i*math.tau/n),z+h)
                     for i in range(n))
    for j in range(len(profile)-1):
        for i in range(n):
            k=(i+1)%n
            faces.append((j*n+i,j*n+k,(j+1)*n+k,(j+1)*n+i))
    # Close both end rings with planar caps instead of degenerate pole quads.
    faces.append(tuple(reversed(range(n))))
    faces.append(tuple((len(profile)-1)*n+i for i in range(n)))
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],faces)
    mesh.update()
    o=ns.place(bpy.data.objects.new(name,mesh),name,material)
    for p in mesh.polygons:
        p.use_smooth=len(p.vertices)==4
    return o


def mount(host, scene, steel, rubber, black):
    mic=scene.objects[host+" microphone body"]
    grille=scene.objects[host+" grille"]
    center=mic.matrix_world.translation.copy()
    axis=(grille.matrix_world.translation-center).normalized()
    # Clamp on the lower body, leaving the capsule end unobstructed.
    center-=axis*.036
    u=axis.cross(Vector((0,0,1))).normalized()
    v=axis.cross(u).normalized()
    for offset in (-.035,.035):
        c=center+axis*offset
        ring(host+" isolation outer hoop",c,axis,.088,.005,steel)
        ring(host+" body isolation collar",c,axis,.067,.0035,rubber)
        for i in range(6):
            t=i*math.tau/6
            radial=lambda a: u*math.cos(a)+v*math.sin(a)
            p=c+radial(t)*.087
            q=c+radial(t+.30)*.067
            r=c+radial(t+.60)*.087
            ns.cable(host+" elastic suspension",[p,q,r],.0019,rubber)
    for t in (0,math.tau/3,2*math.tau/3):
        radial=u*math.cos(t)+v*math.sin(t)
        ns.rod(host+" isolation cage brace",center-axis*.035+radial*.088,
               center+axis*.035+radial*.088,.004,steel)
    # Original boom connection stays in place; a short bracket joins the cage.
    joint=center-axis*.035-u*.088
    ns.rod(host+" shock mount bracket",joint,center-axis*.065-u*.055,.008,black)


def apply(scene):
    if scene.get("heritage_detail_version")!=1:
        raise ValueError("Apply heritage pass first")
    if COLLECTION in bpy.data.collections or scene.get("closeup_detail_version"):
        raise ValueError("Close-up pass already applied")
    names=PROTECTED+("Elias microphone body","Grant microphone body",
                     "Elias grille","Grant grille","Main desk top")
    if any(n not in scene.objects for n in names):
        raise ValueError("Missing original host/desk hardware")
    hardware=bpy.data.collections.get("03 Broadcast hardware")
    if not hardware:
        raise ValueError("Missing original hardware collection")
    mugs=[o for o in hardware.objects if stem(o)=="Coffee mug"]
    drinks=[o for o in hardware.objects if stem(o)=="Coffee surface"]
    if len(mugs)!=2 or len(drinks)!=2 or any(o.parent or o.animation_data for o in mugs+drinks):
        raise ValueError("Original mugs changed; inspect manually")
    bpy.context.view_layer.update()
    before=snapshot(scene)
    count=len(scene.objects)
    ns.collection(COLLECTION)
    steel=ns.material("Close-up / matte nickel",(.17,.19,.20),.36,.7)
    black=ns.material("Close-up / machined black",(.022,.024,.027),.45,.35)
    rubber=ns.material("Close-up / suspension elastomer",(.025,.024,.023),.87)
    ceramic=ns.material("Close-up / ivory glazed stoneware",(.74,.66,.48),.23)
    # Keep original ivory handle material by using ivory on both cups; individual
    # dark station decals distinguish the vessels without recoloring the handles.
    coffee=ns.material("Close-up / coffee liquid",(.042,.019,.008),.18)
    cork=ns.material("Close-up / compressed cork coaster",(.22,.12,.05),.9,grain=True)
    for host in ("Elias","Grant"):
        mount(host,scene,steel,rubber,black)
    for i,o in enumerate(sorted(mugs,key=lambda o:o.location.x)):
        x,y,z=o.location
        # Preserve existing handle position and place the rim near original top.
        o.hide_render=True
        o.hide_set(True)
        old_drink=min(drinks,key=lambda d:abs(d.location.x-x))
        old_drink.hide_render=True
        old_drink.hide_set(True)
        # Desk top surface is 0.9925 m; six-millimeter coaster supports vessel.
        base=scene.objects["Main desk top"].location.z+scene.objects["Main desk top"].dimensions.z/2+.006
        cup("Hollow ceramic cup "+str(i+1),(x,y,base),ceramic)
        ns.cyl("Coffee meniscus",(x,y,base+.135),.059,.002,coffee)
        ns.cyl("Cork coaster",(x,y,base-.003),.085,.006,cork)
        ns.text("Cup station label","NS",(x,y-.067,base+.077),.029,black)
    bpy.context.view_layer.update()
    if before!=snapshot(scene):
        raise RuntimeError("Protected camera/host/timeline changed")
    scene["closeup_detail_version"]=1
    scene["environment_review"]="Native visual acceptance pending"
    return {"schema":1,"objects_before":count,"objects_after":len(scene.objects),
            "protected_state_unchanged":True,"new_mics":2,"new_cups":2}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise ValueError("Open existing studio and use new output blend")
    report=apply(bpy.context.scene)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))
    print(json.dumps(report))


if __name__=="__main__":
    main()
