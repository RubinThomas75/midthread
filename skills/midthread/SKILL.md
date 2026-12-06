---
name: midthread
description: >
  Create pinned-prefix conversation evals (cuts) and whole-conversation evals
  (arcs) for an app that already has a judge. Use when asked to add conversation
  evals, pin earlier turns, stage a stem through the app, check parity against
  recorded context, or bridge probes into an existing judge.
---

# midthread

midthread builds conversation evals for an app that already runs and already has judges. It does not call a model, run the app, or grade replies. The host runs. The host's judges grade.

The adoption guide and the file docs live in the midthread repository (paths from that repo's root):

- [AGENTS.md](../../AGENTS.md) — install, port, threads, judge binding, recording, commands
- [docs/formats.md](../../docs/formats.md) — file shapes
- [docs/host-gaps.md](../../docs/host-gaps.md) — which host gaps the package covers
- [docs/recording.md](../../docs/recording.md) — how to record a context print
- [README.md](../../README.md) — judge-binding contract

On GitHub those files are in [RubinThomas75/midthread](https://github.com/RubinThomas75/midthread). A copy of this skill in a host repo does not contain them.

The port, the judge binding, and the recording hook belong in the host repo. Read the toy and Sage examples for the port's method shape. Write the host port against the host's write path. `examples/sage/adapter.py` is Sage-specific.

## Leave these alone

Do not add a model call, a `run` command, a `judge` command, a compare step, or a hill-climb. Use the judge the project already has. `midthread.reference` is for this repo's tests and the toy example.

Do not add a Harbor exporter here. If the host wants one, it is a thin adapter in the host repo.

Do not write exemplar assistant text, `given_state`, or exemplar labels. A person writes those, or they come from a reviewed production thread.

`unverified` is not a pass. `midthread parity` exits non-zero unless `status` is `verified`. `--allow-unverified` exits 0 when the recording has no print, and still exits non-zero when the check fails.

## Commands

```bash
midthread check <threads> [--overlay overlay.json]
midthread cut <threads> -o cuts.jsonl --shadow [--own own.jsonl]
midthread parity --port <module:factory> --recorded <recorded.json> [--mode replay]
midthread leakscan requests.jsonl --cuts cuts.jsonl
midthread tally outcomes.jsonl --cuts cuts.jsonl
```

Run these. Do not reimplement them.
