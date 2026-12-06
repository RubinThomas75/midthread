# Recording a context print

Parity compares two prints. One is produced by the port under test, staged from the recorded events. The other is `context_print` in the recorded file, which has to come from somewhere else. The file shape is in [formats.md](formats.md). The command is:

```bash
midthread parity --port <module:factory> --recorded recorded.json --mode replay
```

Exit 0 means `status` is `verified`. A file with no print is `unverified` and exits non-zero. `--allow-unverified` keeps that one case at exit 0. A failed round trip, an unstable repeat, a reach miss, or a negative fixture that does not change the staged print is `failed` and exits non-zero either way.

## Where the print comes from

Use traces the host has already anonymized, or log a real run of the app's normal path: the same context builder the live model sees, on a real session. Write that object into `context_print`.

The port under test is what parity is checking. Calling it, or calling a helper that drives the same writer the port uses, makes the expected print a copy of the candidate. That match does not show that staging reproduces production.

`examples/toy/noticeboard.py` defines `record_production` for the quickstart. It is a self-contained demo: it constructs the toy `Noticeboard` and writes the fixture events through it, which is the same class `build_port` wraps. The quickstart calls it so the example has a file to pass. The function's docstring says this. Leave that helper in the toy. A host hook lives next to the app's context builder and does not import the port.

## What to log

Log the compiled model input for one pinned prefix, the events through the cue named by `cut_at`. Include:

- The compiled messages, with roles, speakers, and tool linkage (`call_id`, tool name, and result bodies).
- Session items and memory the model actually received. The toy print uses `memory` and `state`. The Sage example uses `memory_refs` plus `messages`. There is no required key named `session_items`; use the keys the app's context builder already emits.
- The clock used for the prompt. The recorded file has a top-level `clock` string, which parity copies onto the session before `stage`. The toy and the Sage example also put the date (`clock[:10]`) on `system_frame.date` inside the print.

`events` on the recorded file are the thread events, including enough of the prefix for the negative fixtures. Parity keeps events through `cut_at` and drops the later beat. `given_state` is the fixture object injected at stage, not the derived memory or tool results.

A chat-only prefix has no `tool_result` before the cue. Parity then drops an earlier assistant message as the first fixture, and still relabels the first assistant speaker. A tool result that appears only after the cue does not count as the tool fixture. A prefix that is only the cue, with no earlier assistant event, cannot verify: the report is `failed` and the reason says the fixture could not run.

## Keys parity ignores

Before the diff, parity drops object keys named in `ignore_keys` at every depth, and sorts string lists whose key is in `sort_lists`.

The defaults are `tenant`, `tenant_id`, `timestamp`, and `timestamps`, plus sorting of `evidence_ids`. The toy recording sets those explicitly. A key such as `date` or `system_frame` is compared. If the live app stamps a fresh clock under a different name, add that name to `ignore_keys`. An empty array does not clear the defaults; the loader treats it as missing. Pass a name that is not in the print if you need the default list to stay and have nothing extra to ignore.

`reach` is optional. `roster`, `evidence_pattern`, and `citation_pattern` are the keys the CLI understands, and they only see `messages`, `evidence_ids`, and assistant `text` as described in [formats.md](formats.md). A print that uses other names gets no check from those rules.

## What verified means

`verified` requires all of these:

- The staged print matches `context_print` after ignore keys and list sorting.
- Staging the same prefix again matches the first staging.
- Reach rules, if any were set, return no problems.
- Both negative fixtures change the staged print. They are compared to that staging, not to a second copy of the recorded file.

`direct` mode is allowed. Its `fidelity` is `low`. On the toy app, direct writes store messages and skip memory and the `evidence_ids` list, so they fail against a print recorded from the replay path. That failure is the signal.

`--mode snapshot` does not load a snapshot for you. `ReplayPort` raises in snapshot mode unless the session already holds one. Record and compare a replay print unless the host port has its own snapshot restore.
