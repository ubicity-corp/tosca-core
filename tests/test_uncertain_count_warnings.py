"""
Onboarding warns about a count that a substituting template takes from a value
that some assignments of the substituted node may not have.

A property mapping over every relationship of a requirement fills a list input
with one entry for each assignment. Null in it stands for a dropped assignment,
and for a value left unset where the property is optional, so an assignment
without the value is not counted.

DB-free: the real validator method runs on stand-in types and templates.
"""

from types import SimpleNamespace

import pytest

from tosca_core.validate.substitution_mappings import ToscaSubstitutionMappingsValidator

MAC = ('RELATIONSHIP', 'ocf', 'ALL', 'mac-address')
NAME = ('RELATIONSHIP', 'ocf', 'ALL', 'TARGET', 'name')


def warnings(caplog, properties, count=1, requirement_count=1):
    node_type = SimpleNamespace(name='Switch', get_property_declaration=lambda path:
                                SimpleNamespace(is_required=lambda: path == NAME))
    link = SimpleNamespace(name='link', count=requirement_count)
    port = SimpleNamespace(name='port', count=count, requirements=[link])
    service = SimpleNamespace(node_templates={'port': port})
    validator = ToscaSubstitutionMappingsValidator.__new__(ToscaSubstitutionMappingsValidator)
    with caplog.at_level('WARNING'):
        validator.warn_uncertain_counts(service, node_type, SimpleNamespace(properties=properties))
    return [record.getMessage() for record in caplog.records]


@pytest.mark.parametrize('argument', ['macs', ['macs']])
def test_a_node_counted_from_an_optional_value_warns(caplog, argument):
    [warning] = warnings(caplog, {MAC: 'macs'}, {'$length': [{'$get_input': argument}]})
    assert "'port'" in warning and 'mac-address' in warning


def test_a_requirement_counted_from_an_optional_value_warns(caplog):
    [warning] = warnings(caplog, {MAC: 'macs'}, 1, {'$length': [{'$get_input': 'macs'}]})
    assert "the count of 'link' in node template 'port'" in warning


def test_a_count_from_a_required_value_does_not_warn(caplog):
    assert not warnings(caplog, {MAC: 'macs', NAME: 'names'},
                        {'$length': [{'$get_input': 'names'}]})


def test_an_optional_list_that_is_one_value_does_not_warn(caplog):
    assert not warnings(caplog, {'labels': 'macs'}, {'$length': [{'$get_input': 'macs'}]})


@pytest.mark.parametrize('count', [2, {'$get_input': 'macs'}, {'$length': [['a', 'b']]}])
def test_any_other_count_does_not_warn(caplog, count):
    assert not warnings(caplog, {MAC: 'macs'}, count)


def test_no_property_mappings(caplog):
    assert not warnings(caplog, None)
