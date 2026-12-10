# Production Change Management

**Policy ID:** pol-change-mgmt  
**Allowed roles:** Engineer, Manager  
**Classification:** Internal

## Summary

All production changes require a ticket, peer review, and a documented rollback.

## Engineer obligations

- Open a change ticket before merge to `main`.
- Attach canary metrics and rollback commands.
- Page on-call if blast radius includes checkout or payments.

## Manager obligations

- Approve high-risk changes (customer-facing, data deletion, IAM).
- Ensure staffing covers the change window.

## Freeze windows

No non-emergency production changes Friday 16:00–Monday 09:00 local unless a SEV-1 is active.
