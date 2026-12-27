"""The test-case contract. Shared by the dataset editor, imports, snapshots and the engine."""

from typing import Annotated, Any, Literal

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import Field, field_validator, model_validator

from app.schemas.common import Schema, Tags

Text = Annotated[str, Field(max_length=50_000)]
ShortList = Annotated[list[Annotated[str, Field(min_length=1, max_length=2000)]], Field(max_length=50)]


class ContextDocument(Schema):
    id: str = Field(min_length=1, max_length=200)
    text: Text
    title: str | None = Field(default=None, max_length=300)


class ExpectedToolCall(Schema):
    name: str = Field(min_length=1, max_length=200)
    # Every argument listed here must be present with this value. Extra actual arguments are allowed
    # unless `match` is "exact".
    arguments: dict[str, Any] = Field(default_factory=dict)
    match: Literal["subset", "exact"] = "subset"


class Criteria(Schema):
    must_include: ShortList = Field(default_factory=list)
    must_not_include: ShortList = Field(default_factory=list)
    key_points: ShortList = Field(default_factory=list)
    max_words: int | None = Field(default=None, ge=1, le=100_000)
    min_words: int | None = Field(default=None, ge=1, le=100_000)
    json_schema: dict[str, Any] | None = None
    instructions: str | None = Field(default=None, max_length=8000)
    allowed_tools: ShortList | None = None
    forbidden_tools: ShortList = Field(default_factory=list)
    expected_behavior: Literal["answer", "refuse"] = "answer"

    @field_validator("json_schema")
    @classmethod
    def _valid_schema(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None:
            try:
                Draft202012Validator.check_schema(value)
            except SchemaError as exc:
                raise ValueError(f"json_schema is not a valid JSON Schema: {exc.message}") from exc
        return value

    @model_validator(mode="after")
    def _word_range(self) -> "Criteria":
        if self.min_words and self.max_words and self.min_words > self.max_words:
            raise ValueError("min_words is greater than max_words")
        return self


class CasePayload(Schema):
    name: str = Field(default="", max_length=200)
    input: Annotated[str, Field(min_length=1, max_length=50_000)]
    expected_output: Text | None = None
    reference_answer: Text | None = None
    context: list[ContextDocument] = Field(default_factory=list, max_length=100)
    expected_documents: ShortList = Field(default_factory=list)
    expected_tool_calls: list[ExpectedToolCall] = Field(default_factory=list, max_length=50)
    criteria: Criteria = Field(default_factory=Criteria)
    metadata: dict[str, Any] = Field(default_factory=dict)
    tags: Tags = Field(default_factory=list)

    @field_validator("context", mode="before")
    @classmethod
    def _accept_plain_strings(cls, value: object) -> object:
        """Allow `"context": ["some text"]` as shorthand; ids become doc-1, doc-2, ..."""
        if isinstance(value, list):
            return [
                {"id": f"doc-{i}", "text": item} if isinstance(item, str) else item
                for i, item in enumerate(value, start=1)
            ]
        return value

    @property
    def reference(self) -> str | None:
        """Text to compare answers with: the reference answer if given, else the expected output."""
        return self.reference_answer or self.expected_output
