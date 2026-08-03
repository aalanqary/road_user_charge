# Publish Checklist

Use this before pushing the repository publicly.

## Files Intended For Git

- Python analysis and report scripts in the repository root.
- Methodology and research notes in `docs/`.
- Lightweight presentation/report artifacts in `reports/`.
- Small assumption templates in `data/assumptions/`.
- `README.md`, `requirements.txt`, and `.gitignore`.

## Files Intentionally Excluded

- `.venv/` and any other local Python environment.
- `.env`, `.env.*`, credentials, tokens, keys, and certificates.
- `data/raw/` source downloads and large local exports.
- `data/processed/` generated CSV outputs.
- `outputs/` generated model-run outputs.
- `figures/` local/generated legacy figures.
- Python caches such as `__pycache__/` and `.pytest_cache/`.

## Pre-Push Checks

```bash
git status --short --ignored
```

Confirm these are ignored:

```text
.venv/
data/raw/
data/processed/
outputs/
figures/
__pycache__/
```

Run a basic secret scan:

```bash
rg -n --hidden --glob '!.git/**' --glob '!.venv/**' --glob '!data/raw/**' --glob '!data/processed/**' \
  "(api[_-]?key|secret|token|password|credential|bearer|authorization|BEGIN (RSA|OPENSSH|PRIVATE)|sk-[A-Za-z0-9]|ghp_|github_pat_)"
```

Run a syntax check:

```bash
.venv/bin/python -m compileall -q .
```

## Notes

If a future report needs generated data to be public, copy only the small reviewed CSVs into a dedicated public report folder, not the full `data/processed/` directory.
