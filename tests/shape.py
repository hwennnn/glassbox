"""Compare the shape of two JSON values: same keys, same kinds of value, all the way down."""

from typing import Any


def differences(real: Any, example: Any, at: str = "") -> list[str]:
    if real is None or example is None:
        return []  # the type allows null here, and the other side shows what else it can be
    if isinstance(example, bool) != isinstance(real, bool) or (
        not isinstance(real, int | float) and type(real) is not type(example)
    ):
        return [f"{at}: {type(real).__name__} and {type(example).__name__}"]
    if isinstance(example, dict):
        found = [f"{at}.{key}: only in one" for key in sorted(set(real) ^ set(example))]
        for key in sorted(set(real) & set(example)):
            if key not in FREE:
                found += differences(real[key], example[key], f"{at}.{key}")
        return found
    if isinstance(example, list) and example and real:
        return [one for row in real for one in differences(row, example[0], f"{at}[]")]
    return []


FREE = {"spec", "data", "body"}  # typed as unknown
