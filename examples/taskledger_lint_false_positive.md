# Taskledger plan lint false positive: `later` in quoted context

## Summary

Taskledger rejected a plan because it contained the word `later` in
contextual prose. This is a false positive — the lint should not flag
vague scheduling terms when they appear in quoted examples or
non-actionable context sections.

## Reproduction

1. Submit a plan containing `later` in a quoted example or context section.
2. Run `taskledger plan lint`.
3. Observe rejection.

## Expected behavior

The lint should reject vague scheduling terms only in actionable
timing fields (e.g., `delivery_date`, `deadline`, `eta`).

## Actual behavior

The lint rejects the full plan if `later` appears anywhere in the
document, including quoted examples.

## Suggested fix

Make the banned-term check field-aware, or ignore quoted/context
sections entirely. Add a regression test that accepts `later` in
context while rejecting it in actionable fields.

## Impact

The agent cannot store a valid implementation plan without rewriting
harmless context prose, which is error-prone and wastes time.
