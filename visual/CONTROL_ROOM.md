# Control room and broadcast hardware refinement

Run after the midnight environment pass, on a saved copy of the original studio or the reconciled rigged studio:

```sh
blender -b night_signal_midnight.blend --python-exit-code 1 --python visual/refine_control_room.py -- --output night_signal_control_room.blend --report control_room_report.json
```

Replaces the flat black observation-window panel with a physical opening in the rear wall and an actual enclosed booth. Original wall, solid frame, dark window panel and faux indicators are hidden (retained for rollback). An open four-piece frame preserves the original exterior dimensions and existing mullions. Adds deep walnut reveals, rear console, equipment racks, small analog VU meters, standby monitor, subdued practical lighting, and details at realistic scale. The monitor assemblies at the presenters' desk are turned toward the hosts, with rear ventilation, cable plugs, routed wiring and desk grommets. The visible rear-monitor faces are intentionally not public caller overlays. Public graphics will be separate from physically plausible control screens.

The default opening does not use a glass shader. Optional --glass adds a subtle transparent/reflection mix for a separate comparison; inspect in both Cycles and Eevee, and reject if reflection obscures the booth or introduces artifacts. This is a shallow interior, not a fully modeled occupied production room.

The script rejects a changed rear-wall geometry or parented/animated monitor assemblies rather than guessing. It does not rebuild the scene, relocate characters or edit camera transforms. It records object counts and asserts the named host-anchor/camera transforms, active camera, timeline markers and frame range are unchanged. This is a narrow structural guard, not visual proof or complete rig audit. Use original source copies, not in-place edits.

Native acceptance: compare wide and close-ups with identical exposure, inspect depth and parallax through the window, glass reflection (if used), frame continuity, labels, monitor orientation, equipment scale, cable routing, and clearance with actual seated hands. Capture 1080p stills and report Eevee frame times with real host rigs. Meter readings and standby screen are static scenic details, not telemetry; do not imply actual on-air values. No native execution or render evidence in this commit. No public broadcast.
