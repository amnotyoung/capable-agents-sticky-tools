"""Small shared JSON schemas and local validation (Python standard library only)."""


def obj(properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


def array(items, maximum=20):
    return {"type": "array", "items": items, "maxItems": maximum}


def string(maximum=2000, nullable=False):
    return {"type": ["string", "null"] if nullable else "string", "maxLength": maximum}


ANSWERS = array(obj({"id": string(100), "value": string(200)}), 20)
TASK_OUTPUT = obj({"answers": ANSWERS})
ACTIONS = ["work", "use_ai", "create_artifact", "publish", "retrieve",
           "ask_help", "coach", "review", "attend_training", "request_certification",
           "give_guest_lecture", "join_hackathon", "abandon", "wait"]
DECISION = obj({
    "action": {"type": "string", "enum": ACTIONS},
    "task_id": string(100, True),
    "target_id": string(100, True),
    "artifact_ids": array(string(100), 3),
    "content": string(3000),
    "answers": ANSWERS,
    "scope": {"type": ["string", "null"], "enum": ["organization", "shared", None]},
    "review_result": {"type": ["string", "null"], "enum": ["approve", "reject", None]},
    "support_event_id": string(100, True),
    "messages": array(obj({"recipient_id": string(100), "text": string(600)}), 2),
    "brief_reason": string(400),
    "memory_note": string(400),
})


def validate(value, schema, path="root"):
    """Validate the deliberately small subset used in our API contracts."""
    types = schema["type"]
    types = [types] if isinstance(types, str) else types
    actual = ("null" if value is None else "boolean" if type(value) is bool else "object" if isinstance(value, dict)
              else "array" if isinstance(value, list) else "string" if isinstance(value, str)
              else "invalid")
    if actual not in types:
        raise ValueError(f"{path}: wrong type")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path}: unexpected value")
    if actual == "object":
        if set(value) != set(schema["properties"]):
            raise ValueError(f"{path}: missing or unknown fields")
        for key, field in schema["properties"].items():
            validate(value[key], field, f"{path}.{key}")
    elif actual == "array":
        if len(value) > schema["maxItems"]:
            raise ValueError(f"{path}: too many items")
        for item in value:
            validate(item, schema["items"], path + "[]")
    elif actual == "string" and "maxLength" in schema and len(value) > schema["maxLength"]:
        raise ValueError(f"{path}: too long")
