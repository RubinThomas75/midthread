---
name: midthread
description: >
  Create pinned-prefix conversation evals (cuts) and whole-conversation evals
  (arcs) for an app that already has a judge. Use when asked to add conversation
  evals, pin earlier turns, stage a stem through the app, check parity against
  recorded context, or bridge probes into an existing judge.
---

# midthread

midthread creates conversation evals. It does not run the app and it does not judge the product. The host runs. The host's judges grade. Do not add a compare step, a tune step, or a hill-climb.

The package makes no model calls. Do not add one. Do not invent a judge. Use the judge the project already has. The reference judge under `midthread.reference` is for this repo's tests and examples only.

## Refuse

Do not write exemplar assistant text, `given_state`, or exemplar labels. Those come from a human, or from a reviewed production or dogfood thread.

You may draft a user brief, user events, probes, and bent stems.

Do not add a harness exporter in this package. The port is harness-agnostic so a later adapter can sit on it.

## Steps

1. Find the app's chat write path and where a thread is stored. Pick a staging mode: `replay` (default), `snapshot`, or `direct`. `direct` is low fidelity and must be labelled.
2. Implement a port against `midthread.port.Port`. Replay stubs the model and pushes earlier events through the real write path, then settles. Copy the shape of `examples/toy` or `examples/sage`, whichever is closer to the app.
3. Run:

   ```bash
   midthread parity --port <module:factory> --recorded <recorded.json> --mode replay
   ```

   Pass means a round trip, a stable repeat, reach rules, and both negative fixtures flagged. If the app has no recorded context print, stop and record status `unverified` with the reason. Do not treat a self-check as parity.
4. With the owner, pick source threads. Write `*.thread.json` (`midthread/thread@1`). Every cue needs a `why`. Every family needs a foil and a vaulted cue. Paraphrases stay in one pool.
5. Write probes and reply foils. Run:

   ```bash
   midthread check <threads> --overlay <overlay.json>
   ```
6. Run:

   ```bash
   midthread cut <threads> -o cuts.jsonl --shadow
   ```
7. Write a host binding from bridge records to the existing judge. Keep that judge's own payload scoping. Run:

   ```bash
   midthread leakscan requests.jsonl --cuts cuts.jsonl
   ```
8. After the host has graded, run:

   ```bash
   midthread tally outcomes.jsonl --cuts cuts.jsonl
   ```

   Stop.

Cutting, parity, the leak scan, and the tally are the CLI. Do not reimplement them in prose or in a new script. Read `midthread --help` and the README for the file format.
