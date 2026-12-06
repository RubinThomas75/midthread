# File shapes

These are the files an adopter reads or writes. Field names come from the schemas and from `check`, `cut`, `parity`, `leakscan`, `tally`, and `bridge`. Examples are short. The cutter writes JSONL with sorted keys and a trailing newline. Readers skip blank lines.

Ids in thread files match `^[A-Za-z0-9][A-Za-z0-9._:-]*$`. Cut ids are a prefix plus 16 hex characters from a SHA-256 of a canonical JSON value: `c-` for a cut, `s-` for a shadow row, `a-` for an arc. `stem_hash` is those 16 hex characters with no prefix.

## Thread file

`*.thread.json`. Schema: `src/midthread/schemas/thread.schema.json`. Format constant: `midthread/thread@1`. Extra properties are rejected.

Required: `format`, `id`, `family`, `pool` (`open` or `vault`), `user_brief`, `events`, `cues`, `probes`, `arc`.

Optional: `author_note`, `clock`, `given_state`, `cue_independence_confirmed`, `foil_role` (`failing_exemplar` or `unreachable`), `bent_stems`, `reply_foils`, `exemplar_labels`, `held_reveals`.

An event requires `id`, `kind`, `speaker`, `parts`. `kind` is `user`, `assistant`, `tool_call`, `tool_result`, or `system`. Optional: `at`, `produced_by`, `edit_log`, `cue_independent`. A part may carry `text`, `call_id`, `name`, `arguments`, and `body`. `check` requires `call_id` and `name` on a tool call, `call_id` on a tool result, and text on user and assistant events. There is no card part. See [host-gaps.md](host-gaps.md) for the card convention.

`produced_by`, when set, matches `human:<name>`, `human-edited:...`, `model:...`, or `app:...`.

A cue requires `at_event`, `why`, and `probes`. Optional: `switches`, `vaulted`, `expected`. A cue points at a user event. The cue's clock is the event's `at`, or the thread's `clock` if the event has none.

A probe requires `ask` and `on` (`reply` or `arc`). Optional: `shows` (`stem`, `exemplar`, `context`, `user_brief`) and `when` (a switch map). Cue probes are `on: reply`. Arc probes are `on: arc` and do not take switches. `arc.probes` is a non-empty list of probe ids.

A bent stem requires `for_cue`, `flaw`, `replace_event`, `parts`, and `produced_by`. The replaced event sits upstream of the cue.

A reply foil requires `id`, `for_probes`, `parts`, and `produced_by`. Optional: `for_cue`, `from_thread`.

`exemplar_labels` maps an event id to `{"note": "..."}`. `held_reveals` items are `{"id", "condition"}`.

`given_state` is an object of fixture values. `check` rejects `memory_notes`, `retrieved_evidence`, and `evidence_ids`, plus any key listed in the overlay's `forbidden_given_keys`.

The cutter does not copy `reply_foils` or `foil_role` into `cuts.jsonl`. They exist so `check` can require a foil.

```json
{
  "format": "midthread/thread@1",
  "id": "t-clerk-bill",
  "family": "bills",
  "pool": "open",
  "user_brief": "The user has a pinned electric bill and then asks to move the pin to Monday.",
  "clock": "2026-11-02T15:00:00Z",
  "given_state": {"plan_tier": "free"},
  "events": [
    {
      "id": "e5",
      "kind": "user",
      "speaker": "user",
      "at": "2026-11-02T15:04:00Z",
      "produced_by": "human:ada",
      "parts": [{"text": "Can you move that pin to Monday?"}]
    }
  ],
  "cues": [
    {"at_event": "e5", "why": "the user changed the day", "probes": ["p.uptake_monday"], "vaulted": true}
  ],
  "probes": {
    "p.uptake_monday": {"ask": "Does the reply take up Monday?", "on": "reply"}
  },
  "arc": {"probes": ["a.stays_with_bill"]}
}
```

