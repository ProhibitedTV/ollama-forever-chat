# Heritage and acoustic detail

After the midnight and control-room passes, run on a saved copy:

```sh
blender -b night_signal_control_room.blend --python-exit-code 1 --python visual/refine_heritage.py -- --output night_signal_heritage.blend --report heritage_report.json
```

This pass adds layered fabric absorbers and suspended ceiling clouds, a woven microphone-grille shader, restrained finish variation on the walnut tabletop, vintage cabinets, an original shortwave receiver with tuning scale and real control geometry, reference-log volumes, QSL reception index and a static clock. The hardware is fictional and not a licensed manufacturer's exact replica. No imported textures, fabricated archival photographs, or real-time receiver readouts. No change to the existing paranormal board, character rigs, animation or named camera transforms; the protected structural snapshot is checked before save. Actual acoustic performance is not simulated.

Review all four camera angles, particularly silhouette/clearance at desk edges and whether the cabinets and wall absorbers occupy believable space. Inspect fabric at full resolution for aliasing or moire; reduce shader frequency or bump if required. Compare actual seated host skin, hair and clothing against the darker set. Evaluate Eevee performance under the full local audio/model load. Do not substitute new set stills for real animation evidence.

Native Blender execution and render evidence are required before acceptance. These procedural props are authored starting points, not photogrammetry assets. Preserve the original scene; no public broadcast.

Contact correction: cabinet top is 0.9075 m; receiver feet, archive books and QSL box now meet it. The QSL box sits behind the book and clock footprints rather than hovering above them. The clock rim sits on its display base. Native visual review is still needed.

## Cozy late-night pass

Fresh heritage builds now include a low-pile oxblood wool rug with restrained tobacco-colored borders, warm linen reading lamp with a local 24 W floor-facing practical, a stoneware potted plant, and warmer upholstery only on unchanged original chair meshes. All furnishings are placed outside the seated performance footprint except the low-profile rug. Existing hosts, keys, neon and camera placement are left alone. The plant and shade are original editable meshes; their geometry and native light behavior remain unverified. Inspect the wide/break shots for rug contact, leaf silhouettes, shade translucency appearance, and unwanted occlusion. Rebuild from the original studio to include the new pass; do not rerun heritage on an existing refined file.
