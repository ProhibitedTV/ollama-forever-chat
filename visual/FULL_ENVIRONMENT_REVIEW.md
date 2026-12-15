# Full studio environment review

Run from the repository root on Anubis with the original saved Night Signal studio (or an original studio copy containing the current human rigs, not an already-refined scene). No public broadcast or external service is involved.

```powershell
python visual/run_environment_review.py --blender "C:/Program Files/Blender Foundation/Blender 4.5/blender.exe" --source "C:/local/night_signal_rigged.blend" --output "C:/local/night_signal_review_01" --scale 50
```

Use the actual installed Blender executable and source path. Begin with half-resolution for a structural smoke; use a new output directory, --scale 100, and optionally --materials with a reviewed staged manifest and --optics for the final review. --photos and --glass are optional. Do not enable unreviewed assets. This is a local trusted-scene workflow; automatic execution of embedded Python is disabled. If a rig relies on scripted drivers, inspect that limitation before using the comparison as character evidence.

The runner executes midnight lighting and archive, recessed control room, heritage/acoustic details, close-up hardware, optional photographic materials/optics, then the four original camera renders before and after at fixed frame and exposure. It retains every intermediate blend and a separate log per stage, checks source SHA256, validates output existence, checks PNG headers, hashes and camera matrices, and writes completed.json only when all stages and comparisons pass. Failed runs keep logs but no completion record. Run each variant into a new directory. Intermediate .blend files may be large; verify free disk space. External texture paths remain local.

A successful run is structural/render evidence, not proof of photorealism or realtime performance. Inspect all eight stills side by side, including face lighting, mouth and mic clearance, window depth, practicals, paper print quality, wood grain and focus. The optional optics changes focus, not camera transforms. Keep human asset provenance and files local. Benchmark actual animation plus TTS/OBS separately. The regression suite exercises orchestration with fake outputs; it does not launch Blender or decode the synthetic PNG fixtures.

The neon branding pass is now included by default, at intensity 0.72. Use --neon-intensity 0.4 for a dimmer comparison or --no-neon to retain the previous workflow. The final native review checks actual saved driver emission and wall-light energy on reopen; no completion report is issued if brightness evidence is absent or mismatched. Inspect the rendered glow and sign placement separately.

For the rigged studio add `--require-rigs --rig-root "Elias Rig" --rig-root "Grant Rig"` (replace with actual root names, omit if both rigs are already descendants of host anchors). Repeat `--audit-frame` for relevant speaking/listening poses. The runner audits the source before any refinement and the final saved blend before rendering, binds both audit reports to the source file hashes, and stops before rendering if protected scene signatures differ. Without these flags the runner remains a set-only smoke test and the completion record has null character_integrity. The audit is a structural gate, not proof of human realism or complete animation integrity.
