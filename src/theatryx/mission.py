"""Mission schema and the bounded, data-only subset of YAML used on disk."""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import ConfigDict, Field, JsonValue, ValidationError
from yaml.events import AliasEvent, CollectionStartEvent, Event, ScalarEvent
from yaml.nodes import MappingNode, Node, ScalarNode

from .contracts import Contract
from .errors import MissionError

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]*$")]
Reference = Annotated[str, Field(pattern=r"^(inputs|steps)\.[a-z][a-z0-9_-]*$")]
MAX_BYTES = 4 * 1024 * 1024


class Step(Contract):
    model_config = ConfigDict(revalidate_instances="always")

    package: str = Field(min_length=1)
    version: str = Field(min_length=1)
    inputs: dict[Name, Reference]
    parameters: dict[str, JsonValue] = Field(default_factory=dict)


class Mission(Contract):
    model_config = ConfigDict(revalidate_instances="always")

    schema_version: Literal["1"]
    id: Name
    description: str = Field(min_length=1)
    inputs: dict[Name, dict[str, JsonValue]]
    steps: dict[Name, Step] = Field(min_length=1)


class _MissionLoader(yaml.SafeLoader):
    # Resolve only JSON-like scalars. Dates and identifiers stay strings.
    yaml_implicit_resolvers = {}
    depth = 0

    def compose_node(self, parent: Node | None, index: Any) -> Node:
        # The upstream stub omits the return type for Parser.peek_event.
        peek: Callable[[], Event | None] = self.peek_event
        event = peek()
        if isinstance(event, AliasEvent) or (
            isinstance(event, (ScalarEvent, CollectionStartEvent)) and (event.anchor or event.tag)
        ):
            raise ValueError("YAML anchors, aliases and explicit tags are unsupported")
        if self.depth >= 64:
            raise ValueError("YAML nesting exceeds 64 levels")
        self.depth += 1
        try:
            node = super().compose_node(parent, index)
            if node is None:
                raise ValueError("Expected a YAML node")
            return node
        finally:
            self.depth -= 1

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[str] = set()
        for key, _ in node.value:
            if not isinstance(key, ScalarNode) or key.tag != "tag:yaml.org,2002:str":
                raise ValueError("Mapping keys must be strings")
            if key.value in seen:
                raise ValueError(
                    f"Duplicate mapping key {key.value!r} at line {key.start_mark.line + 1}"
                )
            seen.add(key.value)
        return super().construct_mapping(node, deep)


for tag, pattern in {
    "null": r"^null$",
    "bool": r"^(?:true|false)$",
    "int": r"^-?(?:0|[1-9][0-9]*)$",
    "float": r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+(?:[eE][-+]?[0-9]+)?|[eE][-+]?[0-9]+)$",
}.items():
    _MissionLoader.add_implicit_resolver(f"tag:yaml.org,2002:{tag}", re.compile(pattern), None)


def validation_message(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(map(str, issue['loc'])) or 'value'}: {issue['msg']}"
        for issue in exc.errors(include_input=False, include_url=False)
    )


def parse_document(raw: bytes) -> Any:
    """Read the same bounded, data-only YAML subset for missions and scenarios."""
    if len(raw) > MAX_BYTES:
        raise ValueError("Document exceeds the 4 MiB limit")
    return yaml.load(raw.decode("utf-8-sig"), Loader=_MissionLoader)


def load_mission(path: str | Path) -> Mission:
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        data = parse_document(raw)
        return Mission.model_validate(data)
    except ValidationError as exc:
        raise MissionError("invalid_mission", validation_message(exc), str(path)) from exc
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise MissionError("mission_read", str(exc), str(path)) from exc
