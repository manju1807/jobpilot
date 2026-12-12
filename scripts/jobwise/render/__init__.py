"""Resume rendering: resume data (schemas/resume-data.schema.json) to LaTeX, Markdown, DOCX and PDF.

* `data`: load, validate and prefill resume data; template and example paths.
* `inline`: the one inline markup, ``**bold**``, and escaping for each format.
* `latex`: fill templates/resume/jobwise-resume.tex (design system kept as is).
* `markdown`: a plain Markdown copy, used by `resume score`, `ats-preview` and `tailor-check`.
* `docx_out`: an ATS-safe single-column DOCX (python-docx, installed on demand).
* `pdf`: compile the LaTeX with a local TeX engine when one is installed.
"""
