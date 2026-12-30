"""
What a policy's trigger may refer to, and which nodes its policy applies to.

A trigger is evaluated for the node that had the event, which is ``SELF`` in
its condition and in the values its action gives a service's inputs. That can
be any node the policy applies to -- those it targets, the members of a group
it targets, or those its type allows -- so onboarding checks the trigger
against each.
"""

import textwrap

import pytest

from tosca_core.csar import onboard_csar, validate_csar
from tosca_core.models.policy_template import ToscaPolicyTemplate

TEMPLATE = """\
tosca_definitions_version: tosca_2_0
node_types:
  Base:
    properties:
      label: {type: string, default: x}
  Sized:
    derived_from: Base
    properties:
      size: {type: integer, default: 1}
  Measured:
    derived_from: Base
    properties:
      size: {type: float, default: 1.0}
  Other: {}
group_types:
  Pool: {members: [Base]}
policy_types:
  Any: {}
  ForBase: {targets: [Base]}
  ForPool: {targets: [Pool]}
service_template:
  inputs:
    chosen: {type: string, default: none}
  node_templates:
    base: {type: Base}
    sized: {type: Sized}
    measured: {type: Measured}
    other: {type: Other}
  groups:
    pool: {type: Pool, members: [base, sized]}
    sizes: {type: Pool, members: [sized]}
    empty: {type: Pool}
  policies:
    - respond:
        type: %s
%s
"""

LABEL = "{$equal: [{$get_property: [SELF, label]}, x]}"
SIZE = "{$equal: [{$get_property: [SELF, size]}, 1]}"


def template(policy_type="Any", targets=None, condition=LABEL, value="{$get_property: [SELF, label]}",
             triggers=True):
    lines = [f"targets: [{targets}]"] if targets else []
    if triggers:
        lines += ["triggers:",
                  "  failed:",
                  "    event: on_error",
                  f"    condition: {condition}",
                  f"    action: [update: {{chosen: {value}}}]"]
    return TEMPLATE % (policy_type, textwrap.indent("\n".join(lines), " " * 8))


@pytest.fixture
def errors(catalog):
    def validate(**kwargs):
        (catalog / "service.yaml").write_text(template(**kwargs))
        return str(validate_csar(str(catalog / "service.yaml")) or "")
    return validate


@pytest.fixture
def targets(catalog):
    def onboard(**kwargs):
        (catalog / "service.yaml").write_text(template(**kwargs))
        _repository, errors = onboard_csar(str(catalog / "service.yaml"), "service")
        assert errors == {}
        return ToscaPolicyTemplate.query.one()._targets
    return onboard


@pytest.mark.parametrize("applies_to", [
    dict(targets="base"), dict(targets="base, sized"), dict(targets="pool"),
    dict(policy_type="ForBase"), dict(policy_type="ForPool")])
def test_self_is_a_node_the_policy_applies_to(errors, applies_to):
    assert not errors(**applies_to)


@pytest.mark.parametrize("applies_to", [
    dict(targets="base, sized"), dict(targets="pool"), dict(policy_type="ForPool")])
def test_a_condition_has_to_hold_for_every_node(errors, applies_to):
    found = errors(condition=SIZE, **applies_to)
    assert "'base'" in found and "'sized'" not in found


def test_a_value_in_an_update_has_to_hold_for_every_node(errors):
    assert "'other'" in errors()                      # Any: applies to every node
    assert "'other'" in errors(targets="base, other", condition="{$equal: [{$get_input: chosen}, a]}")


def test_an_update_value_has_the_type_of_the_input(errors):
    assert "incompatible" in errors(targets="sized", value="{$get_property: [SELF, size]}")


def test_one_expression_reads_one_type(errors):
    assert "different types" in errors(targets="sized, measured", condition=
                                       "{$equal: [{$get_property: [SELF, size]}, {$get_property: [SELF, size]}]}")


def test_a_condition_may_still_name_a_node(errors):
    assert not errors(targets="other", condition="{$equal: [{$get_property: [base, label]}, x]}",
                      value="{$get_input: chosen}")


def test_what_is_wrong_for_every_node_is_said_once(errors):
    found = errors(targets="base, sized", condition="{$equal: [{$get_property: [SELF, nope]}, x]}")
    assert "nope" in found and "'sized'" not in found


@pytest.mark.parametrize("applies_to, nodes", [
    (dict(targets="pool"), ["base", "sized"]),
    (dict(targets="sizes, base, sized"), ["sized", "base"]),
    (dict(policy_type="ForBase"), None),
    (dict(policy_type="ForPool"), ["base", "sized", "empty"]),
    (dict(targets="pool", triggers=False), ["pool"]),
    # No node, rather than every node
    (dict(targets="empty", condition="{$equal: [{$get_input: chosen}, a]}", value="a"), ["empty"]),
])
def test_a_group_stands_for_its_members(targets, applies_to, nodes):
    assert targets(**applies_to) == nodes
