# Host framing and external occlusion diagnostic

After native rig integration, identify one explicit EMPTY parented/tracked to each head near the eye midpoint (or run separate reports for mouth/eyes). Use exact distinct root and landmark names from the rigged scene; these are examples:

```sh
blender -b final_rigged.blend --disable-autoexec --python-exit-code 1 --python visual/audit_host_framing.py -- --output framing.json --elias-root EliasRig --elias-landmark EliasEyeMid --grant-root GrantRig --grant-landmark GrantEyeMid --frame 1 --frame 60 --frame 120
```

Use actual speaking and listening frames. Reports project both tracked landmarks through each perspective camera, flag the outer 8% frame edge, and raycast from camera to landmark. Wide and respective close-up cameras are required; opposite close-up and break are diagnostic only. External first-hit objects are candidates for occluding the face. Optional --strict rejects candidates after writing the report. No camera or rig changes, no save, no public broadcast.

Limitations: raycasting is a geometric proxy, not rendered visibility. Transparent, hidden or excluded geometry and facial self-occlusion may yield false positives/negatives. A single point does not establish whole-face visibility; choose actual eye and mouth landmarks and inspect the corresponding stills. Native execution is required; Python regression tests cover classification and required-shot policy only.
