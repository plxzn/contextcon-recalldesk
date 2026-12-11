# Limitations, failures and what we would do next

Published because a benchmark without its failures is marketing.

## 1. The reference model is not a reasoning model

`ReferenceModel` ranks and copies; it does not paraphrase, translate or plan. Consequences:

* it answers in the language of the evidence (English runbooks), so a Korean ticket gets an
  English reply - a real agent would translate (the prompts ask for the ticket's language and
  the OpenAI-compatible path does it).
* a free-form ticket whose words do not overlap a runbook escalates even when the runbook would
  cover it. With a real LLM the same context usually resolves; the repo supports that path with
  three environment variables, and we did not publish numbers for it because we did not have a
  paid key and would not publish unmeasured claims.

## 2. Korean retrieval is the weak spot

Korean tickets have no lexical overlap with English runbooks; the hybrid retriever relies on the
embedding side. T-1036/T-1038/T-1039 (Korean) escalated in most runs even though the English
ticket with the same error code resolved. Where a Korean ticket shared an identifier
(`E-4012`, `missing_attribute: email`, `INV-`) reuse worked across languages - which is the
argument for storing codes in memory.

## 3. Memory poisoning is real, and we caused it once

First version: reuse triggered whenever the best memory scored above 0.45. By pass 3 the desk
was reusing a certificate fix for firewall tickets; quality fell from 75 to **14/100** while
tokens fell to 806 - the cheapest, worst runs of the project. Fix: reuse needs an identifier
match (error code, model, SAML code) or confidence ≥ 0.70, and the curator no longer stores a
second memory for a cause it already knows. After the fix, quality stays at 73-75 across passes.

We kept this in the repo history and in `docs/RESULTS.md` because it is the honest answer to
"what goes wrong with shared memory".

## 4. Reuse is conservative, so it fires less than it could

14 of 84 Meko runs took the 2-step reuse path (all ING and SSO - the families whose tickets
carry an error code). The other repeats re-derive the fix from the runbook: correct, but the
same 3 steps as the baseline. A real model with semantic matching would fire more often; we
preferred a rule we could explain over one we could not.

## 5. Quality is a rubric, not a human panel

Action recall, route, grounding and safety are checkable but coarse: an answer that says the
right steps in a confusing order scores the same as a clean one. A human review of 42 answers
would be better and is the obvious next step.

## 6. Environment: local Meko, not the Cloud deployment

The published run is the open-source build on one machine (SQLite + sqlite-vec). Meko Cloud
serves the same datapack from YugabyteDB; the client speaks the same MCP, and `MEKO_URL` /
`MEKO_TOKEN` switch it, but we did not measure the Cloud path, so we do not claim its numbers.
The local engine also crashed under sustained load; the runner detects and recovers, and the
recovery is visible in the tool counts.

## 7. What we would build next

1. Run the same benchmark against a real model (GPT-class and a small local one) and publish the
   spread - the interesting question is how much of the token win survives a model that can
   also read the corpus well.
2. Semantic (not identifier-only) reuse, with a contradiction check before reuse.
3. Promote-on-approval through the Meko UI with real reviewers, and measure how much human time
   the collective memory saves per week.
4. A second datapack per regulated customer, to show access separation without losing the
   shared learnings.
