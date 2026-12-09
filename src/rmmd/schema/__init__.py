"""Versioned RMMD schema definitions.

The current schema major lives in the subpackage ``latest``, which contains its
latest minor version. Older majors are frozen in private subpackages ``_v1``,
``_v2``, ... (``_v0_1``, ``_v0_2``, ... during the beta phase), which are only used
to validate and migrate old files. They are created by the release pipeline. See
"Versioning" in ``CONTRIBUTING.md``.
"""
