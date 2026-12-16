"""
What an embedding application adds to validation (tosca_core.extensions).

tosca-core runs no artifacts, and knows nothing of what runs them. An
application can register implementation checks, called for every
implementation artifact with its artifact type's qualified name, whose
errors join the artifact's own; node template checks, called for every
node template of a service template, whose error is the template's; and
it can install an evaluator for
functions a profile implements with an artifact. With neither, any artifact
type is accepted, and such a function -- Python or not -- is left
unevaluated, as it is when an evaluator says it cannot evaluate it.

Artifacts and signatures are stand-ins; no database is used.
"""

from types import SimpleNamespace

import pytest

from tosca_core import extensions
from tosca_core.models.function_declaration import ToscaSignature
from tosca_core.validate.operation_implementation import (
    ToscaOperationImplementationValidator,
    operation_input_names,
    operation_output_names,
)


@pytest.fixture(autouse=True)
def nothing_registered(monkeypatch):
    monkeypatch.setattr(extensions, "_checks", [])
    monkeypatch.setattr(extensions, "_node_template_checks", [])
    monkeypatch.setattr(extensions, "_evaluator", None)


# ---------------------------------------------------------------------------
# Implementation checks
# ---------------------------------------------------------------------------

def _artifact(type_name):
    """An implementation artifact of the named type, as validation sees it"""
    return SimpleNamespace(
        name="impl",
        declaration=SimpleNamespace(type_entity=SimpleNamespace(qualified_name=type_name)))


def _check(artifact, operation=None):
    return ToscaOperationImplementationValidator().check_implementation(artifact, None, operation)


def test_with_no_checks_any_artifact_type_is_accepted():
    assert _check(_artifact("com.example:1.0:Anything")) == {}


def test_a_check_sees_the_type_name_and_its_errors_are_reported():
    seen = []

    def check(artifact, type_name, operation, declaration):
        seen.append((type_name, operation))
        return {"processor": f"cannot run '{type_name}'"}

    extensions.register_implementation_check(check)
    assert _check(_artifact("com.example:1.0:Script"), "op") == {
        "processor": "cannot run 'com.example:1.0:Script'"}
    assert seen == [("com.example:1.0:Script", "op")]


def test_the_errors_of_every_check_are_reported():
    extensions.register_implementation_check(lambda *args: {"a": "first"})
    extensions.register_implementation_check(lambda *args: {})
    extensions.register_implementation_check(lambda *args: {"b": "second"})
    assert _check(_artifact("t")) == {"a": "first", "b": "second"}


def test_registering_a_check_again_runs_it_once():
    calls = []

    def check(*args):
        calls.append(args)
        return {}

    extensions.register_implementation_check(check)
    extensions.register_implementation_check(check)
    _check(_artifact("t"))
    assert len(calls) == 1


def test_an_artifact_whose_type_does_not_resolve_is_left_to_its_own_validation():
    extensions.register_implementation_check(lambda *args: {"x": "should not run"})
    assert _check(SimpleNamespace(name="impl")) == {}


class Declared:
    def __init__(self, inputs=(), outputs=(), interface=None):
        self.inputs, self.outputs = list(inputs), list(outputs)
        self._containing_interface_declaration = interface
        self._containing_interface_type = None

    def get_input_declarations(self):
        return {name: None for name in self.inputs}

    def get_output_declarations(self):
        return {name: None for name in self.outputs}


def test_an_operations_names_include_its_interfaces_and_its_templates():
    declaration = Declared(inputs=["a"], outputs=["x"], interface=Declared(inputs=["b"], outputs=["y"]))
    template = SimpleNamespace(inputs={"c": 1}, outputs={"z": []})
    assert operation_input_names(template, declaration) == ["a", "b", "c"]
    assert operation_output_names(template, declaration) == ["x", "y", "z"]


# ---------------------------------------------------------------------------
# The function evaluator
# ---------------------------------------------------------------------------

class Signature:
    evaluate = ToscaSignature.evaluate
    intrinsics = {}
    result = None

    def __init__(self):
        self.function = SimpleNamespace(name="f")
        self.artifacts = ["f.py"]

    def resolve_templated_type(self, context, args, value_declaration):
        return None

    def evaluate_function_arguments(self, context, args, **kwargs):
        return args

    def function_expression(self, args, resolved_type):
        return {"$f": args}