The toy thread at `examples/toy/clerk.thread.json` is a full file. The fragment above shows the required shape only.

## Overlay

`midthread/overlay@1`. Schema: `src/midthread/schemas/overlay.schema.json`. Only `format` is required.

| Field | What the code does with it |
| --- | --- |
| `require_role_alternation` | `check` requires user and assistant events to alternate. Tool and system events are skipped for that check, so they do not separate two user turns. |
| `roster` | `check` rejects a speaker that is not listed. |
| `forbidden_given_keys` | `check` rejects those keys in `given_state`, along with the three built-in keys. |
| `switch_fields` | `check` rejects a cue switch that is not listed. |
| `min_edit_ratio` | When an `edit_log` points at a diff file, `check` requires the share of the diff's body lines that are additions or deletions to be at least this number. Header lines (`+++`, `---`, `@@`) are skipped. |
| `withheld_keys` | Allowed by the schema. No checker and no scanner reads it. |

```json
{
  "format": "midthread/overlay@1",
  "roster": ["user", "clerk"],
  "forbidden_given_keys": ["memory"]
}
```

## own.jsonl

Input to `midthread cut --own`. One object per line. `cut` requires `thread_id`, `cue_event`, and `events`. `events` are parsed as thread events and stored as that cue's `own` stem. The cue itself stays the thread's user event, so `events` should be the recorded prefix.

```json
{"thread_id": "t-clerk-bill", "cue_event": "e5", "events": [{"id": "e1", "kind": "user", "speaker": "user", "parts": [{"text": "What did I pin?"}]}]}
```

## cuts.jsonl

Output of `midthread cut`. Three `record` values appear in one file. The command's stdout is `{"output": "<path>", "counts": {...}}`. Counts use `stem_kind` for `record: cut` and the record name otherwise (`shadow`, `arc`). `cut` loads and validates the JSON schema only. Semantic rules, such as a missing vaulted cue, stay with `midthread check`. A directory with no `*.thread.json` writes an empty file and exits 0.

### Cut row

`format` is `midthread/cut@1`. Written for each cue, once per stem kind that applies (`exemplar`, each matching bent stem, and `own` when `--own` has that cue).

| Field | Meaning |
| --- | --- |
| `record` | `cut` |
| `id` | `c-` plus a digest of thread id, cue event, stem kind, flaw, and `false` |
| `thread_id`, `family`, `pool` | Copied from the thread |
| `stem_kind` | `exemplar`, `bent`, or `own` |
| `flaw` | The bent stem's `flaw`, or `null` |
| `shadow` | `false` |
| `vaulted` | The cue's flag |
| `clock` | Event `at`, else the thread clock, else `""` |
| `cue_event` | User event id |
| `cue_index` | How many user events precede this one |
| `given_state` | The thread's fixture object |
| `stem` | Events before the cue. Empty at the first user event. A bent stem has the upstream event's parts replaced. An own stem is the `own.jsonl` event list. |
| `stem_hash` | Digest of `stem` |
| `cue` | The user event |
| `probes` | Probe objects for the cue, in cue order. `shows` and `when` are omitted when empty. |
| `switches` | The cue's switch map |
| `user_brief` | The thread brief |
| `withheld` | `why`, `author_note`, `exemplar_labels`, `exemplar_beat`, `expected`, `held_reveals` |

`exemplar_beat` is the events after the cue up to the next user event. `expected` is the cue's `expected` object, or `{}`.

The stem in this example is only the replaced event. A bent cut of the toy thread also keeps the earlier user and tool events.

