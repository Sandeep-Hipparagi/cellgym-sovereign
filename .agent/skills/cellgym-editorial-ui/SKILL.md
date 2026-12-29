---
name: cellgym-editorial-ui
description: Design system and frontend quality rules for CellGym Sovereign (editorial Swiss-lab aesthetic, Apple HIG clarity, WCAG AA contrast, Indic glyph safety, single-file security constraints).
---

# CellGym Sovereign Editorial UI Skill

Apply alongside `apple-design` and `modern-web-guidance` whenever editing `src/cellgym_sovereign/web/templates/index.html`, wireframe assets, or demo screenshots.

> **Preclinical Research Only:** All UI surfaces, copy, wireframes, and demo screenshots represent preclinical research and experimental-prioritization tooling — never clinical, diagnostic, or patient-treatment guidance.

## 1. Visual Hierarchy & Anti-Clutter Rules
- **Surface layering over nested borders:** Do NOT nest dark `#0A0A0A` boxes inside dark `#0A0A0A` boxes. Use tonal separation:
  - Canvas: `#FAF9F6` (Milky White)
  - Elevated cards: `#FFFFFF` with `1px solid #E2DFD7` hairline (optional subtle `0 1px 2px rgba(10,10,10,0.04)`)
  - Recessed wells / code blocks / KPI cells: `#F3F1EC` with borderless or `1px solid #EAE6DD` edges
  - Reserve `#0A0A0A` borders strictly for **primary interactive buttons**, **active tab/focus indicators**, and **high-priority states**.
- **Top header ceiling:** Left = wordmark + subtle `v0.1.0` tag; Right = max **3** compact controls/status pills (active `Egress` segmented switch, `offline_stub` / `live` badge, `Audit: Intact` pill). Keep wireframe/demo stamps outside primary app chrome.
- **No bracketed CLI chrome:** Use real segmented buttons, clean underlined/pill tabs (`role="tablist"`), and semantic lock icons (inline SVG, `aria-hidden="true"`) — avoid `[1. ...]`, `[Preview]`, or `[LOCKED]` ASCII brackets in UI controls.
- **One control per concept:** Never render both a `<select>` dropdown and chip buttons for the same cohort selector. Expose all 5 cohorts cleanly (`PC9`, `TPC-1`, `B-CPAP`, `IHH-4`, `random_blinded`).

## 2. WCAG AA Color Tokens (`>= 4.5:1` for small text)
- `--bg: #FAF9F6` | `--surface: #FFFFFF` | `--well: #F3F1EC` | `--line: #E2DFD7`
- `--ink: #0A0A0A` (`~18.7:1` on `#FAF9F6`) | `--ink-muted: #52524E` (`~7.4:1` on `#FAF9F6`)
- `--accent: #FF5500` — **fills, left stripes, progress bars, icons, focus rings only** (pair fills with `--ink` `#0A0A0A` text at `~6.2:1`; avoid white text on `#FF5500` for small copy)
- `--accent-text: #B83B00` — small orange labels, links, error/OOD text (`~5.5:1` on `#FAF9F6`)
- `--ok-text: #0F6B43` | `--ok-bg: #EAF5EF` | `--ok-line: #B6DEC9` (`~5.8:1+`)
- `--warn-text: #7A4B00` | `--warn-bg: #FDF4E3` | `--warn-line: #EED5A3`
- `--err-text: #9E1C1C` | `--err-bg: #FCEEEE` | `--err-line: #EBC3C3`

## 3. Typography, Data Tables & Indic Script Safety
- **Sans stack (zero CDN):** `system-ui, -apple-system, "Segoe UI", "Nirmala UI", "Noto Sans Devanagari", "Noto Sans Kannada", sans-serif`
- **Mono stack (IDs, hashes, numerals):** `ui-monospace, "Cascadia Mono", "SFMono-Regular", Consolas, monospace`
- **Tabular figures:** Apply `font-variant-numeric: tabular-nums` on every KPI, table cell, budget bar, and SHA-256 display.
- **Indic glyph verification:** Confirm Devanagari (`०–९`) and Kannada (`೦–೯`) glyphs render cleanly without tofu/fallback corruption. Render HTML-to-PNG via Chromium/Edge using Windows `"Nirmala UI"` when creating offline assets.
- **Table alignment:** Left-align text/status/drug columns; right-align numeric columns (`Dose`, `Metric`, `Killing`, `Viab`, `Reward`, `Cost / Left`). Never clip model IDs (`sarvam-105b-conversations` must fit or wrap cleanly).
- **Single-source math integrity:** Every KPI card must name its exact scope/step (`Step 1 · NVP-BHG712` or `Final · Step 3`). `Budget Saved` and `Budget Utilization` must derive from the **same** denominator (`budget_usd`), and over-budget states must render a visible cap marker + overage segment.

## 4. Security, Honesty & Bundle Hard Limits
- Strictly **`< 48 KB`** total for `index.html`, zero external CDN scripts/fonts, zero `.innerHTML` (`document.createElement` + `textContent` only).
- Strict CSP (`default-src 'self'`, per-response nonce `script-src 'nonce-...'` with `Cache-Control: no-store` / `CDN-Cache-Control: no-store` on `GET /`), `:focus-visible` outlines, `ArrowLeft`/`ArrowRight`/`Home`/`End` tab nav, `prefers-reduced-motion` guard, responsive down to `375px` mobile and `1440px` desktop with zero horizontal overflow on page body (wrap tables in `overflow-x: auto`).
- Never mix two different demo fixtures inside one state without a clear per-card fixture source tag.
- Preclinical research disclaimer visible near top fold; zero clinical claims; embargo-safe TTS label (`Bulbul V4 Flash` or `"Sarvam's latest TTS model"` only).
