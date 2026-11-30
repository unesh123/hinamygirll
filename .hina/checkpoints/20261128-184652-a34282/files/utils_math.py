"""Math utility functions."""
_memo: dict[int, int] = {}

def fibonacci(n: int) -> int:
    """Calculate the n-th Fibonacci number with memoization."""
    if n <= 1:
        return n
    if n not in _memo:
        _memo[n] = fibonacci(n - 1) + fibonacci(n - 2)
    return _memo[n]
