# resources/

Put your application documents here as PDF. Nothing in this folder is committed (see `.gitignore`).

- The files named in `config/settings.toml` → `[application] default_documents` are copied into every application
  folder in that order, after the letter. The CV comes first. Default: `CV.pdf`, `Degree_Certificate.pdf`,
  `Reference_Letter.pdf`; change the list to your own file names.
- Further documents (e.g. `Publication_List.pdf`, a language certificate) are attached only when `data/profile.md`,
  section "Documents", says they fit a role.
- A document that must never be attached automatically (e.g. a reference addressed to one employer) goes into
  `[application] never_attach` (file-name prefix).

The pipeline never modifies, moves or deletes anything here.
