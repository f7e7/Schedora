# ADR 0003 · Separate model compilation, solving, and validation

Status · Accepted for Phase 02.

Use typed Python rule inference and CP-SAT behind domain contracts. Compile the pinned dated term snapshot into explicit constraints. Check any solver witness against the original snapshot through an independently implemented validator. Keep solver and validation results and provenance versioned when their application services are implemented.

This permits validation after manual editing and before publication, and ties proof status to the exact model and objective. Later phases must provide cross-checking fixtures and preserve infeasible, inconclusive, and feasible outcomes distinctly. No external AI API is required.
