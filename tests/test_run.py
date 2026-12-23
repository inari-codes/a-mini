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


def test_run_if_true():
    output = []

    run(
        """
        if true
            say "Passed!"
        end
        """,
        output=output.append,
    )

    assert output == ["Passed!"]


def test_run_if_false_without_else():
    output = []

    run(
        """
        if false
            say "Should not appear"
        end
        """,
        output=output.append,
    )

    assert output == []


def test_run_if_else():
    output = []

    run(
        """
        if false
            say "Passed!"
        else
            say "Try again!"
        end
        """,
        output=output.append,
    )

    assert output == ["Try again!"]


def test_run_nested_if():
    output = []

    run(
        """
        if true
            if true
                say "Nested!"
            end
        end
        """,
        output=output.append,
    )

    assert output == ["Nested!"]
