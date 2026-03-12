# Workflow: Mutation & Generation

## Objective
Expand Base Alpha Templates into a validated Simulation Queue by deterministically exploring the parameter space.

## Inputs
- `.tmp/base_templates.json` (output from Workflow 01)

## Steps
1. Load base templates from `.tmp/base_templates.json`
2. Run `tools/mutate_alphas.py` with the following mutation vectors:
   - **Temporal:** iterate lookback windows [5, 10, 20, 60] days
   - **Cross-Sectional:** swap neutralization groups [sector, industry, subindustry, market]
   - **Data Substitution:** swap correlated fields per substitution map in `tools/field_substitutions.json`
3. Cap at 30 variants per base template
4. Run `tools/syntax_checker.py` on each variant
   - Discard expressions with unmatched parentheses or invalid operators
5. Output valid expressions to `.tmp/simulation_queue.json`

## Output Format
```json
["<valid_brain_expression_1>", "<valid_brain_expression_2>", ...]
```

## Edge Cases
- If a mutation produces a duplicate expression, skip it
- If all mutations for a base template fail syntax check, log and skip

## Notes
- Max 30 variants per base template is a hard cap to control API usage
