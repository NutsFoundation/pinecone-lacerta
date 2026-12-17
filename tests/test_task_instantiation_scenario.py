import pytest

from odin.proc.image.contracts import ProcessCommand
from odin.proc.image.scenario import INSTANTIATION_SCENARIO_ENV, TaskInstantiationScenario


def test_scenario_is_explicit_and_optional_for_legacy_images():
    command = ProcessCommand("p", "task", "test://image")
    assert command.instantiation_scenario is None
    with pytest.raises(ValueError):
        command.require_instantiation_scenario()
    for scenario in TaskInstantiationScenario:
        command = ProcessCommand("p", "task", "test://image", environment=((INSTANTIATION_SCENARIO_ENV, scenario.value),))
        assert command.require_instantiation_scenario() is scenario


@pytest.mark.parametrize("environment", [
    ((INSTANTIATION_SCENARIO_ENV, "NORMAL"),),
    ((INSTANTIATION_SCENARIO_ENV, "debug"),),
    ((INSTANTIATION_SCENARIO_ENV, "DEBUG"), (INSTANTIATION_SCENARIO_ENV, "PRODUCTION")),
])
def test_scenario_rejects_invalid_or_duplicate_values(environment):
    command = ProcessCommand("p", "task", "test://image", environment=environment)
    with pytest.raises(ValueError):
        command.require_instantiation_scenario()
