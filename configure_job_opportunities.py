"""Privately configure the Job Opportunities API key."""

import getpass
from pathlib import Path


def configure_job_opportunities(environment_path=None):
    path = Path(environment_path or Path(__file__).resolve().parent / ".env")
    api_key = getpass.getpass("Job Opportunities API key (input hidden): ").strip()
    if not api_key:
        raise ValueError("A non-empty Job Opportunities API key is required.")
    retained = []
    if path.exists():
        retained = [line for line in path.read_text(encoding="utf-8").splitlines()
                    if not line.strip().startswith("JOB_OPPORTUNITIES_API_KEY=")]
    retained.append("JOB_OPPORTUNITIES_API_KEY=" + api_key)
    path.write_text("\n".join(retained).strip() + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    configured = configure_job_opportunities()
    print(f"Job Opportunities API key saved privately in {configured}")
    print("The .env file is excluded from Git.")
