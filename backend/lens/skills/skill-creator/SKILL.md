---
name: skill-creator
description: Guide for writing or polishing a SourceLens SKILL.md that gives an assistant reusable workflow instructions, bundled references, and scripts.
---

# Skill Creator

Use this guide when creating a new SourceLens Skill or rewriting an existing
`SKILL.md` draft. Keep the result concise, concrete, and faithful to the
original facts: preserve every explicit path, command, rule, and domain
constraint from the draft. Do not invent company names, credentials, tool
names, or files.

## Required Format

- Start with YAML frontmatter delimited by `---` lines.
- `name`: non-empty lowercase identifier using letters, numbers, `-`, or `_`
  (maximum 64 characters), matching the skill folder name.
- `description`: non-empty single-line summary stated in third person that
  explains what the Skill does and when to use it. Include trigger phrases
  from the draft so the assistant can discover when it applies.
- After the frontmatter, write Markdown instructions with a clear title,
  workflow steps, constraints, and an output or verification section when
  relevant. Keep the body operational rather than tutorial prose.

## Package Layout

A SourceLens Skill package is one directory:

```text
skill-name/
  SKILL.md
  sourcelens.json      # optional declarations only when needed
  scripts/             # optional scripts executed through run_skill_script
  templates/           # optional deterministic templates or assets
  references/          # optional detail documents loaded on demand
```

- Keep `SKILL.md` under 256 KB and the package under 300 files.
- Reference another package file only when that file is actually included in
  the package, using its relative path (for example a detail document or a
  script under `scripts/`). Never tell the agent to run a script or command
  that is not bundled or available in the runtime.
- Use progressive disclosure: move long tables, API details, or examples into
  a referenced document and keep only the routing instructions in `SKILL.md`.
- Do not add host-specific absolute paths such as `$CODEX_HOME` or a local
  checkout path.
- Add `sourcelens.json` only when the draft declares environment variables,
  allowed API policy, transforms, or required plugins. Never create
  credentials or undeclared environment variables.

## Writing Rules

1. Preserve concrete facts from the draft: names, numbers, endpoints, file
   paths, commands, permissions, and stop conditions.
2. Put the most important rule first and make each step actionable. State
   what to read or run before an action, not after it.
3. Keep the draft's language unless the user asks for translation.
4. Distinguish required behavior from advice with direct language such as
   "must", "only", "never", and "stop".
5. Include a short verification checklist: what to confirm before returning
   the final output or deliverable.

## Validation

Before returning the rewritten `SKILL.md`, check that:

- the frontmatter opens and closes with `---` and contains `name` and
  `description`;
- every referenced file or script is present in the package;
- the instructions contain no invented facts or unavailable tools;
- the body is concise enough to fit the assistant context window.

Respond with the complete `SKILL.md` Markdown only, without surrounding code
fences or explanation.
