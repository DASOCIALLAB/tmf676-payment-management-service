"""Read-only parser for pom.xml.

Uses the Python standard library's xml.etree.ElementTree only (no external
Maven/XML dependency). Handles a detail specific to this repository: a
module's own pom.xml (e.g. payment-management-service/pom.xml) does not pin
a Spring Boot version directly — it inherits one via the apex-platform
parent aggregator's `spring-boot-dependencies` BOM import. When that is the
case, this parser follows the parent link on disk and resolves the
inherited version instead of reporting it as absent.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional, Tuple

from models.project_context import DependencyInfo, PomInfo


def _strip_namespaces(root: ET.Element) -> None:
    """Strip the Maven POM XML namespace so plain tag names can be used."""
    for element in root.iter():
        if "}" in element.tag:
            element.tag = element.tag.split("}", 1)[1]


def _load_pom(path: Path) -> Optional[ET.Element]:
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError):
        return None
    root = tree.getroot()
    _strip_namespaces(root)
    return root


def _text(element: Optional[ET.Element], tag: str) -> Optional[str]:
    if element is None:
        return None
    child = element.find(tag)
    if child is not None and child.text:
        return child.text.strip()
    return None


def _resolve_spring_boot_version_from_parent(
    module_pom_path: Path, parent_artifact_id: Optional[str]
) -> Tuple[Optional[str], str]:
    """Look for the aggregator pom.xml one directory above the module and
    resolve the Spring Boot BOM version it declares.

    Standard Maven multi-module layout: the parent aggregator's pom.xml
    lives directly in the parent directory of the child module.
    """
    candidate = module_pom_path.parent.parent / "pom.xml"
    if not candidate.exists():
        return None, "unresolved (parent pom.xml not found on disk)"

    parent_root = _load_pom(candidate)
    if parent_root is None:
        return None, f"unresolved (failed to parse {candidate})"

    parent_declared_artifact_id = _text(parent_root, "artifactId")
    if parent_artifact_id and parent_declared_artifact_id != parent_artifact_id:
        return (
            None,
            f"unresolved (parent artifactId mismatch: module pom declares "
            f"'{parent_artifact_id}', but {candidate} is '{parent_declared_artifact_id}')",
        )

    properties = parent_root.find("properties")
    if properties is not None:
        prop = properties.find("spring.boot.version")
        if prop is not None and prop.text:
            return prop.text.strip(), f"resolved from parent BOM property in {candidate}"

    dependency_management = parent_root.find("dependencyManagement")
    if dependency_management is not None:
        for dependency in dependency_management.findall("./dependencies/dependency"):
            if _text(dependency, "artifactId") == "spring-boot-dependencies":
                version = _text(dependency, "version")
                if version:
                    return version, f"resolved from spring-boot-dependencies BOM import in {candidate}"

    return None, f"unresolved (no Spring Boot version found in {candidate})"


def parse_pom(pom_path: Path) -> Optional[PomInfo]:
    """Parse a pom.xml into a PomInfo. Returns None if it can't be read."""
    root = _load_pom(pom_path)
    if root is None:
        return None

    group_id = _text(root, "groupId")
    artifact_id = _text(root, "artifactId")
    version = _text(root, "version")

    parent = root.find("parent")
    parent_group_id = _text(parent, "groupId") if parent is not None else None
    parent_artifact_id = _text(parent, "artifactId") if parent is not None else None
    parent_version = _text(parent, "version") if parent is not None else None

    # Maven inherits groupId/version from the parent when not declared locally.
    if group_id is None:
        group_id = parent_group_id
    if version is None:
        version = parent_version

    java_version = None
    properties = root.find("properties")
    if properties is not None:
        for tag in ("maven.compiler.source", "java.version", "maven.compiler.target"):
            prop = properties.find(tag)
            if prop is not None and prop.text:
                java_version = prop.text.strip()
                break

    dependencies = []
    spring_boot_explicit_version = None
    for dependency in root.findall("./dependencies/dependency"):
        dep_group = _text(dependency, "groupId")
        dep_artifact = _text(dependency, "artifactId")
        dep_version = _text(dependency, "version")
        dep_scope = _text(dependency, "scope")
        dependencies.append(
            DependencyInfo(
                group_id=dep_group,
                artifact_id=dep_artifact,
                version=dep_version,
                scope=dep_scope,
            )
        )
        if dep_group == "org.springframework.boot" and dep_version:
            spring_boot_explicit_version = dep_version

    if spring_boot_explicit_version:
        spring_boot_version = spring_boot_explicit_version
        spring_boot_version_source = "explicit dependency version in module pom.xml"
    elif parent_artifact_id == "spring-boot-starter-parent":
        spring_boot_version = parent_version
        spring_boot_version_source = "module's own <parent> is spring-boot-starter-parent"
    else:
        spring_boot_version, spring_boot_version_source = _resolve_spring_boot_version_from_parent(
            pom_path, parent_artifact_id
        )

    return PomInfo(
        group_id=group_id,
        artifact_id=artifact_id,
        version=version,
        parent_group_id=parent_group_id,
        parent_artifact_id=parent_artifact_id,
        parent_version=parent_version,
        java_version=java_version,
        spring_boot_version=spring_boot_version,
        spring_boot_version_source=spring_boot_version_source,
        dependencies=dependencies,
    )
