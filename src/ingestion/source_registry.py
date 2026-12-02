
"""
SkillPath AI - Source registry and file discovery.
"""

from pathlib import Path

import yaml

from .utils import safe_path


def load_registry(registry_path):

    """Load and validate source registry configuration."""

    with Path(registry_path).open(
        encoding="utf-8"
    ) as file:

        registry = yaml.safe_load(file)

    required_keys = {
        "registry_version",
        "dataset_version",
        "source_groups",
        "allowed_extensions",
        "ingestion",
    }

    if not isinstance(registry, dict):
        raise ValueError("Invalid source registry")

    missing = required_keys - set(registry)

    if missing:
        raise ValueError(
            f"Registry missing keys: {sorted(missing)}"
        )

    return registry


def discover_sources(
    source_root,
    registry,
    groups=None,
):

    """
    Discover explicitly registered source files.

    When groups is None, discover all source groups.
    """

    definitions = registry["source_groups"]

    selected_groups = (
        sorted(definitions)
        if groups is None
        else sorted(set(groups))
    )

    if not selected_groups:

        raise ValueError("No source groups selected")

    unknown = set(selected_groups) - set(definitions)

    if unknown:

        raise ValueError(
            f"Unknown source groups: {sorted(unknown)}"
        )

    discovered = []

    seen_paths = set()

    for group in selected_groups:

        definition = definitions[group]

        for relative_path in definition["required_files"]:

            path = safe_path(
                source_root,
                relative_path,
            )

            if relative_path in seen_paths:

                raise ValueError(
                    f"Duplicate source registration: "
                    f"{relative_path}"
                )

            if not path.is_file():

                raise FileNotFoundError(
                    f"Required source file missing: "
                    f"{relative_path}"
                )

            extension = path.suffix.lower()

            if extension not in registry[
                "allowed_extensions"
            ]:

                raise ValueError(
                    f"Unsupported file format: "
                    f"{relative_path}"
                )

            discovered.append({
                "source_path": relative_path,
                "absolute_path": path,
                "source_group": group,
                "source_system": definition[
                    "source_system"
                ],
                "file_format": extension.lstrip("."),
                "source_kind": "FILE",
            })

            seen_paths.add(relative_path)

    return sorted(
        discovered,
        key=lambda row: row["source_path"],
    )
