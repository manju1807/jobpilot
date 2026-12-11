"""scoring/jdmatch.py with fixed fixtures and hand-computed expected numbers (section 12)."""

from __future__ import annotations

import json

import pytest

from jobpilot.scoring import jdmatch

RESUME = """Asha Rao
Frontend Engineer | asha@example.com | +00 0000 000000

SUMMARY
Frontend engineer with 5 years of experience. Strong communication.

EXPERIENCE
Frontend Developer, Example Labs (2021-2026)
- Built a ReactJS and TypeScript dashboard used by 40k users, cutting load time 35%.
- Set up Jest and Cypress tests in GitHub Actions.

PROJECTS
- Open-source Next.js starter with Tailwind CSS.

SKILLS
JavaScript, TypeScript, React, Redux, Node.js, Docker, GraphQL

EDUCATION
B.Tech in Computer Science, Example Institute of Technology, 2020
"""

JD = {
    "title": "Senior Frontend Engineer",
    "required": ["React", "TypeScript", "Redux", "GraphQL"],
    "preferred": "Docker, Kubernetes",
    "education": "Bachelor's degree in Computer Science or related field",
    "soft": ["communication", "mentoring"],
}

JD_TEXT = """Job Title: Senior Frontend Engineer (Remote)

About us
We are a fintech company running on AWS.

Requirements
- 4+ years with React and TypeScript
- Experience with Redux or similar state management
- B.E./B.Tech in Computer Science or equivalent
- Strong communication skills

Nice to have
- GraphQL, Docker
- Experience with Go is a plus
"""


def _terms(result):
    return {item["term"]: (item["m"], item["where"]) for item in result["terms"]}


def test_reference_fixture_score():
    result = jdmatch.score(RESUME, JD)
    # earned = 3(react) + 3(typescript) + 1.8(redux) + 1.8(graphql) + 3(title) + 2(education)
    #        + 0.9(docker) + 0(kubernetes) + 0.3(communication) + 0(mentoring) = 15.8
    # total  = 3*4 + 3 + 2 + 1.5*2 + 0.5*2 = 21
    assert result["earned_weight"] == 15.8
    assert result["total_weight"] == 21.0
    assert result["score"] == 75.2
    assert result["weights"] == {"required": 3.0, "title": 3.0, "preferred": 1.5, "education": 2.0, "soft": 0.5}
    terms = _terms(result)
    assert terms["react"] == (1.0, "bullets")
    assert terms["typescript"] == (1.0, "bullets")
    assert terms["redux"] == (0.6, "skills")
    assert terms["graphql"] == (0.6, "skills")
    assert terms["Senior Frontend Engineer"] == (1.0, "bullets")
    assert terms["Bachelor's degree in Computer Science or related field"] == (1.0, "education")
    assert terms["docker"] == (0.6, "skills")
    assert terms["kubernetes"] == (0.0, "absent")
    assert terms["communication"] == (0.6, "elsewhere")
    assert terms["mentoring"] == (0.0, "absent")
    assert {m["term"] for m in result["missing"]} == {"kubernetes", "mentoring"}
    assert all(m["m"] > 0 for m in result["matched"])
    json.dumps(result)


def test_second_fixture_score():
    resume = "EXPERIENCE\n- Automated reports in Python for 3 teams\nSKILLS\nSQL, AWS\nSUMMARY\nTeam player"
    jd = {"required": "python, sql", "preferred": ["aws"], "soft": ["teamwork"]}
    result = jdmatch.score(resume, jd)
    # (3*1.0 + 3*0.6 + 1.5*0.6 + 0.5*0.6) / (3 + 3 + 1.5 + 0.5) = 6.0 / 8 = 75.0
    assert result["score"] == 75.0
    assert _terms(result)["teamwork"] == (0.6, "elsewhere")


def test_all_present_and_all_absent():
    resume = "EXPERIENCE\n- Data Engineer building Python and Airflow pipelines\n- Mentoring juniors\nEDUCATION\nM.Tech"
    jd = {"title": "Data Engineer", "required": ["python"], "preferred": ["airflow"],
          "education": ["B.Tech"], "soft": ["mentoring"]}
    assert jdmatch.score(resume, jd)["score"] == 100.0
    assert jdmatch.score("Nothing relevant here.", jd)["score"] == 0.0


def test_stuffing_guard():
    stuffed = "SKILLS\nReact, React.js, ReactJS, React\nEXPERIENCE\n- Built APIs"
    result = jdmatch.score(stuffed, {"required": ["react"]})
    assert _terms(result)["react"] == (0.3, "stuffed")
    assert result["score"] == 30.0
    three = "SKILLS\nReact, React.js, ReactJS\nEXPERIENCE\n- Built APIs"
    assert _terms(jdmatch.score(three, {"required": ["react"]}))["react"] == (0.6, "skills")
    with_bullet = stuffed + "\n- Shipped a React app"
    assert _terms(jdmatch.score(with_bullet, {"required": ["react"]}))["react"] == (1.0, "bullets")


def test_synonyms_match_both_ways():
    resume = "EXPERIENCE\n- Ran workloads on k8s and Amazon Web Services\n- Wrote Golang services"
    result = jdmatch.score(resume, {"required": ["Kubernetes", "aws", "go"]})
    assert result["score"] == 100.0
    assert jdmatch.canonical("ReactJS") == "react"
    assert jdmatch.canonical("Some Unknown Tool") == "some unknown tool"


