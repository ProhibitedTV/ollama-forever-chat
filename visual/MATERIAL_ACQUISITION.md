# Reviewed photographic material acquisition

First-choice candidates (CC0 license pages and individual asset pages reviewed 2026-12-15):
- Desk: [Fine Grained Wood](https://polyhaven.com/a/fine_grained_wood).
- Cabinet: [Smoked Walnut Veneer](https://polyhaven.com/a/smoked_walnut_veneer).
- Cork: [Cork 001](https://ambientcg.com/view?id=Cork001).
- Acoustic panels: [Fabric 075](https://ambientcg.com/view?id=Fabric075).

[Poly Haven terms](https://polyhaven.com/license) and [ambientCG terms](https://docs.ambientcg.com/license/). Verify the actual downloaded files match their source and license. Keep the original download and provenance evidence locally. The list is an art-direction shortlist, not a claim that all files are already downloaded or approved for the final composition. Fabric technique and suitability must be checked visually.

Download 2K base-color/diffuse and roughness maps from the official asset pages, plus optional OpenGL normal map for future UV work. Extract manually into an untracked local directory. Create a selection JSON with actual paths:

```json
{"desk_walnut":{"maps":{"base_color":"C:/local/night-signal/wood/color.jpg","roughness":"C:/local/night-signal/wood/rough.jpg"},"tile_m":0.5}}
```

Use absolute input paths or paths relative to the current working directory. The provided tile sizes are initial art-direction assumptions: replace with physical measurements from the source and native review. The explicit --reviewed flag is an operator attestation that the downloaded asset, license, and map roles match the catalog. It is not automated legal or image verification. Do not use it for arbitrary substitute textures.

```sh
python visual/stage_materials.py --selection selection.json --output local/staged_materials --reviewed
blender -b night_signal_closeups.blend --python-exit-code 1 --python visual/refine_photographic.py -- --manifest local/staged_materials/materials.json --optics --output night_signal_photo.blend --report photo_report.json
blender -b night_signal_photo.blend --python-exit-code 1 --python visual/render_studio_review.py -- --output review_photo --engine CYCLES --scale 100
```

Compare the four identical camera views with the procedural source. Check real grain direction, cloth weave at broadcast resolution, muted color, highlight roll-off, cork legibility, and actual eye-plane focus. Start at 2K and only increase to 4K if the native close-up justifies it. Preserve local texture paths; keep downloads, local manifests and media out of public Git. The staged bundle hashes every selected file, validates against the existing material manifest and refuses overwrites. Tests use synthetic byte fixtures, not decoded textures. No network transfer, real import or Blender render performed by this change.
