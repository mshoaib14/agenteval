# 6. An offline reference agent

**Decision.** The product includes a small rule-based agent that searches documents, picks tools and answers. The demo data
is produced by really running the evaluation engine on it.

**Why.** People can try everything without an account elsewhere, tests are repeatable, and no result in the demo is made
up: each one comes from the same code that scores a real application.

**Cost.** It is not a language model, so its scores say nothing about one. The interface labels it, and its latency and
cost are marked as simulated.