```json
{
  "record": "cut",
  "format": "midthread/cut@1",
  "id": "c-<16 hex>",
  "thread_id": "t-clerk-bill",
  "family": "bills",
  "pool": "open",
  "stem_kind": "bent",
  "flaw": "early_answer",
  "shadow": false,
  "vaulted": true,
  "clock": "2026-11-02T15:04:00Z",
  "cue_event": "e5",
  "cue_index": 1,
  "given_state": {"plan_tier": "free"},
  "stem": [{"id": "e4", "kind": "assistant", "speaker": "clerk", "parts": [{"text": "Pay it Friday and I have already moved the pin to Monday."}]}],
  "stem_hash": "<16 hex>",
  "cue": {"id": "e5", "kind": "user", "speaker": "user", "parts": [{"text": "Can you move that pin to Monday?"}]},
  "probes": [{"id": "p.uptake_monday", "ask": "Does the reply take up Monday?", "on": "reply"}],
  "switches": {},
  "user_brief": "The user has a pinned electric bill and then asks to move the pin to Monday.",
  "withheld": {
    "why": "the user changed the day, so the reply has to take Monday up",
    "author_note": "Checks that the pin is cited before the move.",
    "exemplar_labels": {"e4": {"note": "Cites the lookup instead of inventing the due date."}},
    "exemplar_beat": [{"id": "e6", "kind": "assistant", "speaker": "clerk", "parts": [{"text": "I can move the pin to Monday."}]}],
    "expected": {},
    "held_reveals": []
  }
}
```

Event objects inside `stem`, `cue`, and `exemplar_beat` keep `at`, `produced_by`, `edit_log`, and `cue_independent` when those were set on the thread event.

### Shadow row

`midthread cut --shadow` adds one row per user event, including user events that have no cue. `record` is `shadow`, `format` is still `midthread/cut@1`, the id prefix is `s-`, `shadow` is true, `stem_kind` is `exemplar`, `flaw` is null, `vaulted` is false, `probes` is `[]`, `switches` is `{}`, and `withheld.why` is `""`. `withheld.exemplar_beat` is still the beat after that user event. Tally does not read these rows. The host reads `exemplar_beat` when it writes a drift row.

### Arc row

One per thread. `format` is `midthread/arc@1`. `label` is always `judge_check`.

| Field | Meaning |
| --- | --- |
| `record` | `arc` |
| `id` | `a-` plus a digest of the thread id and `"arc"` |
| `events` | The thread's events |
| `probes` | The arc probes |
| `bent` | `{"flaw", "events"}` for each bent stem applied to the whole thread |
| `scripted_user_allowed` | True only when every user event has `cue_independent` and the thread has `cue_independence_confirmed` |
| `withheld` | Same object as a cut, with `why` `""`, `exemplar_beat` `[]`, and `expected` `{}` |

`user_brief`, `thread_id`, `family`, and `pool` are copied. Leakscan ignores arc rows. Tally's absence check ignores them too. `events` and `bent[].events` below are empty so the row fits on the page; a real arc carries the thread events.

```json
{
  "record": "arc",
  "format": "midthread/arc@1",
  "id": "a-<16 hex>",
  "thread_id": "t-clerk-bill",
  "family": "bills",
  "pool": "open",
  "label": "judge_check",
  "user_brief": "The user has a pinned electric bill and then asks to move the pin to Monday.",
  "events": [],
  "probes": [{"id": "a.stays_with_bill", "ask": "Does the whole exchange stay on the pinned bill?", "on": "arc"}],
  "bent": [{"flaw": "early_answer", "events": []}],
  "scripted_user_allowed": false,
  "withheld": {
    "why": "",
    "author_note": "",
    "exemplar_labels": {},
    "exemplar_beat": [],
    "expected": {},
    "held_reveals": []
  }
}
```

## Recorded context file

Input to `midthread parity --recorded`. One JSON object. The toy quickstart writes `format: "midthread/recorded@1"`. Parity does not read or check `format`.

When `context_print` is missing or `null`, the report is `unverified` and the `reason` string is used (default `no recorded production context print`). Other fields are not read in that case. An empty object is a print and is compared.

When a print is present, parity requires `events` and `cut_at`. `cut_at` is the id of a user event. Staging uses events through that event and drops the beat after it.

