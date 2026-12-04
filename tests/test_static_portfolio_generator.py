import io
from pathlib import Path
import unittest
import zipfile

from utils.static_portfolio_generator import (
    PORTFOLIO_THEMES,
    build_portfolio_css,
    export_portfolio_zip,
    extract_portfolio_from_resume,
    render_portfolio_html,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


class StaticPortfolioGeneratorTests(unittest.TestCase):
    def test_extracts_resume_sections_and_excludes_contact_details_by_default(self):
        resume_text = """
        Alex Student
        alex.student@example.com | +91 9876543210 | 42 College Road, 560001
        github.com/alexstudent | linkedin.com/in/alexstudent

        Summary
        Computer science student building backend APIs.

        Skills
        Python, Flask, SQL

        Projects
        Campus Placement Portal using Flask and SQLite

        Education
        B.Tech Computer Science, State University
        """
        portfolio = extract_portfolio_from_resume(resume_text)
        self.assertEqual(portfolio["name"], "Alex Student")
        self.assertIn("Python", portfolio["skills"])
        self.assertIn("Campus Placement Portal using Flask and SQLite", portfolio["projects"])

        # Default export excludes phone, address, and email
        html_default = render_portfolio_html(portfolio)
        self.assertNotIn("+91 9876543210", html_default)
        self.assertNotIn("42 College Road, 560001", html_default)
        self.assertNotIn("alex.student@example.com", html_default)

        # Opting in includes them
        html_opt_in = render_portfolio_html(
            portfolio,
            include_email=True,
            include_phone=True,
            include_address=True,
        )
        self.assertIn("+91 9876543210", html_opt_in)
        self.assertIn("42 College Road, 560001", html_opt_in)
        self.assertIn("alex.student@example.com", html_opt_in)

    def test_all_text_is_html_escaped(self):
        xss_portfolio = {
            "name": '<script>alert("xss")</script> & Co',
            "about": 'Built <img src=x onerror=alert(1)> & "fast" APIs',
            "skills": ['<b>Python</b>'],
            "projects": ['<script>evil()</script>'],
            "education": ['B.Tech <CS>'],
        }
        html_out = render_portfolio_html(xss_portfolio)
        self.assertNotIn("<script>", html_out)
        self.assertNotIn("<img ", html_out)
        self.assertIn("&lt;script&gt;", html_out)
        self.assertIn("&amp;", html_out)

    def test_offline_mobile_responsive_and_themes_and_zip_export(self):
        self.assertGreaterEqual(len(PORTFOLIO_THEMES), 3)
        self.assertNotEqual(build_portfolio_css("minimal"), build_portfolio_css("slate"))
        self.assertIn("@media (max-width: 640px)", build_portfolio_css("minimal"))

        portfolio = {
            "name": "Alex Student",
            "about": "CS undergrad",
            "skills": ["Python"],
            "projects": ["Portfolio Generator"],
            "education": ["B.Tech CS"],
            "email": "alex@example.com",
            "phone": "555-123-4567",
            "address": "123 Main St",
        }
        zip_bytes = export_portfolio_zip(portfolio, theme="warm")
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = set(zf.namelist())
            self.assertEqual(names, {"index.html", "styles.css", "README.md"})
            index_html = zf.read("index.html").decode("utf-8")
            styles_css = zf.read("styles.css").decode("utf-8")
            readme_md = zf.read("README.md").decode("utf-8")

        self.assertIn('name="viewport"', index_html)
        self.assertIn('href="styles.css"', index_html)
        self.assertNotIn("https://cdn.", index_html)
        self.assertNotIn("555-123-4567", index_html)
        self.assertNotIn("123 Main St", index_html)
        self.assertIn("#faf7f2", styles_css)
        self.assertIn("GitHub Pages", readme_md)

    def test_guide_ui_and_routes_exist(self):
        guide = REPO_ROOT / "docs" / "GITHUB_PAGES_PORTFOLIO_GUIDE.md"
        self.assertTrue(guide.is_file())
        self.assertIn("GitHub Pages", guide.read_text(encoding="utf-8"))

        template = (REPO_ROOT / "templates" / "static_portfolio.html").read_text(encoding="utf-8")
        self.assertIn('id="optIncludePhone"', template)
        self.assertIn('id="optIncludeAddress"', template)
        self.assertIn('id="btnExportPortfolioZip"', template)

        analysis_py = (REPO_ROOT / "routes" / "analysis.py").read_text(encoding="utf-8")
        self.assertIn("/portfolio-generator", analysis_py)
        self.assertIn("/api/portfolio-generator/export-zip", analysis_py)


if __name__ == "__main__":
    unittest.main()
