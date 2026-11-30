def is_palindrome(s: str) -> bool:
    """Determine if a string is a palindrome, ignoring non-alphanumeric characters and case."""
    cleaned = ''.join(c.lower() for c in s if c.isalnum())
    return cleaned == cleaned[::-1]
