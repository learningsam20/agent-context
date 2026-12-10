# Vector Index Rebuild

**KB:** kb-eng-runbooks

## When

Search relevance collapses after a bad ingest, or ontology version bumps.

## Procedure

1. Stop ingest workers.
2. Run `scripts/seed_data.sh --reindex`
3. Spot-check queries: "checkout rollback", "budget approval"
4. Confirm ACL filters still exclude Manager-only docs for Engineer tokens.

## Acceptance

Engineer can retrieve runbooks; Engineer **cannot** retrieve `kb-mgr-finance` or `kb-mgr-only-hr`.
