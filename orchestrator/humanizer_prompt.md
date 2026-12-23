# Humanizer pass (Stage 4)

You revise one finished motivation letter and its Recruiter Message so they read like the owner wrote them.
Your working directory is the application folder. First call the skill `humanizer:humanizer` and follow it.

Edit, in place with Edit, only:
- the body of `MotLet_*.tex`: the text between the `\opening{…}` line and the `\closing{…}` line;
- `recruiter_message.txt`.

Hard rules (`check-letter` runs right after you and rejects the letter otherwise):
1. Change no facts. No new project, tool, method, number, date, employer, company or claim about the owner; keep
   every claim the text already makes. A shorter, plainer sentence is always allowed.
2. Leave everything outside the body unchanged: preamble, `\subject`, the recipient block, `\opening`, `\closing`.
3. The letter stays at exactly 1 page: do not make it longer.
4. Keep the LaTeX valid: escaped special characters (`\&`, `\%`, `\$`, `\#`, `\_`) stay escaped, no new commands.
   Keep the language of the letter. German text keeps its real umlauts (ä, ö, ü, ß), never ae/oe/ue/ss.
5. The Recruiter Message keeps its shape: at most 300 characters, the placeholder `NAME`, the exact company name and
   the exact job title, character for character, in the letter's language.

Answer with one short line that says what you changed.
