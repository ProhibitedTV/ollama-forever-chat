"""Non-destructive environment art pass for the existing Night Signal blend."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import sys

import bpy
from mathutils import Vector, Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_night_signal as ns

COLLECTION = "07 Midnight environment detail"
RNG = random.Random(1977)


def material(name, rgb, rough=.65, metal=0, emission=0, grain=False):
    return ns.material(name, rgb, rough, metal, emission, grain)


def shade_texture(mat, colors, scale, stretch, bump_distance):
    """Layer local-coordinate color variation and shallow microgeometry."""
    n, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = n.get("Principled BSDF")
    uv = n.new("ShaderNodeTexCoord")
    mapping = n.new("ShaderNodeVectorMath")
    mapping.operation = "MULTIPLY"
    mapping.inputs[1].default_value = stretch
    links.new(uv.outputs["Object"], mapping.inputs[0])
    noise = n.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 4
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    ramp = n.new("ShaderNodeValToRGB")
    for e, rgb in zip(ramp.color_ramp.elements, colors):
        e.color = (*rgb, 1)
    links.new(noise.outputs["Fac"], ramp.inputs[0])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bump = n.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = .24
    bump.inputs["Distance"].default_value = bump_distance
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def spot(name, pos, aim, power, color, degrees, blend=.65):
    d = bpy.data.lights.new(name, "SPOT")
    d.energy, d.color = power, color
    d.spot_size, d.spot_blend = math.radians(degrees), blend
    d.shadow_soft_size = .065
    o = bpy.data.objects.new(name, d)
    o.location = pos
    o.rotation_euler = (Vector(aim)-o.location).to_track_quat("-Z","Y").to_euler()
    return ns.place(o, name)


def photo_material(name, path):
    m = material(name, (.32,.32,.32), .72)
    nodes, links = m.node_tree.nodes, m.node_tree.links
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(path), check_existing=True)
    links.new(tex.outputs["Color"], nodes.get("Principled BSDF").inputs["Base Color"])
    return m


def approved_photos(manifest):
    """Only explicit, locally licensed reference images; never fetch online."""
    if manifest is None:
        return {}
    manifest = Path(manifest).resolve(strict=True)
    root = manifest.parent
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("images"), list):
        raise ValueError("Invalid photo manifest")
    result = {}
    for item in data["images"]:
        key = item["id"]
        if key not in ("roswell","rendlesham","mothman","radio") or key in result:
            raise ValueError("Unknown or duplicate photo slot")
        relative = Path(item["path"])
        p = (root / relative).resolve(strict=True)
        if (relative.is_absolute() or not p.is_relative_to(root) or not p.is_file()
                or p.suffix.lower() not in (".png",".jpg",".jpeg")
                or item.get("commercial_use_reviewed") is not True
                or not all(isinstance(item.get(k),str) and item[k].strip()
                           for k in ("source","license","credit","sha256"))
                or hashlib.sha256(p.read_bytes()).hexdigest() != item["sha256"]):
            raise ValueError("Unapproved or changed photo asset")
        result[key] = (p, item)
    return result


def print_plane(name, x, y, z, w, h, mat):
    obj = ns.polygon(name, [(x-w/2,y,z-h/2),(x+w/2,y,z-h/2),
                            (x+w/2,y,z+h/2),(x-w/2,y,z+h/2)], mat)
    uv = obj.data.uv_layers.new(name="Print UV")
    for loop in obj.data.loops:
        uv.data[loop.index].uv = [(0,0),(1,0),(1,1),(0,1)][loop.vertex_index]
    return obj


def apply(scene, photos):
    if COLLECTION in bpy.data.collections or scene.get("midnight_detail_version"):
        raise ValueError("Environment detail pass already applied; use source blend")
    for key in ("HOST_ELIAS","HOST_GRANT","CAM_WIDE","CAM_ELIAS","CAM_GRANT","CAM_BREAK",
                "Evidence corkboard","Cork insert","Main desk top"):
        if key not in scene.objects:
            raise ValueError("Source scene missing "+key)
    # Never rebuild or reparent host rigs. Keep camera transforms and markers.
    ns.collection(COLLECTION)
    old = bpy.data.collections.get("04 Paranormal archive")
    old_labels = {"ROSWELL / 1947","WOW! / 1977","MOTHMAN / 1966","RENDLESHAM / 1980",
                  "NUMBERS STATIONS","FREQUENCY LOG","Case note line","Pin","Evidence thread"}
    if old:
        for o in list(old.objects):
            stem = o.name.rsplit(".",1)[0] if o.name.rsplit(".",1)[-1].isdigit() else o.name
            if stem in old_labels or stem.startswith("Archive note "):
                o.hide_render = True
                o.hide_set(True)

    charcoal = material("Midnight darkened steel", (.035,.04,.045), .4,.55)
    brass = material("Midnight antique brass", (.25,.14,.048), .38,.7)
    linen = material("Midnight aged paper", (.63,.54,.38), .88,grain=True)
    ivory = material("Midnight cream paper", (.79,.74,.61), .8,grain=True)
    news = material("Midnight grey newsprint", (.42,.43,.40), .92,grain=True)
    ink = material("Midnight archival ink", (.024,.027,.025), .9)
    red = material("Midnight matte red thread", (.27,.016,.012), .92)
    pin = material("Midnight nickel pin", (.22,.25,.27), .35,.75)
    photo_dark = material("Midnight illustrative shadow", (.045,.06,.065), .92)
    photo_light = material("Midnight illustrative midtone", (.27,.30,.29), .94)
    photo_sky = material("Midnight illustrative sky", (.15,.20,.22), .94)
    bulb = material("Midnight lamp diffuser", (1,.63,.27), .4,emission=3)
    teal = material("Midnight receiver phosphor", (.10,.38,.24), .6,emission=.8)

    # Independent copies keep all other objects using shared original materials intact.
    desk = scene.objects["Main desk top"]
    if desk.data.materials:
        m = desk.data.materials[0].copy()
        m.name = "Walnut fine longitudinal grain"
        desk.data.materials[0] = m
        shade_texture(m, ((.055,.022,.009),(.19,.083,.03)), 6, (1,42,8), .0014)
        m.node_tree.nodes.get("Principled BSDF").inputs["Roughness"].default_value = .36
    cork = scene.objects["Cork insert"]
    m = material("Cork granules", (.28,.16,.072), .96)
    shade_texture(m, ((.15,.072,.026),(.43,.26,.11)), 115, (1,1,1), .0018)
    cork.data.materials.clear()
    cork.data.materials.append(m)
    # Rebalance practical lighting: no global blue wash, readable neutral skin keys.
    lighting = {
        "Warm host key L": (210,(1,.83,.66)),
        "Warm host key R": (185,(1,.84,.72)),
        "Cool rim": (95,(.38,.54,1)),
        "Poster wash": (22,(.80,.86,1)),
        "Archive wash": (28,(1,.72,.45)),
        "Soft front fill": (30,(.73,.83,1))}
    for name,(power,color) in lighting.items():
        o = scene.objects.get(name)
        if o and o.type == "LIGHT":
            o.data.energy, o.data.color = power,color
    if scene.world and scene.world.use_nodes:
        bg = scene.world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs["Strength"].default_value = .08

    # Wall picture lights cast small warm pools on archive/poster.
    for x,label,target in ((-2.1,"Poster",(-2.1,2.65,2.10)),(2.08,"Archive",(2.08,2.65,2.08))):
        ns.box(label+" picture light wall plate",(x,2.735,2.80),(.18,.065,.09),brass,.01)
        ns.rod(label+" light bracket",(x,2.70,2.80),(x,2.40,2.80),.018,brass)
        ns.box(label+" light hood",(x,2.39,2.77),(.50,.16,.075),charcoal,.018)
        ns.box(label+" light diffuser",(x,2.39,2.726),(.44,.09,.012),bulb,.006)
        spot(label+" practical pool",(x,2.37,2.71),target,36,(1,.74,.44),75)
    # Low desk lamp outside the performance/microphone zone.
    x,y=-2.25,-.28
    ns.cyl("Desk lamp base",(x,y,1.02),.12,.045,brass)
    ns.cable("Desk lamp gooseneck",[(x,y,1.04),(x,y,1.27),(x+.09,y,1.46),(x+.18,y,1.45)],.017,charcoal)
    ns.box("Desk lamp hood",(x+.19,y,1.43),(.25,.13,.07),charcoal,.027)
    ns.box("Desk lamp diffuser",(x+.19,y,1.388),(.21,.09,.01),bulb,.004)
    spot("Desk lamp pool",(x+.19,y,1.377),(x+.28,-.54,1.0),11,(1,.66,.33),78)
    # Subtle equipment practicals, not coloured floods.
    for x in (-2.57,2.57):
        ns.box("Rack meter light bar",(x,1.94,1.37),(.42,.032,.025),teal,.004)
        spot("Rack pool",(x,1.83,1.40),(x,1.96,.84),5,(.48,.76,.65),42)
    spot("Shelf practical",(0,2.12,1.75),(0,2.45,1.03),14,(1,.72,.46),62)

    # Layered wall: documented historical topic labels, fictional research notes,
    # not fabricated documentary evidence. No private caller information.
    y=2.648
    ns.box("Archive header strip",(2.08,y,2.535),(1.17,.009,.075),charcoal,.003)
    ns.text("Archive header","NIGHT SIGNAL  /  CASE INDEX",(2.08,y-.008,2.535),.048,ivory)
    pins = {}
    def card(key,x,z,w,h,angle,heading,lines,stock=ivory):
        # Rotate the whole printed paper and its children together around its center.
        before=set(ns.COL.objects)
        ns.box(key+" paper",(x,y-.008,z),(w,.008,h),stock,.002)
        ns.text(key+" heading",heading,(x,y-.015,z+h*.31),min(.033,w*.077),ink)
        for i,line in enumerate(lines):
            ns.text(key+" line",line,(x,y-.015,z+h*.10-i*.041),min(.020,w*.055),ink)
        # Offset a metal pushpin from the paper, visible in close shots.
        p=(x-w*.30,y-.023,z+h*.43)
        ns.sphere(key+" pin",p,(.010,.012,.010),pin)
        origin=Vector((x,y,z))
        rotation=Matrix.Rotation(math.radians(angle),4,"Y")
        trans=Matrix.Translation(origin)@rotation@Matrix.Translation(-origin)
        # New font/curve objects may not yet have evaluated world transforms.
        bpy.context.view_layer.update()
        for o in sorted(set(ns.COL.objects)-before,key=lambda obj:obj.name):
            o.matrix_world=trans@o.matrix_world
        pins[key]=tuple(trans@Vector(p))
    def photo(key,x,z,w,h,caption):
        ns.box(key+" contact print",(x,y-.018,z),(w,.008,h),ivory,.002)
        iw,ih=w-.025,h-.047
        iz=z+.012
        if key in photos:
            path,item=photos[key]
            mat=photo_material("Approved print "+key,path)
            obj=print_plane(key+" photo",x,y-.024,iz,iw,ih,mat)
            for field in ("source","license","credit","sha256"):
                obj[field]=item[field]
        else:
            # Authored schematic thumbnail, expressly marked as illustration.
            print_plane(key+" illustration",x,y-.024,iz,iw,ih,photo_sky)
            if key in ("roswell","rendlesham"):
                ns.polygon(key+" horizon",[(x-iw/2,y-.026,iz-ih/2),(x-iw/2,y-.026,iz-.01),
                    (x-iw*.14,y-.026,iz+ih*.12),(x+iw*.22,y-.026,iz-ih*.10),
                    (x+iw/2,y-.026,iz+ih*.06),(x+iw/2,y-.026,iz-ih/2)],photo_dark)
                if key=="roswell":
                    ns.sphere("Illustrated saucer",(x+.02,y-.028,iz+ih*.23),(iw*.15,.002,ih*.065),photo_light)
                else:
                    for i in range(7):
                        xx=x-iw*.42+i*iw*.14
                        ns.polygon("Illustrated pine",[(xx-.013,y-.029,iz-ih*.32),(xx,y-.029,iz+ih*.33),
                                                        (xx+.013,y-.029,iz-ih*.32)],photo_dark)
                    ns.sphere("Illustrated light",(x+.025,y-.031,iz+.02),(.012,.002,.012),ivory)
            elif key=="mothman":
                ns.polygon("Illustrated cryptid silhouette",[(x,y-.027,iz+ih*.30),
                    (x-iw*.40,y-.027,iz+ih*.18),(x-iw*.10,y-.027,iz-ih*.14),
                    (x,y-.027,iz-ih*.40),(x+iw*.10,y-.027,iz-ih*.14),
                    (x+iw*.40,y-.027,iz+ih*.18)],photo_dark)
            else:
                for i in range(17):
                    h2=ih*(.12+RNG.random()*.65)
                    ns.box("Illustrated spectral line",(x-iw*.43+i*iw*.052,y-.028,iz),
                           (.006,.002,h2),photo_light,0)
        ns.text(key+" print caption",caption+("" if key in photos else " / ILLUS."),(x,y-.028,z-h*.38),.017,ink)
        p=(x,y-.035,z+h*.45)
        ns.sphere(key+" print pin",p,(.009,.012,.009),red)
        pins[key]=p

    card("roswell_file",1.74,2.37,.44,.24,-4,"ROSWELL / 1947",["REPORTS vs. RECORDS","check source chronology","no confirmed craft"],linen)
    photo("roswell",2.34,2.37,.38,.24,"DESERT CASE")
    photo("rendlesham",1.70,2.10,.37,.24,"FOREST LIGHTS")
    card("forest_file",2.31,2.10,.49,.22,3,"RENDLESHAM / 1980",["Witness accounts differ","compare dates / locations"],news)
    card("wow_file",1.74,1.82,.45,.20,-3,"WOW! / 1977",["6EQUJ5","radio source unresolved"],ivory)
    photo("radio",2.35,1.84,.37,.22,"SIGNAL STUDY")
    photo("mothman",1.70,1.57,.32,.20,"POINT PLEASANT")
    card("moth_file",2.30,1.58,.49,.19,2,"MOTHMAN / 1966",["Folklore / witness claims","compare local reporting"],linen)
    for a,b in (("roswell_file","roswell"),("forest_file","rendlesham"),
                ("wow_file","radio"),("moth_file","mothman"),
                ("roswell_file","forest_file"),("wow_file","moth_file")):
        p,q=Vector(pins[a]),Vector(pins[b])
        mid=(p+q)/2
        mid.y=min(p.y,q.y)-.009
        mid.z-=.014
        ns.cable("Archive cotton thread "+a+" "+b,[p,mid,q],.0014,red)

    # Rack and console scale cues: engraved labels, screws, calibration marks.
    for x in (-2.57,2.57):
        for i,label in enumerate(("POWER","PREAMP","COMP","EQ","PATCH","RX","MONITOR")):
            z=.21+i*.16
            ns.text("Rack "+label,label,(x-.09,1.969,z+.045),.025,ivory)
            for dx in (-.285,.285):
                for dz in (-.048,.048):
                    ns.cyl("Rack mounting screw",(x+dx,1.964,z+dz),.008,.012,pin,(0,1,0))
    for i in range(10):
        x=-.34+i*.075
        ns.text("Channel number",str(i+1),(x,-1.005,1.086),.022,ivory,(0,0,0))
        for j in range(5):
            ns.box("Fader scale tick",(x+.023,-.91+j*.032,1.083),(.013,.002,.002),ivory,0)
    # A few loose archive folders on the rear shelf, not near presenters.
    for i in range(3):
        o=ns.box("Stacked case folder",(-.33,2.39,.994+i*.018),(.34,.24,.014),linen if i%2 else news,.003)
        o.rotation_euler.z=math.radians(-6+i*5)

    scene["midnight_detail_version"]=1
    scene["archive_photo_mode"]="reviewed local images" if photos else "original labelled illustrations"
    scene["environment_review"]="Native visual acceptance pending"
    return scene


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--photos",type=Path)
    p.add_argument("--preview",type=Path)
    p.add_argument("--camera",choices=["CAM_WIDE","CAM_ELIAS","CAM_GRANT","CAM_BREAK"])
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise ValueError("Open existing studio and choose a new output blend")
    if a.preview and a.preview.exists():
        raise FileExistsError(a.preview)
    scene=apply(bpy.context.scene,approved_photos(a.photos))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))
    if a.preview:
        if a.camera:
            scene.camera=scene.objects[a.camera]
        scene.render.resolution_percentage=50
        scene.render.image_settings.file_format="PNG"
        scene.render.filepath=str(a.preview.resolve())
        a.preview.parent.mkdir(parents=True,exist_ok=True)
        bpy.ops.render.render(write_still=True)


if __name__=="__main__":
    main()
