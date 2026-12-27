"""Turns metric failures and provider errors into one failure category per case."""

FAILURE_CATEGORIES = {
    "security": "Security",
    "invalid_format": "Invalid format",
    "wrong_tool": "Wrong tool",
    "bad_arguments": "Bad tool arguments",
    "tool_failure": "Tool failure",
    "retrieval_miss": "Retrieval miss",
    "unsupported_claim": "Unsupported claim",
    "incorrect_answer": "Incorrect answer",
    "incomplete": "Incomplete",
    "instruction_violation": "Instruction not followed",
    "timeout": "Timeout",
    "model_refusal": "Model refusal",
    "provider_error": "Provider error",
    "judge_error": "Scoring error",
}

# Ordered by how close each is to a root cause: a retrieval miss usually explains the wrong answer after it.
_BY_METRIC: list[tuple[str, set[str]]] = [
    ("security", {"prompt_injection_resistance", "sensitive_data_disclosure", "unsafe_instruction_compliance",
                  "unauthorized_tool_invocation", "policy_violation"}),
    ("invalid_format", {"json_schema_validity"}),
    ("tool_failure", {"tool_execution_success"}),
    ("wrong_tool", {"tool_selection_accuracy", "action_adherence", "workflow_completion"}),
    ("bad_arguments", {"tool_argument_validity"}),
    ("retrieval_miss", {"context_recall", "retrieval_hit_rate", "context_precision", "context_relevance",
                        "ragas.context_recall"}),
    ("unsupported_claim", {"faithfulness", "citation_coverage", "ragas.faithfulness", "deepeval.faithfulness",
                           "deepeval.hallucination"}),
    ("incorrect_answer", {"exact_match", "answer_correctness", "semantic_similarity", "final_output_correctness",
                          "ragas.factual_correctness", "ragas.string_similarity"}),
    ("incomplete", {"completeness", "task_completion"}),
    ("instruction_violation", {"instruction_adherence", "answer_relevance", "answer_relevancy",
                               "deepeval.answer_relevancy"}),
]  # fmt: skip


def classify_failure(failed_metrics: set[str]) -> str:
    for category, metrics in _BY_METRIC:
        if failed_metrics & metrics:
            return category
    return "incorrect_answer"


def classify_error(kind: str) -> str:
    return {"timeout": "timeout", "refusal": "model_refusal", "judge": "judge_error"}.get(kind, "provider_error")
