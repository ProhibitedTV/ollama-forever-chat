# Night Signal neon branding

Run on an existing saved studio, preferably the final environment review scene:

```sh
blender -b night_signal_final.blend --disable-autoexec --python-exit-code 1 --python visual/refine_neon.py -- --output night_signal_neon.blend --intensity 0.72
```

Original monoline lettering, warm amber emissive tubes, separate smaller THE, enamel backing, mounting hardware, transformer and a low-power wall-facing practical. Existing flat sign is retained hidden; ON AIR indicator remains independent. No rig, animation or camera transforms changed. No flashing or flicker. Select NS_NEON_CONTROL and adjust the intensity custom property between zero and one; simple-expression drivers control tube emission and supplementary wall spill together. Alternatively run with --dim-only --intensity 0.3 and a new output blend. Driver evaluation with autoexec disabled needs native confirmation.

Render all four existing cameras at matching exposure using render_studio_review.py. Check legibility, tube joints and standoffs, clipped highlights, wall bounce, skin color, and competition with ON AIR. Do not add global bloom or change exposure without a side-by-side comparison. Geometry and drivers remain untested in native Blender; tests cover pure lettering layout only. The sign is a separate pass so existing consolidated review outputs remain usable. No public broadcast.

The full environment runner now installs the neon sign by default. Use --no-neon for a comparison without it. The standalone pass verifies the dimmer's evaluated emission and wall-light values before saving, and the four-camera review verifies them again after reopening the blend. This remains a native acceptance requirement, not a demonstrated render result.