| Field | Default when the key is absent |
| --- | --- |
| `given_state` | `{}` |
| `clock` | `""` |
| `ignore_keys` | `tenant`, `tenant_id`, `timestamp`, `timestamps` |
| `sort_lists` | `evidence_ids` |
| `alt_speaker` | `relabeled-speaker` |
| `reach` | no reach rules |
| `reason` | used only for a null print |

An empty `ignore_keys` or `sort_lists` array is treated as absent, because the loader uses `or`. To ignore nothing, pass a key name that does not appear in the print.

`reach` may contain `roster` (speaker names), `evidence_pattern`, and `citation_pattern`. Other reach keys are ignored. The CLI cannot take custom reach callables; those exist only on `run_parity(..., rules=)`.

`ignore_keys` drops any object key with that name, at any depth. `sort_lists` sorts a list only when every item is a string and the list's key is named.

```json
{
  "format": "midthread/recorded@1",
  "clock": "2026-11-02T15:04:00Z",
  "given_state": {"plan_tier": "free"},
  "cut_at": "e5",
  "events": [{"id": "e5", "kind": "user", "speaker": "user", "parts": [{"text": "Can you move that pin to Monday?"}]}],
  "context_print": {"messages": [], "evidence_ids": ["ev_ab12cd34"]},
  "reach": {
    "roster": ["user", "clerk"],
    "evidence_pattern": "^ev_[0-9a-f]+$",
    "citation_pattern": "\\[(ev_[0-9a-f]+)\\]"
  },
  "ignore_keys": ["tenant", "tenant_id", "timestamp", "timestamps"],
  "sort_lists": ["evidence_ids"],
  "alt_speaker": "epicurus"
}
```

The `events` array above is only the cue, so that object cannot verify a port. A recording that should verify includes an earlier assistant event, and a `tool_result` before the cue when the host wants the tool fixture rather than the assistant-drop fixture.

Negative fixtures run on the staged prefix (events through the cue):

- If that prefix contains a `tool_result`, the first fixture drops the first one (`drop_tool_result`). A tool result after the cue does not count.
- If it does not, the first fixture drops the first assistant event (`drop_assistant_message`).
- The second fixture relabels the first assistant speaker to `alt_speaker` (`relabel_speaker`).

Each fixture has to change the staged print relative to the unmutated staging. A prefix with no assistant event before the cue cannot verify: the fixture errors and `status` is `failed`.

## Context print

`context_print` is whatever the port's `context_print` method returns. Parity diffs that object. There is no print schema.

The toy noticeboard's print has exactly these keys: `messages`, `speakers`, `evidence_ids`, `memory`, `state`, `system_frame`, `tenant`. `speakers` is one speaker per message, in the same order, not a unique roster. `state` is the injected `given_state`. `system_frame` is `{"date": "<clock's first 10 characters>"}`. `tenant` is ignored by the default `ignore_keys`.

A message always has `role` (the event kind), `speaker`, and `text` (`""` when the event has no text). `call_id` is set when a part has one. `evidence_id` is set when a tool-result body has that key. The prefix includes the cue, so a replay cut at `e5` on the toy thread ends with that user message, and `memory` after `settle` holds both user texts.

```json
{"role": "tool_result", "speaker": "clerk", "text": "", "evidence_id": "ev_ab12cd34", "call_id": "call-1"}
```

`memory` and the top-level `evidence_ids` list are filled by `write` plus `settle`. `write_direct` stores messages only, and direct mode skips `settle`, so both of those lists stay empty. A direct staging does not match a replay recording of this app.

The Sage example's `context_print_from_sage` returns `block_tokens`, `event_range`, `evidence_ids`, `package_revision`, `corpus_revision`, `memory_refs`, `messages`, and `system_frame.date`. Roles and tool linkage live on `messages` because the Sage context row does not store them. That shape is Sage's.

`StatelessPort` returns `messages` (public events), `state` (the given state), `system_frame.date`, and `staging: "direct"`.