def test_word_boundaries():
    assert jdmatch.count_term("java", "JavaScript and TypeScript") == 0
    assert jdmatch.count_term("java", "Java, Spring") == 1
    assert jdmatch.count_term("c", "C/C++ and C#") == 1
    assert jdmatch.count_term("c++", "C/C++ and C#") == 1
    assert jdmatch.count_term("c#", "C/C++ and C#") == 1
    assert jdmatch.count_term("react", "react.js") == 1
    assert jdmatch.count_term("node.js", "Node.js.") == 1
    assert jdmatch.count_term("machine learning", "machine-learning models") == 1


def test_case_sensitive_short_terms():
    assert jdmatch.count_term("go", "my go-to approach; ready to go") == 0
    assert jdmatch.count_term("go", "Wrote services in Go") == 1
    assert jdmatch.count_term("r", "R&D lead") == 0
    assert jdmatch.count_term("excel", "excel in teams") == 0
    assert jdmatch.count_term("excel", "Advanced Excel") == 1


def test_resume_zones():
    zones = jdmatch.split_resume(
        "Asha Rao\n- loose bullet\nintro line\n## Technical Skills:\nPython\n"
        "Work Experience\nAnalyst at Example Labs\nEducation\nBSc Maths\nSkills: Pandas"
    )
    assert zones["bullets"] == "- loose bullet\nAnalyst at Example Labs"
    assert zones["skills"] == "Python\nPandas"
    assert zones["other"] == "Asha Rao\nintro line\nBSc Maths"


@pytest.mark.parametrize(
    "requirement, resume, expected",
    [
        ("Bachelor's degree", "EDUCATION\nM.Sc Physics", (1.0, "education")),
        ("Bachelor's degree", "EDUCATION\nDiploma in IT", (0.0, "absent")),
        ("Master's in Computer Science", "EDUCATION\nB.Tech CSE", (0.0, "absent")),
        ("B.Tech in Computer Science", "EDUCATION\nB.Tech Mechanical", (0.6, "degree-other-field")),
        ("B.Tech in Computer Science or related field", "EDUCATION\nB.Tech Mechanical", (1.0, "education")),
        ("BS in Computer Science", "EDUCATION\nBS, Computer Science", (1.0, "education")),
        ("PhD", "EDUCATION\nPh.D. in Statistics", (1.0, "education")),
        ("CFA charter", "CERTIFICATIONS\nCFA Charter holder", (1.0, "education")),
        ("CFA charter", "nothing", (0.0, "absent")),
    ],
)
def test_education_matching(requirement, resume, expected):
    assert jdmatch.match_education(requirement, resume) == expected


def test_ms_office_is_not_a_masters():
    assert jdmatch.degree_level("Skilled in MS Office") is None
    assert jdmatch.degree_level("MS in Data Science") == 3


@pytest.mark.parametrize(
    "title, core",
    [
        ("Senior Frontend Engineer", "frontend engineer"),
        ("Sr. Front-end Developer - Payments", "frontend developer"),
        ("Full Stack Engineer II (Remote)", "fullstack engineer"),
        ("QA Lead", "qa lead"),
    ],
)
def test_title_core(title, core):
    assert jdmatch.title_core(title) == core


def test_title_matches_role_synonyms():
    zones = jdmatch.split_resume("EXPERIENCE\nFront End Developer, Example Labs")
    assert jdmatch.match_title("Senior Frontend Engineer", zones) == (1.0, "bullets")
    zones = jdmatch.split_resume("Asha Rao, Frontend Engineer\nEXPERIENCE\n- Built things")
    assert jdmatch.match_title("Frontend Engineer", zones) == (0.6, "elsewhere")
    assert jdmatch.match_title("Senior", zones) == (0.0, "absent")


def test_string_inputs_and_dedup():
    result = jdmatch.score("EXPERIENCE\n- React", {"required": "React and Redux; GraphQL", "preferred": "reactjs, vue"})
    types = {item["term"]: item["type"] for item in result["terms"]}
    assert types == {"react": "required", "redux": "required", "graphql": "required", "vue": "preferred"}


def test_empty_jd_has_no_score():
    result = jdmatch.score("anything", {})
    assert result["score"] is None and result["terms"] == []
    assert jdmatch.score("", {"required": [None, "", "  "]})["score"] is None


def test_extract_terms_from_sections():
    terms = jdmatch.extract_terms(JD_TEXT)
    assert terms == {
        "title": "Senior Frontend Engineer (Remote)",
        "required": ["react", "typescript", "redux"],
        "preferred": ["graphql", "docker", "go", "aws"],
        "education": ["B.E./B.Tech in Computer Science or equivalent"],
        "soft": ["communication"],
    }


def test_extract_terms_without_sections():
    text = "Backend Developer\nWe need someone strong in Python, Django and PostgreSQL. Docker is a plus."
    terms = jdmatch.extract_terms(text)
    assert terms["title"] == "Backend Developer"
    assert terms["required"] == ["python", "django", "postgresql"]
    assert terms["preferred"] == ["docker"]
    assert terms["education"] == [] and terms["soft"] == []


def test_extracted_terms_feed_score():
    result = jdmatch.score(RESUME, jdmatch.extract_terms(JD_TEXT))
    assert result["score"] is not None and 0 <= result["score"] <= 100
    assert _terms(result)["go"] == (0.0, "absent")
