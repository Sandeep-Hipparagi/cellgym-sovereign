# CellGym Sovereign — Final Demo Video Blueprint (`60–85s` Target, `82s` Cut)

> **Scope & Honesty Rules:** Strictly **preclinical research only** (zero clinical, diagnostic, dosing, or treatment claims). Refer to TTS solely as **Bulbul V4 Flash (`bulbul:v4-flash`)** or **"Sarvam's latest TTS model"** (never mention any preview codename or private preview URL). Label `offline_stub` / `surrogate_sim` / `measured_replay` honestly on screen, and insert live Token Factory or real Checkpoint 3 callouts **only** after they are genuinely captured. **Surface A vs. Surface B:** This script records flagship Surface A (`src/cellgym_sovereign/web/`, `offline_stub` by default until live env vars are configured), distinct from the untracked local `sovereign_brain/` prototype (`CellGemma 4.5B` references + live `bulbul:v4-flash` narration adapter).

## 1. Engineering Fixes Over V2 Audit Flaws

| V2 Flaw (`automated_persona_qa`) | V3 Blueprint Standard |
| --- | --- |
| `cellgym_sovereign_v2_30s.mp4` overshot to **`34.00s`** (+4.00s / +13.3%) | Hard-capped **`82.0s`** (`60–85s` envelope); reject any cut `> 85.0s` |
| Uneven, sluggish pacing (`64.0–77.4 WPM` 15s; `68.6` vs `115.0 WPM` 30s) | Even **~105–125 WPM** caption-driven pace (**~138–160** total spoken words across `82s`) |
| Near-clipping WAV peaks (`-0.2 dB` / `-0.5 dB`) | Two-pass `ffmpeg` loudnorm: **`loudnorm=I=-16:TP=-1.5:LRA=9`** (`TP <= -1.5 dB`) |
| Unreported silences (`0` claimed vs `6` / `1.69s` at `-35dB:d=0.25`) | Gate final MP4 with `ffmpeg -af silencedetect=noise=-35dB:d=0.25` and log exact count/max gap |
| Tiny full-page text & floating pill occluding verdict cards | **Zoomed crop (`125%–150%` region framing)** + **strict lower-third captions only** (`y >= H-92`, dark translucent strip, `>= 22px` font at `1080p` / `16px` at `720p`) |
| Jargon pronunciation stumbles (`B-CPAP`, `TPC-1`, `OOD`, `NaNs`) | Write phonetic cues for TTS synthesis only (*"T-P-C one"*, *"out-of-data"*, *"zero NaNs"*), while captions display canonical names |

## 2. Measured Baseline Audio Reference (`artifacts/v2_audio_meta.json`, Local Only)

- Previous local `bulbul:v4-flash` segments (`shubh_enhi_companion`, `en-IN`, `22050 Hz`, `pace=1.0`): **0.75s–1.99s** synthesis latency per segment (`0.87s` / `1.04s` on 15s cut; `1.50s` in `checkpoint2_meta.json`). Use exact measured latency from the actual V3 narration receipt when recording — never hardcode an unmeasured figure.

## 3. Second-by-Second Shot List (`82s` Total · ~138 Words · ~105–125 WPM Spoken Pace)

