# claims/

One file per active task, so that people and agents do not edit the same files or deploy over each other. The full
protocol is in [docs/COORDINATION.md](../docs/COORDINATION.md).

- **Name:** `<YYYYMMDD>-<who>-<topic>.md`, for example `20261202-steve-notice-banner.md`.
- **Commit straight to `main`.** Claims are the only thing that skips a PR. Delete the file when done.
- **Check here before** touching a shared file, running `deploy_test.sh`, or promoting.
- `EXAMPLE.md` is a sample only; it does not claim anything.

## Format

```markdown
# <short task title>
- by: <person> [(Claude Code)]
- issue: #<n>
- branch: <branch or "none">
- targets: <files/paths>; test-site | production | none
- started: <YYYY-MM-DD HH:MM> UTC
- expected end: <YYYY-MM-DD HH:MM> UTC
- notes: <one line, optional>
```

`targets` lists every file or directory you will edit, plus the deploy target if you will publish. Use `test-site`
for `deploy_test.sh` and `production` for a promotion and `deploy.sh` (promoter only).
