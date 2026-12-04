# Knowledge Base Maintenance Guide

Contributors and campus placement cell staff can add or update placement policy documents by editing Markdown (`.md`) files in `data/knowledge_base/`.

## Adding or Updating a Document
1. Create a new `.md` file in `data/knowledge_base/` (for example, `data/knowledge_base/internship_policy.md`) or edit an existing file.
2. Start the file with a top-level `# Document Title` heading.
3. Organize each topic under clear `## Section Heading` subheadings with concise, factual paragraphs so retrieval can match and cite specific sections accurately.
4. Keep each policy up to date whenever campus placement rules change; no Python code edits are required.
5. Run `python -m unittest tests.test_knowledge_base -v` to verify retrieval and citations.