def test_with_no_evaluator_the_function_is_left_unevaluated():
    assert extensions.function_evaluator() is None
    assert Signature().evaluate(None, [1]) == {"$f": [1]}


def test_an_evaluator_is_installed_and_removed():
    def evaluator(signature, context, args):
        return 42

    extensions.set_function_evaluator(evaluator)
    assert extensions.function_evaluator() is evaluator
    extensions.set_function_evaluator(None)
    assert extensions.function_evaluator() is None


def test_the_evaluator_is_given_the_signature_and_the_evaluated_arguments():
    seen = []

    def evaluator(signature, context, args):
        seen.append((signature.function.name, context, args))
        return 42

    extensions.set_function_evaluator(evaluator)
    assert Signature().evaluate("ctx", [1]) == 42
    assert seen == [("f", "ctx", [1])]


def test_a_function_the_evaluator_cannot_evaluate_is_left_unevaluated():
    def evaluator(signature, context, args):
        raise extensions.CannotEvaluate("not mine")

    extensions.set_function_evaluator(evaluator)
    assert Signature().evaluate(None, [1]) == {"$f": [1]}


def test_an_evaluator_that_fails_fails_the_evaluation():
    def evaluator(signature, context, args):
        raise RuntimeError("script exited 1")

    extensions.set_function_evaluator(evaluator)
    with pytest.raises(NotImplementedError, match="script exited 1"):
        Signature().evaluate(None, [1])


# ---------------------------------------------------------------------------
# Node template checks
# ---------------------------------------------------------------------------

# A selectable node that no requirement targets: TOSCA selects it by its
# node filter, and it may, but need not, be the target of a relationship
SELECTED_ALONE = """\
tosca_definitions_version: tosca_2_0
node_types:
  Compute: {}
service_template:
  node_templates:
    my-node:
      type: Compute
      directives: [ select ]
"""


def _validate(catalog, text):
    from tosca_core.csar import validate_csar
    (catalog / "main.yaml").write_text(text)
    return validate_csar(str(catalog / "main.yaml"))


def test_a_selectable_node_need_not_be_targeted(catalog):
    assert _validate(catalog, SELECTED_ALONE) == {}


def test_a_node_template_check_sees_every_node_template_and_refuses_it(catalog):
    seen = []

    def check(node_template):
        seen.append(node_template.name)
        if node_template.is_selectable() and not node_template.targeted_by:
            return f"'select' node {node_template.name} is not targeted"
        return None

    extensions.register_node_template_check(check)
    errors = _validate(catalog, SELECTED_ALONE)
    assert seen == ["my-node"]
    assert "'select' node my-node is not targeted" in str(errors)
    assert "my-node" in str(errors).split("is not targeted")[0]


def test_registering_a_node_template_check_again_runs_it_once(catalog):
    calls = []

    def check(node_template):
        calls.append(node_template.name)

    extensions.register_node_template_check(check)
    extensions.register_node_template_check(check)
    assert _validate(catalog, SELECTED_ALONE) == {}
    assert calls == ["my-node"]


# A selectable node a requirement targets, written before and after the
# template whose requirement targets it: a mapping has no order
_TARGETED_TYPES = """\
tosca_definitions_version: tosca_2_0
capability_types:
  Host: {}
relationship_types:
  HostedOn:
    valid_capability_types: [ Host ]
node_types:
  Compute:
    capabilities:
      host: Host
  App:
    requirements:
      - host:
          capability: Host
          relationship: HostedOn
service_template:
  node_templates:
"""
_PICKED = """\
    my-node:
      type: Compute
      directives: [ select ]
"""
_APP = """\
    app:
      type: App
      requirements:
        - host: my-node
"""


@pytest.mark.parametrize("templates", [_PICKED + _APP, _APP + _PICKED],
                         ids=["select node first", "select node last"])
def test_a_node_template_check_sees_every_relationship_targeting_it(catalog, templates):
    targeted = {}

    def check(node_template):
        targeted[node_template.name] = len(node_template.targeted_by)

    extensions.register_node_template_check(check)
    assert _validate(catalog, _TARGETED_TYPES + templates) == {}
    assert targeted == {"my-node": 1, "app": 0}
