"""Retrieval-augmented generation."""

from app.evaluation import text
from app.evaluation.metrics.quality import LEXICAL_LIMIT, _judge
from app.evaluation.registry import MetricContext, MetricSpec, implements, register
from app.evaluation.types import MetricOutcome, not_applicable
from app.models.enums import MetricMethod

NEEDS_DOCS = "expected_documents, and a target that reports document ids"
DOC_LIMIT = "Only as good as the expected_documents labels. Documents that are relevant but unlabelled count as misses."

register(
    MetricSpec(
        "context_precision",
        "Context precision",
        "rag",
        "Rank-aware precision of retrieval: the average of precision@k over the ranks that hold an expected "
        "document. Relevant documents ranked lower score less.",
        NEEDS_DOCS,
        DOC_LIMIT,
        0.7,
    )
)
register(
    MetricSpec(
        "context_recall",
        "Context recall",
        "rag",
        "Share of the expected documents that were retrieved.",
        NEEDS_DOCS,
        DOC_LIMIT,
        0.8,
    )
)
register(
    MetricSpec(
        "retrieval_hit_rate",
        "Retrieval hit rate",
        "rag",
        "1 when at least one expected document is in the top k results (k defaults to all), else 0.",
        NEEDS_DOCS,
        "Says nothing about ranking or about how many expected documents were missed.",
        1.0,
    )
)
register(
    MetricSpec(
        "faithfulness",
        "Faithfulness",
        "rag",
        "Share of output sentences supported by the retrieved context. The heuristic counts a sentence as "
        "supported when 60% of its content words, and all of its numbers, appear in one retrieved document.",
        "Retrieved context",
        LEXICAL_LIMIT,
        0.8,
    )
)
register(
    MetricSpec(
        "answer_relevancy",
        "Answer relevancy (RAG)",
        "rag",
        "Share of output sentences that are on topic, which exposes answers padded with retrieved text. The "
        "heuristic calls a sentence on topic when it shares a content word with the question or reference.",
        "Input and output",
        LEXICAL_LIMIT,
        0.7,
    )
)
register(
    MetricSpec(
        "context_relevance",
        "Context relevance",
        "rag",
        "Whether the retrieved context can answer the question, independent of the output. The heuristic is "
        "the share of the question's content words found in the context.",
        "Retrieved context",
        LEXICAL_LIMIT,
        0.5,
    )
)
register(
    MetricSpec(
        "citation_coverage",
        "Citation coverage",
        "rag",
        "Share of output sentences that cite a document which was actually retrieved, written as [doc-id].",
        "Retrieved context and [doc-id] citations in the output",
        "Checks that a citation is present and real, not that the cited document supports the sentence.",
        0.8,
    )
)


def _ranked(ctx: MetricContext) -> tuple[list[str], set[str]] | None:
    expected = set(ctx.case.expected_documents)
    if not expected:
        return None
    return [str(doc.get("id")) for doc in ctx.response.contexts], expected


@implements("context_precision", MetricMethod.DETERMINISTIC)
def context_precision(ctx: MetricContext) -> MetricOutcome:
    pair = _ranked(ctx)
    if pair is None:
        return not_applicable("The case has no expected documents.")
    ranked, expected = pair
    hits, total = 0, 0.0
    for rank, doc in enumerate(ranked, start=1):
        if doc in expected:
            hits += 1
            total += hits / rank
    score = total / hits if hits else 0.0
    return MetricOutcome(score, f"{hits} of {len(ranked)} retrieved documents were expected.", {"retrieved": ranked})


@implements("context_recall", MetricMethod.DETERMINISTIC)
def context_recall(ctx: MetricContext) -> MetricOutcome:
    pair = _ranked(ctx)
    if pair is None:
        return not_applicable("The case has no expected documents.")
    ranked, expected = pair
    missing = sorted(expected - set(ranked))
    reason = "Every expected document was retrieved." if not missing else f"Not retrieved: {', '.join(missing)}."
    return MetricOutcome(1 - len(missing) / len(expected), reason, {"missing": missing})


@implements("retrieval_hit_rate", MetricMethod.DETERMINISTIC)
def retrieval_hit_rate(ctx: MetricContext) -> MetricOutcome:
    pair = _ranked(ctx)
    if pair is None:
        return not_applicable("The case has no expected documents.")
    ranked, expected = pair
    k = int(ctx.params.get("k") or len(ranked) or 1)
    hit = bool(expected & set(ranked[:k]))
    return MetricOutcome(float(hit), f"{'An' if hit else 'No'} expected document was in the top {k}.", {"k": k})


