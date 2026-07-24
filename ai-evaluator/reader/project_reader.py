"""Project Reader — HLD.md section 4.1.

Walks a Java/Spring Boot module on disk and produces a ProjectContext. This
class is strictly read-only with respect to the evaluated service: it only
ever opens files for reading. It never writes, creates, renames, or deletes
anything under `service_path`.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from models.project_context import ControllerInfo, JavaClassInfo, PackageInfo, ProjectContext
from reader.java_parser import JavaFileInfo, parse_java_file
from reader.pom_parser import parse_pom
from reader.properties_parser import parse_properties

# Directory-name keyword -> ProjectContext bucket. Matched case-insensitively
# against every path segment between the Java source root and the file.
_BUCKET_KEYWORDS = {
    "controller": "controllers",
    "service": "services",
    "repository": "repositories",
    "entity": "entities",
    "dto": "dtos",
    "client": "clients",
    "gateway": "gateways",
}


class ProjectReader:
    """Reads a Java/Spring Boot module from disk into a ProjectContext."""

    def __init__(self, service_path: str | Path):
        self.service_path = Path(service_path)

    def read(self) -> ProjectContext:
        context = ProjectContext()
        package_classes: Dict[str, List[str]] = defaultdict(list)
        uncategorized: List[str] = []

        main_java_root = self.service_path / "src" / "main" / "java"
        test_java_root = self.service_path / "src" / "test" / "java"

        for source_root, is_test in ((main_java_root, False), (test_java_root, True)):
            if not source_root.exists():
                continue
            for java_file in sorted(source_root.rglob("*.java")):
                self._process_file(
                    java_file, source_root, is_test, context, package_classes, uncategorized
                )

        context.packages = [
            PackageInfo(name=name, class_count=len(classes), classes=sorted(classes))
            for name, classes in sorted(package_classes.items())
        ]

        pom_path = self.service_path / "pom.xml"
        if pom_path.exists():
            context.pom_xml = parse_pom(pom_path)

        properties_path = self.service_path / "src" / "main" / "resources" / "application.properties"
        if properties_path.exists():
            context.application_properties = parse_properties(properties_path)

        self._uncategorized = uncategorized  # exposed for the CLI summary only
        return context

    def _process_file(
        self,
        java_file: Path,
        source_root: Path,
        is_test: bool,
        context: ProjectContext,
        package_classes: Dict[str, List[str]],
        uncategorized: List[str],
    ) -> None:
        try:
            info: Optional[JavaFileInfo] = parse_java_file(java_file)
        except Exception:
            # A single malformed/unexpected file must never abort the run.
            return

        if info is None:
            return

        relative_dir_parts = [
            p.lower() for p in java_file.relative_to(source_root).parts[:-1]
        ]
        bucket = self._classify(relative_dir_parts, is_test)

        if info.package:
            package_classes[info.package].append(info.class_name)

        summary = self._select_summary(info, bucket)
        file_path_str = str(java_file.relative_to(self.service_path))

        if bucket == "controllers":
            class_info = ControllerInfo(
                class_name=info.class_name,
                package=info.package,
                file_path=file_path_str,
                type=info.kind,
                annotations=info.annotations,
                summary=summary,
                endpoints=info.endpoints,
            )
            context.controllers.append(class_info)
            return

        class_info = JavaClassInfo(
            class_name=info.class_name,
            package=info.package,
            file_path=file_path_str,
            type=info.kind,
            annotations=info.annotations,
            summary=summary,
        )

        bucket_list = {
            "tests": context.tests,
            "services": context.services,
            "repositories": context.repositories,
            "entities": context.entities,
            "dtos": context.dtos,
            "clients": context.clients,
            "gateways": context.gateways,
        }.get(bucket)

        if bucket_list is not None:
            bucket_list.append(class_info)
        else:
            # Not one of the seven typed buckets (e.g. the application's
            # @SpringBootApplication entry point). Still represented via
            # context.packages above; just not duplicated into a typed list.
            uncategorized.append(info.class_name)

    @staticmethod
    def _classify(relative_dir_parts: List[str], is_test: bool) -> str:
        if is_test:
            return "tests"
        for part in relative_dir_parts:
            if part in _BUCKET_KEYWORDS:
                return _BUCKET_KEYWORDS[part]
        return "other"

    @staticmethod
    def _select_summary(info: JavaFileInfo, bucket: str) -> List[str]:
        if info.kind == "enum":
            return info.enum_values
        if bucket in ("entities", "dtos"):
            return info.fields
        return info.methods
