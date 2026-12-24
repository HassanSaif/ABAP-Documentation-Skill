"""modlib -- the module-index pipeline."""

# The one place the skill version lives in code. SKILL.md's frontmatter must say the
# same; scripts/selftest.py asserts it. It is stamped into the workbook, the validation
# report and _stamps.json, so a deliverable always says which rule set produced it.
__version__ = "1.9.1"
