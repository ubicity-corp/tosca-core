"""
ToscaPolicyValidator class
"""
__author__ = "Chris Lauwers"
__copyright__ = "Copyright (c) 2018-2026, Ubicity Corp."
__email__ = "info@ubicity.com"

# Logging support
import logging
logger = logging.getLogger(__name__)

# Type hint support
from typing import Any, Callable

import copy

import tosca_core.models.exceptions as te

# Validator support
from .template import ToscaTemplateValidator

# Validator
from . import get_validator
from .validator import ToscaValidator
from .activity import validate_activity as _validate_activity


class ToscaPolicyValidator(ToscaTemplateValidator):
    """The ToscaPolicyValidator class validates policies in Tosca
    service templates
    """

    def __init__(self) -> None:
        """Constructor
        """
        super(ToscaPolicyValidator, self).__init__()


    def validate_template(self, policy: "Any") -> dict:
        """Check if a policy is valid for the specified policy declaration.

        Args:
          policy: policy to validate

        Returns:
          (Possibly empty) dict of validation errors

        Raises:
          None
        """

        # Is this a valid  template
        validation_errors = super(ToscaPolicyValidator,
                                  self).validate_template(policy)

        # Does this policy have valid targets?
        errors = self.validate_targets(policy)
        if errors:
            logger.error("Policy '%s': invalid targets", policy.name)
            validation_errors['targets'] = errors
        else:
            self.resolve_group_targets(policy)

        # Does this policy have valid triggers?
        errors = self.validate_triggers(policy)
        if errors:
            logger.error("Policy '%s': invalid triggers", policy.name)
            validation_errors['triggers'] = errors

        # All done
        return validation_errors


    def validate_targets(self, policy: "Any") -> dict:
        """Check if a policy defines valid targets

        Args:
          policy(ToscaPolicy): policy for which to validate targets

        Returns:
          (Possibly empty) dict of validation errors

        Raises:
          None
        """

        validation_errors = {}

        # check targets field if present
        try:
            targets = policy.targets
        except AttributeError:
            # Optional targets attribute not present or
            # targets value is None
            logger.debug("Policy '%s': no targets to validate", policy.name)
            return validation_errors

        # Validate each target
        for target in targets:
            try:
                logger.debug("Policy '%s': validating target '%s'",
                             policy.name, target)
                try:
                    # Does target represent a valid node template?
                    target_node = policy.service.node_templates[target]

                    # Make sure this node is a valid target for the
                    # policy's type
                    target_type = target_node.declaration.type_entity
                    policy_type = policy.declaration.type_entity
                    if not policy_type.is_valid_target(target_type):
                        logger.error("Policy '%s' invalid target node '%s'", 
                                     policy.name, target)
                        validation_errors[target] = "invalid specialization <{0}> node targets".format(policy_type.name)
                except (AttributeError, KeyError):
                    # Not a reference to a node template defined in
                    # the service. Must be a group instead.
                    try:
                        target_group = policy.service.groups[target]
                        # Make sure this group is a valid target for the
                        # policy's type
                        group_type = target_group.declaration.type_entity
                        policy_type = policy.declaration.type_entity
                        if not policy_type.is_valid_target(group_type):
                            logger.error("Policy '%s' invalid target group '%s'", 
                                         policy.name, target)
                            validation_errors[target] = "invalid specialization of type's group targets ({0})".format(policy_type.name)
                    except (AttributeError, KeyError):
                        # Target group not found either.
                        logger.error("Policy '%s' has unknown target '%s'", 
                                     policy.name, target)
                        validation_errors[target] = 'not found'
                        continue
            except Exception as e:
                logger.error("Policy '%s': error while validating targets: %s", 
                             policy.name, e)
                validation_errors[target] = "validator error {0}".format(e)

        # Everything OK
        return validation_errors


    def resolve_group_targets(self, policy: "Any") -> None:
        """Replace each group a policy with triggers targets by the group's
        member nodes. A trigger responds to an event on a node, so its policy
        applies to nodes, and the runtime finds a node's policies by name.

        A policy that names no targets applies to every node its type
        allows. Where its type allows a type of group, it applies to the
        members of the groups of that type too, and is given those targets.

        A group without members stays as it was written. It names no node,
        so the policy responds to nothing on its account, where an empty list
        would mean every node.
        """
        try:
            policy.triggers
        except AttributeError:
            return
        nodes = policy.service.node_templates
        groups = policy.service.groups

        def members(group: Any) -> list:
            names = list(getattr(group, 'members', None) or [])
            if not names:
                logger.warning("Policy '%s': group '%s' has no members, so the policy "
                               "responds to nothing for it", policy.name, group.name)
            return names

        try:
            targets = policy.targets
        except AttributeError:
            policy_type = policy.declaration.type_entity
            if not self._names_target_types(policy_type):
                return
            allowed = [group for group in groups.values()
                       if policy_type.is_valid_target(group.declaration.type_entity)]
            if not allowed:
                return
            resolved = [name for name, node in nodes.items()
                        if policy_type.is_valid_target(node.declaration.type_entity)]
            for group in allowed:
                resolved.extend(members(group) or [group.name])
        else:
            resolved = []
            for target in targets:
                if target in nodes:
                    resolved.append(target)
                else:
                    resolved.extend(members(groups[target]) or [target])
        policy._targets = list(dict.fromkeys(resolved))


    @staticmethod
    def _names_target_types(policy_type: Any) -> bool:
        """Whether a policy type, or one it derives from, says which types it
        applies to."""
        while policy_type is not None:
            if getattr(policy_type, 'targets', None):
                return True
            try:
                policy_type = policy_type.parent
            except (AttributeError, te.CircularInheritance):
                return False
        return False


    def target_nodes(self, policy: "Any") -> list:
        """The node templates a policy with triggers applies to: those it
        targets, or every one its type allows."""
        nodes = policy.service.node_templates
        try:
            return [nodes[target] for target in policy.targets if target in nodes]
        except AttributeError:
            policy_type = policy.declaration.type_entity
            return [node for node in nodes.values()
                    if policy_type.is_valid_target(node.declaration.type_entity)]


    def _for_each_target(self, policy: "Any", expression: Any,
                         validate: Callable[[Any, Any], Any]) -> Any:
        """Validate an expression of a policy's trigger as it is evaluated:
        in the context of the node that had the event, which is what ``SELF``
        refers to. That can be any node the policy applies to, so the
        expression has to be valid for each.

        Args:
          expression: the expression, as written
          validate: validates it in the context given, and returns its
            canonical form
        Returns:
          the canonical form, which is the same for each node
        Raises:
          ValidationError: naming each node it is not valid for
        """
        targets = self.target_nodes(policy)
        if not targets:
            return validate(policy, expression)
        errors: dict = {}
        forms: list = []
        for node in targets:
            try:
                forms.append((node, validate(node, copy.deepcopy(expression))))
            except te.ValidationError as e:
                errors[node.name] = e.errors
        if errors:
            # What is wrong for every node is not about any one of them
            found = list(errors.values())
            if len(found) == len(targets) and all(error == found[0] for error in found):
                raise te.ValidationError('invalid expression', found[0])
            raise te.ValidationError('invalid expression', errors)
        first, form = forms[0]
        for node, other in forms[1:]:
            # A function with several signatures is resolved to the one that
            # takes its arguments' types, and one expression is stored.
            if other != form:
                raise te.ValidationError(
                    'invalid expression',
                    f"reads values of different types in '{first.name}' and '{node.name}'")
        return form


    def validate_triggers(self, policy: "Any") -> dict:
        """Check if a policy template has valid triggers

        Args:
          policy(ToscaPolicyTemplate): policy template for which to
            validate triggers

        Returns:
          (Possibly empty) dict of validation errors

        Raises:
          None
        """

        validation_errors = {}
        
        # Get triggers field if present
        try:
            triggers = policy.triggers
        except AttributeError:
            # Optional triggers attribute not present or
            # triggers value is None
            logger.debug("Policy '%s': no triggers to validate", policy.name)
            return validation_errors

        # Validate each trigger individually
        for trigger_name, trigger in triggers.items():
            errors = self.validate_trigger(policy, trigger)
            if errors:
                validation_errors[trigger_name] = errors

        # All done
        return validation_errors
        

    def validate_trigger(self, policy: "Any", trigger: dict) -> dict:
        """Check if a policy template has a valid trigger. Triggers use an
         (event, condition, action) pattern. We validate each of these
         separately.

        Args:
          policy(ToscaPolicyTemplate): policy template for which to
            validate the (event, condition, action) trigger.

        Returns:
          (Possibly empty) dict of validation errors

        Raises:
          None
        """
        
        logger.debug("%s: validating trigger '%s'", policy.name, trigger['name'])
        validation_errors = {}

        # validate event
        errors = self.validate_event(policy, trigger)
        if errors:
            logger.error("Trigger %s: invalid event", trigger['name'])
            validation_errors["event"] = errors

        # validate condition
        errors = self.validate_condition(policy, trigger)
        if errors:
            logger.error("Trigger %s: invalid constraints", trigger['name'])
            validation_errors["condition"] = errors

        # validate action
        errors = self.validate_action(policy, trigger)
        if errors:
            logger.error("Trigger %s: invalid action", trigger['name'])
            validation_errors["action"] = errors
        
        # All done
        return validation_errors


    def validate_event(self, policy: "Any", trigger: dict) -> dict:
        """Check if a trigger has a valid event

        Args:
          policy(ToscaPolicy): policy definition for which to validate
            the trigger

        Returns:
          (Possibly empty) dict of validation errors

        Raises:
          None
        """

        validation_errors = {}

        # Make sure we have a trigger that defines a event
        try:
            event = trigger["event"]
        except KeyError:
            logger.debug("Trigger %s does not define a event.", trigger['name'])
            return 'no event specified'

        return validation_errors


    def validate_condition(self, policy: "Any", trigger: dict) -> dict:
        """Check if a trigger has valid condition

        Args:
          policy(ToscaPolicy): policy definition for which to validate
            the trigger conditions.

        Returns:
          (Possibly empty) dict of validation errors

        Raises:
          None
        """
        # Make sure we have a trigger that defines a condition
        try:
            condition = trigger["condition"]
        except KeyError:
            logger.debug("Trigger %s does not define a condition.", trigger['name'])
            return {}

        # Upgrade Version 1.3 conditions if necessary
        if (policy.tosca_version and
            policy.tosca_version.startswith("tosca_simple_yaml")):
            validator = get_validator('ToscaCondition')
            errors = validator.validate_and_upgrade_trigger_conditions(policy.service, trigger)
            if errors:
                return errors
            condition = trigger["condition"]

        def validate(context: Any, expression: Any) -> Any:
            errors, canonical = self._validate_boolean_expression(context, expression, 'preconditions')
            if errors:
                raise te.ValidationError('invalid condition', errors)
            return canonical
        try:
            canonical = self._for_each_target(policy, condition, validate)
        except te.ValidationError as e:
            return e.errors
        trigger['condition'] = canonical
        # 'triggers' is a MutableDict, but the assignment above is to a dict
        # nested inside it, and MutableDict only tracks its own keys. Without
        # this the canonical form is never written.
        policy.triggers.changed()

        # All done
        return {}


    def validate_action(self, policy: "Any", trigger: dict) -> dict:
        """Check if a trigger has a valid action

        Args:
          policy(ToscaPolicy): policy definition for which to validate
            the trigger
        Returns:
          (Possibly empty) dict of validation errors
        Raises:
          None
        """

        validation_errors = {}

        try:
            actions = trigger["action"]
        except KeyError:
            logger.debug("Trigger %s has no action.", trigger['name'])
            return validation_errors
        try:
            counter = 0
            for activity in actions:
                activity['name'] = str(counter)
                logger.debug("validating activity '%s'", activity['name'])
                counter = counter+1
                errors = self.validate_activity(policy, activity)
                if errors: validation_errors[activity['name']] = errors
        except TypeError:
            logger.debug("Trigger %s has an action that is not a list.", trigger['name'])
            return f"Trigger '{trigger['name']}' has an action that is not a list"

        return validation_errors


    def validate_activity(self, policy: "Any", activity: dict) -> "Any":
        """Check if policy activities are valid.

        Shares the action dispatch with workflow steps via
        ``validate.activity.validate_activity``. ``call_operation``
        passes no resolver because the orchestrator hasn't yet decided
        which entity a policy trigger calls the operation on, so the
        check stops at the syntactic level (operation present and
        formatted as ``<interface>.<operation>``).
        """
        return _validate_activity(
            policy, activity,
            owner_label='Policy',
            changed_collection=policy.triggers,
            validate_input=lambda declaration, value: self._for_each_target(
                policy, value, declaration.validate_value),
        )
