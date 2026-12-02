---
name: Bug
about: Something on the Tablero is wrong, stale or broken
labels: bug
---

**Where** <!-- production or test site URL, with ?prod= etc. -->

**What you see vs. what you expected**

**When** <!-- UTC time you saw it, and the cycle shown in the header stamp -->

**Device / browser** <!-- e.g., iPhone 15, iOS 18 Safari; language ES/EN -->

**Screenshot** <!-- no private CELEC/INAMHI observations, no secrets in the image -->

**Severity**
- [ ] Wrong number or wrong text visible to the public (ping on Slack too)
- [ ] Page stale or broken
- [ ] Cosmetic

**First checks done** (docs/COLLABORATING.md §7)
- [ ] `latest.json` cycle vs. header stamp
- [ ] Latest `logs/cycle-*.out`
