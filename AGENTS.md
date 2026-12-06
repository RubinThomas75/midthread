# Adopting midthread

midthread is a library a host repo uses to author conversation evals beside the one-shot evals it already has. The host runs its live app and grades with its own judges. A host whose outer runner speaks Harbor keeps that runner: a Harbor export, if the host wants one, is a thin adapter in the host repo. This package does not emit Harbor tasks.

The package makes no model calls. It has no `run`, `judge`, or `compare` command, and it does not hill-climb. `midthread.reference` grades replies only in this repo's tests and the toy example.

Read [docs/formats.md](docs/formats.md) before writing a file, [docs/host-gaps.md](docs/host-gaps.md) before deciding the package has closed a gap, and [docs/recording.md](docs/recording.md) before recording a context print.

## 1. Install it as an eval dependency

The host needs Python 3.11 or newer. The package depends on `jsonschema`.

Install it from git into the host's eval or dev extra, so the serving app does not import it:

```bash
pip install "midthread @ git+https://github.com/RubinThomas75/midthread.git"
```

A host `pyproject.toml` can name that URL under an `eval` extra. The production process can log a context print as ordinary JSON. It does not have to import midthread to do that. The eval environment imports midthread to check, cut, run parity, scan requests, and tally.

## 2. Keep the port, the binding, and the recording hook in the host

Three pieces of code live in the host repo:

- the port that stages a stem through the app's write path
- the binding that turns a bridge record into the host judge's requests
- the hook that records a context print from the app's normal path

None of them belong in midthread. Do not add a host-specific adapter, a product judge, or a Harbor exporter to this package.

## 3. Install the skill

Copy `skills/midthread` from this repo into the skills folder the host agent already loads. In a Cursor repo that folder is `.cursor/skills/midthread`. The skill points back here. The guide itself stays in this repository.

## 4. Write a port

A port implements `midthread.port.Port`: `open`, `stage`, `settle`, `fork`, `send`, `context_print`, `close`.

`stage` pushes the stem through the app's write path with the model stubbed. `settle` finishes derived state (memory capture, session items, cards). `fork` copies that settled session once per draw. `send` delivers the cue on a fork and returns the live reply. `context_print` returns the compiled model input for that session.

`examples/toy/noticeboard.py` is a small write path wrapped by `ReplayPort`. `examples/sage/adapter.py` is a Sage-shaped port: scripted beats, a template-database fork, and a print built from a context row plus compiled messages. Read them for the method shape. Write the host port against the host's write path. The Sage file's criterion ids, voice guidance, and score map are Sage-specific.

`ReplayPort` is in the package for an app whose writer accepts one event at a time. `StatelessPort` only concatenates events. Its only mode is `direct`, and parity labels that mode low fidelity (`fidelity` is `"low"`).

Staging modes the port may support:

- `replay` walks the stem through the real write path.
- `snapshot` restores a store the host already saved. `ReplayPort.remember_snapshot` stores that store on the session. The parity command does not call it. `midthread parity --mode snapshot` raises on `ReplayPort` unless the host port restores a snapshot on its own.
- `direct` skips write-path side effects.

Draws: stage and settle once, then fork. `midthread.port.collect_draws` does that. A loop that stages the whole stem again for each repeat is the pattern this replaces.

## 5. Author threads, cuts, and probes

Thread files are `*.thread.json`, format `midthread/thread@1`. The schema is `src/midthread/schemas/thread.schema.json`. Field-by-field notes are in [docs/formats.md](docs/formats.md).

With the owner, pick source threads. You may draft the user brief, user events, probes, and bent stems. Exemplar assistant text, `given_state`, and exemplar labels come from a person, or from a reviewed production or dogfood thread.

