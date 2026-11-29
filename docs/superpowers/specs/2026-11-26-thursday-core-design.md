# Thursday core: sim ingredients, order API, Gemini loop (design)

Approved by Shaun on 2026-11-26 in chat. Full context: `docs/PLAN.md`.

## Why
Shaun has no arm until Sunday. Everything that does not need the real arm (orders, recipe,
agent loop, status, scripted backup) must work end to end in the MuJoCo sim before the event,
so Sunday is only calibration and tuning.

## Goals
- Coloured blocks in the sim stand in for ingredients: bread, cheese, luncheon, cucumber.
  Two known slots (A, B) per ingredient; one plate.
- Order API: `POST /orders {"item"} -> {"id"}`, `GET /orders/{id} -> {"status","step"}`,
  status `queued | making | ready | incomplete`. Phone order page. One order at a time.
- Menu: `the-works` (bread, cheese, luncheon, cucumber, bread), `cheese-toastie`
  (bread, cheese, bread), `luncheon-cucumber` (bread, luncheon, cucumber, bread).
- Gemini (`gemini-4-hydrogen`) builds each layer with a few big tools; it chooses the
  occupied slot and judges success from camera images. It never chooses coordinates.
- Scripted mode: same motions, no model (try slot A, then B). Testing and stage backup.
- "ready" only when every layer was confirmed; otherwise "incomplete". Never fake ready.

## Non-goals
Passport firmware (other tab), real-arm calibration, recovery from items moved anywhere,
voice, final photo, video.

## Constraints
- Lives in `~/Projects/sandwich-bot/sandwich/`. Never modify `../rua`.
- Must use Hebbian RUA SDK and Gemini 4. SDK comes from `../rua` (path dependency) so it
  matches the station built there.
- Python 3.12+, black + ruff, line length 100.
- Robot safety: preview before move; `completed` does not prove a grasp.

## Approaches considered
1. **Gemini with a few big tools over tested motions** (chosen): reliable motions in code,
   the agent decides what needs eyes (which slot, did it work). Answers "why an agent?".
2. Gemini with the SDK's low-level robot tools (raw poses): most "agentic", least reliable;
   rejected (reliability is a judging criterion).
3. Script only: reliable but fails the Gemini rule and the agent story; kept only as backup mode.

## Left to the builder
Exact slot coordinates and block sizes (found by a reachability spike), prompt wording,
page styling.
