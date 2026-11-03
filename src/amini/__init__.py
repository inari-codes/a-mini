from .parser import parse_program
from .runtime import Runtime


def run(source: str, output=print) -> None:
    """Parse and execute an A Mini program."""
    program = parse_program(source)
    runtime = Runtime(output=output)
    runtime.execute(program)
