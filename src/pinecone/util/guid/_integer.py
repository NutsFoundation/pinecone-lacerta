MASK64 = (1 << 64) - 1
MIN_I64 = -(1 << 63)
MAX_I64 = (1 << 63) - 1


def signed_i64(value: int) -> int:
    value &= MASK64
    return value if value <= MAX_I64 else value - (1 << 64)


def require_i64(value: int) -> None:
    if type(value) is not int:
        raise TypeError("Expected an int64 integer")
    if not MIN_I64 <= value <= MAX_I64:
        raise OverflowError(f"Value outside int64 range: {value}")