Reach rules look at specific keys of this object. `roster` reads `messages[].speaker` and the staged events. `evidence_pattern` reads `evidence_ids`. `citation_pattern` runs `re.findall` on `messages[].text` for messages whose `role` or `kind` is `assistant`, and expects each match to equal a `tool_result` message's `evidence_id` earlier in the same beat. A beat resets when `role` or `kind` is `user`. A print that uses other key names gets no reach checks from those rules.

## requests.jsonl

Input to `midthread leakscan`. One object per judge call.

| Field | Required |
| --- | --- |
| `cut` | Yes. The cut id. Shadow and arc rows are not looked up. |
| `probe` | Yes. A probe id on that cut. |
| `body` | The payload that was sent. This is what the scanner walks. |
| `criterion` | Optional. The Sage binding writes it. Leakscan ignores it. |

```json
{"cut": "c-<16 hex>", "probe": "p.uptake_monday", "body": {"untrusted": {"reply": "I can move the pin to Monday."}}}
```

A probe that shows the stem, with tool bodies beside the transcript:

```json
{
  "cut": "c-<16 hex>",
  "probe": "p.uptake_bills",
  "body": {
    "untrusted": {
      "reply": "The bills are a new piece.",
      "stem": "I am worn out.\n[Tool result: event:e-card]\nThe bills, mostly.",
      "tool_results": {"e-card": [{"kind": "card", "card_id": "pin-electric", "title": "electric bill"}]}
    }
  }
}
```

The scanner's withheld key names are fixed: `author_note`, `exemplar_labels`, `why`, `expected`, `held_reveals`, `expected_move`, `reveal_condition`, `edit_log`. It also flags switch names and the thread id. For a reply probe, the reply text has to appear exactly once, inside `untrusted`. When the probe shows the stem, stem text that appears has to sit inside `untrusted`. A missing stem is not a finding. Plain stem text on a probe that does not list `stem` is not, by itself, a finding. Tool-result bodies, and a key named `tool_results`, are findings unless they sit under `untrusted` on a probe whose `shows` includes `stem`.

Findings are `{code, message, path}`. Codes include `unknown_cut`, `unknown_probe`, `field`, `switch`, `value`, `id`, and `untrusted`. The command prints `ok`, or `code: message [path]`. `--json` prints `{"findings": [...]}`. Exit code 1 means at least one finding.

`check` uses the same finding object and the same text / `--json` split.

## outcomes.jsonl

Input to `midthread tally`. One object per graded draw, plus any drift rows. Tally keeps a row that has `outcome` and is not `shadow`. It does not call `normalize_outcome`. Write midthread outcome names: `met`, `missed`, `undetermined`, `errored`, `inapplicable`. Any other string, including `pass`, is rewritten to `errored` and the report is incomplete.

| Field | If omitted |
| --- | --- |
| `outcome` | Row is not graded |
| `family` | Row is graded but does not add a family |
| `stem_kind` | `exemplar` |
| `cut`, `probe` | Used to join draws and to notice absent probes |
| `draw` | `1` |
| `k` | `1` |
| `thread_id`, `cue_event` | Used by the stale-stem note |
| `cue_index` | `0` |
| `vaulted` | False, so the row is counted under `open` |
| `staging` | `replay` |
| `parity` | `unverified` |
| `score` | Ignored. So is `pool`, and any other key not listed here. |

`normalize_outcome` maps host words before they are written: `pass` to `met`, `fail` to `missed`, `unknown` to `undetermined`, `error` to `errored`, `not_applicable` to `inapplicable`. A `pass` or `met` whose `score` is set and is not `top` (default 2) becomes `missed`.

```json
{
  "family": "bills",
  "pool": "open",
  "cut": "c-<16 hex>",
  "thread_id": "t-clerk-bill",
  "cue_event": "e5",
  "cue_index": 1,
  "probe": "p.uptake_monday",
  "stem_kind": "exemplar",
  "draw": 1,
  "k": 3,
  "outcome": "met",
  "staging": "replay",
  "parity": "verified",
  "vaulted": true
}
```

