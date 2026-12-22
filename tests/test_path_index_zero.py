"""
An index of 0 in a path is an index, not the end of the path.

A path into a list input or property is resolved one step at a time, and what
is left after each step was tested for truth: an index of 0 read as nothing
left, so `[addresses, $node_index, 0]` answered with the list rather than its
first entry, at validation (the declaration) and at evaluation (the value).
Each step now tests for None.

DB-free: the real methods run on stand-ins.
"""

from types import SimpleNamespace

from tosca_core.models.property_declaration import ToscaPropertyDeclaration
from tosca_core.models.service_template import ToscaServiceTemplate
from tosca_core.models.workflow_template import ToscaWorkflowTemplate


class Recorder:
    """An input declaration that records the sub-entity it is asked for."""
    def __init__(self):
        self.asked = []

    def get_property_declaration(self, sub_entity):
        self.asked.append(sub_entity)
        return ('entry', sub_entity)


def test_a_service_input_path_ending_in_zero_descends():
    recorder = Recorder()
    template = SimpleNamespace(inputs={'names': recorder})
    assert ToscaServiceTemplate.get_input_declaration(template, ['names', 0]) == ('entry', 0)


def test_a_workflow_input_path_ending_in_zero_descends():
    recorder = Recorder()
    template = SimpleNamespace(inputs={'names': recorder})
    assert ToscaWorkflowTemplate.get_input_declaration(template, ['names', 0]) == ('entry', 0)


def test_a_list_declaration_descends_into_index_zero(monkeypatch):
    # [entries, $node_index, 0]: the first step selects an entry of the outer
    # list, and 0 must then select the first entry of the inner one.
    inner = Recorder()
    outer = SimpleNamespace(
        name='addresses',
        type_entity=SimpleNamespace(is_list=lambda: True, is_map=lambda: False),
        get_entry_schema=lambda: inner,
        entry_schema=inner)

    import tosca_core.models.property_declaration as module
    integer = SimpleNamespace(create_declaration=lambda name: SimpleNamespace(
        validate_value=lambda context, value: value))
    monkeypatch.setattr(module.builtin_types, 'get', lambda name: integer)

    result = ToscaPropertyDeclaration.get_property_declaration(outer, ['$node_index', 0])
    assert result == ('entry', 0)


def test_a_bare_input_name_in_a_list_is_the_input_itself():
    recorder = Recorder()
    template = SimpleNamespace(inputs={'engine': recorder})
    assert ToscaServiceTemplate.get_input_declaration(template, ['engine']) is recorder
    assert ToscaWorkflowTemplate.get_input_declaration(template, ['engine']) is recorder
    assert recorder.asked == []
