"""
A CSAR's entry definitions are any TOSCA file: a profile, a service
template, or definitions only.

TOSCA's Entry-Definitions names "the TOSCA definitions file that SHOULD be
used as entry point", and a file of types or functions with neither a
profile name nor a service template is one: it is what other files import.
Validating it validates those definitions. Whether such a CSAR can be added
to a catalog is the embedding application's to decide. A CSAR that defines
both a profile and a service template is still refused.
"""

import textwrap

from tosca_core.csar import validate_csar

# Types, but no profile name and no service template
DEFINITIONS = textwrap.dedent("""\
    tosca_definitions_version: tosca_2_0
    node_types:
      Server: {}
    """)

# Definitions only, with an error in them
BROKEN_DEFINITIONS = textwrap.dedent("""\
    tosca_definitions_version: tosca_2_0
    node_types:
      Server:
        derived_from: NoSuchType
    """)

SERVICE = textwrap.dedent("""\
    tosca_definitions_version: tosca_2_0
    node_types:
      Server: {}
    service_template:
      node_templates:
        server:
          type: Server
    """)

BOTH = textwrap.dedent("""\
    tosca_definitions_version: tosca_2_0
    profile: org.example.both
    node_types:
      Server: {}
    service_template:
      node_templates:
        server:
          type: Server
    """)


def test_a_file_of_definitions_only_validates(catalog):
    (catalog / "definitions.yaml").write_text(DEFINITIONS)
    assert validate_csar(str(catalog / "definitions.yaml")) == {}


def test_the_definitions_in_it_are_still_validated(catalog):
    (catalog / "broken.yaml").write_text(BROKEN_DEFINITIONS)
    assert "NoSuchType" in str(validate_csar(str(catalog / "broken.yaml")))


def test_a_service_template_still_validates(catalog):
    (catalog / "service.yaml").write_text(SERVICE)
    assert validate_csar(str(catalog / "service.yaml")) == {}


def test_a_profile_with_a_service_template_is_still_refused(catalog):
    (catalog / "both.yaml").write_text(BOTH)
    assert "defines both profile and service catalog entry" in str(
        validate_csar(str(catalog / "both.yaml")))
