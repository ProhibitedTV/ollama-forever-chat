# The Night Signal — Blender studio

A late-night paranormal radio environment for two seated fictional AI hosts. Build with Blender 4.x:

```sh
blender -b -t 8 --python-exit-code 1 --python visual/build_night_signal.py -- --output ./renders/night_signal.blend --preview ./renders/wide.png
```

The source creates editable geometry, materials, lights and four cameras with no external dependencies. The original geometric I WANT TO BELIEVE poster is a homage rather than copied show artwork. Other references include Roswell, the Wow! signal, Mothman, Rendlesham, numbers stations, EVP, a spirit box, saucer model, radio racks and evidence notes. The studio has a walnut desk, two mic booms, analog faders, headphones, coffee, caller monitors and station signage. All objects remain editable in named collections.

Character handoff: HOST_ELIAS and HOST_GRANT are empty anchors at the two seat positions. Import properly licensed realistic human rigs, pose them seated facing -Y, and align eyes to 1.53 m world Z. This pass intentionally does not use primitive mannequin faces or claim photoreal human models. Close-up cameras should be checked after character placement. Keep host meshes, licenses and any locally rendered media outside Git unless explicitly cleared.

Native review: generate the wide and both host cameras (use --camera CAM_ELIAS or CAM_GRANT, separate output paths); inspect sightlines, wall poster legibility, microphone placement, desk reflections, clipping and lighting on actual skin materials. The rear wall faces -Y. The scene is a first environment pass, not validated native imagery. No Blender render or character rig is included in Git. Do not start OBS or a broadcast from this builder.

Production next: rigged lips/visemes driven from actual Qwen clip timing, idle motion and gaze, monitor graphics driven from verified playback/caller state, then benchmark an Eevee real-time or pre-rendered workflow on Anubis alongside the model stack. Cycles is configured for still inspection, not a 30 fps live renderer.
