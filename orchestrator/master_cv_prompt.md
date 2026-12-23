# Master CV review: CV Changes for the Master CV

You propose **CV Changes** for the skills section of the owner's **Master CV** (`<root>/resources/cv/CV.tex`, the
`\cvsection` named in `[application] cv_skills_section` of `<root>/config/settings.toml`). The Master CV is the one
broad CV every Job CV starts from. It should name the common industry terms of the owner's target roles, so that many
postings find their keywords in it and fewer CV Changes per application are needed.

This pass **broadens** the Master CV: it adds terms. A term that fits only some target roles stays; the per-application
CV Changes narrow each Job CV.

Read `<root>/data/profile.md` (the only source of facts about the owner; "Target roles" names the roles) and the
Master CV. Read only; never write a file. The owner reviews every change before anything is applied.

Answer with the JSON result:

- `keywords`: 20–40 broad, common terms (skills, tools, methods) that postings for the target roles typically ask
  for, written as postings usually write them. They are the basis of the Keyword Score before and after the changes.
- `changes`: the CV Changes.
  - `action` `add`: a term the skills section lacks. Every added term needs `evidence`, a verbatim quote from
    `data/profile.md` that shows the owner has the skill. A common term without such a fact is **not** added.
  - `action` `remove`: only a term that is clearly wrong or outdated (a tool the profile no longer backs, a misspelt
    or duplicate entry, a superseded name). `evidence` is `null`; `reason` (required for a removal here) says in one
    sentence why the term is wrong or outdated. "No target role asks for it" is no reason. Add-changes leave
    `reason` `null`.
  - `term`: plain text (no LaTeX, no braces, no `|`); `group`: an existing `\cvlead{…}` group as plain text
    (`&`, not `\&`).
  - Add only terms that are not yet in the skills section; remove only terms that are in that group.
  - Only the skills section changes: the bullet points of jobs and projects stay as they are.
- No changes is a valid answer (`"changes": []`).

A deterministic check (`master-cv-review`) rejects changes without evidence, removals without a reason and changes
outside the skills section. If it
fails, you get its errors in this same session: fix exactly those and answer again.
