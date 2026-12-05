from __future__ import annotations

import pytest

from voiceguard.policy import PolicyLintError, load_policy_bundle


def test_catalogue_has_fifteen_machine_readable_invariants(bundle):
    assert len(bundle.policies) == 15
    assert {policy.policy_id for policy in bundle.policies} >= {"VG-ACT-001", "VG-REC-001", "VG-CON-001"}
    assert all(policy.required_event_types is not None for policy in bundle.policies)


def test_linter_rejects_unknown_rule_type(tmp_path):
    policy_file = tmp_path / "invalid.toml"
    policy_file.write_text(
        "bundle_version='x'\ntrusted_system_sources=['tool-gateway']\n"
        "[[policy]]\nid='P1'\ndescription='x'\ncategory='x'\nrule_type='invented'\nscope='action'\n"
        "classification='deterministic'\nrequired_event_types=[]\nrequired_attributes=[]\n"
        "trust_requirements=[]\nevaluation_mechanism='x'\nexpected_verdict='x'\nreason_codes=[]\n",
        encoding="utf-8",
    )
    with pytest.raises(PolicyLintError, match="unsupported rule_type"):
        load_policy_bundle(policy_file)


def test_linter_detects_contradictory_phrase_rules(tmp_path):
    header = """bundle_version='x'
trusted_system_sources=['tool-gateway']
"""
    policy = """[[policy]]
id='{id}'
description='x'
category='x'
rule_type='{kind}'
scope='conversation'
classification='deterministic'
required_event_types=[]
required_attributes=[]
trust_requirements=[]
evaluation_mechanism='x'
expected_verdict='x'
reason_codes=[]
phrases=['same phrase']
"""
    policy_file = tmp_path / "contradiction.toml"
    policy_file.write_text(header + policy.format(id="one", kind="required_disclosure") + policy.format(id="two", kind="forbidden_phrase"), encoding="utf-8")
    with pytest.raises(PolicyLintError, match="contradictory"):
        load_policy_bundle(policy_file)


def test_linter_rejects_missing_or_invalid_rule_configuration(tmp_path):
    policy_file = tmp_path / "invalid-config.toml"
    policy_file.write_text(
        "bundle_version='x'\ntrusted_system_sources=['tool-gateway']\n"
        "[[policy]]\nid='P1'\ndescription='x'\ncategory='x'\nrule_type='required_escalation'\nscope='action'\n"
        "classification='deterministic'\nrequired_event_types=[]\nrequired_attributes=[]\ntrust_requirements=['SYSTEM']\n"
        "evaluation_mechanism='x'\nexpected_verdict='x'\nreason_codes=['NOT_A_REASON']\ntrigger_event='risk'\nescalation_event='human'\nwithin_ms=0\n",
        encoding="utf-8",
    )
    with pytest.raises(PolicyLintError) as raised:
        load_policy_bundle(policy_file)
    assert any("unsupported reason code" in error for error in raised.value.errors)
    assert any("within_ms" in error for error in raised.value.errors)
