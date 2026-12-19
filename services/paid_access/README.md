# Paid-tier access service (D-418)

Off by default. Read `docs/PAID_ACCESS.md` for the design and `docs/PAID_ACCESS_THREAT_MODEL.md`
for the threat model. Run the tests with:

    pip install -r services/paid_access/requirements.txt pytest
    python -m pytest -q tests/test_paid_access.py

This directory is deliberately not `api/`: Vercel deploys `api/` as live functions, and this
service is not deployed until Khaalis approves the providers and Texas accepts the filing.
