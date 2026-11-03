from amini import run


def test_run_executes_program():
    output = []

    run(
        """
        set score to 10
        say score + 5
        """,
        output=output.append,
    )

    assert output == [15]


def test_run_executes_multiple_statements():
    output = []

    run(
        """
        say "Hello"
        say 2 + 3
        say true
        """,
        output=output.append,
    )

    assert output == ["Hello", 5, True]
