"""Explicit Cycles device selection; never silently choose CPU for a GPU request."""

BACKENDS = ("CPU", "OPTIX", "CUDA")


def configure(scene, preferences, backend):
    if backend not in BACKENDS:
        raise ValueError("Unsupported Cycles device")
    if backend == "CPU":
        scene.cycles.device = "CPU"
        return {"backend": "CPU", "devices": []}
    try:
        preferences.compute_device_type = backend
        preferences.refresh_devices()
    except (RuntimeError, TypeError, ValueError, AttributeError) as exc:
        raise RuntimeError("Requested Cycles backend unavailable: "+backend) from exc
    devices = [d for d in preferences.devices if d.type == backend]
    if not devices:
        raise RuntimeError("No GPU enumerated for requested Cycles backend: "+backend)
    for d in preferences.devices:
        d.use = d.type == backend
    scene.cycles.device = "GPU"
    return {"backend": backend,
            "devices": sorted(d.name for d in devices if d.use)}


def valid_evidence(report, backend):
    if not isinstance(report,dict) or report.get("backend")!=backend:
        return False
    devices=report.get("devices")
    if not isinstance(devices,list):
        return False
    if backend=="CPU":
        return devices==[]
    return backend in ("OPTIX","CUDA") and bool(devices) and all(
        isinstance(name,str) and name.strip() for name in devices)