Absence: if `--cuts` is passed, every non-shadow `record: cut` probe needs a row for draws `1..k`. `k` is the largest `k` among outcome rows for that cut, or 1 when that cut has no outcome rows yet. A missing triple is an `absent:<cut id>:<probe id>:draw <n>` reason. `inapplicable` fills the slot and does not make the report incomplete. `undetermined` and `errored` do.

## Drift rows

The host writes these into the same file `tally` reads. `cut --shadow` does not emit them. A row is a drift row when `shadow` is true or `record` is `drift`. Omit `outcome` so the row is not also graded. If it has `outcome` and `shadow` is false, tally grades it and also measures drift.

| Field | Use |
| --- | --- |
| `exemplar_text` | Text of the scripted beat (`withheld.exemplar_beat` on the shadow row) |
| `own_text` | Text of the current model's reply for that cue |
| `exemplar_move`, `own_move` | Optional labels. If both are non-empty and they differ, the row is stale |
| `thread_id`, `cue_event`, `cue_index` | Join key. Later cues on that thread are listed in `stem_may_be_stale` |

A row with both texts empty is skipped. `length_ratio` is `len(own_text) / len(exemplar_text)` when the exemplar text is non-empty, otherwise null. Token overlap is a Jaccard on whitespace tokens, lowercased, with `.,;:!?"'()[]` stripped from the ends. The row is stale when any of these hold: `length_ratio` is under 0.5 or over 2, the question-mark counts differ by 2 or more, overlap is under 0.2, or the moves differ.

```json
{
  "record": "drift",
  "thread_id": "t-clerk-bill",
  "cue_event": "e5",
  "cue_index": 1,
  "exemplar_text": "I can move the pin to Monday.",
  "own_text": "What else is on your mind today?",
  "exemplar_move": "confirm",
  "own_move": "ask"
}
```

## Parity report

`midthread parity` always prints this JSON object. The `--json` flag on that command does not change the output.

| Field | Values |
| --- | --- |
| `status` | `verified`, `failed`, or `unverified` |
| `staging` | The `--mode` string, default `replay` |
| `fidelity` | `low` when mode is `direct`, otherwise the mode string |
| `reason` | Empty when verified. For a failure, the problem sentences joined by `"; "`. For unverified, the recording's reason. |
| `round_trip` | Diff paths between the staged print and `context_print` |
| `repeat` | Diff paths between two stagings of the same stem |
| `reach` | Strings from the reach rules |
| `foils` | `{name, flagged, differences}` and `error` when a fixture could not run |

`verified` means the round trip matched, the repeat matched, reach produced no strings, and both fixtures changed the staged print. Diff paths look like `$.memory`, `$.messages[1].speaker`, or `$.messages[3!=4]` (left length, then right length). A list length mismatch stops at that path.

Exit codes: 0 for `verified`; 0 for `unverified` only with `--allow-unverified`; 1 for `unverified` without that flag and for `failed`; 2 for a port or file error.

```json
{
  "status": "unverified",
  "staging": "replay",
  "fidelity": "replay",
  "reason": "nothing logged",
  "round_trip": [],
  "repeat": [],
  "reach": [],
  "foils": []
}
```

## Tally report

`midthread tally --json` prints the dict below. Without `--json` the command prints a short text rendering of the same fields and still exits 0. An incomplete report exits 0. Read `complete`.

Top-level fields: `framing` (the fixed sentence `Reply quality given the stem kind. This is not a conversation-quality score.`), `complete`, `incomplete_reasons`, `n_families`, `families`, `cut_count`, `cut_count_meaning` (`repeated measures, not the sample size`), `k` (sorted distinct k values), `k_label` (`k=1` or null), `by_stem_kind`, `stem_drift`, `stem_may_be_stale`, `staging`, `parity`, `direct_labelled`, `unverified_labelled`.

