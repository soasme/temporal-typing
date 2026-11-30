"""Scopes as Python has them: a comprehension's variables are its own, a walrus in one binds the module's
name, an annotation in a class reads the class's names, and a comprehension in a class reads a function's
around it."""

squares = [i * i for i in range(3)]
leaked = i  # E: unknown-name
late = lambda: j  # E: unknown-name
pairs = {j: 0 for j in range(2)}
counted = [(last := k) for k in range(3)]
after = last


def reads_loop() -> int:
    return k  # E: unknown-name


class Box:
    Size = int
    width: Size = 3

    def area(self, by: Size) -> Size:
        return self.width * by


def make() -> None:
    step = 2

    class Inner:
        steps = [step for _ in range(2)]
        lost = [gone for _ in range(2)]  # E: unknown-name


def doubled(n: int) -> int:
    return n * 2


halved = n // 2  # E: unknown-name


def scaled(by=lambda m: m * 2) -> int:
    return by(1)


shifted = m + 1  # E: unknown-name


def handles() -> int:
    try:
        return 1
    except ValueError as err:
        return len(str(err))


def matches(v: int) -> int:
    match v:
        case [first, *others]:
            return len(others) + first
        case {"k": _, **extra}:
            return len(extra)
        case _:
            return v


caught = err  # E: unknown-name
