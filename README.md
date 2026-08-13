# Skills

A collection of reusable agent skills. Each skill lives in its own top-level directory and includes the instructions and resources an agent needs to perform a focused workflow.

## Available skills

| Skill | Description |
| --- | --- |
| [`progressive-pr-review`](./progressive-pr-review/) | Reviews GitHub pull requests in resumable behavioral slices, tracks findings across new commits, and finishes with a code-only approval recommendation. |

## Installation

Clone the repository:

```bash
git clone https://github.com/lalitindoria/skills.git ~/lalitindoria-skills
```

Then copy or link the skill you want into the skills directory used by your agent. For example, with `~/.agents/skills`:

```bash
mkdir -p ~/.agents/skills
ln -s ~/lalitindoria-skills/progressive-pr-review ~/.agents/skills/progressive-pr-review
```

To install a standalone copy instead:

```bash
cp -R ~/lalitindoria-skills/progressive-pr-review ~/.agents/skills/
```

Restart or reload your agent after installing a skill so it can discover the new directory.

## Usage

Invoke a skill by name. For example:

```text
Use $progressive-pr-review to review https://github.com/owner/repository/pull/123.
```

See each skill's `SKILL.md` for its full workflow and requirements.

## Repository structure

```text
skills/
├── README.md
└── progressive-pr-review/
    ├── SKILL.md
    ├── agents/
    │   └── openai.yaml
    ├── references/
    └── scripts/
```

Future skills should use a lowercase, hyphenated top-level directory and contain a matching `SKILL.md`. Keep reusable scripts and detailed reference material inside the skill that owns them.

Before publishing a skill, run the skill validator available in your agent environment and exercise any bundled scripts against temporary data.