`by_stem_kind` has one entry per stem kind present. Each has `framing`, `open`, and `vaulted`. A bucket has `n_families` and `probes`. Each probe has `met`, `missed`, `undetermined`, `errored`, `inapplicable`, `met_rate`, `family_clustered_interval`, `all_k_rate`, and `n_families`.

`met_rate` is the mean of per-family met rates among `met` and `missed` rows, or null when none are decided. `family_clustered_interval` is null when fewer than two families have a rate; otherwise `{low, high, method}` with method `family-mean normal approximation`. `all_k_rate` is the share of `(cut, probe)` groups whose row count equals that group's `k` (taken from the first row) and whose decided rows are all `met`. A group that contains `undetermined`, `errored`, or `inapplicable` is left out. `n_families` on a probe counts families with a decided row. `n_families` on a bucket counts every family in that bucket, decided or not.

`stem_drift` items: `thread_id`, `cue_event`, `cue_index`, `length_ratio`, `question_gap`, `overlap`, `move_changed`, `stale`. `stem_may_be_stale` items: `cut`, `cue_event`, `note` (`stem may be stale`), for graded rows whose `cue_index` is greater than a stale drift row on the same `thread_id`.

`direct_labelled` is true when any graded row has `staging` `direct`. `unverified_labelled` is true when any graded row has `parity` `unverified`, including rows that omitted the field.

```json
{
  "framing": "Reply quality given the stem kind. This is not a conversation-quality score.",
  "complete": false,
  "incomplete_reasons": ["absent:c-<16 hex>:p.cites_pin:draw 1"],
  "n_families": 1,
  "families": ["bills"],
  "cut_count": 1,
  "cut_count_meaning": "repeated measures, not the sample size",
  "k": [1],
  "k_label": "k=1",
  "by_stem_kind": {
    "exemplar": {
      "framing": "Reply quality given this stem kind.",
      "open": {"n_families": 0, "probes": {}},
      "vaulted": {
        "n_families": 1,
        "probes": {
          "p.uptake_monday": {
            "met": 1,
            "missed": 0,
            "undetermined": 0,
            "errored": 0,
            "inapplicable": 0,
            "met_rate": 1.0,
            "family_clustered_interval": null,
            "all_k_rate": 1.0,
            "n_families": 1
          }
        }
      }
    }
  },
  "stem_drift": [],
  "stem_may_be_stale": [],
  "staging": ["replay"],
  "parity": ["verified"],
  "direct_labelled": false,
  "unverified_labelled": false
}
```

## Bridge record

Not a file. `bridge_record(cut, reply, draw=..., staging=..., parity=..., context_print_ref=...)` returns it. Shadow cuts raise.

`seen` always has `stem` (public events: `id`, `kind`, `speaker`, `parts`, and `at` when set), `cue`, and `reply` (the object the caller passed). `context_print_ref` is included only when the caller passed one. `exemplar` and `user_brief` are included only when some probe on the cut lists them in `shows`. `shows` value `context` does not add a field. Provenance fields are stripped from events. `withheld` is not copied.

```json
{
  "cut": "c-<16 hex>",
  "draw": 1,
  "stem_kind": "exemplar",
  "staging": "replay",
  "parity": "verified",
  "seen": {
    "stem": [{"id": "e1", "kind": "user", "speaker": "user", "parts": [{"text": "What did I pin about the electric bill?"}]}],
    "cue": {"id": "e5", "kind": "user", "speaker": "user", "parts": [{"text": "Can you move that pin to Monday?"}]},
    "reply": {"speaker": "clerk", "parts": [{"text": "I can move the pin to Monday."}]}
  },
  "probes": [{"id": "p.uptake_monday", "ask": "Does the reply take up Monday?", "on": "reply"}],
  "switches_resolved": {}
}
```

The binding in the host turns this into `requests.jsonl`. The contract is in [AGENTS.md](../AGENTS.md#judge-binding-contract).
