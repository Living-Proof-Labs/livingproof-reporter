# SPDX-License-Identifier: Apache-2.0
"""Pilot contract: exact release transport, no broader credentialed jobs."""

import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
REGISTRY_ACTION = (
    "Living-Proof-Labs/living-proof-labs.github.io/.github/actions/manual-registry"
    "@9134867a005009d3e222af7819d2f437d55e8757 # v2.13.0"
)


def workflow(name):
    return (WORKFLOWS / name).read_text()


def jobs(text):
    body = text.split("\njobs:\n", 1)[1]
    return dict(re.findall(r"(?ms)^  ([-\w]+):\n(.*?)(?=^  [-\w]+:\n|\Z)", body))


def permissions(text, indent):
    pattern = rf"(?m)^{' ' * indent}permissions:\n((?:{' ' * (indent + 2)}[-\w]+: \w+\n)+)"
    match = re.search(pattern, text)
    assert match
    return dict(re.findall(r"([-\w]+): (\w+)", match.group(1)))


def test_registry_permissions_are_job_local_and_read_only_for_preview():
    release = workflow("release.yml")
    preview = workflow("manual-previews.yml")
    assert permissions(release, 0) == {"contents": "read"}
    assert permissions(preview, 0) == {"contents": "read"}
    for name, job in jobs(release).items():
        granted = permissions(job, 4)
        if name == "store-manual":
            assert granted == {
                "contents": "read",
                "actions": "read",
                "packages": "write",
                "attestations": "write",
                "id-token": "write",
            }
        else:
            assert "packages" not in granted and "attestations" not in granted
    assert permissions(jobs(preview)["publish-previews"], 4) == {
        "contents": "read",
        "actions": "read",
        "packages": "read",
        "attestations": "read",
        "pages": "write",
        "id-token": "write",
    }


def test_exact_release_and_no_fallback_after_registry_failure():
    release = jobs(workflow("release.yml"))
    job = release["store-manual"]
    assert "github.ref_protected" in job
    assert "github.ref == 'refs/heads/main'" in job
    assert "github.event_name == 'push'" in job
    assert "needs.release.outputs.commit == github.sha" in job
    assert permissions(release["build-manual"], 4) == {"contents": "read"}
    assert "artifact-ids: ${{ needs.build-manual.outputs.artifact-id }}" in job
    assert "sha256sum --strict -c -" in job
    assert 'test ! -L "$ROOT/artifact.tar"' in job
    assert '[[ "$ARTIFACT_ID" =~ ^[1-9][0-9]*$ ]]' in job
    assert '[[ "$TAR_SHA256" =~ ^[0-9a-f]{64}$ ]]' in job
    assert "tar-sha256: ${{ needs.build-manual.outputs.tar-sha256 }}" in job
    assert "archive: ${{ runner.temp }}/accepted-manual/artifact.tar" in job
    assert "release-commit: ${{ needs.release.outputs.commit }}" in job
    assert "needs: [release, build-manual]" in release["deploy-docs"]
    assert "if: needs.build-manual.result == 'success'" in release["deploy-docs"]
    assert "concurrency:" not in job
    # No checkout or source scripts are run in the new credentialed job.
    assert re.findall(r"(?m)^ +uses: (.+)$", job) == [
        "actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093 # v4.3.0",
        REGISTRY_ACTION,
    ]
    assert "continue-on-error" not in job

    preview = jobs(workflow("manual-previews.yml"))["publish-previews"]
    assert f"uses: {REGISTRY_ACTION}" in preview
    assert "legacy-through: v5.18.0" in preview
    assert "wait-seconds: '300'" in preview
    assert "steps.registry.outputs.restored == 'true'" in preview
    assert "steps.registry.outputs.restored == 'false'" in preview
    # The registry-backed branch must not use the legacy restore helper.
    registry, legacy = preview.split("Assemble open PR previews over registry-backed release", 1)[
        1
    ].split("Assemble open PR previews over explicitly pre-cutover release", 1)
    assert "release-workflow:" not in registry
    assert "release-workflow: release.yml" in legacy
    assert "continue-on-error" not in preview
    assert "always()" not in preview
