# The Night Signal — human host character design and acquisition

## Creative direction

Two original fictional human presenters, not replicas of Art Bell, actors, or recognizable real people. Aim for a believable overnight paranormal talk-radio broadcast rather than stylized game avatars. Keep the established studio, original I WANT TO BELIEVE poster homage, evidence board, vintage radio equipment, microphone placement and warm/cool lighting.

| Detail | Elias Vale (A) | Grant Mercer (B) |
|---|---|---|
| Apparent age | Approximately 58 | Approximately 46 |
| Personality | Warm, curious, dry humor, patient storyteller | Analytical, skeptical, quietly witty, former radio technician |
| Hair | Short silver hair, trimmed beard | Dark brown hair with greying temples, clean-shaven |
| Wardrobe | Burgundy knit sweater, understated reading glasses | Charcoal button-down shirt |
| Performance | Open expression, modest nods, occasional hand gesture | Restrained expression, attentive gaze, thoughtful head tilt |
| Existing voice | Ryan | Aiden |

These are design targets, not finished assets. Differentiate facial proportions, silhouettes, hands, posture and clothing as well as hair. Use realistic aged skin, subtle asymmetry, wetline and iris detail, appropriate eye reflections, physically based roughness, believable hairline and cloth weave. Avoid uncanny smooth plastic skin, exaggerated movement, staring into camera, and hand/microphone interpenetration.

## Asset acquisition order

1. **MakeHuman/MPFB2 (preferred):** https://github.com/makehumancommunity/mpfb2 ; https://extensions.blender.org/add-ons/mpfb/ ; https://static.makehumancommunity.org/assets/assetpacks/ . Generate two original identities locally. Core human assets are offered under CC0 and the add-on is GPL; verify the exact version and each optional skin, garment, hair, accessory, expression and texture's own terms. Inspect available facial expressions/ARKit mappings and rig support in the installed version; do not assume a particular shape-key name or that a rig automatically exports all 54 keys.
2. **CharMorph/Vitruvian (alternative):** https://github.com/Upliner/CharMorph ; https://github.com/Upliner/CharMorph-Vitruvian . Candidate CC0 character base with facial morphs; confirm the actual license and redistribution terms for every used asset, including optional accessories.
3. **Blender Studio realistic human research base (sculpting alternative):** https://studio.blender.org/training/realistic-human-research/use-of-base-meshes/ . Check exact download license and supply required CC BY attribution where applicable; more rig/material work may be necessary.
4. **Renderpeople free sample models (reference or local fallback only):** https://renderpeople.com/free-3d-people/ . Free-to-download is not open source. Do not place models or derivatives in the public repo without explicit redistribution permission. Check commercial broadcast terms and facial rig availability before considering use.

Record exact source URL, asset name/version, author, license, attribution, modifications, and whether commercial streaming and source redistribution are allowed. Preserve source license files. Unverified assets remain local and excluded from broadcast and Git until cleared. Do not add large binaries, copyrighted reference photos, or third-party model packages to Git by default. Keep the acquisition recipe and provenance manifest reproducible; use local asset paths.

## Blender integration

- Work from the latest reconciled scene and PR #19, preserving any parallel native changes. Keep HOST_ELIAS and HOST_GRANT anchors, A/B identity mapping and the four named cameras. Fit seated bodies facing -Y, eye height near 1.53 m; adjust the set only where required for credible ergonomics.
- Import actual rigged human assets; verify deforming arms, fingers, neck, jaw, eyelids, gaze and facial shape keys. Use explicit bindings for face_object, jaw_shape, blink_shape, head_control as required by visual/apply_direction.py; a dedicated XYZ Euler empty must drive each head independently. Map additional visemes and separate eyelids only when the actual rig supports them.
- Create a new rehearsal .blend, not an overwrite of the source. Check existing animation channels before inserting keys. Use actual mastered Qwen WAVs in order and maintain frame/audio synchronization. Current RMS jaw envelope is only a motion proxy; phoneme-aware local alignment and viseme mapping are later production gates.
- Add restrained blink and breathing, listening reactions, gaze toward the other host or notes, and subtle posture changes. No gestures that obstruct microphones or intersect furniture. Do not animate a silent host's mouth.

## Acceptance gates on Anubis

- Produce genuine Blender 1920x1080 wide and both close-up stills, plus a private 30–60 second two-speaker rehearsal MP4 using real host audio. Inspect eyes, teeth, beard/hair, skin, clothes, hand anatomy, shadows, clipping, reflections, mouth closure, speaker switches and audio sync. Record any remaining defects; do not claim photorealism from a blockout.
- Profile Eevee at 1080p30 on the RTX 3060 12 GB with Ollama, Qwen3-TTS and OBS under representative load; report frame-time median/p95, dropped frames, VRAM peak, inference latency and any contention. 30 fps is a target, not a demonstrated result. If needed, compare lower-cost hair/shadow/material choices or pre-rendered segments rather than jeopardizing audio.
- Preserve source scene and local asset provenance, run repository tests, report exact branch/commit, evidence paths and blockers. Keep draft until genuine native review. Recording only; no public stream or live call-in activation.