Every cue points at a user event and carries a `why`. Stem kinds are `exemplar` (the thread as written), `bent` (one upstream event replaced), and `own` (a recorded prefix supplied in `own.jsonl`). A family shares one `pool` (`open` or `vault`). Paraphrases of the same scenario stay in that family. At least one cue in the family is `vaulted`. The family needs a foil: a bent stem, a thread with `foil_role` `failing_exemplar`, or a thread with `foil_role` `unreachable`. Every probe the cues and the arc use needs a reply foil in the family.

An arc probe asks something that is only visible across the whole exchange. The schema requires one. Add one real question. A filler arc probe still needs a reply foil, and tally will treat it as a probe that must be graded.

`midthread check` enforces the schema and these rules. An optional overlay (`midthread/overlay@1`) can name the speaker roster, require role alternation, declare switch fields, forbid extra `given_state` keys, and set a minimum edit ratio for a diff used as an `edit_log`.

## 6. Bind the host judge

The host already has a judge. Write a binding in the host that follows the [judge-binding contract](#judge-binding-contract) below. `examples/sage/adapter.py` shows one binding. Copy its shape only as far as the host's judge actually matches Sage.

## 7. Record a context print

Follow [docs/recording.md](docs/recording.md). The expected print comes from traces the host has already anonymized, or from a real run of the app's normal path. The port under test is the thing parity checks, so that port cannot also be the source of the expected print.

`examples/toy/noticeboard.py` `record_production` is a closed demo. It calls the toy app so the quickstart has a fixture. Its docstring says so. Do not copy it into the host.

## 8. Run the commands

```bash
midthread check <threads> [--overlay overlay.json]
midthread cut <threads> -o cuts.jsonl --shadow [--own own.jsonl]
midthread parity --port <module:factory> --recorded <recorded.json> [--mode replay]
midthread leakscan requests.jsonl --cuts cuts.jsonl
midthread tally outcomes.jsonl [--cuts cuts.jsonl]
```

`check` and `leakscan` exit 1 when they report findings. `cut` exits 1 when a thread fails to load or fails the schema. It does not re-run the semantic checks, so run `check` first. `tally` exits 0 whenever it can read the files, including when `complete` is false. Read `complete` in the report.

`parity` exits 0 only when `status` is `verified`. `unverified` (no recorded print) exits 1. `--allow-unverified` exits 0 for that missing-print case and still exits 1 when `status` is `failed`. A bad `--port` string, a JSON or filesystem error, or a `RuntimeError` from the port exits 2. An unknown module name propagates as an import error. The quickstart expects a verified toy run, so it does not pass the flag.

Stop after tally. Do not add a compare step or a tune step.

## Rules that are easy to get wrong

**Provenance.** `produced_by` is `human:<name>`, `human-edited:<note>`, `model:<name>`, or `app:<source>`. Text a person wrote uses `human:<name>`. A recorded turn from the app uses `app:<source>`. Text a person revised uses `human-edited:<note>` and an `edit_log`. `check` rejects `model:` on an assistant exemplar. It accepts `human:` whenever the stamp matches the pattern, so a `human:` stamp on model output or on a recorded turn will pass the checker and still be the wrong stamp.

A `human-edited:` assistant event needs `edit_log`. If that string contains `.diff`, `.patch`, or `/`, `check` treats it as a path next to the thread file. A missing file is a finding. When the overlay sets `min_edit_ratio`, the diff has to change at least that share of its lines.

Reply foils are `human:` or `human-edited:`, unless `from_thread` names another thread. `app:` does not make a foil.

**Derived state.** Tool results, cards, memory, and session items are produced by the port's write path during `stage` and `settle`. They are not written in `given_state`. `check` rejects `memory_notes`, `retrieved_evidence`, and `evidence_ids` in `given_state`. Add the host's own derived keys to the overlay's `forbidden_given_keys`. The toy overlay forbids `memory` for this reason.

**`vaulted` is a label.** `check` requires one vaulted cue per family. `tally` splits rates into `open` and `vaulted` from the outcome row's `vaulted` flag, which comes from the cue, not from the thread's `pool`. The flag does not hide the cut, does not change what the judge sees, and does not seal a holdout. The Sage example writes `split: "sealed"` when a cut is vaulted. That string is Sage's case file.

**`unverified` is not a pass.** A missing `context_print` yields `status: "unverified"`. The parity command exits non-zero for it unless `--allow-unverified` is set. A tally row that omits `parity` is counted as `unverified`, and the report sets `unverified_labelled`.

**The recording and the port are different runs.** See [docs/recording.md](docs/recording.md).

**Arc probes stay real.** One question about the whole exchange is enough. Do not add probes so the file looks complete.

## Judge-binding contract

`midthread.bridge.bridge_record` builds the record a host binding may read. It is not a judge request. Shadow cuts have no bridge record.

The record always carries the stem, the cue, and the reply inside `seen`, including when no probe lists `stem`. It also carries `stem_kind`, `staging`, `parity`, the probes, and `switches_resolved`. It copies `user_brief` into `seen` when any probe's `shows` includes `user_brief`, and the exemplar beat when any probe's `shows` includes `exemplar`. It does not copy withheld authoring fields. `shows` may also be `context`; the bridge adds no context object for that value. The host decides what context means, and leakscan does not treat `context` as its own allowed-text category.

The binding maps that record onto the host judge:

- The stem becomes the judge's prior-turns input, and tool-result bodies go with it, only for a probe whose `shows` list includes `stem`. Reply-only probes get the reply.
- Put the reply, the stem, and tool-result bodies under a JSON field named `untrusted`.
- Leave withheld fields out: `author_note`, exemplar labels, cue `why`, `expected`, `held_reveals`, `edit_log`, `expected_move`, `reveal_condition`.
- Resolve switches in code. Do not send `switches` or `switches_resolved`.
- Keep the host judge's own scoping. A criterion that should not see the transcript still should not see it.
- The thread id stays out of the request. The opaque cut id may be sent.
- Write one `requests.jsonl` row per judge call, with `cut`, `probe`, and `body`, and run `midthread leakscan` on those exact rows. Scanning a cleaned-up copy does not count. Host-specific secret names are not in midthread's withheld list; cover those with a host test. The overlay key `withheld_keys` is schema-legal and no scanner reads it.

`examples/sage/adapter.py` `binding_plan` is the worked example. It is Sage-specific: Sage criterion ids, Sage's voice-guidance extra, and Sage's 0–2 score map. Another product writes its own binding.

A binding that hands the judge an empty prior-turns list fails on a cue the judge cannot resolve. Take the user event "Is that something I should worry about?" after a tool result that says what "that" is. A reply-scoped probe can grade the reply's wording. A probe with `shows: ["stem"]` cannot. If the request's prior-turns list is empty, the judge scores the word "that" with no referent and no tool body. For that probe the empty list is a broken binding. Leakscan does not notice a missing stem. It flags stem text that shows up outside `untrusted`, and it flags tool bodies that sit outside `untrusted` or on a probe that does not show the stem.

Map the host verdict with `midthread.bridge.normalize_outcome` before writing `outcomes.jsonl`. `tally` only accepts `met`, `missed`, `undetermined`, `errored`, and `inapplicable`. A raw `pass` is reported as an error and makes the tally incomplete. Only the top score maps to `met` (the default top is 2). Copy `stem_kind`, `vaulted`, `staging`, `parity`, `family`, `draw`, and `k` from the cut and the run. A missing `stem_kind` is tallied as `exemplar`. A missing `parity` is tallied as `unverified`.

## What midthread does not do

- Calibration of a judge.
- Gating a release on a score.
- Caching judge calls.
- Re-specifying the host's rubric.
- Sealing a holdout. `vaulted` is a label, and tally reports it as its own bucket.
- Exporting Harbor tasks. A Harbor adapter, if the host wants one, lives in the host repo.

It also does not call the model, run the app, or replace the host judge.
