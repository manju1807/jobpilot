# Jobwise resume template

A one-page, single-column resume design that ATS parsers read cleanly: real text, IBM
Plex Sans, no hyphenation, no ligatures, Unicode-mapped glyphs and dates inline on
education lines. The sample content is fictional.

| File | What it is |
|---|---|
| `jobwise-resume.tex` | The template: a design system (sizes, colours, spacing, macros) plus a marked content region |
| `example-resume.json` | The sample content as resume data (`schemas/resume-data.schema.json`) |

## Use it with Jobwise

Type `/jobwise:resume-builder`. It fills resume data from your verified profile and
original resume, renders `.tex`, `.md` and `.docx` (and `.pdf` when a TeX engine such as
tectonic or xelatex is installed), and checks every claim against your original resume.

From the CLI:

```
python scripts/jobwise.py resume template --from-profile
python scripts/jobwise.py resume render ~/Jobwise/resumes/data/resume.json --format tex,md,docx,pdf
```

`resume render` replaces only the regions between `% @jobwise-metadata-begin`/`-end`
and `% @jobwise-body-begin`/`-end`; the design system stays as it is.

## Use it on its own

Upload `jobwise-resume.tex` to Overleaf (New Project > Upload Project), set Menu >
Compiler to XeLaTeX, and edit the content region. pdfLaTeX and LuaLaTeX also work.

## Resume data in short

```json
{
  "version": 1,
  "header": {"name": "...", "location": "...", "email": "...", "links": [{"url": "https://..."}]},
  "summary": "Text with **bold** for results and scale figures.",
  "skills": [{"label": "Languages", "items": "TypeScript, Python"}],
  "experience": [{"organisation": "...", "about": "...", "role": "...", "start": "Jan 2024",
                  "end": "Present", "location": "...", "bullets": ["..."]}],
  "projects": [{"name": "...", "url": "https://...", "dates": "2025", "bullets": ["..."]}],
  "education": [{"institution": "...", "degree": "...", "grade": "CGPA: **8.1/10**", "dates": "2018 – 2022"}],
  "extra_sections": [{"title": "Certifications", "items": ["..."]}]
}
```

All text is plain: LaTeX and Markdown characters are escaped for you, and only
http(s), mailto and tel links are linked.
