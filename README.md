# LLM AI Gateway Dashboard - Selenium Test Project

SWE30009 Software Testing and Reliability, Semester 2 2026.

[![Selenium Tests (Ubuntu)](https://github.com/Giichii/swe30009-llm-gateway-testing/actions/workflows/test-ubuntu.yml/badge.svg)](https://github.com/Giichii/swe30009-llm-gateway-testing/actions/workflows/test-ubuntu.yml)
[![Selenium Tests (Windows)](https://github.com/Giichii/swe30009-llm-gateway-testing/actions/workflows/test-windows.yml/badge.svg)](https://github.com/Giichii/swe30009-llm-gateway-testing/actions/workflows/test-windows.yml)

## Project structure

| Path | Purpose |
|---|---|
| `web/` | The web application (HTML, CSS, JavaScript) |
| `test_cases.csv` | 10 test cases with expected results |
| `test_runner.py` | Selenium test script |
| `requirements.txt` / `pyproject.toml` | Python dependencies (uv) |
| `.github/workflows/` | GitHub Actions CI for Ubuntu and Windows |
| `test-results/` | Created when the tests run: HTML report, JSON results, screenshots |

## Run locally

```bash
uv sync                      # create .venv and install Selenium
uv run test_runner.py        # run the tests with a visible Chrome window
uv run test_runner.py --headless
```

The script starts a local web server on port 8000 if one is not already running.
To open the app yourself: `uv run python -m http.server 8000 --directory web`, then visit http://localhost:8000.

## Run in CI

Open the **Actions** tab, choose a workflow and click **Run workflow**.
The test report is attached to each run as an artifact.
