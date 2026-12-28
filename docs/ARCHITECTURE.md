# Core architecture

Core compiles a mission before calling a calculation. The engine knows about Python contracts and explicit references. All Earth geometry, time conventions and sample interpretation live in the two built-in packages.

```mermaid
flowchart LR
  YAML[Mission YAML] --> Loader[Safe loader and Mission schema]
  Loader --> Compiler[Resolve versions, validate ports, sort graph]
  Registry[Trusted local registry] --> Compiler
  Compiler --> Execution[Sequential execution]
  Execution --> Result[JSON and provenance]
```

The unreleased Studio layer adds a separate authoring document for editable scenarios. Its local service and CLI translate saved analyses into ordinary missions and explicitly register the Studio packages. Its browser consumes the resulting geometry and evidence. The optional numerical dependencies, local library and model conventions are described in the [Studio guide](STUDIO.md).

## Mission format 1

`Mission.model_json_schema()` exposes the structural JSON Schema. Package descriptions provide the schemas for referenced input values, parameters and outputs. Validation through the registry checks bindings and semantic rules that a static schema cannot express.

| Field | Meaning |
| --- | --- |
| `schema_version`, `id`, `description` | Quoted version string `"1"`, local identifier and study description |
| `inputs` | Named literal JSON-compatible objects. Each has at least one consuming port |
| `steps.<name>.package`, `version` | Explicit package identifier and exact installed version string |
| `steps.<name>.inputs` | Each named port binds to one `inputs.<name>` or `steps.<name>` reference |
| `steps.<name>.parameters` | Package-specific object. The empty default suits a parameterless package |

Local names start with a lowercase ASCII letter and may also contain digits, underscores and hyphens. The input format supports UTF-8 YAML mappings, sequences, strings and JSON-form numeric, boolean and null scalars. Quote version strings. UTC time tags remain strings. Duplicate keys, explicit tags, anchors, aliases, non-string keys and multiple documents are errors. Input size is limited to 4 MiB and nesting to 64 levels. Every step's result goes to stdout as part of one JSON document. Output redirection belongs to the caller.

## Compilation and execution

1. Resolve all package identifiers and exact versions in the caller's registry.
2. Validate parameters, port names, literal input contracts and referenced steps. For an upstream binding, require identity of the producing output class and the consuming port class. A unit or frame conversion requires an explicit capability.
3. Use Python's topological sorter. Sort each simultaneously ready group by step name. Reject cycles before execution. Listing the summary first in the example exercises forward references.
4. Validate the assembled arguments, call the trusted function once, verify its declared output type and data, and pass data to consumers. Cross-port constraints involving an upstream value become checkable when the value exists.
5. Return the engineering outputs, plan, bindings, parameter values, input hashes, package versions, assumptions and evidence references. Resolve evidence paths relative to the matching source distribution or checkout. Environment versions occupy a separate object. The envelope carries no clock readings, random identifiers or absolute paths.

The SDK raises `MissionError` with code, location and message. CLI mission, registry and filesystem failures produce one JSON error on stderr and exit 1. Argument syntax errors follow argparse conventions and exit 2. A failed run returns no partial success document. Third-party code can still cause external side effects.

## Reproducibility and trust

SHA-256 covers sorted-key, compact, ASCII-escaped UTF-8 JSON of the parsed mission and each named literal input. YAML comments and mapping order are immaterial. A written integer and float can have different hashes. Archive the mission, source revision, distribution artifacts, dependency versions and external dataset licenses with a study. A version string alone cannot identify locally edited code. Floating-point results can vary with the platform math library.

The CLI registers only the shipped capabilities. In the SDK the host explicitly imports and registers trusted code. Packages run with the host user's privileges and can access files, networks and process state. Input data cannot specify an import, subprocess or installation command. Use a separately restricted environment if evaluating unfamiliar code. Large inputs and graphs consume memory. All samples and intermediate outputs are held in process.

The registry permits one installed version per identifier. Each invocation produces one structured output object. Named multi-output routing, persisted plans, separate processes and synchronized clocks require future evidence of need. Adapters can introduce additional domains without changing the compiler.

## Development implementation fingerprint

New results include `environment.theatryx_python_sha256`. This is the canonical JSON hash of the mapping of package-relative Python filenames to their file SHA-256 values in the installed Core and Studio module directories. It is calculated once per process. Restart after source changes. It identifies those source bytes, including line endings. This field does not identify third-party packages, data, web assets or a complete wheel. Preserve the source revision, original distribution digest, external package versions and input datasets for replay.
