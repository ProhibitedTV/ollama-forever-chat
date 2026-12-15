# Midnight studio environment pass

This is an additive art pass applied to the existing studio (including a separately rigged copy), not a replacement builder. It preserves host anchors, camera transforms, markers and animation. Use a fresh output:

```sh
blender -b night_signal.blend --python-exit-code 1 --python visual/refine_midnight_studio.py -- --output night_signal_midnight.blend --preview midnight_wide.png --camera CAM_WIDE
```

## Direction
Low-key practical lighting: warm picture lights and desk lamp, restrained receiver LEDs, smaller pools on the archive shelf, cool separation light, reduced world and front fill. Keep faces legible and natural. Light levels are starting values; tune exposure and practical-to-key ratio from actual renders with characters present.

The investigation board replaces the earlier evenly spaced notes with layered aged paper, rotated case sheets, pinned contact prints, modest cotton threads, specific topic labels and skeptical notes. Original illustrative thumbnails are marked ILLUS.; no invented documentary photos are implied. Add independently reviewed local imagery via optional --photos manifest: schema 1, images array with id (roswell/rendlesham/mothman/radio), relative path, source, license, credit, sha256 and commercial_use_reviewed:true. Keep assets and licensing evidence local; use public-domain/CC0 or appropriately licensed images, not scraped show stills or invented evidence. Verify each license independently; the flag is operator attestation, not legal verification. PNG/JPEG only. The source .blend keeps linked image paths, so preserve local assets when moving it.

Walnut anisotropic grain and cork microstructure are procedural starting points; replace with independently licensed physically based materials when justified by native comparison. Rack screws, labels and fader ticks add physical scale.

## Native review
Compare original vs refined wide, both host angles and archive-board crop at identical exposure. Check face readability and skin tone with human rigs, shadow detail, no clipped practicals, no lights or papers floating, believable pin/thread attachment, legibility at Twitch scale, and no collision with hosts or microphones. Evaluate Eevee 1080p30 with actual host materials; no fps result claimed. Keep original scene and render evidence. The script has not been executed in Blender here; no native renders included. No public stream.
