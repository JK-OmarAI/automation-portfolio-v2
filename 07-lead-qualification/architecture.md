# Scoring and review

The [processor](lead_processor.py) assigns up to 35 points for budget, 30 for service fit, 20 for timeline and 15 for the domain rule. These are sample heuristics, not probabilities. Review the factor breakdown before acting.

The local fingerprint is based on normalized email and company. SQLite arbitrates concurrent inserts. Pending entries are ranked for human review and a conditional update accepts the decision once. The manual workflow preview has no database, active trigger, external credentials or delivery step.
