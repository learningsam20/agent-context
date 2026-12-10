# Checkout Service Rollback Runbook

**KB:** kb-eng-runbooks  
**Service:** svc-checkout  
**Access:** Engineer role OR user manager-001

## Symptoms

Elevated 5xx on `/pay`, payment latency > 2s p95, or canary error budget burn.

## Steps

1. Freeze deploys: `./common/scripts/pause.sh agent`
2. Roll back Helm release: `helm rollback checkout 1`
3. Verify: error rate < 1% for 10 minutes
4. Page secondary if rollback fails twice

## Contact

Owner: engineer-001  
Slack: #checkout-oncall

## Sensitive ops note

Database restore credentials are **not** in this doc; fetch from vault path `checkout/db-restore`.
