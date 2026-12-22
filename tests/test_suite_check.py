"""The CI check that every test ran (D-131) must itself be able to fail."""
import check_every_test_ran as c


def xml(tmp_path, name, cases):
    p = tmp_path / f"{name}.xml"
    p.write_text("<testsuites><testsuite>" + "".join(
        f'<testcase classname="{k}" name="{n}">{b}</testcase>' for k, n, b in cases)
        + "</testsuite></testsuites>")
    return p


def test_a_skip_is_fine_only_when_another_environment_ran_the_test(tmp_path):
    a = xml(tmp_path, "a", [("tests.test_x", "t1", ""), ("tests.test_x", "t2", "<skipped/>")])
    b = xml(tmp_path, "b", [("tests.test_x", "t1", "<skipped/>"), ("tests.test_x", "t2", "")])
    assert c.problems(c.read([a, b])[0], ["test_x"]) == []
    assert c.problems(c.read([a])[0], ["test_x"]) == ["passed in no environment: tests.test_x::t2"]


def test_failures_errors_and_empty_files_are_reported(tmp_path):
    a = xml(tmp_path, "a", [("tests.test_x", "t1", "<failure/>"), ("", "tests.test_y", "<skipped/>")])
    b = xml(tmp_path, "b", [("tests.test_x", "t1", "")])
    got = c.problems(c.read([a, b])[0], ["test_x", "test_y"])
    assert got == ["failed: tests.test_x::t1 (a)", "no test ran from: tests/test_y.py"]
