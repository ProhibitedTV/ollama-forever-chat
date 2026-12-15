# Host direction and rehearsal animation

This is a first deterministic animation control layer, not photoreal human generation. Use actual local mastered 24 kHz mono Qwen WAVs and separately licensed, seated facial rigs. No external model or asset is downloaded.

Create clips.json with an ordered array of objects containing host ("ELIAS" or "GRANT") and path (local WAV). Run from repo root:

```sh
python visual/direction_plan.py --clips clips.json --output direction.json
blender -b rigged_studio.blend --python-exit-code 1 --python visual/apply_direction.py -- --plan direction.json --bindings bindings.json --output rehearsal.blend
```

Bindings JSON maps ELIAS and GRANT to face_object, jaw_shape, blink_shape and head_control (dedicated XYZ Euler empty driving the head). Use exact rig names; no automatic rig binding. Both eyelids should be driven by the mapped combined blink shape. Use a fresh rigged scene copy with no overlapping animation on these channels. Never overwrite the production .blend. The script creates keyframes and camera markers; audio is not embedded. Assemble audio using the same clip order and pad each clip to the next 30 fps frame boundary for this prototype to avoid cumulative rounding drift.

The planner generates deterministic restrained jaw amplitude, blinks, gentle head pitch/yaw and wide/close-up camera cuts with two-second wide holds. It closes the listening host's jaw. RMS amplitude is not phoneme-aware lip sync; use local phoneme alignment and mapped visemes for production. Native rig fit, actual facial motion, timing, collision, camera composition and renderer performance must be inspected before use. No real-time controller, live caller visuals, imported character model or public broadcast is included.
