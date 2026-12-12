import pressure_cooker


def test_package_is_installed_with_a_version() -> None:
    assert pressure_cooker.__version__ == "0.1.0"
