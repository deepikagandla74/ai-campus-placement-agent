# CI Quality Gate & Local Pre-Push Parity Guide

> **Workflow File:** `.github/workflows/standalone_modules_ci.yml`  
> **Runtime:** Python `3.11` (`ubuntu-latest`) with `pip` dependency caching  
> **Purpose:** Guarantees that every pull request adding standalone Blueprints, engines, JSON datasets, scripts, or unit tests passes formatting, static linting, JSON schema validation, and hermetic `pytest` verification before merge.

---

## 1. GitHub Actions CI Status Badge

Add the badge below to the top of your `README.md` (replacing `<OWNER>/<REPO>` with your repository slug) to surface live build health for the standalone modules pipeline:

```markdown
[![Standalone Modules CI](https://github.com/<OWNER>/<REPO>/actions/workflows/standalone_modules_ci.yml/badge.svg)](https://github.com/<OWNER>/<REPO>/actions/workflows/standalone_modules_ci.yml)