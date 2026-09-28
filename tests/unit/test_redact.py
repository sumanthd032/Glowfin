"""Secret masking before excerpts reach a hosted LLM.

Fake credentials are assembled at runtime so no literal in this file looks like a real token to
secret scanners.
"""

from __future__ import annotations

import pytest

from glowfin.generation.prompt import ContextExcerpt
from glowfin.generation.redact import MASK, redact_excerpts, redact_lines, redact_text

GITHUB = "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
GROQ = "gs" + "k_" + "Zq8Xw7Vu6Ts5Rq4Po3Nm2Lk1Ji0Hg9Fe8Dc"
ANTHROPIC = "sk-" + "ant-api03-" + "Qw3Er5Ty7Ui9Op1As3Df5Gh7Jk9Lz2Xc4"
AWS_EXAMPLE = "AKIA" + "IOSFODNN7EXAMPLE"  # AWS's documented example key


@pytest.mark.parametrize("secret", [GITHUB, GROQ, ANTHROPIC, AWS_EXAMPLE])
def test_known_key_formats_are_masked(secret: str) -> None:
    line = f'client = Client(key="{secret}")'
    assert redact_text(line) == f'client = Client(key="{MASK}")'


def test_random_literal_assigned_to_a_secret_name_is_masked() -> None:
    assert redact_text('SECRET_KEY = "f8a9S7d6F5a4s3D2f1q0"') == f'SECRET_KEY = "{MASK}"'
    assert redact_text("DB_PASSWORD=Xk29fLq81mZp04TbWr") == f"DB_PASSWORD={MASK}"


@pytest.mark.parametrize(
    "code",
    [
        "api_key = config.groq_api_key.get_secret_value()",
        'token = os.environ["GITHUB_TOKEN"]',
        "password = prompt_for_password(user)",
        'SECRET_KEY = "your-secret-key-here"',
        'author = "Sumanth D"',
        "def rotate_token(token: str) -> str:",
        'TOKEN_URL = "https://auth.example.com/oauth/token/refresh/v2"',
    ],
)
def test_ordinary_code_is_left_alone(code: str) -> None:
    assert redact_text(code) == code


def test_private_key_block_keeps_its_line_count() -> None:
    lines = [
        "KEY = '''",
        "-----BEGIN RSA PRIVATE KEY-----",
        "MIIEowIBAAKCAQEA0aB1cD2eF3gH4iJ5kL6mN7oP8qR9sT0uV1wX2yZ3",
        "aB4cD5eF6gH7iJ8kL9mN0oP1qR2sT3uV4wX5yZ6aB7cD8eF9gH0iJ1k",
        "-----END RSA PRIVATE KEY-----",
        "'''",
    ]
    out, masked = redact_lines(lines)
    assert len(out) == len(lines)
    assert out[2] == out[3] == MASK
    assert out[1] == lines[1] and out[4] == lines[4]
    assert masked == 1


def test_private_key_on_one_line_is_masked_whole() -> None:
    line = '"key": "-----BEGIN PRIVATE KEY-----\\nMIIEvQ...\\n-----END PRIVATE KEY-----"'
    assert redact_text(line) == MASK


def test_excerpt_spans_and_line_numbers_are_preserved() -> None:
    excerpt = ContextExcerpt(
        file_path="settings.py",
        start_line=10,
        end_line=12,
        symbol="settings",
        symbol_type="module",
        language="python",
        lines=("import os", f'GROQ_KEY = "{GROQ}"', "DEBUG = False"),
    )
    (redacted,), masked = redact_excerpts([excerpt])
    assert masked == 1
    assert redacted.span == excerpt.span
    assert len(redacted.lines) == 3
    assert GROQ not in redacted.text

    clean = ContextExcerpt("a.py", 1, 1, "f", "function", "python", ("return 1",))
    (same,), none = redact_excerpts([clean])
    assert same is clean and none == 0
