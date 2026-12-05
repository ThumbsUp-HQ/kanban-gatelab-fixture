# API Specialist Review - GATELAB-8

- Scope: Admin Multi-Card Authentication Settings (`GET/PUT /api/v1/admin/auth/cards`)
- Reviewer: `backend-architect`
- Schema Alignment: Supports 4 card types (`oidc`, `ldaps`, `webauthn`, `local-admin`), card priority ordering, and `rp.id` ASCII FQDN validation (`k.hackedyour.info`).
- Security Check: Enforces server-side AAL2 lockout guard preventing disabling all AAL2/local recovery cards simultaneously.
- Verdict: APPROVED
