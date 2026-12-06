# Host gaps

A host that already runs an app and already has judges often has conversation-eval holes beside its one-shot set. This list maps the common holes onto midthread, and onto the work that stays in the host. File shapes are in [formats.md](formats.md). The adoption steps are in [AGENTS.md](../AGENTS.md).

| Host gap | What midthread does | What the host still does |
| --- | --- | --- |
| History is seeded as text. Tool results, cards, memory, and session state never enter the prompt. | Thread events include `tool_call` and `tool_result`. `stage` plus `settle` on a `replay` or `snapshot` port runs the write path that derives that state. `parity` diffs the resulting context print against a recorded one. | Author the tool events. Implement the port on the real write path. Record a print that contains the derived state. Put host-derived keys in the overlay's `forbidden_given_keys` so they are not pasted into `given_state`. |
| The judge sees the latest reply and no earlier turns, so a cue like "Is that something I should worry about?" is graded with no referent. | Probes that need history set `shows` to include `stem`. The bridge record always carries the stem. Leakscan flags stem text that appears outside `untrusted` on those probes. It flags tool-result bodies that appear outside `untrusted` or on a probe that does not show the stem. It does not flag a stem that was left out. | Map the stem and tool-result bodies into the judge's prior-turns input, for those probes only. Run leakscan on the requests that were sent. If the judge API has no prior-turns field, add one in the host. |
| Parity is a self-check. Nothing has to change when a tool result is dropped or a speaker is relabeled. | `midthread parity` stages the recorded prefix twice, diffs it against `context_print`, runs reach rules, and requires both negative fixtures to change the staged print. A chat-only prefix drops an earlier assistant message instead of a tool result. `unverified` is a distinct status and the CLI exits non-zero for it. | Supply a recorded print from an already-anonymized trace or from a normal app run. Do not take that print from the port under test. |
| Mistake-injected stems are averaged together with clean ones. | A bent stem is its own cut with `stem_kind: bent`. `tally` reports `by_stem_kind` and does not publish a rate across kinds. | Write one upstream flaw per bent stem. Copy `stem_kind` onto every outcome row. A missing `stem_kind` is tallied as `exemplar`, which collapses the split. |
| Each repeat replays the whole history, so side effects run k times and the prefix can drift. | `collect_draws` stages and settles once, then `fork`s k times and `send`s the cue on each fork. | Call that path from the host runner. Do not call `stage` inside the draw loop. |
| Scripted follow-ups no longer match what the current model does, and later cues still assume the script. | `cut --shadow` writes a shadow row per user event whose `withheld.exemplar_beat` is the scripted beat. `tally` scores drift rows the host supplies and flags later cues on that thread in `stem_may_be_stale`. | Run the current model outside midthread, write `exemplar_text` and `own_text` (and optional move labels), and decide what to do with a stale stem. midthread does not call the model. |
| Author notes, cue reasons, and exemplar labels show up in the judge prompt. | `withheld` holds `why`, `author_note`, `exemplar_labels`, `expected`, `held_reveals`, and the exemplar beat. `bridge_record` leaves them out. Leakscan flags those field names, their values, switch names, and the thread id. | Build requests from the bridge record, scan the exact payload, and add a host test for secret fields midthread does not know. `overlay.withheld_keys` is not consulted. |

## State that is not chat text

Memory notes, retrieved passages, session items, and UI cards are derived. The thread file's `given_state` is fixture data the port injects (the toy uses `plan_tier`). The built-in forbidden keys are `memory_notes`, `retrieved_evidence`, and `evidence_ids`. The toy overlay also forbids `memory`, because the noticeboard creates memory at `settle` from user text queued during `write`.

`replay` runs that write path with the model stubbed. `snapshot` restores a store the host saved after a replay (`ReplayPort.remember_snapshot` keeps it on the session). The parity CLI does not save one. `direct` skips the side effects; `StatelessPort` only concatenates events and labels the staging `direct`. A tally of direct rows sets `direct_labelled`.

The context print is where this state has to be visible. Parity can only diff what the print contains. The toy print carries `memory`, `evidence_ids`, and `state`. The Sage example carries `memory_refs` plus the compiled `messages`. A host print should carry the same kind of material the model actually received: compiled messages, roles, tool linkage, session items, memory refs, and the clock. Key names are the host's. [recording.md](recording.md) describes what to log.

`pool: vault` and a vaulted cue are different. `pool` is a thread label, and a family cannot sit in two pools. `vaulted` is a cue flag. Tally's buckets follow the outcome row's `vaulted` boolean.

## UI cards

The event schema has no card part. A card is a `tool_result` body with a stable `kind` field so replay, the context print, and the judge binding can tell cards from other tool payloads. midthread does not read `kind`. Leakscan treats the body as a tool result: on a probe that shows the stem it must sit under `untrusted`, and on any other probe it is a finding.

```json
{
  "id": "e3",
  "kind": "tool_result",
  "speaker": "clerk",
  "parts": [
    {
      "call_id": "call-1",
      "body": {"kind": "card", "card_id": "pin-electric", "title": "electric bill"}
    }
  ]
}
```

Use one `kind` value per card type and keep the rest of the body stable across recording and replay, so parity sees the same object. The Sage binding's pattern for structured results is a `tool_results` map of event id to bodies, plus a marker in the stem text. That map is Sage's request shape. The scanner cares that the body is under `untrusted` on a stem-scoped probe, not that the host used Sage's marker string.

## Gaps midthread does not close

The host still owns judge calibration, release gating, judge caching, and any rewrite of its rubric. `vaulted` does not seal a holdout. midthread does not export Harbor tasks; a host that wants a Harbor task builds a thin adapter in the host repo. Recordings are the host's already-anonymized traces; this package does not redact them.

Leakscan cannot see a secret that is not one of its fixed field names and not a value stored on the cut. A judge API with nowhere to put prior turns or tool bodies has to grow that input in the host. Choosing a real arc question, calling the model for draws, and calling the model for a drift comparison are host work.