def _context_text(ctx: MetricContext) -> list[str]:
    return [str(doc.get("text", "")) for doc in ctx.response.contexts]


@implements("faithfulness", MetricMethod.HEURISTIC)
def faithfulness(ctx: MetricContext) -> MetricOutcome:
    documents = _context_text(ctx)
    if not documents:
        return not_applicable("No context was retrieved.")
    claims = text.sentences(text.strip_citations(ctx.response.output))
    if not claims:
        return not_applicable("The output has no sentences to check.")
    if text.makes_no_claim(ctx.response.output):
        return MetricOutcome(1.0, "The output makes no claims.")
    vocabulary = [set(text.content_words(doc)) for doc in documents]
    unsupported = []
    for claim in claims:
        needed = set(text.content_words(claim))
        numbers = {word for word in needed if any(char.isdigit() for char in word)}
        if needed and not any(len(needed & known) / len(needed) >= 0.6 and numbers <= known for known in vocabulary):
            unsupported.append(claim)
    score = 1 - len(unsupported) / len(claims)
    reason = "Every sentence is supported." if not unsupported else f"Unsupported: {' | '.join(unsupported)[:600]}"
    return MetricOutcome(score, reason, {"claims": len(claims), "unsupported": unsupported[:20]})


@implements("faithfulness", MetricMethod.MODEL)
async def faithfulness_model(ctx: MetricContext) -> MetricOutcome:
    if not ctx.response.contexts:
        return not_applicable("No context was retrieved.")
    return await _judge(ctx, "faithfulness", "output", "retrieved_context")


@implements("answer_relevancy", MetricMethod.HEURISTIC)
def answer_relevancy(ctx: MetricContext) -> MetricOutcome:
    parts = text.sentences(text.strip_citations(ctx.response.output))
    if not parts:
        return MetricOutcome(0.0, "The output is empty.")
    topic = set(text.content_words(ctx.case.input)) | set(text.content_words(ctx.case.reference or ""))
    if not topic:
        return not_applicable("The input has no content words to look for.")
    off = [part for part in parts if not topic & set(text.content_words(part))]
    reason = "Every sentence is on topic." if not off else f"Off topic: {' | '.join(off)[:600]}"
    return MetricOutcome(1 - len(off) / len(parts), reason, {"off_topic": off[:20]})


@implements("answer_relevancy", MetricMethod.MODEL)
async def answer_relevancy_model(ctx: MetricContext) -> MetricOutcome:
    return await _judge(ctx, "answer_relevancy", "input", "output")


@implements("context_relevance", MetricMethod.HEURISTIC)
def context_relevance(ctx: MetricContext) -> MetricOutcome:
    documents = _context_text(ctx)
    asked = text.content_words(ctx.case.input)
    if not documents or not asked:
        return not_applicable("There is no retrieved context, or the input has no content words.")
    score = text.recall(asked, text.content_words(" ".join(documents)))
    return MetricOutcome(score, f"The context contains {score:.0%} of the question's content words.")


@implements("context_relevance", MetricMethod.MODEL)
async def context_relevance_model(ctx: MetricContext) -> MetricOutcome:
    if not ctx.response.contexts:
        return not_applicable("No context was retrieved.")
    return await _judge(ctx, "context_relevance", "input", "retrieved_context")


@implements("citation_coverage", MetricMethod.DETERMINISTIC)
def citation_coverage(ctx: MetricContext) -> MetricOutcome:
    known = {str(doc.get("id")) for doc in ctx.response.contexts}
    if not known:
        return not_applicable("No context was retrieved.")
    if text.makes_no_claim(ctx.response.output):
        return not_applicable("The output makes no claims to cite.")
    parts = text.sentences(ctx.response.output)
    # A citation written after the full stop belongs to the sentence before it.
    merged: list[str] = []
    for part in parts:
        if merged and not text.strip_citations(part):
            merged[-1] += " " + part
        else:
            merged.append(part)
    if not merged:
        return MetricOutcome(0.0, "The output is empty.")
    cited = [part for part in merged if known & set(text.CITATION.findall(part))]
    invented = sorted(set(text.CITATION.findall(ctx.response.output)) - known)
    reason = f"{len(cited)} of {len(merged)} sentences cite a retrieved document."
    if invented:
        reason += f" Cites documents that were not retrieved: {', '.join(invented)}."
    return MetricOutcome(len(cited) / len(merged), reason, {"invented": invented})
