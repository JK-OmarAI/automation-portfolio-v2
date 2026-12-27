"""Scope a brief to demonstrable projects. Only explicitly listed lab evidence is eligible."""
from pathlib import Path
import re
import sys
import json

CATALOG = {
    "03": ("03-smart-returns", "returns refund exchange policy"),
    "05": ("05-data-sync", "sync api pagination python"),
    "06": ("06-crm-router", "crm webhook routing python retry"),
    "07": ("07-lead-qualification", "lead qualification scoring python n8n"),
    "08": ("08-data-ingestion", "pipeline api ingestion reporting python"),
    "09": ("09-wordpress-crm", "wordpress cf7 n8n crm webhook"),
    "10": ("10-form-intake", "wordpress form webhook idempotency"),
}


def recommend(brief, available=None):
    if not isinstance(brief, str):
        raise TypeError("Expected text")
    terms = set(re.findall(r"[a-z0-9]+", brief.casefold()))
    terms |= {word[:-1] for word in terms if word.endswith("s")}
    matches = []
    for number, (folder, tools) in CATALOG.items():
        if available is None:
            if not (Path(__file__).resolve().parents[1]/folder/"README.md").is_file():
                continue
        elif number not in available:
            continue
        overlap = sorted(terms.intersection(tools.split()))
        if overlap:
            matches.append(dict(number=number, evidence="synthetic", terms=overlap,
                                reference=folder+"/README.md", human_review=True))
    return sorted(matches, key=lambda match: (-len(match["terms"]), match["number"]))[:3]


def assess(opportunity, available=None):
    """Produce a detached evidence note from explicit skills, leaving the lifecycle unchanged."""
    if not isinstance(opportunity, dict):
        raise ValueError("Expected an opportunity object")
    metadata = opportunity.get("platform_metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("Expected metadata object")
    skills = metadata.get("required_skills", [])
    if not isinstance(skills, list) or len(skills) > 64 or any(
        not isinstance(skill, str) or not skill.strip() or len(skill) > 100 for skill in skills
    ):
        raise ValueError("Invalid skill list")
    aliases = {"webhooks": "webhook", "apis": "api", "contact form 7": "cf7",
               "wordpress": "wordpress", "ووردبريس": "wordpress", "بايثون": "python"}
    requested = {skill.strip().casefold() for skill in skills}
    requested = {aliases.get(term, term) for term in requested}
    known = {term for _, terms in CATALOG.values() for term in terms.split()}
    # Match exact known tags only. Never copy free text, client data or unknown terms.
    matches = recommend(" ".join(sorted(requested & known)), available=available)
    for match in matches:
        match["terms"] = sorted(requested.intersection(match["terms"]))
    matches = [match for match in matches if match["terms"]]
    shown = {term for match in matches for term in match["terms"]}
    return {
        "evidence_match": matches,
        "unsupported_count": len(requested - shown) if requested else None,
        "single_example_covers_terms": any(set(m["terms"]) == requested for m in matches),
        "human_review": True,
    }


if __name__ == "__main__":
    print(json.dumps(recommend(" ".join(sys.argv[1:])), indent=2))
