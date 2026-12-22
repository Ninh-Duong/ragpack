"""Scan profiles: limits and time budgets for the deterministic scan."""

PROFILES = {
    "quick": {
        "max_files": 2_000,
        "max_bytes": 20 * 1024**2,
        "checks": ["gitleaks"],
        "module_pages": 5,
        "budget_seconds": 60,
    },
    "standard": {
        "max_files": 20_000,
        "max_bytes": 200 * 1024**2,
        "checks": ["gitleaks", "osv-scanner", "semgrep"],
        "module_pages": 15,
        "budget_seconds": 300,
    },
    "deep": {
        "max_files": 100_000,
        "max_bytes": 1024**3,
        "checks": ["gitleaks", "osv-scanner", "semgrep"],
        "module_pages": None,  # every module
        "budget_seconds": 1200,
    },
}


def get(name: str) -> dict:
    if name not in PROFILES:
        raise ValueError(f"unknown profile {name!r}; choose one of {', '.join(PROFILES)}")
    return PROFILES[name]
