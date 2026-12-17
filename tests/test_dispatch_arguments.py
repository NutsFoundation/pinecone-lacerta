import pytest

from heist.manhattan.models import HeistDispatchRequest


def test_startup_mapping_is_snapshotted_and_serialized_as_an_object():
    values = {"artifact.arguments": '{"attempt_id":"9007199254740993"}'}
    request = HeistDispatchRequest("task", startup_args=values)
    values["artifact.arguments"] = "changed"
    assert request.to_dict()["startupArgs"] == {"artifact.arguments": '{"attempt_id":"9007199254740993"}'}
    with pytest.raises(TypeError):
        request.startup_args["artifact.arguments"] = "changed"
    assert "startupArgs" not in HeistDispatchRequest("task").to_dict()


@pytest.mark.parametrize("value", [[], {"": "value"}, {"key": 3}, {"key": "line\n"}, {"key": "x" * 16385}])
def test_invalid_startup_arguments_are_rejected(value):
    with pytest.raises(ValueError):
        HeistDispatchRequest("task", startup_args=value)