| Time | Visual (Zoomed Surface A `http://127.0.0.1:8000`) | Voiceover (~words) | Lower-Third Caption |
| --- | --- | --- | --- |
| **0:00–0:10** (10s) | Title card + crisp architecture slide (`README.md` mermaid render) | *"Drug-screening AI either leaks proprietary lab data to foreign clouds or invents biological numbers. CellGym Sovereign keeps both problems local."* (20 words) | `CellGym Sovereign · Preclinical Research Only` |
| **0:10–0:24** (14s) | Cold start (`1280×720` showing **Start Here** + all 3 CTAs above fold) → click **Red-Team Payload** → **Preview Redaction** (zoom into PrivacyGate receipt + amber Scanner note) | *"Before anything leaves your machine, PrivacyGate scrubs patient IDs, API keys, and SMILES locally with a SHA-256 receipt—and defaults fail-closed to air-gapped mode."* (24 words) | `PrivacyGate: local redaction · airgapped_only default` |
| **0:24–0:46** (22s) | Click **PC9 OOD Trap** → **Run Verified Workflow** (zoom on candidate pills, unclipped `COST / LEFT` table `$470.00 / $500.00`, `dmso_vehicle · halted (cap)`) → check **Simulate Hallucinated Number** → re-run (red diff `4.1333` vs `0.8833` + locked TTS button) | *"On PC9, crizotinib shows measured replay while NVP-BHG712 flags out-of-data, halting the vehicle control at the five-hundred-dollar cap. Toggle a hallucinated number and the verifier catches it, locking voice playback with HTTP 403."* (34 words) | `PC9: $470/$500 (6.00% saved) · HTTP 403 TTS lock` |
| **0:46–1:02** (16s) | Switch to **TPC-1 HI/KN** → run **HI** (`कोशिका जीवितता`, `जैविक साक्ष्य नहीं।`) then **KN** (`ಜೈವಿಕ ಸಾಕ್ಷ್ಯವಲ್ಲ.`) → `[INSERT_REAL_CP3_FIX_CALLOUT_OR_OMIT]` | *"Switch to Hindi or Kannada and Sarvam-105B briefs preserve biological caveats and exact metrics, normalized across native numerals before Bulbul V4 Flash can speak."* (23 words) | `EN / HI / KN verified · Bulbul V4 Flash (HMAC gated)` |
| **1:02–1:16** (14s) | **Tab 2 Scanner** (`Adversarial` preset → `5` findings `CLIN/INJ/PRIV/SEC` → **Download SARIF 2.1.0**) → **Tab 3 Audit Ledger** (`Audit: Intact`, `0` vs `—` telemetry, honest `Not Run` / live eval card) | *"Tab two scans five safety families into SARIF for GitHub Actions and Indus reviews. Tab three chains every event with SHA-256, showing real metrics or honest pending slots."* (27 words) | `SARIF 2.1.0 · Hash-chained audit · Honest eval status` |
| **1:16–1:22** (6s) | GitHub URL + Vercel URL + bold preclinical disclaimer card | *"Apache 2.0, preclinical research only. Explore CellGym Sovereign on GitHub."* (10 words) | `Apache 2.0 · Preclinical research only · github.com/Sandeep-Hipparagi/cellgym-sovereign` |

*Total narration:* **~138 words across 82s (~101–125 WPM caption-driven pace with natural pauses; align pauses or trim/pad up to ~160 words only after test-render if needed).*

## 4. `ffmpeg` Mastering & QA Gate Commands

```powershell
# Normalize audio (true peak <= -1.5 dB, integrated loudness -16 LUFS)
ffmpeg -y -i raw_v3_narration.wav -af "loudnorm=I=-16:TP=-1.5:LRA=9" -ar 44100 v3_master.wav

# Mux H.264 1280x720 + AAC mono, strict 82s max
ffmpeg -y -i raw_v3_video.mp4 -i v3_master.wav -t 82 -c:v libx264 -preset medium -crf 22 -pix_fmt yuv420p -c:a aac -b:a 128k -movflags +faststart cellgym_sovereign_final_v3.mp4

# Mandatory silence & peak verification before upload
ffmpeg -i cellgym_sovereign_final_v3.mp4 -af "volumedetect,silencedetect=noise=-35dB:d=0.25" -f null -
ffprobe -v quiet -print_format json -show_format -show_streams cellgym_sovereign_final_v3.mp4
```

*Accept criteria:* Duration `60.0s <= t <= 85.0s`, `max_volume <= -1.5 dB`, zero accidental silences `> 0.8s`, legible lower-third captions with zero card occlusion, zero secrets/paths on screen.
