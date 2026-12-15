# Close-up detail and locked native review

Run on a saved heritage scene; existing host positions, facial rigs, cameras and timeline are not rebuilt.

```sh
blender -b night_signal_heritage.blend --python-exit-code 1 --python visual/refine_closeups.py -- --output night_signal_closeups.blend
blender -b night_signal_closeups.blend --python-exit-code 1 --python visual/render_studio_review.py -- --output review_closeups --frame 1 --engine CYCLES --scale 100
```

Adds physical microphone isolation hoops and elastic suspension, ceramic cups with actual inner walls and lips, a coffee surface below the rim, and cork coasters. Original cup bodies are retained hidden; original handles remain. These are editable procedural parts, not scans. Verify microphone mouth clearance and shock-mount bracket fit on both actual seated rigs. Check cup normals and handle attachment, material highlights, no floating props, and no doubled coffee surfaces. Revert or tune if any obstruct the characters.

The review tool uses all four existing cameras, a fixed frame, exposure, 1920x1080 or half scale, and saves a PNG per view plus source/render SHA256, camera transforms and measured still-render durations. It opens a new output directory and never saves the source scene. The removal of camera markers is in-memory only so each camera can be rendered independently. For an A/B run use the same frame, engine, scale, samples and exposure. Still-render durations are **not** real-time FPS. Native Blender execution and actual image review are outstanding; no public broadcast.
