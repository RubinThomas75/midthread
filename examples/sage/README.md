# Sage adapter example

Sage (`github.com/RubinThomas75/philosopher-corpus`) is the first adopter. This directory is the mapping, not the integration. A later pull request in that repo wires these calls into `server/src/chat_server/evals/`.

`weariness.thread.json` is an original thread in `midthread/thread@1`. It is not one of Sage's model-written goldens. The second assistant beat was human-edited; the diff is `edits/weariness-e2.diff`.

What the adapter does:

- **Port.** `SagePort.stage` primes a scripted step with the beat's assistant text and tool calls, then calls `send_input` for the user event. That is the replay path. `send` switches to the live model before the cue, so a draw is not another scripted beat. `settle` drains memory capture. `fork` calls the Postgres `TEMPLATE` fork. `context_print` reads a `ContextBuild` row and the compiled messages, because the row alone has no roles or tool linkage. The clock is passed through so the system frame's `Date:` can be fixed.
- **Cases.** `eval_case_from_cut` emits `fixture.pinned_events`. It does not emit `thread_prefix`, which Sage replays live today.
- **Judging.** `binding_plan` keeps Sage's split. Voice guidance goes only to `conv.voice`. Only probes with `shows: ["stem"]` receive the stem and structured tool results. The request puts both under `untrusted`. Markers in the transcript link to result bodies by event ID. `conv.questions` stays a code check. `expected_move` is not copied. Sage's timing judge still sends that field today; fixing it is Sage's call, and `midthread leakscan` flags it.
- **Verdicts.** `pass|fail|unknown|error|not_applicable`, plus a score from 0 to 2. Only 2 becomes `met`.

The goldens under `docs/research/golden-conversations/` stay source material for briefs and bent stems until a person edits them or a dogfood thread replaces them.
