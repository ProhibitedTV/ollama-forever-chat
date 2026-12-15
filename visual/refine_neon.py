"""Replace flat station lettering with a controllable warm amber tube sign."""
import argparse
import json
import math
from pathlib import Path
import sys

import bpy

sys.path.insert(0,str(Path(__file__).resolve().parent))
import build_night_signal as ns
from refine_control_room import snapshot
from neon_lettering import sign_paths

COLLECTION="12 Night Signal neon branding"
CONTROL="NS_NEON_CONTROL"
MATERIAL="NS Neon / warm amber"
SPILL="NS Neon wall bounce"


def drive_level(owner, data_path, control, factor):
    # Simple expression driver, no arbitrary Python or external dependency.
    fcurve=owner.driver_add(data_path)
    driver=fcurve.driver
    driver.type="SCRIPTED"
    v=driver.variables.new()
    v.name="level"
    v.type="SINGLE_PROP"
    v.targets[0].id=control
    v.targets[0].data_path='["intensity"]'
    driver.expression=str(factor)+"*min(max(level,0.0),1.0)"


def verify_level(scene):
    """Fail closed if the saved driver values disagree with the dimmer."""
    control=scene.objects[CONTROL]
    level=float(control["intensity"])
    if not math.isfinite(level) or not 0<=level<=1:
        raise ValueError("Invalid neon control")
    emission=bpy.data.materials[MATERIAL].node_tree.nodes.get("Principled BSDF").inputs["Emission Strength"].default_value
    energy=scene.objects[SPILL].data.energy
    if not math.isclose(emission,7*level,abs_tol=1e-4) or not math.isclose(energy,14*level,abs_tol=1e-4):
        raise RuntimeError("Neon drivers did not evaluate to requested intensity")
    return {"intensity":level,"emission_strength":float(emission),"spill_watts":float(energy)}


def tube(name, points, radius, material):
    c=bpy.data.curves.new(name,"CURVE")
    c.dimensions="3D"
    c.bevel_depth=radius
    c.bevel_resolution=4
    c.use_fill_caps=True
    # Straight strokes and short chamfered bends; geometry remains editable.
    spline=c.splines.new("POLY")
    spline.points.add(len(points)-1)
    for p,co in zip(spline.points,points):
        p.co=(*co,1)
    return ns.place(bpy.data.objects.new(name,c),name,material)


def apply(scene,intensity):
    if not math.isfinite(intensity) or not 0<=intensity<=1:
        raise ValueError("Neon intensity must be 0..1")
    if COLLECTION in bpy.data.collections or CONTROL in scene.objects:
        raise ValueError("Neon already installed; use --dim-only")
    for key in ("Station sign housing","Station sign","HOST_ELIAS","HOST_GRANT",
                "CAM_WIDE","CAM_ELIAS","CAM_GRANT","CAM_BREAK"):
        if key not in scene.objects:
            raise ValueError("Missing original studio object: "+key)
    housing=scene.objects["Station sign housing"]
    if (housing.location.length==0 or abs(housing.location.z-2.80)>.03
            or abs(housing.location.y-2.70)>.03 or abs(housing.location.x)>.03):
        raise ValueError("Station sign moved; review placement manually")
    bpy.context.view_layer.update()
    before=snapshot(scene)
    ns.collection(COLLECTION)
    for name in ("Station sign","Station sign housing"):
        o=scene.objects[name]
        o.hide_render=True
        o.hide_set(True)
    backing=ns.material("NS Neon / charcoal enamel",(.025,.028,.032),.46,.24)
    brass=ns.material("NS Neon / aged brass mounts",(.23,.14,.055),.44,.68)
    rubber=ns.material("NS Neon / cable insulation",(.018,.019,.02),.78)
    glow=ns.material(MATERIAL,(1,.30,.065),.24,emission=0)
    ns.box("Neon enamel backing",(0,2.70,2.81),(2.45,.075,.35),backing,.025)
    for x in (-1.15,1.15):
        for z in (2.68,2.94):
            ns.cyl("Neon backing fastener",(x,2.652,z),.012,.018,brass,(0,1,0))
            ns.cyl("Neon wall mounting spacer",(x,2.773,z),.018,.075,brass,(0,1,0))
    # Tube runs are in front of the backing, with short brass wall clips.
    for i,path in enumerate(sign_paths()):
        coords=[(x,2.626,z) for x,z in path]
        radius=.006 if max(z for x,z in path)>2.87 else .009
        tube("Neon letter stroke %02d"%i,coords,radius,glow)
        for x,y,z in (coords[0],coords[-1]):
            ns.cyl("Neon electrode standoff",(x,2.644,z),radius*1.25,.037,brass,(0,1,0))
    ns.box("Neon transformer enclosure",(1.17,2.73,2.57),(.12,.075,.075),backing,.006)
    ns.cable("Neon insulated feed",[(1.12,2.65,2.66),(1.17,2.65,2.63),(1.17,2.69,2.59)],.004,rubber)
    # Low powered supplementary fill for Eevee; aimed into the rear wall,
    # not at the faces. Cycles will also receive actual emissive tube bounce.
    light=ns.light(SPILL,(0,2.47,2.83),(0,2.81,2.81),(1,.40,.13),0,1.25)
    control=ns.place(bpy.data.objects.new(CONTROL,None),CONTROL)
    control.empty_display_type="PLAIN_AXES"
    control.empty_display_size=.08
    control.location=(0,2.73,2.81)
    control["intensity"]=intensity
    control.id_properties_ui("intensity").update(min=0.,max=1.,description="Neon brightness; 0 off, 1 full")
    bsdf=glow.node_tree.nodes.get("Principled BSDF")
    # Use the owning node tree and the exact socket RNA path.
    socket=bsdf.inputs["Emission Strength"]
    drive_level(glow.node_tree,socket.path_from_id("default_value"),control,7)
    drive_level(light.data,"energy",control,14)
    control.update_tag()
    bpy.context.view_layer.update()
    verify_level(scene)
    if before!=snapshot(scene):
        raise RuntimeError("Protected host or camera state changed")
    scene["neon_branding_version"]=1
    return {"schema":1,"sign":"THE NIGHT SIGNAL","intensity":intensity,
            "protected_state_unchanged":True}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--intensity",type=float,default=.72)
    p.add_argument("--dim-only",action="store_true")
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise ValueError("Use existing scene and new output blend")
    scene=bpy.context.scene
    if a.dim_only:
        if not math.isfinite(a.intensity) or not 0<=a.intensity<=1:
            raise ValueError("Neon intensity must be 0..1")
        scene.objects[CONTROL]["intensity"]=a.intensity
        scene.objects[CONTROL].update_tag()
        bpy.context.view_layer.update()
        report=verify_level(scene)
    else:
        report=apply(scene,a.intensity)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))
    print(json.dumps(report))


if __name__=="__main__":
    main()
