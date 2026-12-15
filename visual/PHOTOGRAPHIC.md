# Photographic materials and camera optics

The procedural scene remains available without external assets. To upgrade it, acquire independently reviewed photographic PBR sets for desk walnut, cork, acoustic cloth, and cabinetry. Store maps and license evidence locally outside Git. Use the provided schema below; do not substitute a free download for verified commercial-use permission.

```json
{"schema":1,"materials":[{"slot":"desk_walnut","source":"actual asset source URL","license":"actual license","credit":"actual creator","commercial_use_reviewed":true,"tile_m":0.5,"maps":{"base_color":{"path":"wood/color.jpg","sha256":"actual SHA256"},"roughness":{"path":"wood/rough.png","sha256":"actual SHA256"}}}]}
```

```sh
blender -b night_signal_closeups.blend --python-exit-code 1 --python visual/refine_photographic.py -- --output night_signal_photo.blend --manifest local/materials.json --optics --report photo_report.json
```

Maps are limited to 4K per side when loaded, 64 MiB each on disk, and verified against manifest hashes. Base color uses sRGB and roughness uses non-color data. Mapping is object-space box projection at the specified tile size; inspect wood direction and seams, especially cabinet fronts. A normal map can be documented and validated (OpenGL convention only) but is deliberately not connected: tangent-space normals need an authored UV basis or correct triplanar normal blending. Do not silently apply a wrong normal map. No image decoding is performed by the standard-library manifest tests. External image paths must remain accessible.

Optional lens pass uses f/8 wide and break shots, f/5.6 host shots, focus distance measured along existing camera axes to the nominal seated eye plane. No camera transform, focal length, timeline or rig changes. Review real eye positions with actual hosts; if focus misses, correct focus or stop down. Compare with previous renders using the same exposure; avoid excessive bokeh that obscures paranormal props. Still renders are not real-time performance measurements. No actual photographic files, native renders, or public stream are included.
