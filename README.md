# Crosswalk

Map compliance frameworks in **one command**. Get an Excel workbook with deliverables, a review queue, and evidence data — no manual crosswalk spreadsheets.

Built for GRC and security practitioners mapping SOC 2, NIST CSF, HIPAA, ISO 27001, and custom control matrices.

## Quick start

```bash
pip install -e .

crosswalk map -a soc2 -b nist_csf -o ./results
```

Open the `.xlsx` in `./results/`. On first run, Crosswalk downloads the Secure Controls Framework automatically (~20MB, one time).

## What you get

One Excel file with:

- **Deliverables** — high-confidence mappings ready to use
- **Review Queue** — mappings that need analyst review
- **Evidence Data** — control IDs and evidence request references
- **All Mappings** — full bidirectional crosswalk

## Examples

```bash
# SOC 2 → NIST CSF (most common)
crosswalk map -a soc2 -b nist_csf -o ./results

# HIPAA → ISO 27001
crosswalk map -a hipaa -b iso_27001 -o ./results

# Your client's control matrix (Excel/CSV) — keep the file local, never commit it
crosswalk map -a ./client_rcm.xlsx -b nist_800_53 -o ./results --mode semantic
```

## Supported frameworks

`soc2` · `nist_csf` · `nist_800_53` · `hipaa` · `iso_27001` · `scf`

Also accepts OSCAL JSON, SCF JSON, CSV, Excel, and PDF files.

List frameworks:

```bash
crosswalk frameworks
```

## Docker

```bash
docker build -t crosswalk .
docker run --rm -v "$(pwd)/results:/output" crosswalk map -a soc2 -b nist_csf -o /output
```

## Advanced options

```bash
# JSON/CSV instead of Excel
crosswalk map -a soc2 -b nist_csf -o ./results --format json

# SCF crosswalks only (fast, no AI)
crosswalk map -a soc2 -b nist_csf -o ./results --mode scf

# Claude for unmapped controls (requires ANTHROPIC_API_KEY)
pip install -e ".[claude]"
crosswalk map -a soc2 -b nist_csf -o ./results --backend claude

# Web UI
streamlit run streamlit_app.py
```

## How it works

1. **SCF crosswalks** — authoritative mappings from the Secure Controls Framework
2. **Semantic gap filling** — local AI matches anything SCF doesn't cover
3. **Export** — structured for GRC platforms and audit workpapers

## Privacy and data handling

- **Client RCMs stay on your machine.** Pass file paths to the CLI or upload in Streamlit locally. Do not commit spreadsheets, `.env` files, or `./results/` output to git.
- **Default mode runs locally.** Semantic matching uses a local embedding model. First run downloads framework catalogs (SCF, NIST) and a Hugging Face model over the network — your control text is not sent unless you opt in below.
- **Claude mode sends control text to Anthropic.** With `--backend claude`, control titles and descriptions are sent to the Anthropic API. Do not use this for confidential client data unless your organization has approved it (DPA/BAA, data handling policy).

## Data attribution

Crosswalk bundles or downloads publicly available framework content:

| Source | Use |
|--------|-----|
| [NIST OSCAL content](https://github.com/usnistgov/oscal-content) | SOC 2, NIST CSF 2.0, NIST SP 800-53 Rev 5 catalogs |
| [Secure Controls Framework (SCF)](https://securecontrolsframework.com/) | Authoritative crosswalk hub (downloaded on first run, ~20MB) |
| [SCF OSCAL catalog model](https://github.com/runyx1325/scf-oscal-catalog-model) | SCF JSON download source |

HIPAA and ISO 27001 catalogs included under `data/oscal/` are derived from SCF crosswalk columns for mapping convenience. See SCF and NIST terms for redistribution requirements.

## Development

```bash
pip install -e ".[dev]"
pytest -m "not slow"
```

Before your first push:

```bash
git init
bash scripts/pre_push_check.sh
```

On GitHub: enable **Secret scanning** under **Settings → Code security and analysis**.

## License

MIT — see [LICENSE](LICENSE).
