"""Static single-page HTML portfolio generator and offline ZIP exporter."""

from __future__ import annotations

import html
import io
import re
from typing import Any, Dict, List, Optional
import zipfile


PORTFOLIO_THEMES: Dict[str, Dict[str, str]] = {
    "minimal": {
        "label": "Minimal Light",
        "bg": "#ffffff",
        "surface": "#f8fafc",
        "text": "#0f172a",
        "muted": "#475569",
        "accent": "#2563eb",
        "border": "#e2e8f0",
    },
    "slate": {
        "label": "Modern Slate",
        "bg": "#0f172a",
        "surface": "#1e293b",
        "text": "#f8fafc",
        "muted": "#cbd5e1",
        "accent": "#38bdf8",
        "border": "#334155",
    },
    "warm": {
        "label": "Warm Editorial",
        "bg": "#faf7f2",
        "surface": "#ffffff",
        "text": "#1f2937",
        "muted": "#6b7280",
        "accent": "#b45309",
        "border": "#e5e7eb",
    },
}


def _extract_sections(resume_text: str) -> Dict[str, str]:
    buckets: Dict[str, List[str]] = {
        "header": [],
        "about": [],
        "skills": [],
        "projects": [],
        "education": [],
        "experience": [],
    }
    heading_map = {
        "about": re.compile(r"^\s*(?:[#*_\-~=]+\s*)?(?:professional\s+)?(?:summary|objective|about(?:\s+me)?|profile)\s*:?\s*$", re.IGNORECASE),
        "skills": re.compile(r"^\s*(?:[#*_\-~=]+\s*)?(?:technical\s+|core\s+)?skills(?:\s*&\s*tools)?\s*:?\s*$", re.IGNORECASE),
        "projects": re.compile(r"^\s*(?:[#*_\-~=]+\s*)?(?:key\s+|academic\s+|personal\s+|portfolio\s+)?projects\s*:?\s*$", re.IGNORECASE),
        "education": re.compile(r"^\s*(?:[#*_\-~=]+\s*)?(?:education|academics|qualifications)\s*:?\s*$", re.IGNORECASE),
        "experience": re.compile(r"^\s*(?:[#*_\-~=]+\s*)?(?:work\s+|professional\s+)?(?:experience|internships?)\s*:?\s*$", re.IGNORECASE),
    }
    current = "header"
    for raw_line in (resume_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        matched = None
        for key, rx in heading_map.items():
            if rx.match(line):
                matched = key
                break
        if matched:
            current = matched
        else:
            buckets[current].append(line)
    return {k: "\n".join(v) for k, v in buckets.items()}


def extract_portfolio_from_resume(resume_text: str) -> Dict[str, Any]:
    """
    Extract editable portfolio fields strictly from ``resume_text`` without inventing details.
    """
    text = (resume_text or "").strip()
    sections = _extract_sections(text)

    header_lines = [ln.strip() for ln in sections["header"].splitlines() if ln.strip()]
    name = "Student Portfolio"
    for ln in header_lines:
        if "@" not in ln and "http" not in ln.lower() and not re.search(r"\d{5,}", ln):
            name = ln
            break

    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    phone_match = re.search(r"(?:\+?\d[\d\s\-()]{7,}\d)", text)
    github_match = re.search(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9_-]+", text, flags=re.IGNORECASE)
    linkedin_match = re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9_-]+", text, flags=re.IGNORECASE)

    address = ""
    for ln in header_lines:
        for part in ln.split("|"):
            chunk = part.strip()
            if (
                "@" not in chunk
                and "http" not in chunk.lower()
                and not re.fullmatch(r"\+?\d[\d\s\-()]{7,}\d", chunk)
                and re.search(r"\b(?:street|st\.|road|rd\.|ave|avenue|city|pin|zip|\d{5,6})\b", chunk, flags=re.IGNORECASE)
            ):
                address = chunk
                break
        if address:
            break

    skills_raw = sections["skills"]
    skills = [
        s.strip(" \t-*•–")
        for s in re.split(r"[,;\n|]+", skills_raw)
        if s.strip(" \t-*•–")
    ]

    projects = [
        ln.lstrip("-*•– ").strip()
        for ln in sections["projects"].splitlines()
        if ln.lstrip("-*•– ").strip()
    ]
    education = [
        ln.lstrip("-*•– ").strip()
        for ln in sections["education"].splitlines()
        if ln.lstrip("-*•– ").strip()
    ]

    return {
        "name": name,
        "about": sections["about"],
        "skills": skills,
        "projects": projects,
        "education": education,
        "email": email_match.group(0) if email_match else "",
        "phone": phone_match.group(0).strip() if phone_match else "",
        "address": address,
        "github": github_match.group(0) if github_match else "",
        "linkedin": linkedin_match.group(0) if linkedin_match else "",
    }


