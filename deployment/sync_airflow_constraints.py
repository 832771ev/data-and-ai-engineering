"""Neem de Airflow-constraints over in pyproject.toml, zodat uv.lock dezelfde versies kiest als Docker.

De Docker-image installeert met pip en het constraints-bestand van Airflow. Dit script zoekt in dat
bestand de versies op van alle pakketten in uv.lock en zet ze in [tool.uv] constraint-dependencies.
Pakketten die niet in de Airflow-constraints staan (bv. pandera) laat uv zelf oplossen.

Opnieuw draaien na een Airflow-upgrade of na het toevoegen van een dependency:
    uv run --no-project python deployment/sync_airflow_constraints.py
Het script draait `uv lock` zelf, en herhaalt dat tot de pakketlijst niet meer verandert.
"""
import re
import subprocess
import tomllib
import urllib.request
from pathlib import Path

AIRFLOW_VERSION = "3.4.0"   # gelijk houden aan de image in deployment/Dockerfile
PYTHON_VERSION = "3.12"
CONSTRAINTS_URL = (
    f"https://raw.githubusercontent.com/apache/airflow/"
    f"constraints-{AIRFLOW_VERSION}/constraints-{PYTHON_VERSION}.txt"
)

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
LOCKFILE = ROOT / "uv.lock"
BLOCK = re.compile(r"(# BEGIN airflow-constraints\n).*?(# END airflow-constraints)", re.DOTALL)


def normalize(name: str) -> str:
    """Pakketnaam volgens PEP 503 (PyYAML en pyyaml zijn hetzelfde pakket)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def airflow_constraints() -> dict[str, str]:
    """Haal de Airflow-constraints op als {genormaliseerde naam: 'Naam==versie'}."""
    with urllib.request.urlopen(CONSTRAINTS_URL) as response:
        text = response.read().decode()
    pins = {}
    for line in text.splitlines():
        line = line.strip()
        if "==" in line and not line.startswith("#"):
            pins[normalize(line.split("==")[0])] = line
    return pins


def locked_packages() -> set[str]:
    """Namen van alle pakketten in uv.lock, behalve het project zelf."""
    lock = tomllib.loads(LOCKFILE.read_text(encoding="utf-8"))
    project = normalize(tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["name"])
    return {normalize(p["name"]) for p in lock["package"]} - {project}


def write_constraints(pins: list[str]) -> None:
    """Vervang de lijst tussen de BEGIN/END-markers in pyproject.toml."""
    lines = "".join(f'    "{pin}",\n' for pin in pins)
    block = f"constraint-dependencies = [\n{lines}]\n"
    text = PYPROJECT.read_text(encoding="utf-8")
    PYPROJECT.write_text(BLOCK.sub(lambda m: m.group(1) + block + m.group(2), text), encoding="utf-8")


def main() -> None:
    constraints = airflow_constraints()
    previous = None
    for _ in range(5):
        subprocess.run(["uv", "lock"], cwd=ROOT, check=True)
        packages = locked_packages()
        if packages == previous:
            break
        pins = sorted((constraints[p] for p in packages if p in constraints), key=str.lower)
        write_constraints(pins)
        previous = packages
    else:
        raise SystemExit("Pakketlijst bleef veranderen; controleer uv.lock handmatig.")
    not_in_airflow = sorted(packages - constraints.keys())
    print(f"{len(pins)} versies uit de Airflow-constraints vastgezet in pyproject.toml.")
    print(f"Zelf opgelost door uv (niet in Airflow-constraints): {', '.join(not_in_airflow) or '-'}")


if __name__ == "__main__":
    main()
