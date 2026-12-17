"""Clean-room $0 Engine C: Netflix-Style Investigative Documentary Engine."""

from __future__ import annotations

from .audio_sfx import (
    build_autoduck_lufs_filter,
    generate_micro_sfx_wav,
    plan_engine_c_sfx_kit_cues,
)
from .build_doc_html import (
    build_doc_html,
    compile_doc_project,
)
from .spec_validator import (
    DOC_SCHEMA_VERSION,
    VALID_DOC_MODULES,
    VALID_MICRO_SFX,
    validate_doc_storyboard,
)

__all__ = [
    "DOC_SCHEMA_VERSION",
    "VALID_DOC_MODULES",
    "VALID_MICRO_SFX",
    "validate_doc_storyboard",
    "generate_micro_sfx_wav",
    "plan_engine_c_sfx_kit_cues",
    "build_autoduck_lufs_filter",
    "build_doc_html",
    "compile_doc_project",
]
