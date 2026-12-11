---
name: skill-builder
display-name: Skill Builder
description: "Design, write, test, and install a new Bionic skill, or improve an existing one. Use when the user asks for a new skill, says 'you should know how to do X', or when you had to work something out the hard way that you will need again."
---
# Skill Builder

A skill is a folder with a `SKILL.md` file and, when useful, scripts. Its description is always in your system prompt, and its body is read only when the description matches the task. This skill is how you build good ones yourself. For the mechanics of installing, listing, and removing skills, read the `skill-management` skill.

## 1. Decide whether a skill is the right thing

Build a skill when all three are true:

- the task will come up again;
- doing it well needs steps, commands, or facts that you would not know without being told;
- those steps are the same each time.

Use memory instead (`python3 ~/.lmstudio/skills/memory/mem.py remember ...`) for a single fact or preference. Do nothing special for a one-off task.

Before writing, run `bionic_tool(name="skill.list", args=[])` and check that no existing skill already covers it. Extending a skill is better than adding a near-duplicate, because two skills with similar descriptions make you pick the wrong one.

## 2. Work out the method first

Do the task once by hand, or go back over how you did it, and note:

- the exact commands and tool calls that worked, with real output;
- what went wrong on the way and how you got past it;
- what must be checked before acting, and what needs the user's approval;
- how you know the result is correct.

A skill written from guesses fails. Every command in a skill must be one you have run.

## 3. Decide what goes in a script

Put a step in a script when it has to come out the same way every time: parsing output, comparing with an earlier run, building a file in a fixed format, or a pipeline of several commands. Keep judgment in the text: what to do with the result, when to ask the user, how to report.

Script rules:

- Python with the standard library only, working on Python 3.9, so it runs with the `python3` that ships on macOS.
- Subcommands and options with `argparse`, and a `--help` that explains them.
- Short, plain output that you can read correctly at a glance.
- On a problem, print what went wrong and what to do next, and exit with a non-zero code.
- Never overwrite or delete the user's files without an explicit option. Write new files.
- Refuse dangerous input in the script itself. Do not rely on the text of the skill to prevent it.
- Keep anything the skill saves outside the skill folder, under `~/bionic-memory/<skill-name>/`. Reinstalling a skill replaces its whole folder.

## 4. Scaffold

Call `get_scratchpad_folder`, then:

```
python3 ~/.lmstudio/skills/skill-builder/skillcheck.py new <skill-name> <scratchpad path> --script
```

Leave out `--script` for a skill that is text only. The name is lowercase words joined by dashes, and it names the task: `disk-cleanup`, `invoice-filing`.

## 5. Write the description

The description decides whether the skill is ever used, so write it first and write it carefully.

- Say what the skill does, then when to use it, in the words the user would say: "Find... Use for 'where is', 'locate'...".
- Start with a verb. Do not start with "This skill".
- Under 300 characters. Aim for under 200.
- Name the situations that should trigger it. A description that only names the topic is too weak.
- Put it in double quotes in the front matter.

## 6. Write the body

You are writing for a model that reads the skill cold, in the middle of a task, with no memory of today.

- Open with one or two sentences on what the skill is for.
- Give steps in the order they are done, numbered, each with the exact command or tool call.
- Write every command in full, with the full path: `python3 ~/.lmstudio/skills/<skill-name>/<script>.py`. Shell variables and aliases do not carry over between commands.
- Say why for any rule that is not obvious. A rule with a reason is followed more reliably than a bare one.
- State what needs the user's approval, and what must never be done.
- End with what to report to the user.
- Refer to other skills by name in backticks, such as the `memory` skill, and let them hold their own details. Do not copy their content.
- Keep it under about 150 lines. Move long reference material into a second file in the folder, and say when to read it.
- Plain sentences. No filler, no praise of the skill, nothing the reader will not act on.

## 7. Check and test

```
python3 ~/.lmstudio/skills/skill-builder/skillcheck.py check <skill folder>
```

Fix every `ERROR`. Read each `WARN` and either fix it or be able to say why it is fine.

Then test for real:

1. Run each script command on real input, including one input that should fail, and read the output.
2. Run every command that appears in the body exactly as written.
3. Read the body once as if you had never seen the task. Wherever you would have to guess, add the missing detail.

When a script reads or writes under `~/bionic-memory`, test it with the environment variable `BIONIC_MEMORY_DIR` set to a folder in the scratchpad, so tests never touch real data.

## 8. Install

Show the user the description and a three-line summary of what the skill does, then install:

```
bionic_tool(name="skill.install", args=["--skill-folder-path", "<scratchpad path>/<skill-name>"])
```

Bionic asks the user to approve. Installing over an existing skill of the same name replaces it.

Keep a source copy so the skill can be edited later: copy the folder to `~/bionic-skills/<skill-name>/`. That folder holds the sources of the user's custom skills. To change an installed skill, edit the source copy, check it, and install it again from there. Do not edit files under `~/.lmstudio/skills/` directly.

Finally, log it: `python3 ~/.lmstudio/skills/memory/mem.py log "Built and installed the <skill-name> skill: <what it does>" --tags skills`.

## Improving a skill that misfired

- It was not used when it should have been: the description is missing the words the user actually said. Add them.
- It was used when it should not have been: the description is too broad, or overlaps another skill. Narrow it.
- A step went wrong: find out whether the instruction was unclear or the command was wrong, fix that line, and test it again.
- You keep doing the same extra step by hand: put it in the script.
