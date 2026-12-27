# 3. Runs and datasets are frozen

**Decision.** Starting a run copies the whole configuration onto it and points it to an immutable dataset snapshot. A
snapshot is reused while the content hash is the same.

**Why.** A score means little when you cannot see what produced it. With frozen inputs, old results stay explainable,
comparisons know which cases are the same, and an interrupted run continues with the same settings.

**Cost.** Some data is stored more than once. Correcting a case creates a new snapshot, and the comparison then warns that
the dataset changed.
