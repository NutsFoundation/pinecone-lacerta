from heist.scheme import LightweightScheme, SchemeSnapshot, SchemeValidationError
from heist.manhattan.schemes import validate_task_info


async def load_task_scheme(manhattan, task_guid: str | None) -> SchemeSnapshot | None:
    if not task_guid:
        return None
    if manhattan is None:
        raise SchemeValidationError("Manhattan client is required to resolve a Heist task's scheme binding")
    task = validate_task_info(await manhattan.get_task_info(task_guid), task_guid)
    scheme_guid = (task["appliedSchemeGuid"] or "").strip()
    if not scheme_guid:
        return None
    applied = await manhattan.get_task_scheme(task_guid)
    if applied.task_guid != task_guid or applied.scheme_guid != scheme_guid:
        raise SchemeValidationError("Task scheme binding changed while preparing the execution")
    entity = await manhattan.get_scheme(scheme_guid)
    if entity.get("guid") != scheme_guid:
        raise SchemeValidationError("Scheme response guid does not match the task binding")
    if entity.get("hookScriptEnable") not in (None, 0, False):
        raise SchemeValidationError("Lightweight scheme execution does not support enabled hook scripts")
    config = LightweightScheme.from_json(applied.scheme_file)
    current = LightweightScheme.from_json(entity.get("schemeFile"))
    if config.to_dict() != current.to_dict():
        raise SchemeValidationError("Scheme changed while preparing the execution")
    return SchemeSnapshot(task_guid, scheme_guid, config, entity.get("version"))
