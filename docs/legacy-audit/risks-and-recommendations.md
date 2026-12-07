# Legacy risks and rebuild recommendations

[Audit index](README.md) · [Finding classifications](features-and-gaps.md)

| Priority | Risk and evidence | Rebuild recommendation and verification |
| --- | --- | --- |
| Critical | Positive publication evidence can represent unchecked placements or an unauthorized decision at the persistence layer. L09, L12, L13. | Define an application publication transaction tied to the exact approved revision. Recheck the live grant, input freshness and independently computed full-semester validation. Use negative tests for empty revisions, collisions, stale approvals and forged positive evidence. |
| High | An existing table, package or dependency smoke can be mistaken for a usable academic workflow. L02, L06, L07, L10. | Require acceptance through the real application entry point. Verify capture, generation, promotion and published reads with synthetic full-semester data. |
| High | Departmentally acceptable schedules can collide when combined across shared instructors, students or rooms. L12. | Use canonical university-wide resource identities and independently validate the composite. Test with two individually admissible alternatives that become invalid when mixed. |
| High | Sample files may contain sensitive academic data and assumptions about structure. L19. | Confirm custodianship, obtain approved mappings and build sanitized fixtures. Verify import preview and explicit atomic commit. Keep sample material out of Git and audit output. |
| High | Personal reads and multi-role grants need ongoing scope protection as academic writes and exports are added. L03, L15. | Test cross-tenant and cross-department authorizations, withdrawn grants, personal identity binding and approved exports at API, worker and database boundaries. |
| Medium | Legacy stored dates and recurrence are insufficient evidence of institutional term rules. L07, L18. | Confirm calendar and workload rules with accountable owners. Verify dated recurrence, makeups, closures, overnight rules and contact-minute preservation. |
| Medium | Integration evidence comes from controlled infrastructure and prior project records. Deployment recovery, data volumes and UI fit remain unverified. L16–L18. | Use an isolated runtime, create a restore exercise, and record observed outcomes. Test Persian RTL on representative devices and require approved pilot exit evidence. |

Preserve the legacy checkout, history and database. Start the rebuild with its own migration chain, credentials, volumes and synthetic fixtures. An eventual data transfer requires approved scope, a documented mapping, a dry run through the new import path and reconciliation. The future platform should preserve proven invariants and test scenarios from discovery while independently implementing the product.

Institutional confirmation remains necessary for academic rules, low-enrollment decisions, ownership of fields in example files, review delegation, retention and pilot operating targets. The audit records these as open questions.
