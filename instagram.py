"""
Instagram Graph API client.

All outbound calls to Meta's Graph API live here. Every function:
  - logs the request/response
  - retries on rate-limit (HTTP 429 / Graph error code 4, 17, 32) with
    exponential backoff
  - raises InstagramAPIError on unrecoverable failures so callers can decide
    what to do (e.g. mark a webhook event as failed vs. processed)

Uses only the official Instagram Graph API (via Facebook Graph API), no
unofficial/private endpoints and no browser-automation libraries.
"""

import logging
import time
from typing import Optional

import httpx

logger = logging.getLogger("instagram_api")

GRAPH_API_VERSION = "v21.0"
GRAPH_API_BASE = f"https://graph.instagram.com/{GRAPH_API_VERSION}"

MAX_RETRIES = 4
BASE_BACKOFF_SECONDS = 2

# Graph API error codes that indicate a transient rate-limit situation and
# are worth retrying. See Meta's Graph API error reference.
RATE_LIMIT_ERROR_CODES = {4, 17, 32, 613}


class InstagramAPIError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None, payload: Optional[dict] = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


def _request_with_retry(method: str, url: str, **kwargs) -> dict:
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with httpx.Client(timeout=15) as client:
                response = client.request(method, url, **kwargs)

            logger.info("Graph API %s %s -> %s", method, url.split("?")[0], response.status_code)

            if response.status_code == 200:
                return response.json()

            body = {}
            try:
                body = response.json()
            except ValueError:
                pass

            error_code = body.get("error", {}).get("code")
            is_rate_limited = response.status_code == 429 or error_code in RATE_LIMIT_ERROR_CODES

            if is_rate_limited and attempt < MAX_RETRIES:
                wait = BASE_BACKOFF_SECONDS ** attempt
                logger.warning(
                    "Rate limited (code=%s). Retrying in %ss (attempt %s/%s)",
                    error_code, wait, attempt, MAX_RETRIES,
                )
                time.sleep(wait)
                last_error = InstagramAPIError(
                    f"Rate limited: {body}", status_code=response.status_code, payload=body
                )
                continue

            # Non-retryable error
            raise InstagramAPIError(
                f"Graph API error: {body}", status_code=response.status_code, payload=body
            )

        except httpx.RequestError as exc:
            logger.warning("Network error on attempt %s/%s: %s", attempt, MAX_RETRIES, exc)
            last_error = InstagramAPIError(f"Network error: {exc}")
            if attempt < MAX_RETRIES:
                time.sleep(BASE_BACKOFF_SECONDS ** attempt)
                continue

    raise last_error or InstagramAPIError("Unknown error calling Graph API")


def reply_to_comment(comment_id: str, message: str, access_token: str) -> dict:
    """Post a public reply to a comment.
    Graph API: POST /{comment-id}/replies
    """
    url = f"{GRAPH_API_BASE}/{comment_id}/replies"
    payload = {"message": message, "access_token": access_token}
    result = _request_with_retry("POST", url, data=payload)
    logger.info("Replied to comment %s", comment_id)
    return result


def send_dm(instagram_user_id: str, message: str, ig_business_account_id: str, access_token: str) -> dict:
    """Send a private DM to a commenter.
    Graph API: POST /{ig-business-account-id}/messages

    IMPORTANT LIMITATION (see README): this only succeeds if the recipient
    has messaged the business before, OR the app has been approved for the
    instagram_manage_messages "human agent" / advanced access use case.
    """
    url = f"{GRAPH_API_BASE}/{ig_business_account_id}/messages"
    payload = {
        "recipient": {"id": instagram_user_id},
        "message": {"text": message},
        "access_token": access_token,
    }
    result = _request_with_retry("POST", url, json=payload)
    logger.info("Sent DM to IG user %s", instagram_user_id)
    return result


def get_post_details(post_id: str, access_token: str) -> dict:
    """Fetch thumbnail + caption for display in the dashboard.
    Graph API: GET /{ig-media-id}?fields=caption,media_url,thumbnail_url,permalink
    """
    url = f"{GRAPH_API_BASE}/{post_id}"
    params = {
        "fields": "caption,media_url,thumbnail_url,permalink,media_type",
        "access_token": access_token,
    }
    return _request_with_retry("GET", url, params=params)


def verify_long_lived_token(access_token: str, app_id: str, app_secret: str) -> dict:
    """Debug/verify a token's validity and expiry via the /debug_token endpoint."""
    url = f"{GRAPH_API_BASE}/debug_token"
    params = {
        "input_token": access_token,
        "access_token": f"{app_id}|{app_secret}",
    }
    return _request_with_retry("GET", url, params=params)