def build_portfolio_css(theme_name: str = "minimal") -> str:
    """Return offline, mobile-responsive CSS for the selected theme."""
    theme = PORTFOLIO_THEMES.get(theme_name, PORTFOLIO_THEMES["minimal"])
    return f""":root {{
  --bg: {theme['bg']};
  --surface: {theme['surface']};
  --text: {theme['text']};
  --muted: {theme['muted']};
  --accent: {theme['accent']};
  --border: {theme['border']};
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.6;
}}
.container {{
  max-width: 900px;
  margin: 0 auto;
  padding: 24px 16px 48px;
}}
header {{
  padding: 24px 0;
  border-bottom: 1px solid var(--border);
  margin-bottom: 24px;
}}
header h1 {{ margin: 0 0 8px; font-size: 2rem; }}
nav {{
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 12px;
}}
nav a {{
  color: var(--accent);
  text-decoration: none;
  font-weight: 600;
}}
section {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 20px;
  margin-bottom: 16px;
}}
h2 {{ margin-top: 0; font-size: 1.25rem; color: var(--accent); }}
.skills-list {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  list-style: none;
  padding: 0;
  margin: 0;
}}
.skills-list li {{
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 4px 12px;
  font-size: 0.9rem;
}}
.muted {{ color: var(--muted); }}
@media (max-width: 640px) {{
  header h1 {{ font-size: 1.5rem; }}
  .container {{ padding: 16px 12px 32px; }}
  section {{ padding: 16px; }}
}}
"""


def render_portfolio_html(
    portfolio: Dict[str, Any],
    *,
    theme: str = "minimal",
    include_email: bool = False,
    include_phone: bool = False,
    include_address: bool = False,
    inline_css: bool = False,
) -> str:
    """
    Render a single-page responsive HTML portfolio with strict HTML escaping.

    Contact details (email, phone, address) are excluded by default unless explicitly opted in.
    """
    esc = lambda val: html.escape(str(val or ""), quote=True)

    name = esc(portfolio.get("name") or "Student Portfolio")
    about = esc(portfolio.get("about") or "")
    skills = [esc(s) for s in (portfolio.get("skills") or []) if str(s).strip()]
    projects = [esc(p) for p in (portfolio.get("projects") or []) if str(p).strip()]
    education = [esc(e) for e in (portfolio.get("education") or []) if str(e).strip()]

    contact_items: List[str] = []
    if include_email and portfolio.get("email"):
        e_val = esc(portfolio["email"])
        contact_items.append(f"<li><strong>Email:</strong> {e_val}</li>")
    if include_phone and portfolio.get("phone"):
        p_val = esc(portfolio["phone"])
        contact_items.append(f"<li><strong>Phone:</strong> {p_val}</li>")
    if include_address and portfolio.get("address"):
        a_val = esc(portfolio["address"])
        contact_items.append(f"<li><strong>Address:</strong> {a_val}</li>")
    if portfolio.get("github"):
        gh_val = esc(portfolio["github"])
        contact_items.append(f"<li><strong>GitHub:</strong> {gh_val}</li>")
    if portfolio.get("linkedin"):
        li_val = esc(portfolio["linkedin"])
        contact_items.append(f"<li><strong>LinkedIn:</strong> {li_val}</li>")

    skills_html = (
        '<ul class="skills-list">' + "".join(f"<li>{s}</li>" for s in skills) + "</ul>"
        if skills
        else '<p class="muted">No skills listed.</p>'
    )
    projects_html = (
        "<ul>" + "".join(f"<li>{p}</li>" for p in projects) + "</ul>"
        if projects
        else '<p class="muted">No projects listed.</p>'
    )
    education_html = (
        "<ul>" + "".join(f"<li>{e}</li>" for e in education) + "</ul>"
        if education
        else '<p class="muted">No education details listed.</p>'
    )
    contact_html = (
        "<ul>" + "".join(contact_items) + "</ul>"
        if contact_items
        else '<p class="muted">Contact details are private by default.</p>'
    )

    css_block = (
        f"<style>{build_portfolio_css(theme)}</style>"
        if inline_css
        else '<link rel="stylesheet" href="styles.css">'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{name} - Portfolio</title>
  {css_block}
</head>
<body>
  <div class="container">
    <header>
      <h1>{name}</h1>
      <nav aria-label="Portfolio sections">
        <a href="#about">About</a>
        <a href="#skills">Skills</a>
        <a href="#projects">Projects</a>
        <a href="#education">Education</a>
        <a href="#contact">Contact</a>
      </nav>
    </header>
    <main>
      <section id="about">
        <h2>About</h2>
        <p>{about if about else '<span class="muted">No summary provided.</span>'}</p>
      </section>
      <section id="skills">
        <h2>Skills</h2>
        {skills_html}
      </section>
      <section id="projects">
        <h2>Projects</h2>
        {projects_html}
      </section>
      <section id="education">
        <h2>Education</h2>
        {education_html}
      </section>
      <section id="contact">
        <h2>Contact</h2>
        {contact_html}
      </section>
    </main>
  </div>
</body>
</html>
"""


def export_portfolio_zip(
    portfolio: Dict[str, Any],
    *,
    theme: str = "minimal",
    include_email: bool = False,
    include_phone: bool = False,
    include_address: bool = False,
) -> bytes:
    """Package static portfolio files (``index.html``, ``styles.css``, ``README.md``) into a ZIP."""
    index_html = render_portfolio_html(
        portfolio,
        theme=theme,
        include_email=include_email,
        include_phone=include_phone,
        include_address=include_address,
        inline_css=False,
    )
    styles_css = build_portfolio_css(theme)
    readme_md = (
        "# Static Portfolio Site\n\n"
        "Open `index.html` in any browser to view offline.\n\n"
        "## Host on GitHub Pages\n"
        "1. Create a new GitHub repository (e.g. `username.github.io`).\n"
        "2. Upload `index.html` and `styles.css` to the root of the `main` branch.\n"
        "3. Open **Settings -> Pages**, choose **Deploy from a branch** (`main` / `/ (root)`), and save.\n"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.html", index_html)
        zf.writestr("styles.css", styles_css)
        zf.writestr("README.md", readme_md)
    return buf.getvalue()
