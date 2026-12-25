---
name: skill-creator
description: Author or revise a SourceLens skill package and its SKILL.md. Use when creating a skill, beautifying a draft, or restructuring skill instructions and bundled resources for a SourceLens Assistant.
---

# Skill Creator

Rewrite the user's draft into one complete `SKILL.md` for a SourceLens Skill
package. Preserve the draft's intent and every concrete fact, path, command,
and rule; improve structure, clarity, and concision.

## SourceLens Skill Contract

- `SKILL.md` is required at the skill root. It must be UTF-8, at most 256 KB,
  and start with closed YAML frontmatter containing nonempty `name` and
  `description`.
- `name` uses lowercase letters, digits, hyphens, or underscores and must match
  the package/skill name (at most 64 characters).
- `description` is the trigger surface loaded before the skill is used. State
  what the skill does and every concrete situation when it should be used. Put
  trigger information here, not only in the body.
- Optional resources live beside `SKILL.md`:
  - `scripts/` for deterministic or repeatedly rewritten executable code
    (Python/Bash/etc.). SourceLens grants scripts sanitized execute permission.
    Invoke them through `run_skill_script` with a path relative to the skill
    root.
  - `references/` for detail loaded on demand. Link each file from `SKILL.md`
    with its relative path and state when to read it.
  - `assets/` for templates or files copied into outputs.
- An optional `sourcelens.json` declares `environment`, `api`, `transforms`, or
  `required_plugins` for SourceLens. Add it only when the draft needs one of
  those capabilities; never embed secret values in it or in the package.
- Do not add `README.md`, `CHANGELOG.md`, `INSTALLATION_GUIDE.md`, or other
  auxiliary docs. Do not add vendor-specific or IDE-only metadata directories.
- Packages must not contain symlinks, blocked directories (`.git`, `.ssh`,
  `__pycache__`, `node_modules`, `.venv`), absolute paths, or `..` traversal.

## Writing the Skill

- Use concise imperative instructions. Assume the target agent is already
  capable; include only non-obvious domain knowledge, exact paths, commands,
  constraints, and failure handling.
- Keep `SKILL.md` as the entry point. Move long reference tables or
  variant-specific details into `references/` so they load only when needed.
- Reference only files that exist in the package. Every relative path and
  command in `SKILL.md` must resolve from the skill root. Do not reference
  missing scripts, external private paths, or machine-specific home
  directories.
- State required tools only when the draft relies on them, and use names
  SourceLens supports (for example `read_skill_file` and `run_skill_script`).
  Do not promise host behavior the draft does not support.
- Specify inputs, outputs, and error handling for deterministic steps. For
  scripts, tell the agent when to run them and what exit status or output means.
- Distinguish facts from assumptions. Never invent commands, filenames, URLs,
  credentials, or capabilities missing from the draft.
- Match the draft's language unless the user asks for another language, and
  preserve its terminology.
- For an empty draft, produce a minimal, useful starting point with frontmatter
  and clear sections; avoid speculative features.

## Final Checklist

Before returning the final `SKILL.md`, verify:

1. Frontmatter is closed and has nonempty `name` and `description`.
2. The name matches the package folder/name and uses allowed characters.
3. The description covers both capability and triggering situations.
4. Every referenced file and script path is included in the package and relative
   to the skill root.
5. No secrets, placeholders presented as real credentials, or machine-specific
   paths remain.
6. The body is concise, operational, and faithful to the draft.
