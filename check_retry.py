
from unittest.mock import patch, Mock

from agent.tools import request_with_retry


def create_response(status_code):

    response = Mock()

    response.status_code = status_code

    return response


# --------------------------------
# TEST 1: TEMPORARY SERVER FAILURE
# --------------------------------

print("\nTEST 1: Server recovery")

with patch(
    "agent.tools.requests.get"
) as mock_get:

    with patch(
        "agent.tools.time.sleep"
    ) as mock_sleep:

        mock_get.side_effect = [
            create_response(503),
            create_response(500),
            create_response(200)
        ]

        response = request_with_retry(
            "https://example.com",
            {}
        )

        assert response.status_code == 200

        assert mock_get.call_count == 3

        assert mock_sleep.call_count == 2

        print("API calls:", mock_get.call_count)

        print("Final status:", response.status_code)

        print("TEST 1 PASSED")


# --------------------------------
# TEST 2: AUTHENTICATION FAILURE
# --------------------------------

print("\nTEST 2: Authentication failure")

with patch(
    "agent.tools.requests.get"
) as mock_get:

    mock_get.return_value = create_response(401)

    response = request_with_retry(
        "https://example.com",
        {}
    )

    assert response.status_code == 401

    assert mock_get.call_count == 1

    print("API calls:", mock_get.call_count)

    print("TEST 2 PASSED")


# --------------------------------
# TEST 3: RATE LIMIT
# --------------------------------

print("\nTEST 3: Rate limit")

with patch(
    "agent.tools.requests.get"
) as mock_get:

    mock_get.return_value = create_response(429)

    response = request_with_retry(
        "https://example.com",
        {}
    )

    assert response.status_code == 429

    assert mock_get.call_count == 1

    print("API calls:", mock_get.call_count)

    print("TEST 3 PASSED")


# --------------------------------
# TEST 4: RETRY LIMIT
# --------------------------------

print("\nTEST 4: Persistent server failure")

with patch(
    "agent.tools.requests.get"
) as mock_get:

    with patch(
        "agent.tools.time.sleep"
    ) as mock_sleep:

        mock_get.return_value = create_response(503)

        response = request_with_retry(
            "https://example.com",
            {}
        )

        assert response.status_code == 503

        assert mock_get.call_count == 3

        assert mock_sleep.call_count == 2

        print("API calls:", mock_get.call_count)

        print("TEST 4 PASSED")


print("\nAll retry tests passed.")
