from openmeet_api.contracts import OPENAPI, openapi


def test_the_published_contract_matches_the_api():
    assert OPENAPI.read_text() == openapi(), (
        "Run `uv run python -m openmeet_api.contracts` in apps/api, then `npm run types` in apps/web")
