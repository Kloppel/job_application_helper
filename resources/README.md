# resources/

Put your application documents here as PDF. Everything in this folder except this README is git-ignored.

| File (default names, change them in `config/settings.toml` → `[application] default_documents`) | Used for |
|---|---|
| `CV.pdf` | every application (must come first and its name must start with `CV`) |
| `Degree_Certificate.pdf` | every application |
| `Reference_Letter.pdf` | every application |
| `Publication_List.pdf` (optional) | research roles, if `data/profile.md` ("Documents") says so |
| any other PDF | only when `data/profile.md` ("Documents") or the posting calls for it |

The pipeline only reads these files and copies them into `applications/<date>/<Company>_<Position>/`.
