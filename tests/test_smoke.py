from typer.testing import CliRunner

import ai_guardrails
from ai_guardrails.cli import app


def test_package_imports():
    assert ai_guardrails.__version__ == "0.1.0"


def test_cli_help_and_version():
    runner = CliRunner()
    help_result = runner.invoke(app, ["--help"])
    assert help_result.exit_code == 0
    assert "AI-Guardrails" in help_result.output
    version_result = runner.invoke(app, ["version"])
    assert version_result.exit_code == 0
    assert version_result.output.strip() == ai_guardrails.__version__
