"""Pydantic data models for ProjectContext.

Field set and structure follow HLD.md section 5.1 exactly. These models are
pure data containers — no I/O, no LLM calls, no evaluation logic lives here.
"""

from __future__ import annotations

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

ClassKind = Literal["class", "interface", "enum"]


class Endpoint(BaseModel):
    """A single REST endpoint exposed by a controller method."""

    http_method: str
    path: str
    request_type: Optional[str] = None
    response_type: Optional[str] = None
    method_name: Optional[str] = None


class JavaClassInfo(BaseModel):
    """Structural summary of a single Java class / interface / enum.

    `summary` holds different content depending on the kind of class it
    describes: method signatures for services/controllers/repositories/
    clients/gateways/tests, field declarations for entities/DTOs, or enum
    constant names for enums.
    """

    class_name: str
    package: str
    file_path: str
    type: ClassKind
    annotations: List[str] = Field(default_factory=list)
    summary: List[str] = Field(default_factory=list)


class ControllerInfo(JavaClassInfo):
    """A JavaClassInfo specialised for REST controllers, adding endpoints."""

    endpoints: List[Endpoint] = Field(default_factory=list)


class PackageInfo(BaseModel):
    """Summary of a single Java package and the classes it contains."""

    name: str
    class_count: int
    classes: List[str] = Field(default_factory=list)


class DependencyInfo(BaseModel):
    """A single Maven <dependency> entry from pom.xml."""

    group_id: Optional[str] = None
    artifact_id: Optional[str] = None
    version: Optional[str] = None
    scope: Optional[str] = None


class PomInfo(BaseModel):
    """Parsed contents of pom.xml, including a resolved Spring Boot version.

    `spring_boot_version` must be resolved even when the module's own
    pom.xml does not pin it directly (e.g. inherited from a parent
    aggregator's BOM import) — it must never be reported as absent purely
    because the module pom.xml itself has no explicit version string.
    """

    group_id: Optional[str] = None
    artifact_id: Optional[str] = None
    version: Optional[str] = None
    parent_group_id: Optional[str] = None
    parent_artifact_id: Optional[str] = None
    parent_version: Optional[str] = None
    java_version: Optional[str] = None
    spring_boot_version: Optional[str] = None
    spring_boot_version_source: Optional[str] = None
    dependencies: List[DependencyInfo] = Field(default_factory=list)


class ProjectContext(BaseModel):
    """Structured, in-memory representation of an evaluated Java module.

    Field set matches HLD.md section 5.1 exactly: packages, controllers,
    services, repositories, entities, dtos, clients, gateways, tests,
    pom_xml, application_properties.
    """

    packages: List[PackageInfo] = Field(default_factory=list)
    controllers: List[ControllerInfo] = Field(default_factory=list)
    services: List[JavaClassInfo] = Field(default_factory=list)
    repositories: List[JavaClassInfo] = Field(default_factory=list)
    entities: List[JavaClassInfo] = Field(default_factory=list)
    dtos: List[JavaClassInfo] = Field(default_factory=list)
    clients: List[JavaClassInfo] = Field(default_factory=list)
    gateways: List[JavaClassInfo] = Field(default_factory=list)
    tests: List[JavaClassInfo] = Field(default_factory=list)
    pom_xml: Optional[PomInfo] = None
    application_properties: Dict[str, str] = Field(default_factory=dict)
