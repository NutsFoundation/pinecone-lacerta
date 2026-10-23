class CorsairError(RuntimeError):
    def __init__(
        self, message: str, *, error_code: str, request_id: str,
        http_status: int | None = None, recoverable: bool = False,
        outcome_unknown: bool = False,
    ) -> None:
        super().__init__(f"Corsair {error_code} [{request_id}]: {message}")
        self.error_code = error_code
        self.request_id = request_id
        self.http_status = http_status
        self.recoverable = recoverable
        self.outcome_unknown = outcome_unknown
