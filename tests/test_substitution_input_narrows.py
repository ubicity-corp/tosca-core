"""
A property maps onto an input of the property's type, of a type the property's
derives from, or of a type deriving from the property's. The last narrows: the
substituting template accepts only some of the values the abstract type admits,
and instantiating it checks each mapped value against the input's declaration.
Unrelated types are refused.

DB-free: the real validator method runs on stand-in declarations.
"""

from types import SimpleNamespace

import pytest

from tosca_core.validate.substitution_mappings import ToscaSubstitutionMappingsValidator


class Type:
    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent

    def has_type(self, other):
        t = self
        while t is not None:
            if t is other:
                return True
            t = t.parent
        return False


STRING = Type('string')
URL = Type('Url', STRING)
SSH_URL = Type('SshUrl', URL)
INTEGER = Type('integer')


class Declaration:
    def __init__(self, type_entity, required=True):
        self.name = 'x'
        self.type = type_entity.name
        self.type_entity = type_entity
        self.required = required

    def has_type(self, other):
        return self.type_entity.has_type(other)

    def is_required(self):
        return self.required


def mapping_error(property_type, input_type):
    validator = ToscaSubstitutionMappingsValidator.__new__(ToscaSubstitutionMappingsValidator)
    service = SimpleNamespace(inputs={'i': Declaration(input_type)})
    return validator.validate_property_to_input_mapping(service, Declaration(property_type), 'i')


@pytest.mark.parametrize('property_type, input_type', [
    (URL, URL),          # the same type
    (SSH_URL, URL),      # the input widens
    (URL, SSH_URL),      # the input narrows
])
def test_compatible_types_map(property_type, input_type):
    assert mapping_error(property_type, input_type) is None


@pytest.mark.parametrize('property_type, input_type', [
    (URL, INTEGER),
    (INTEGER, SSH_URL),
])
def test_unrelated_types_are_refused(property_type, input_type):
    assert 'incompatible' in mapping_error(property_type, input_type)
