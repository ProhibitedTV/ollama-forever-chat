"""Warm, lived-in studio details in the existing furniture footprint."""
import math

import bpy
from mathutils import Vector

import build_night_signal as ns

COLLECTION="09b Cozy late-night furnishings"


def textile(name,rgb):
    mat=ns.material(name,rgb,.91)
    nodes=mat.node_tree.nodes
    links=mat.node_tree.links
    shader=nodes.get("Principled BSDF")
    shader.inputs["Sheen Weight"].default_value=.18
    coords=nodes.new("ShaderNodeTexCoord")
    tex=nodes.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value=190
    tex.inputs["Detail"].default_value=2
    links.new(coords.outputs["Object"],tex.inputs["Vector"])
    bump=nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value=.22
    bump.inputs["Distance"].default_value=.001
    links.new(tex.outputs["Fac"],bump.inputs["Height"])
    links.new(bump.outputs["Normal"],shader.inputs["Normal"])
    return mat


def lathe(name,x,y,profile,material,segments=48):
    verts=[(x+r*math.cos(i*math.tau/segments),y+r*math.sin(i*math.tau/segments),z)
           for r,z in profile for i in range(segments)]
    faces=[]
    for row in range(len(profile)-1):
        for i in range(segments):
            j=(i+1)%segments
            faces.append((row*segments+i,row*segments+j,(row+1)*segments+j,(row+1)*segments+i))
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],faces)
    mesh.update()
    obj=ns.place(bpy.data.objects.new(name,mesh),name,material)
    for face in mesh.polygons:
        face.use_smooth=True
    return obj


def floor_lamp(x,y,metal,linen,bulb,rubber):
    ns.cyl("Reading lamp weighted base",(x,y,.035),.19,.06,metal)
    ns.cyl("Reading lamp floor pad",(x,y,.007),.17,.014,rubber)
    ns.cyl("Reading lamp upright",(x,y,.79),.018,1.46,metal)
    ns.cyl("Reading lamp socket",(x,y,1.58),.032,.14,metal)
    # Double-sided cloth shade, open at both ends; 2 mm material thickness.
    shade=lathe("Tapered warm linen shade",x,y,
                [(.226,1.57),(.156,1.86),(.154,1.86),(.224,1.57),(.226,1.57)],linen)
    ns.sphere("Reading lamp frosted bulb",(x,y,1.65),(.048,.048,.070),bulb)
    # Local warm pool aimed below the shade, not a second face key.
    ns.light("Reading lamp floor pool",(x,y,1.555),(x+.05,y-.20,.15),(1,.66,.36),24,.24)
    ns.cable("Reading lamp power lead",[(x-.13,y+.04,.025),(x-.23,y+.12,.014),
              (x-.39,y+.25,.012),(x-.48,y+.45,.012)],.004,rubber)
    return shade


def leaf(name,start,end,width,material):
    # Broad folded leaves, with a raised midrib and curved silhouette.
    a,b=Vector(start),Vector(end)
    direction=b-a
    side=Vector((-direction.y,direction.x,0)).normalized()
    verts=[]
    for i in range(7):
        t=i/6
        center=a+direction*t+Vector((0,0,.09*math.sin(math.pi*t)))
        w=width*max(.02,math.sin(math.pi*t))**.75
        verts.extend((tuple(center-side*w-Vector((0,0,.012*math.sin(math.pi*t)))),
                      tuple(center),tuple(center+side*w-Vector((0,0,.012*math.sin(math.pi*t))))))
    faces=[]
    for i in range(6):
        for j in (0,1):
            k=i*3+j
            faces.append((k,k+1,k+4,k+3))
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],faces)
    mesh.update()
    obj=ns.place(bpy.data.objects.new(name,mesh),name,material)
    for p in mesh.polygons:
        p.use_smooth=True
    return obj


def plant(x,y,pot,soil,greens,stem):
    # Hollow rim; soil fills the visible interior. All leaves below eye height.
    lathe("Stoneware plant pot",x,y,[(.12,.005),(.145,.025),(.175,.31),(.168,.325),
          (.155,.325),(.149,.29),(.115,.025),(.12,.005)],pot)
    ns.cyl("Potting soil",(x,y,.29),.147,.016,soil)
    for i in range(11):
        t=i*2.399963
        r=.16+.035*(i%4)
        h=.55+.065*(i%5)
        start=(x+.06*math.cos(t),y+.06*math.sin(t),h-.10)
        end=(x+r*math.cos(t),y+r*math.sin(t),h+.16-.025*(i%3))
        ns.rod("Plant stem",(x,y,.30),start,.0045,stem)
        leaf("Plant leaf",start,end,.043+.006*(i%3),greens[i%len(greens)])


def apply(scene):
    if COLLECTION in bpy.data.collections:
        raise ValueError("Cozy furnishings already present")
    ns.collection(COLLECTION)
    rug=textile("Cozy / muted oxblood wool",(.105,.039,.032))
    trim=textile("Cozy / faded warm tobacco wool",(.22,.115,.055))
    inner=textile("Cozy / dark rug inset",(.052,.028,.025))
    leather=textile("Cozy / warm charcoal upholstery",(.075,.045,.030))
    linen=ns.material("Cozy / warm woven linen shade",(.48,.32,.18),.86,emission=.22)
    brass=ns.material("Cozy / patinated reading lamp brass",(.25,.16,.07),.38,.68)
    rubber=ns.material("Cozy / lamp rubber",(.025,.021,.018),.78)
    bulb=ns.material("Cozy / frosted warm bulb",(1,.67,.34),.45,emission=3)
    ceramic=ns.material("Cozy / matte glazed stoneware",(.15,.087,.048),.58)
    soil=ns.material("Cozy / dark potting soil",(.035,.023,.015),.95)
    greens=[ns.material("Cozy / leaf tone "+str(i),c,.55) for i,c in enumerate(
        ((.065,.15,.043),(.09,.20,.063),(.045,.11,.035)))]
    stem=ns.material("Cozy / plant stem",(.085,.14,.04),.7)

    # Low-profile studio rug over floor seams; no new obstacle in the host area.
    ns.box("Low pile broadcast rug",(0,-.25,.0085),(5.18,2.80,.008),rug,.004)
    for x in (-2.48,2.48):
        ns.box("Rug bound side",(x,-.25,.013),( .025,2.61,.002),trim,.001)
        ns.box("Rug inner side",(x*.96,-.25,.013),(.012,2.42,.002),inner,.001)
    for y in (-1.55,1.05):
        ns.box("Rug bound end",(0,y,.013),(4.96,.025,.002),trim,.001)
        ns.box("Rug inner end",(0,-.25+(y+.25)*.93,.013),(4.76,.012,.002),inner,.001)
    floor_lamp(-3.26,.82,brass,linen,bulb,rubber)
    plant(3.30,.78,ceramic,soil,greens,stem)

    # Only the original unparented furniture, not the human meshes.
    changed=[]
    for host in ("Elias Vale","Grant Mercer"):
        for part in ("seat","back"):
            obj=scene.objects.get(host+" "+part)
            if (obj and obj.type=="MESH" and not obj.parent and not obj.animation_data
                    and len(obj.data.materials)==1
                    and obj.data.materials[0] and obj.data.materials[0].name=="Acoustic charcoal"):
                obj.data=obj.data.copy()
                obj.data.materials[0]=leather
                changed.append(obj.name)
    scene["cozy_detail_version"]=1
    return {"rug":"muted oxblood wool with restrained woven border",
            "practical":"warm linen reading lamp",
            "plant":"stoneware potted foliage",
            "upholstery":changed}
