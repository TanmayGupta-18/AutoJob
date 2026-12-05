"""Skill normalisation, alias resolution, and a small lexicon for deterministic fallback.

``normalize_text`` mirrors ``app.modules.profile.service.normalize_skill`` (casefold +
collapsed whitespace) so catalog ``Skill.normalized_name`` values stay consistent. It is
re-stated here only to keep the matching core importable without a database stack.
"""

from __future__ import annotations

import re

# alias (normalised) -> canonical (normalised)
ALIASES: dict[str, str] = {
    "js": "javascript", "ecmascript": "javascript", "es6": "javascript",
    "ts": "typescript", "py": "python", "python3": "python",
    "reactjs": "react", "react.js": "react", "react js": "react",
    "nodejs": "node.js", "node": "node.js", "node js": "node.js",
    "vuejs": "vue", "vue.js": "vue", "angularjs": "angular", "angular.js": "angular",
    "nextjs": "next.js", "next": "next.js", "expressjs": "express", "express.js": "express",
    "postgres": "postgresql", "psql": "postgresql", "pg": "postgresql",
    "mongo": "mongodb", "mssql": "sql server", "ms sql": "sql server",
    "k8s": "kubernetes", "golang": "go", "cpp": "c++", "csharp": "c#", "c sharp": "c#",
    "dotnet": ".net", "dot net": ".net", "aws cloud": "aws", "amazon web services": "aws",
    "gcp": "google cloud", "google cloud platform": "google cloud",
    "ml": "machine learning", "dl": "deep learning", "nlp": "natural language processing",
    "gen ai": "generative ai", "genai": "generative ai", "llms": "llm",
    "large language models": "llm", "large language model": "llm",
    "ci/cd": "ci/cd", "cicd": "ci/cd", "ci cd": "ci/cd",
    "rest": "rest api", "restful": "rest api", "restful api": "rest api",
    "restful apis": "rest api", "rest apis": "rest api", "apis": "rest api",
    "scikit learn": "scikit-learn", "sklearn": "scikit-learn", "tf": "tensorflow",
    "html5": "html", "css3": "css", "tailwindcss": "tailwind css", "tailwind": "tailwind css",
    "sql db": "sql", "mysql db": "mysql", "github actions": "github actions",
    "gitlab ci": "gitlab ci", "springboot": "spring boot", "spring-boot": "spring boot",
    "fast api": "fastapi", "tensor flow": "tensorflow", "pytorch": "pytorch", "torch": "pytorch",
    "ms excel": "excel", "microsoft excel": "excel", "powerbi": "power bi",
}

# Canonical names used by the offline heuristic extractor.
LEXICON: tuple[str, ...] = (
    "python", "java", "javascript", "typescript", "go", "rust", "c", "c++", "c#", "ruby", "php",
    "kotlin", "swift", "scala", "r", "sql", "bash", "react", "angular", "vue", "next.js",
    "node.js", "express", "django", "flask", "fastapi", "spring boot", ".net", "html", "css",
    "tailwind css", "redux", "graphql", "rest api", "grpc", "postgresql", "mysql", "mongodb",
    "redis", "elasticsearch", "sql server", "oracle", "sqlite", "kafka", "rabbitmq", "spark",
    "hadoop", "airflow", "dbt", "snowflake", "aws", "azure", "google cloud", "docker",
    "kubernetes", "terraform", "ansible", "jenkins", "github actions", "gitlab ci", "ci/cd",
    "linux", "git", "machine learning", "deep learning", "natural language processing",
    "computer vision", "generative ai", "llm", "tensorflow", "pytorch", "scikit-learn",
    "pandas", "numpy", "power bi", "tableau", "excel", "data analysis", "data structures",
    "algorithms", "microservices", "system design", "agile", "scrum", "jira", "selenium",
    "pytest", "junit", "cypress", "figma", "pgvector", "langchain", "rag", "prometheus",
    "grafana", "react native", "flutter", "android", "ios", "opencv", "mlops",
)


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).casefold()


def canonical_skill(value: str) -> str:
    """Return the canonical normalised form of a skill name."""
    norm = normalize_text(value).strip(" .,;:-")
    return ALIASES.get(norm, norm)


def skill_pattern(canonical: str) -> re.Pattern[str]:
    """Whole-token regex for a skill (handles c++, c#, .net, node.js)."""
    variants = {canonical} | {a for a, c in ALIASES.items() if c == canonical}
    body = "|".join(re.escape(v) for v in sorted(variants, key=len, reverse=True))
    return re.compile(rf"(?<![\w+#.]){'(?:' + body + ')'}(?![\w+#]|\.\w)", re.IGNORECASE)
