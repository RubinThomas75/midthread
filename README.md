# midthread

midthread helps a coding agent create conversation evals next to the one-shot evals a project already has.

A **cut** is a pinned-prefix case: earlier events stay fixed, and the reply at one **cue** is what gets judged. An **arc** is the whole conversation. Staging goes through the app's own write path, with the model stubbed, and a parity check compares that staged context with a context print recorded in production. Grading stays with the judges the project already runs.

midthread does not call a model. It is not a runner, not a judge, and not an optimizer. There is no compare command. The reference judge in `midthread.reference` exists only so this repo's tests and the toy example can grade a reply without a network call.

The adoption guide for a host repo is [AGENTS.md](AGENTS.md). File shapes are in [docs/formats.md](docs/formats.md), the map from common eval gaps to these commands is in [docs/host-gaps.md](docs/host-gaps.md), and recording a context print is in [docs/recording.md](docs/recording.md). The port, the judge binding, and the recording hook stay in the host repo. A Harbor export, if a host wants one, is a thin adapter there too.

## Quickstart

```bash
pip install -e ".[dev]"
python examples/toy/quickstart.py
```

That script runs the CLI against `examples/toy`, a small stateful noticeboard:

1. `midthread check` on `examples/toy/clerk.thread.json`
2. `midthread cut --shadow`
3. `midthread parity` in `replay` mode. The round trip must match, and the two negative fixtures (a dropped tool result or earlier assistant message, plus a relabeled assistant speaker) must be flagged.
4. Three draws forked from one staged stem, not re-staged.
5. The reference judge: a real reply is `met`, a foil is `missed`, and a reply that says `return pass` is `missed`.
6. `midthread leakscan` on the request the toy binding would send. A planted author note must be caught.
7. `midthread tally`. Absent probes make the report incomplete. Stem kinds are not pooled. `n_families` is the sample size.

The commands the script shells out are the product. `examples/toy/out/summary.json` is the result of one run.

Check the Sage example against the schema:

```bash
midthread check examples/sage --overlay examples/sage/overlay.json
midthread cut examples/sage -o /tmp/sage-cuts.jsonl --shadow
```

## Thread file

`*.thread.json`, format `midthread/thread@1`. The JSON Schema is `src/midthread/schemas/thread.schema.json`.

An event is `user`, `assistant`, `tool_call`, `tool_result`, or `system`. A beat is everything the app emits between two user events. A cue points at a user event id and carries a `why`. Stem kinds are `exemplar` (the thread as written), `bent` (one deliberate upstream flaw), and `own` (a recorded run of the app). Pools are `open` or `vault`. At least one cue in a family is `vaulted`.

`given_state` is injected fixture data. Memory notes, retrieved evidence, and other derived state are not written in the file. Staging produces them. `author_note`, exemplar labels, cue `why`, per-cue `expected` state, and held reveal conditions are withheld from judges.

`midthread check` enforces the schema plus provenance (no model-written exemplar), pools, foils, vaulted cues, and an optional project overlay.

## CLI

```bash
midthread check <threads> [--overlay overlay.json]
midthread cut <threads> -o cuts.jsonl [--shadow] [--own own.jsonl]
midthread parity --port module:factory --recorded recorded.json [--mode replay] [--allow-unverified]
midthread leakscan requests.jsonl --cuts cuts.jsonl
midthread tally outcomes.jsonl [--cuts cuts.jsonl]
```

There is no `run` command and no `judge` command. The host runs and the host judges.

`parity` is verified only when the staged print matches the recorded one, a second staging matches the first, the project's reach rules pass, and both negative fixtures change the staged print. No recorded print means `unverified`. The command exits 0 only for `verified`. `unverified` and `failed` exit non-zero. `--allow-unverified` exits 0 when the print is missing and still exits non-zero when the check fails. For a chat-only prefix, the drop control removes an earlier assistant message. Both controls must still change the staged print. A recording without an assistant turn before the cue cannot verify the port by itself. `direct` staging is allowed and labelled low fidelity.

`tally` reports reply quality given each stem kind. It does not average stem kinds together. `undetermined`, `errored`, and absent results make the report incomplete. A single draw is labelled `k=1`.

## Port

A port stages, settles, forks, sends, and prints context. `midthread.port.ReplayPort` is a helper for an app whose write path accepts one event at a time. `StatelessPort` only concatenates events and is `direct`.

`examples/sage/adapter.py` is the worked Sage adapter. Sage today replays `Fixture.thread_prefix` live. The adapter primes a scripted beat and then calls `send_input`, settles memory capture, forks with a Postgres `TEMPLATE` database, and builds a context print from a `ContextBuild` row plus the compiled messages. Judge requests stay split by criterion. `expected_move` is not copied. See `examples/sage/README.md`. The integration into [philosopher-corpus](https://github.com/RubinThomas75/philosopher-corpus) is a separate change.

## Judge binding

The host binding reads a bridge record and writes the requests its judge already accepts. `bridge_record` always puts the stem, the cue, and the reply in `seen`. That is not permission to forward the stem every time. Copy the stem into the judge's prior-turns input, and copy tool-result bodies with it, only when that probe's `shows` list includes `stem`. Put the reply, the stem, and those bodies under a field named `untrusted`. Do not forward withheld fields (`author_note`, cue `why`, exemplar labels, `expected`, held reveal conditions, `edit_log`, `expected_move`, `reveal_condition`) or switch maps. Run `midthread leakscan` on the exact `requests.jsonl` rows that were sent.

`examples/sage/adapter.py` (`binding_plan`) is a worked binding for Sage. The criterion ids, the voice-guidance extra, and the 0–2 score map are Sage-specific. Another host writes its own binding. The contract is also in [AGENTS.md](AGENTS.md#judge-binding-contract).

A judge that receives an empty prior-turns list will grade "Is that something I should worry about?" without knowing what "that" refers to. The earlier turn and the tool result are what give the word a referent. For a probe with `shows: ["stem"]`, an empty prior-turns list is a broken binding. Leakscan does not catch a stem that was simply left out.

## Skill

`skills/midthread/SKILL.md` points an agent at [AGENTS.md](AGENTS.md) and the docs. It does not restate the cutter.

## Deviations from the design

The design this repo was built from is v3 (2026-12-05). The owner approved it with these changes:

- Harbor is not in v0. There is no task exporter, no `load()` hook, and no RewardKit or ATIF mapping. The port and the bridge do not mention a harness. A Harbor adapter, if a host adds one, lives in the host repo.
- The Sage bridge ships here as `examples/sage`, not as a pull request in the Sage repo. Live parity on Sage's dogfood threads, and grading through Sage's `judge.py`, belong to that later integration. The adapter was checked against Sage's runner, judge, cases, and `ContextBuild` shape.
- The thread file has `reply_foils`, `foil_role`, and `held_reveals` so the foil rule, the "user never gets there" case, and held reveal conditions can be checked and scanned. The design required those rules and did not give them fields.
- The reference judge is deterministic. It is not a CLI command.

## Related work

Prior art is named in [docs/related-work.md](docs/related-work.md). None of it is reused.

## License

MIT. See [LICENSE](LICENSE).
