"""Lightweight, regex/text-based parsing of individual .java source files.

Deliberately avoids any real Java parser/AST library, per HLD.md's
requirement to keep the Project Reader dependency-light. Parsing is
heuristic: it is tuned for straightforward, single-top-level-type files
(exactly what payment-management-service contains) and is resilient by
design — a file that doesn't match the expected shape simply yields empty
fields (or is skipped entirely), never an exception that aborts the run.

This module only ever reads file contents; it never writes anything.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from models.project_context import Endpoint

# ---------------------------------------------------------------------------
# Regex building blocks
# ---------------------------------------------------------------------------

_PACKAGE_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)
_TYPE_RE = re.compile(r"\b(class|interface|enum)\s+(\w+)")
_ANNOTATION_LINE_RE = re.compile(r"^\s*@(\w+)(\([^)]*\))?\s*$")

_LINE_COMMENT_RE = re.compile(r"//.*")
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)

# Tolerates one level of nested parentheses inside a parameter list, e.g.
# method(@PathVariable("id") String id) — needed because Spring MVC
# parameter annotations commonly carry their own (...) arguments.
_NESTED_PARENS_GROUP = r"\(((?:[^()]|\([^()]*\))*)\)"

_TYPE_TOKEN = r"[A-Za-z_][\w<>\[\],.]*"

_METHOD_RE = re.compile(
    r"(?:@\w+(?:\((?:[^()]|\([^()]*\))*\))?\s*)*"  # optional leading annotations
    r"(?:(public|private|protected)\s+)?"  # optional visibility modifier
    r"(?:static\s+)?(?:final\s+)?"  # optional modifiers
    r"(?!new\b)"  # guard against "new Foo(...)" object-creation expressions
    rf"\b({_TYPE_TOKEN})\s+"  # return type; \b so scanning can't restart mid-word (e.g. "ew" inside "new")
    r"(\w+)\s*"  # method name
    rf"{_NESTED_PARENS_GROUP}\s*"  # parameter list
    r"(?:throws\s+[\w.,\s]+)?\s*"
    r"[{;]"  # method body opens, or interface method ends with ';'
)

_FIELD_RE = re.compile(
    rf"\b(private|protected|public)\s+(?:final\s+)?\b({_TYPE_TOKEN})\s+(\w+)\s*;"
)

_ENUM_BODY_RE = re.compile(r"enum\s+\w+\s*\{([^}]*)\}")

_MAPPING_TO_HTTP = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "DeleteMapping": "DELETE",
    "PatchMapping": "PATCH",
}

_ENDPOINT_RE = re.compile(
    r"@(GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping|RequestMapping)"
    r"\(([^)]*)\)\s*"
    r"(?:public\s+)?"
    rf"({_TYPE_TOKEN})\s+"
    r"(\w+)\s*"
    rf"{_NESTED_PARENS_GROUP}"
)

_REQUEST_BODY_RE = re.compile(rf"@RequestBody\s+({_TYPE_TOKEN})")
_QUOTED_STRING_RE = re.compile(r'"([^"]*)"')


@dataclass
class JavaFileInfo:
    """Everything extracted from a single .java file."""

    package: str = ""
    class_name: str = ""
    kind: str = "class"
    annotations: List[str] = field(default_factory=list)
    methods: List[str] = field(default_factory=list)
    fields: List[str] = field(default_factory=list)
    enum_values: List[str] = field(default_factory=list)
    endpoints: List[Endpoint] = field(default_factory=list)


def _strip_comments(text: str) -> str:
    text = _BLOCK_COMMENT_RE.sub(" ", text)
    text = _LINE_COMMENT_RE.sub("", text)
    return text


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _extract_annotations(lines: List[str], type_line_index: int) -> List[str]:
    """Walk upward from the class/interface/enum declaration line, collecting
    consecutive `@Annotation` lines directly above it."""
    annotations: List[str] = []
    i = type_line_index - 1
    while i >= 0:
        match = _ANNOTATION_LINE_RE.match(lines[i])
        if not match:
            break
        annotations.insert(0, match.group(1))
        i -= 1
    return annotations


def _extract_methods(normalized: str, class_name: str) -> List[str]:
    methods: List[str] = []
    for match in _METHOD_RE.finditer(normalized):
        _, return_type, name, params = match.groups()
        if name == class_name:
            continue  # constructor-shaped match; not a real method
        signature = f"{return_type} {name}({params.strip()})"
        methods.append(re.sub(r"\s+", " ", signature).strip())
    return methods


def _extract_fields(normalized: str) -> List[str]:
    fields: List[str] = []
    for match in _FIELD_RE.finditer(normalized):
        modifier, field_type, name = match.groups()
        fields.append(f"{modifier} {field_type} {name}")
    return fields


def _extract_enum_values(normalized: str) -> List[str]:
    match = _ENUM_BODY_RE.search(normalized)
    if not match:
        return []
    values: List[str] = []
    for token in match.group(1).split(","):
        token = token.strip().rstrip(";").strip()
        if token and re.match(r"^[A-Z][A-Z0-9_]*$", token):
            values.append(token)
    return values


def _extract_endpoints(normalized: str) -> List[Endpoint]:
    endpoints: List[Endpoint] = []
    for match in _ENDPOINT_RE.finditer(normalized):
        annotation, args, return_type, method_name, params = match.groups()
        http_method = _MAPPING_TO_HTTP.get(annotation, "REQUEST")
        path_match = _QUOTED_STRING_RE.search(args)
        path = path_match.group(1) if path_match else ""
        request_match = _REQUEST_BODY_RE.search(params)
        request_type = request_match.group(1) if request_match else None
        endpoints.append(
            Endpoint(
                http_method=http_method,
                path=path,
                request_type=request_type,
                response_type=return_type.strip(),
                method_name=method_name,
            )
        )
    return endpoints


def parse_java_file(path: Path) -> Optional[JavaFileInfo]:
    """Parse a single .java file.

    Returns None if the file can't be read, or doesn't contain a
    recognisable top-level class/interface/enum declaration — callers are
    expected to skip such files gracefully. Never raises.
    """
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None

    text = _strip_comments(raw_text)

    package_match = _PACKAGE_RE.search(text)
    package = package_match.group(1) if package_match else ""

    type_match = _TYPE_RE.search(text)
    if not type_match:
        return None
    kind, class_name = type_match.groups()

    lines = text.splitlines()
    type_line_index = next(
        (i for i, line in enumerate(lines) if type_match.group(0) in line),
        len(lines),
    )
    annotations = _extract_annotations(lines, type_line_index)

    normalized = _normalize_whitespace(text)

    info = JavaFileInfo(
        package=package,
        class_name=class_name,
        kind=kind,
        annotations=annotations,
    )

    if kind == "enum":
        info.enum_values = _extract_enum_values(normalized)
    else:
        info.fields = _extract_fields(normalized)
        info.methods = _extract_methods(normalized, class_name)

    info.endpoints = _extract_endpoints(normalized)

    return info
