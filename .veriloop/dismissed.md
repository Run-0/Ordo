# Dismissed False Positives Ledger

Record confirmed false positives or intentional exemptions here via `/solo-signoff` or `/evolve`.
Note: In Diff/PR review, `veriloop` enforces SEC-1 and reads this file strictly from the base branch.

<!-- Example entry:
### DISM-0001 | Ignore local dev seed credential in `scripts/dev_seed.py`
- **Scope**: `scripts/dev_seed.py`
- **Category**: `security/hardcoded-secret`
- **Reason**: Used strictly for local Docker seed data; excluded from production builds.
- **Expires**: `2027-12-31`
-->
