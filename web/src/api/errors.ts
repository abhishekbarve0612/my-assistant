/** A failed API call, carrying the backend's `{code, message, retryable, details}` shape. */
export class ApiError extends Error {
  readonly code: string;
  readonly retryable: boolean;
  readonly details: Record<string, unknown>;
  readonly status: number;

  constructor(
    body: { code: string; message: string; retryable?: boolean; details?: Record<string, unknown> },
    status = 0,
  ) {
    super(body.message);
    this.name = "ApiError";
    this.code = body.code;
    this.retryable = body.retryable ?? false;
    this.details = body.details ?? {};
    this.status = status;
  }
}

/** The server definitively refused this command; retain text, release its sealed send. */
export const rejectedMutation = (error: unknown): error is ApiError =>
  error instanceof ApiError && error.status >= 400 && error.status < 500 && error.status !== 408;
