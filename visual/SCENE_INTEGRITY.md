# Native character and scene integrity gate

Run against the original rigged scene and final refined scene using identical explicit character root names and sample frames. Anchors and all descendants are included automatically; supply --root for any actual rig not parented under the two anchors. Add all separate face/body/wardrobe roots if needed.

```sh
blender -b original_rigged.blend --disable-autoexec --python-exit-code 1 --python visual/audit_scene_integrity.py -- --output before_integrity.json --root EliasRig --root GrantRig --require-rigs
blender -b final_refined.blend --disable-autoexec --python-exit-code 1 --python visual/audit_scene_integrity.py -- --output after_integrity.json --root EliasRig --root GrantRig --require-rigs
python visual/compare_scene_integrity.py before_integrity.json after_integrity.json --require-rigs
```

Replace example rig names with exact real object names. The audit writes no blend changes. It records protected object hierarchy, mesh counts, shape key names, material names, armature bone structure, action names, sampled evaluated transforms/poses/shape values, four camera transforms, markers, frame range and ordinary external image/library presence. Default samples are first, middle and final frames; use repeated --frame flags for specific speech/gesture events. It rejects missing ordinary external files and, with --require-rigs, rejects anchor-only scenes. The two-armature/two-mesh threshold is necessary but not sufficient to establish genuine human hosts; explicitly inspect both rigs and all assets. New environmental images are allowed if present.

This audit is intentionally bounded: it does not hash geometry, action curves or texture contents, validate UDIM/sequences, prove actual lip-sync, or inspect occlusion/appearance. Scripted drivers may be disabled by --disable-autoexec; compare with known safe driver settings if required. Use native render review and actual playback separately. Reports may include local object/asset names; keep them private. Standard-library tests cover report comparison only. No native execution claimed.
