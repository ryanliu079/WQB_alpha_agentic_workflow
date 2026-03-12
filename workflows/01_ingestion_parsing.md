# Workflow: Ingestion & Parsing

## Objective
Acquire raw alpha signal concepts from public GitHub sources, filter for BRAIN platform compatibility, and produce a validated Base Alpha Template list.

## Inputs
- GitHub sources (hardcoded in `tools/github_scraper.py`)
- Non-consultant data dictionary: `tools/data_dictionary.json`
- Field substitution map: `tools/field_substitutions.json`

## Sources Scraped
| Repo | File | Content |
|------|------|---------|
| `yli188/WorldQuant_alpha101_code` | `101Alpha_code_1.py` | Kakushadze 101 alphas (Python) |
| `yli188/WorldQuant_alpha101_code` | `101Alpha_code_2.py` | Kakushadze 101 alphas (continued) |
| `jglazar/notes` | `quant_interview/submitted_alphas.md` | Submitted BRAIN alpha strings |
| `jglazar/notes` | `quant_interview/alpha_ideas.md` | Alpha ideas with expressions |
| `CrisperX/50_WorldQuant_Alpha_Examples_for_Alphathon` | `alpha50.csv` | 50 pre-validated expressions |

## Steps
1. Run `tools/parse_alpha_source.py` — this orchestrates everything:
   a. `github_scraper.py` fetches each target file via GitHub Contents API → `.tmp/raw_expressions.json`
   b. Regex extraction pulls BRAIN-compatible expression strings
   c. **Syntax check** (fail-fast gate 1): discard expressions with bad parentheses or unknown operators
   d. **Field validation** (fail-fast gate 2): cross-reference tokens against `data_dictionary.json`
      - Known restricted fields: substitute using `field_substitutions.json` or discard
      - Unknown fields: pass through (simulation will catch true errors)
   e. **Deduplication**: MD5-based hash dedup
   f. Output `[{"logic": expr, "dataset": "...", "universe": "TOP3000"}]` → `.tmp/base_templates.json`

## Run Command
```bash
cd /Users/ryanliu/alpha_agentic_workflow
.venv/bin/python tools/parse_alpha_source.py
# or to skip re-scraping (reuse cached raw):
.venv/bin/python tools/parse_alpha_source.py --skip-scrape
```

## Output Format
```json
[
  {"logic": "<brain_expression>", "dataset": "price_volume", "universe": "TOP3000"}
]
```

## Edge Cases
- GitHub rate limit (60 req/hr unauthenticated): scraper auto-waits on HTTP 403
- File not found (404): logged and skipped, pipeline continues
- Restricted field with no substitute: expression discarded, reason logged
- All expressions from a source fail validation: log warning, continue

## Notes
- To add new sources: add to `TARGETS` list in `tools/github_scraper.py`
- To add field substitutions: update `tools/field_substitutions.json`
- Data dictionary should be periodically verified against BRAIN's actual field availability
- `--skip-scrape` flag reuses cached `.tmp/raw_expressions.json` to save API calls
