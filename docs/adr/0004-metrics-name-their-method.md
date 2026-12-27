# 4. Metrics name their method

**Decision.** One metric can be scored by an exact rule, a heuristic or a judge model. The method is stored with each score
and shown beside it. Scores from different methods are never compared. Missing data gives “not scored”, not 0.

**Why.** “Correctness 0.8” from word overlap and from a model are different claims. Hiding that would make the platform
look better and be less useful. Rules and heuristics also let the product work offline and free of charge.

**Cost.** More concepts on the screen. Heuristics are weak for free text, and the app says so.
