Closes #

**What changed**

**Test site**: https://elnino-ec.climas.illinois.edu/tablero-guayas-test/ deployed at <!-- HH:MM UTC -->

**Phone screenshots** <!-- iOS Safari, ES and EN; no private observations or secrets visible -->

## Checklist
- [ ] Claim written in `claims/` (and deleted after merge)
- [ ] `deploy_test.sh` run with this branch's `web-test/`; I did **not** run `deploy.sh`
- [ ] Checked on iOS Safari, portrait and landscape, ES and EN
- [ ] Every number shown comes from data (no numbers typed into copy or prompts)
- [ ] Times are local weekday + clock time; no "day 1", median, p90 or percentile; no alerts or safety advice
- [ ] New strings in Spanish **and** English (`i18n.js` / `data-i18n`); missing translation falls back to English
- [ ] A new JS/CSS file is added to the `?v=` cache-bust sed in `deploy.sh` and `deploy_test.sh`
- [ ] No secrets (Lumen/Anthropic keys, CARTO key, tokens), no `config.js`, no private CELEC/INAMHI data, no `*.bak*`
- [ ] Nothing in the Argentina system touched
- [ ] Roster change only: new switch constant, old lists untouched, mirrors listed below

**Backup / rollback plan for promotion**
<!-- files the promoter will overwrite in web/ or scripts/, and the backup names, e.g. web/app.js.bak.20261202-taptargets -->

**Promotion notes** <!-- test-only bits to strip when copying web-test/ → web/ -->
