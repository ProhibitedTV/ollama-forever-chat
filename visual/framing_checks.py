"""Pure framing checks for explicit native character landmarks."""
import math


def classify(x,y,depth,*,margin=.08):
    if not all(math.isfinite(v) for v in (x,y,depth,margin)) or not 0<=margin<.5:
        raise ValueError("Invalid projection")
    if depth<=0:
        return "behind_camera"
    if not (0<=x<=1 and 0<=y<=1):
        return "outside_frame"
    if not (margin<=x<=1-margin and margin<=y<=1-margin):
        return "near_edge"
    return "inside_safe_area"


def required_shots(host):
    if host=="elias":
        return ("CAM_WIDE","CAM_ELIAS")
    if host=="grant":
        return ("CAM_WIDE","CAM_GRANT")
    raise ValueError("Unknown host")


def summarize(rows):
    issues=[]
    for row in rows:
        if row["camera"] not in required_shots(row["host"]):
            continue
        if row["framing"]!="inside_safe_area":
            issues.append({"camera":row["camera"],"host":row["host"],
                           "frame":row["frame"],"issue":row["framing"]})
        if row["external_occluder"]:
            issues.append({"camera":row["camera"],"host":row["host"],
                           "frame":row["frame"],"issue":"external_occluder",
                           "object":row["external_occluder"]})
    return issues
