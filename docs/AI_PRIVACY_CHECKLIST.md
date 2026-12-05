# Privacy Checklist for New AI Features

Every new feature or pull request that sends data to an external AI provider (such as Google Gemini) must complete this checklist (#1299).

## 1. Data Minimization Inventory

Document each field sent to the AI provider and its exact purpose:

| Field Sent | Purpose | Can It Be Omitted or Redacted? |
|---|---|---|
| Example: `resume_skills` | Match against job description | No (required for gap analysis) |
| Example: `student_email` | N/A | **Yes — must be stripped/redacted before sending** |

## 2. Required Privacy Checks

- [ ] **No unnecessary PII**: Names, email addresses, phone numbers, and street addresses are redacted or omitted unless explicitly required.
- [ ] **No secrets or credentials**: API keys, session tokens, and database URLs are never included in prompts.
- [ ] **Private Research Mode respected**: If the student enabled Private Research Mode, extracted text and AI responses are not persisted to the database.
- [ ] **User consent verified**: Feature respects per-feature data usage controls before invoking the AI provider.
- [ ] **Processing receipt emitted**: AI call metadata (provider, model, timestamp, privacy flags) is recorded without storing raw sensitive text.
