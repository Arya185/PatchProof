import json
import os
from pathlib import Path

from datasets import load_dataset

TARGETS = [
    "sympy__sympy-20590",
    "sympy__sympy-18199",
    "sympy__sympy-12419",
]

DATASETS = {
    "verified": "SWE-bench/SWE-bench_Verified",
    "lite": "SWE-bench/SWE-bench_Lite",
}

records = {}
membership = {}

for name, dataset_id in DATASETS.items():
    dataset = load_dataset(
        dataset_id,
        split="test",
    )

    for row in dataset:
        if row["repo"] != "sympy/sympy":
            continue

        instance_id = row["instance_id"]

        membership.setdefault(
            instance_id, []
        ).append(name)

        records.setdefault(instance_id, row)

selected = []

for instance_id in TARGETS:
    if instance_id not in records:
        print(f"NOT FOUND: {instance_id}")
        continue

    row = records[instance_id]

    public = {
        "instance_id": instance_id,
        "repo": row["repo"],
        "base_commit": row["base_commit"],
        "version": row["version"],
        "problem_statement": row["problem_statement"],
        "datasets": membership[instance_id],
    }

    private = {
        "instance_id": instance_id,
        "patch": row["patch"],
        "test_patch": row["test_patch"],
        "FAIL_TO_PASS": row["FAIL_TO_PASS"],
        "PASS_TO_PASS": row["PASS_TO_PASS"],
        "environment_setup_commit":
            row.get("environment_setup_commit"),
        "eval_script": row.get("eval_script"),
    }

    public_dir = Path("cases") / instance_id
    # Private evaluation data lives OUTSIDE the repository (see docs/BENCHMARK_PROTOCOL.md).
    private_dir = (
        Path(os.environ.get(
            "PATCHPROOF_EVALUATOR_DIR",
            Path(__file__).resolve().parents[2]
            / "PatchProof-Evaluator" / "evaluator_private",
        )) / instance_id
    )

    public_dir.mkdir(parents=True, exist_ok=True)
    private_dir.mkdir(parents=True, exist_ok=True)

    (public_dir / "case.json").write_text(
        json.dumps(public, indent=2)
    )

    (private_dir / "evaluation.json").write_text(
        json.dumps(private, indent=2)
    )

    selected.append(public)

    print("\nSELECTED:", instance_id)
    print("Dataset:", membership[instance_id])
    print("Commit:", row["base_commit"])
    print("Version:", row["version"])

    print(
        "Held-out tests:",
        row["FAIL_TO_PASS"]
    )

print("\nALTERNATIVE VERIFIED SYMPY CASES")

alternatives = []

for instance_id, row in records.items():
    if "verified" not in membership[instance_id]:
        continue

    if instance_id in TARGETS:
        continue

    alternatives.append({
        "instance_id": instance_id,
        "base_commit": row["base_commit"],
        "version": row["version"],
        "title": row["problem_statement"].splitlines()[0],
        "patch_lines": len(row["patch"].splitlines()),
    })

alternatives.sort(key=lambda x: x["patch_lines"])

for item in alternatives[:15]:
    print(json.dumps(item))

Path("cases/manifest.json").write_text(
    json.dumps(selected, indent=2)
)