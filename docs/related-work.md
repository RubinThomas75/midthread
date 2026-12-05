# Related work

Nothing in this repository is taken from another eval toolkit: not code, not file formats, and not terms. The notes below are prior art only.

Pinned histories and instance-level questions show up in MultiChallenge (arXiv:2501.17399), which grades the next reply after a fixed history, and in MT-Eval (arXiv:2401.16745), which compares a gold history with a self-generated one. Laban et al. (2025) trace a lot of multi-turn degradation to an early wrong assumption that later turns never recover from.

Other systems seed state in their own way. τ-bench resets a database and grades a state hash. Rasa end-to-end tests can pre-fill slots. n8n's eval notes describe inline and replay thread seeds. Pinecall goldens can start mid-call.

Several eval frameworks already carry a transcript. promptfoo can simulate a user and, in a stateful session, send only the latest message. DeepEval can place `ConversationalGolden` turns into a transcript and hand the trailing user turn to a callback. openevals runs a multi-turn simulation over a thread id. Ragas has a multi-turn sample. Inspect AI accepts chat messages. OpenAI graders take templated messages. Braintrust scores turns and traces.

Harbor is an agent harness with trajectory loading, used by some teams as their eval runner. midthread does not export Harbor tasks. A later adapter can sit on the port.

LangChain publishes an eval-engineering skill. It was not used here.

CStack and Understando interview a product owner and author evals. midthread does not depend on either, does not hand work to either, and does not share a format or a vocabulary with either.

The gap this package is for is narrower than "conversation evals" in general. It is the combination of three things: one annotated thread cut into pinned-prefix cases across stem kinds, plus arcs; staging through the app's own write path with a parity check against a recorded production context print, including fixtures that must fail; and a leak-scanned bridge into whatever judges the project already runs.
